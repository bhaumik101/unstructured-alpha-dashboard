"""Investor Pro's calendar feed: valid iCalendar, private token, empty when Pro lapses. Never a forecast."""
import pathlib
import re
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import delete, insert

from utils import calendar_feed as cf
from utils import db

ROOT = pathlib.Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 15)
SUMMARY = {"events": {
    "earnings": {"status": "validated"},
    "jobs": {"market": {"ratio": 1.22, "lo": 1.08, "hi": 1.39, "p": 0.002},
             "forces": [{"force": "rates", "ratio": 1.45, "p": 0.0002}]},
    "claims": {"market": {"ratio": 0.99, "lo": 0.9, "hi": 1.1, "p": 0.8}, "forces": []},
}}
CAL = {"jobs": [{"date": "2027-01-08", "kind": "scheduled"}, {"date": "2026-12-10", "kind": "released"}],
       "claims": [{"date": "2026-12-17", "kind": "scheduled"}]}
EARN = {"NKE": {"date": "2026-12-17", "end_date": None, "confirmed": True},
        "KO": {"date": "2027-01-05", "end_date": "2027-01-09", "confirmed": False},
        "XOM": {"date": "2027-06-01", "end_date": None, "confirmed": True},        # beyond 90 days
        "AMD": {"date": "2026-12-20", "end_date": None, "confirmed": True}}       # not held
REACT = {"NKE": {"earnings": {"catalyst": True, "ratio": 5.0, "lo": 4.06, "hi": 5.99, "n_events": 62}},
         "KO": {"earnings": {"catalyst": False, "ratio": 1.1, "lo": 0.9, "hi": 1.3, "n_events": 40}}}
HELD = {"NKE": [("Core", 25.0), ("Growth", 10.0)], "KO": [("Core", 15.0)], "XOM": [("Core", 60.0)]}


def _events():
    return cf.events(HELD, TODAY, earnings=EARN, reactions=REACT, summary=SUMMARY, calendar=CAL,
                     names={"NKE": "Nike, Inc."})


def test_events_cover_held_stocks_in_90_days_and_measured_releases_only():
    ev = _events()
    assert [e["summary"] for e in ev] == ["NKE earnings", "KO earnings (estimated)", "Jobs report"]
    nke, ko, jobs = ev
    assert (nke["start"], nke["end"]) == ("2026-12-17", "2026-12-18")
    assert (ko["start"], ko["end"]) == ("2027-01-05", "2027-01-10")          # the estimate window, inclusive
    assert "25% of Core; 10% of Growth" in nke["description"] and "5.00x" in nke["description"]
    assert "not been measurably larger" in ko["description"] and "Yahoo Finance's estimate" in ko["description"]
    assert all("It is not a forecast." in e["description"] for e in ev)


def test_the_ics_is_valid_icalendar():
    body = cf.ics(_events(), "https://app.x", now=datetime(2026, 12, 15, 12, tzinfo=timezone.utc))
    assert body.startswith("BEGIN:VCALENDAR\r\n") and body.endswith("END:VCALENDAR\r\n")
    assert "\n" not in body.replace("\r\n", "")                              # CRLF only
    assert all(len(line.encode()) <= 75 for line in body.split("\r\n"))       # folded
    assert body.count("BEGIN:VEVENT") == body.count("END:VEVENT") == 3
    assert "DTSTART;VALUE=DATE:20261217\r\nDTEND;VALUE=DATE:20261218" in body
    unfolded = body.replace("\r\n ", "")
    assert "SUMMARY:KO earnings (estimated)" in unfolded
    assert "25% of Core\\; 10% of Growth" in unfolded                         # escaped
    assert "range 4.06-5.99x\\, 62 reports" in unfolded


def test_an_empty_calendar_is_still_a_calendar():
    body = cf.ics([], "https://app.x")
    assert "BEGIN:VEVENT" not in body and "X-WR-CALNAME:" in body and body.endswith("END:VCALENDAR\r\n")


# ── the token ───────────────────────────────────────────────────────────────

@pytest.fixture
def people():
    db.init_db()
    with db.engine.begin() as conn:
        for t in (db.calendar_feeds, db.portfolio_holdings, db.portfolios):
            conn.execute(delete(t))
        conn.execute(delete(db.users).where(db.users.c.email.like("%@cal-test.example")))
        pro = conn.execute(insert(db.users).values(email="pro@cal-test.example", password_hash="x", created_at="x",
                                                   email_verified=True, subscription_tier="pro")).inserted_primary_key[0]
        free = conn.execute(insert(db.users).values(email="free@cal-test.example", password_hash="x", created_at="x",
                                                    email_verified=True, subscription_tier="free")).inserted_primary_key[0]
        pid = conn.execute(insert(db.portfolios).values(user_id=pro, name="Core", is_default=1, created_at="x",
                                                        updated_at="x")).inserted_primary_key[0]
        conn.execute(insert(db.portfolio_holdings).values(portfolio_id=pid, ticker="nke", weight_pct=25,
                                                          created_at="x", updated_at="x"))
    return pro, free


def _feed(token):
    return cf.feed_for(token, TODAY, "https://app.x", earnings=EARN, reactions=REACT, summary=SUMMARY, calendar=CAL)


def test_token_is_long_stable_and_resettable(people):
    pro, _ = people
    t1 = cf.get_or_create_token(pro)
    assert len(t1) >= 40 and cf.get_or_create_token(pro) == t1
    t2 = cf.reset_token(pro)
    assert t2 != t1 and cf.owner(t1) is None and cf.owner(t2) == (pro, True)


def test_only_pro_gets_events_and_unknown_tokens_get_nothing(people):
    pro, free = people
    body = _feed(cf.get_or_create_token(pro))
    assert "SUMMARY:NKE earnings" in body and "Jobs report" in body
    lapsed = _feed(cf.get_or_create_token(free))
    assert lapsed is not None and "BEGIN:VEVENT" not in lapsed
    assert _feed("not-a-token") is None and cf.owner("x" * 65) is None


def test_the_route(people, monkeypatch):
    from fastapi.testclient import TestClient
    import seo.main as M
    import utils.week_ahead as wa
    from utils import catalysts as cat
    pro, _ = people
    monkeypatch.setattr(M, "_get_engine", lambda: (db.engine, None, None))
    monkeypatch.setattr(M, "_earnings_data", lambda: (EARN, REACT, {}))
    monkeypatch.setattr(M, "_cached", lambda key, fn, ttl=0: CAL if key == "catalysts:calendar" else fn())
    monkeypatch.setattr(cat, "load_summary", lambda *a: SUMMARY)
    monkeypatch.setattr(wa, "today_ny", lambda: TODAY)
    c = TestClient(M.app)
    r = c.get(f"/calendar/{cf.get_or_create_token(pro)}.ics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    assert "noindex" in r.headers["x-robots-tag"] and r.headers["cache-control"].startswith("private")
    assert "SUMMARY:NKE earnings" in r.text
    assert c.get("/calendar/nope.ics").status_code == 404
    assert c.get(f"/calendar/{cf.get_or_create_token(pro)}").status_code == 404


def test_wired_in_and_sold():
    cfg = (ROOT / "unstructured-alpha-web/next.config.ts").read_text()
    assert '{ source: "/calendar/:name", destination: `${SEO_ORIGIN}/calendar/:name` }' in cfg
    page = (ROOT / "pages/60_Exposure_Report.py").read_text()
    assert "if user and is_pro and report.get(\"status\") == \"ok\":\n    with st.expander(\"Add your holdings'" in page
    assert "_cf.reset_token(int(user[\"id\"]))" in page
    line = "Your holdings' earnings dates in your own calendar"
    for f in ("pages/65_Pricing.py", "pages/29_Upgrade.py"):
        assert line in (ROOT / f).read_text(), f
    assert "Your holdings&rsquo; earnings dates in your own calendar" in (
        ROOT / "unstructured-alpha-web/app/Landing.tsx").read_text()
