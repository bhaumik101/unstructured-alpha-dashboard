"""Free earnings-date email from the public earnings pages: double opt-in, one email per date, one-click stop."""
import pathlib
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import delete

from utils import db, earnings_watch as ew

ROOT = pathlib.Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 15, 10, tzinfo=timezone.utc)
TODAY = date(2026, 12, 15)


@pytest.fixture
def clean():
    db.init_db()
    with db.engine.begin() as conn:
        conn.execute(delete(db.earnings_watches))
        conn.execute(delete(db.earnings_confirmations))
    yield


def _token(email, ticker):
    w = db.earnings_watches
    with db.engine.begin() as conn:
        return conn.execute(w.select().where(w.c.email == email, w.c.ticker == ticker)).mappings().first()["token"]


def test_sign_up_is_double_opt_in_with_a_cooldown(clean):
    sent = []
    assert ew.watch("not-an-email", "NKE") == "invalid"
    assert ew.watch("A@Example.com", "nke", send=lambda e, t: sent.append((e, t)) or True, now=NOW) == "sent"
    assert sent[0][0] == "a@example.com"
    assert ew.watch("a@example.com", "NKE", now=NOW + timedelta(minutes=2)) == "cooldown"
    assert ew.confirm(_token("a@example.com", "NKE")) == "NKE"
    assert ew.watch("a@example.com", "NKE") == "already"
    assert ew.watch("a@example.com", "MU", now=NOW) == "sent"        # another company: its own watch


def test_stop_ends_it_and_a_stopped_link_cannot_reconfirm(clean):
    ew.watch("a@example.com", "NKE", now=NOW)
    tok = _token("a@example.com", "NKE")
    assert ew.confirm(tok) == "NKE" and ew.stop(tok) == "NKE" and ew.confirm(tok) is None
    assert ew.confirm("nope") is None and ew.stop("x" * 65) is None


def _confirmation(ticker, day, ago=timedelta(hours=3)):
    with db.engine.begin() as conn:
        conn.execute(db.earnings_confirmations.insert().values(
            ticker=ticker, date=day, detected_at=(datetime.now(timezone.utc) - ago).isoformat()))


def test_notify_emails_confirmed_watches_once_per_date(clean, monkeypatch):
    from utils import catalysts as cat
    monkeypatch.setattr(cat, "load_reactions", lambda t: ({"NKE": {"earnings": {
        "catalyst": True, "ratio": 5.0, "lo": 4.06, "hi": 5.99}}}, "x"))
    for email, confirm in (("yes@example.com", True), ("pending@example.com", False)):
        ew.watch(email, "NKE", now=NOW)
        if confirm:
            ew.confirm(_token(email, "NKE"))
    ew.watch("mu@example.com", "MU", now=NOW)
    ew.confirm(_token("mu@example.com", "MU"))
    _confirmation("NKE", "2026-12-17")
    _confirmation("MU", "2026-12-17", ago=timedelta(days=5))          # too old to be news
    sent = []
    stats = ew.notify(lambda to, mail, key: sent.append((to, mail)) or True, TODAY, "https://www.x", "https://app.x")
    assert stats == {"sent": 1, "failed": 0} and [s[0] for s in sent] == ["yes@example.com"]
    mail = sent[0][1]
    assert mail["subject"] == "NKE confirmed its earnings date: Thu Dec 17, 2026"
    assert mail["unsubscribe"].startswith("https://www.x/watch/stop?t=") and mail["unsubscribe"] in mail["html"]
    assert "5.00×" in mail["html"] and "How much, never which way" in mail["html"]
    assert ew.notify(lambda *a: sent.append(a) or True, TODAY, "https://www.x", "https://app.x") == {"sent": 0, "failed": 0}


def test_a_failed_send_is_retried_and_a_stopped_watch_is_not_emailed(clean, monkeypatch):
    from utils import catalysts as cat
    monkeypatch.setattr(cat, "load_reactions", lambda t: ({}, None))
    ew.watch("a@example.com", "NKE", now=NOW)
    ew.confirm(_token("a@example.com", "NKE"))
    _confirmation("NKE", "2026-12-17")
    assert ew.notify(lambda *a: False, TODAY, "https://www.x", "https://app.x")["failed"] == 1
    assert ew.notify(lambda *a: True, TODAY, "https://www.x", "https://app.x")["sent"] == 1
    _confirmation("NKE", "2027-03-19")                                 # next quarter
    ew.stop(_token("a@example.com", "NKE"))
    assert ew.notify(lambda *a: True, TODAY, "https://www.x", "https://app.x")["sent"] == 0


def test_the_form_shows_only_where_the_confirmation_can_be_sent(monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    assert ew.form_html("NKE", False) == ""
    monkeypatch.setenv("RESEND_API_KEY", "k")
    html = ew.form_html("NKE", True)
    assert 'data-ticker="NKE"' in html and "after this one" in html and "/api/watch" in html


def test_routes(clean, monkeypatch):
    from fastapi.testclient import TestClient
    import seo.main as M
    from utils import public_weekly
    monkeypatch.setattr(M, "_get_engine", lambda: (db.engine, None, None))
    monkeypatch.setattr(M, "_earnings_data", lambda: ({}, {"NKE": {"earnings": {}}}, {}))
    monkeypatch.setattr(ew, "send_confirmation", lambda *a, **k: True)
    c = TestClient(M.app)
    monkeypatch.setattr(public_weekly, "enabled", lambda: False)
    assert c.post("/api/watch", json={"email": "a@example.com", "ticker": "NKE"}).status_code == 503
    monkeypatch.setattr(public_weekly, "enabled", lambda: True)
    assert c.post("/api/watch", json={"email": "a@example.com", "ticker": "NKE"}).json() == {"ok": True}
    assert c.post("/api/watch", json={"email": "b@example.com", "ticker": "ZZZZ"}).json() == {"ok": True}
    w = db.earnings_watches
    with db.engine.begin() as conn:
        assert [r["ticker"] for r in conn.execute(w.select()).mappings()] == ["NKE"]   # no page, no watch
    tok = _token("a@example.com", "NKE")
    assert "Yes, email me" in c.get(f"/watch/confirm?t={tok}").text                  # GET never confirms
    assert ew.confirm  # noqa
    assert "Done: NKE" in c.post("/watch/confirm", data={"t": tok}).text
    assert "Stopped" in c.post("/watch/stop", data={"t": tok}).text


def test_wiring():
    cfg = (ROOT / "unstructured-alpha-web/next.config.ts").read_text()
    for p in ("/api/watch", "/watch/confirm", "/watch/stop"):
        assert f'{{ source: "{p}", destination: `${{SEO_ORIGIN}}{p}` }}' in cfg
    cron = (ROOT / "cron/send_earnings_confirmed.py").read_text()
    assert "watched = _watches(api_key, no_key)" in cron
