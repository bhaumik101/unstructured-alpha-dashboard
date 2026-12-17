"""Investor Pro: email when a holding's earnings date is confirmed. Opt-in, once per company and date."""
import pathlib
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import delete, insert

from utils import db, earnings_alerts as ea, earnings_calendar as ecal

ROOT = pathlib.Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 15)
NOW = datetime(2026, 12, 15, 7, 0, tzinfo=timezone.utc)


def _yahoo(day, estimate):
    return {"quoteSummary": {"result": [{"calendarEvents": {"earnings": {
        "earningsDate": [{"fmt": day}], "isEarningsDateEstimate": estimate}}}]}}


@pytest.fixture
def clean():
    db.init_db()
    with db.engine.begin() as conn:
        for t in (db.earnings_upcoming, db.earnings_confirmations, db.earnings_alerts_sent,
                  db.earnings_alert_optin, db.portfolio_holdings, db.portfolios):
            conn.execute(delete(t))
        conn.execute(delete(db.users).where(db.users.c.email.like("%@ea-test.example")))
    yield


# ── what counts as a confirmation ───────────────────────────────────────────

@pytest.mark.parametrize("old,new,want", [
    (None, {"date": "2026-12-17", "confirmed": True}, False),                      # first sight
    ({"date": "2026-12-17", "confirmed": False}, {"date": "2026-12-17", "confirmed": True}, True),
    ({"date": "2026-12-15", "confirmed": None}, {"date": "2026-12-17", "confirmed": True}, True),
    ({"date": "2026-12-17", "confirmed": True}, {"date": "2026-12-17", "confirmed": True}, False),  # no change
    ({"date": "2026-12-17", "confirmed": True}, {"date": "2026-12-18", "confirmed": True}, True),   # moved
    ({"date": "2026-12-17", "confirmed": False}, {"date": "2026-12-18", "confirmed": False}, False),
    ({"date": "2026-12-10", "confirmed": False}, {"date": "2026-12-10", "confirmed": True}, False),  # past
    ({"date": "2026-12-17", "confirmed": False}, None, False),
])
def test_is_confirmation(old, new, want):
    assert ecal.is_confirmation(old, new, TODAY.isoformat()) is want


def test_the_fetch_records_a_confirmation_once(clean):
    ecal.refresh(["NKE"], get=lambda t: _yahoo("2026-12-17", True), pause=0, now=NOW)
    stats = ecal.refresh(["NKE"], get=lambda t: _yahoo("2026-12-17", False), pause=0, now=NOW)
    assert stats["confirmed"] == 1
    again = ecal.refresh(["NKE"], get=lambda t: _yahoo("2026-12-17", False), pause=0, now=NOW)
    assert again["confirmed"] == 0
    with db.engine.begin() as conn:
        assert conn.execute(db.earnings_confirmations.select()).mappings().all()[0]["date"] == "2026-12-17"


# ── who gets it ─────────────────────────────────────────────────────────────

def _user(conn, email, tier, verified=True):
    return conn.execute(insert(db.users).values(
        email=email, password_hash="x", created_at="2026-01-01", email_verified=verified,
        subscription_tier=tier)).inserted_primary_key[0]


def _hold(conn, uid, name, tickers):
    pid = conn.execute(insert(db.portfolios).values(user_id=uid, name=name, is_default=1, created_at="x",
                                                    updated_at="x")).inserted_primary_key[0]
    for t, w in tickers:
        conn.execute(insert(db.portfolio_holdings).values(portfolio_id=pid, ticker=t, weight_pct=w,
                                                          created_at="x", updated_at="x"))


@pytest.fixture
def people(clean):
    with db.engine.begin() as conn:
        pro = _user(conn, "pro@ea-test.example", "pro")
        quiet = _user(conn, "quiet@ea-test.example", "pro")                 # Pro, not opted in
        free = _user(conn, "free@ea-test.example", "free")                  # opted in, not Pro
        unver = _user(conn, "unver@ea-test.example", "pro", verified=False)
        for uid in (pro, quiet, free, unver):
            _hold(conn, uid, "Core", [("NKE", 25), ("XOM", 75)])
        _hold(conn, pro, "Growth", [("NKE", 10)])
        conn.execute(db.earnings_confirmations.insert().values(
            ticker="NKE", date="2026-12-17", detected_at=datetime.now(timezone.utc).isoformat()))
        conn.execute(db.earnings_confirmations.insert().values(          # not held by anyone
            ticker="MU", date="2026-12-17", detected_at=datetime.now(timezone.utc).isoformat()))
    for uid in (pro, free, unver):
        assert ea.set_opt_in(uid, True)
    return pro


def test_only_opted_in_verified_pro_holders_get_one_email_then_never_again(people, monkeypatch):
    from utils import catalysts as cat
    monkeypatch.setattr(cat, "load_reactions", lambda t: ({"NKE": {"earnings": {
        "catalyst": True, "ratio": 5.0, "lo": 4.06, "hi": 5.99}}}, "2026-12-05"))
    sent = []
    stats = ea.run(lambda to, body, key: sent.append((to, body, key)) or True, TODAY, "https://app")
    assert [s[0] for s in sent] == ["pro@ea-test.example"] and stats["sent"] == 1
    body = sent[0][1]
    assert body["subject"] == "Earnings date confirmed: NKE Thu Dec 17"
    assert "25% of Core; 10% of Growth" in body["html"] and "5.00×" in body["html"]
    assert "not a forecast" in body["html"]
    sent.clear()
    ea.run(lambda to, body, key: sent.append(to) or True, TODAY, "https://app")
    assert sent == []


def test_a_failed_send_is_retried_next_run(people, monkeypatch):
    from utils import catalysts as cat
    monkeypatch.setattr(cat, "load_reactions", lambda t: ({}, None))
    assert ea.run(lambda *a: False, TODAY, "https://app")["failed"] == 1
    got = []
    ea.run(lambda to, body, key: got.append(body) or True, TODAY, "https://app")
    assert len(got) == 1 and "has not been measurably larger on its earnings days" in got[0]["html"]


def test_old_or_past_confirmations_are_not_news(people):
    assert ea.pending(date(2026, 12, 18)) == {}          # the date has passed


def test_opt_out(people):
    assert ea.get_opt_in(people) and ea.set_opt_in(people, False) and not ea.get_opt_in(people)


# ── wiring ──────────────────────────────────────────────────────────────────

def test_wired_into_the_lifecycle_job_the_report_and_pricing():
    from cron.run_group import GROUPS
    assert "cron.send_earnings_confirmed" in GROUPS["lifecycle"]
    page = (ROOT / "pages/60_Exposure_Report.py").read_text()
    assert "if user and report.get(\"status\") == \"ok\" and is_pro:" in page
    assert "_ea.set_opt_in(int(user[\"id\"]), _wants_ea)" in page
    line = "An email when a holding's earnings date is confirmed"
    assert line in (ROOT / "pages/65_Pricing.py").read_text()
    assert line.replace("'", "&rsquo;") in (ROOT / "unstructured-alpha-web/app/Landing.tsx").read_text()


def test_without_a_key_the_job_fails_only_when_there_was_something_to_send(monkeypatch):
    from cron import send_earnings_confirmed as job
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    calls = []
    # Nothing to send: a missing key is not a failure (it failed the lifecycle group daily).
    monkeypatch.setattr(ea, "run", lambda send, today, base: {"people": 0, "sent": 0, "failed": 0, "nothing": 0})
    assert job.main() == 0

    def one_email(send, today, base):
        ok = send("pro@x.example", {"subject": "s", "html": "h"}, "k")
        calls.append(ok)
        return {"people": 1, "sent": 0, "failed": 0 if ok else 1, "nothing": 0}
    monkeypatch.setattr(ea, "run", one_email)
    assert job.main() == 2 and calls == [False]     # not sent, so not marked sent: retried once the key is set


def test_a_date_reconfirmed_after_flipping_back_is_not_recorded_twice(clean):
    for est in (True, False, True):
        ecal.refresh(["NKE"], get=lambda t, e=est: _yahoo("2026-12-17", e), pause=0, now=NOW)
    stats = ecal.refresh(["NKE"], get=lambda t: _yahoo("2026-12-17", False), pause=0, now=NOW)
    assert stats["confirmed"] == 0 and stats["stored"] == 1
