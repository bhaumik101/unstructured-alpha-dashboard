"""The Action Desk around its arithmetic: what it stores, who it emails, what the
landing page's miniature says, and that a dead database costs a sign-in, not the page."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from utils import action_plan as ap
from utils import desk_alerts, desk_chart
from utils import desk_data as dd
from utils import desk_store as ds
from utils import desk_ui as dui

ROOT = Path(__file__).resolve().parent.parent
MON = date(2026, 12, 28)


@pytest.fixture
def db_(monkeypatch, tmp_path):
    from sqlalchemy import create_engine

    from utils import db
    e = create_engine(f"sqlite:///{tmp_path}/d.db")
    db.metadata.create_all(e)
    monkeypatch.setattr(db, "engine", e)
    return e


def test_a_dead_database_signs_the_visitor_out_instead_of_crashing_the_page():
    """Live on 2026-12-28: Neon's quota ran out, and render_header() raised for everyone
    with a remember-me cookie, so each page was a stack trace."""
    src = (ROOT / "utils" / "header.py").read_text(encoding="utf-8")
    i = src.index("_hdr_user = try_restore_session(_cookies)")
    assert "try:" in src[i - 30:i] and "except Exception:" in src[i:i + 80] and "_hdr_user = None" in src[i:i + 700]


@pytest.mark.parametrize("line,want", [
    ("NVDA 40 @ 112.50", ("NVDA", 40, 112.5)), ("voo 25", ("VOO", 25, None)), ("BRK.B, 3, 401.2", ("BRK-B", 3, 401.2)),
    ("AAPL 1,200 shares at $171", ("AAPL", 1200, 171)), ("SHOP 2.5", ("SHOP", 2.5, None))])
def test_holdings_text(line, want):
    (r,), bad = dd.parse_positions_text(line, 15)
    assert (r["ticker"], r["shares"], r["cost_basis"]) == want and not bad


def test_holdings_text_names_what_it_left_out_and_survives_a_round_trip():
    rows, bad = dd.parse_positions_text("AAPL\nMSFT 0\nhello world\nKO 5 @ 60\nPEP 1\n", 1)
    assert [r["ticker"] for r in rows] == ["KO"] and bad[:3] == ["AAPL", "MSFT 0", "hello world"] and "PEP" in bad[3]
    assert dd.parse_positions_text(dd.positions_text(rows), 15)[0] == rows


def test_rules_and_dismissals_are_kept(db_):
    assert ds.load_rules(1) == (None, 0.0)
    r = ap.PRESETS["Careful"]
    assert ds.save_rules(1, r, 50) and ds.save_rules(1, r, 75) and ds.load_rules(1) == (r, 75.0)
    assert ds.mark(1, "size:AAA", "skipped", MON) and ds.hidden_keys(1, MON) == {"size:AAA"}
    assert ds.hidden_keys(1, date(2027, 1, 3)) == {"size:AAA"} and ds.hidden_keys(1, date(2027, 1, 4)) == set()
    assert ds.hidden_keys(2, MON) == set()


def _plan(*keys, optional=()):
    acts = [{"key": k, "kind": "size", "ticker": k.split(":")[1], "title": f"{k.split(':')[1]} is 30% of your account",
             "why": "w", "shares": 3.0, "dollars": 300.0, "after": "20%", "by": None, "optional": k in optional} for k in keys]
    return {"actions": acts, "saved_on": "2026-12-28", "priced": {"AAA", "BBB"}}


@pytest.fixture
def one_person(monkeypatch, db_):
    monkeypatch.setattr(ds, "alert_people", lambda: [(1, "a@b.c")])
    box = []
    return box, lambda to, body, key: box.append((to, body, key)) or True


def test_an_action_is_emailed_once_until_it_resolves_and_returns(one_person):
    box, send = one_person
    go = lambda d, p: desk_alerts.run(send, d, "https://app", plan=lambda u, t: p)
    assert go(MON, _plan("size:AAA"))["sent"] == 1
    assert go(date(2026, 12, 29), _plan("size:AAA"))["sent"] == 0
    assert go(date(2026, 12, 30), _plan("size:AAA", "size:BBB"))["sent"] == 1 and "AAA" not in box[-1][1]["html"]
    go(date(2026, 12, 31), _plan("size:BBB"))                    # AAA resolved
    assert go(date(2027, 1, 4), _plan("size:AAA", "size:BBB"))["sent"] == 1
    assert "AAA" in box[-1][1]["subject"] and "not a forecast" in box[-1][1]["html"]


def test_no_email_on_a_holiday_for_an_optional_action_or_one_dismissed(one_person):
    box, send = one_person
    assert desk_alerts.run(send, date(2027, 1, 1), "x", plan=lambda u, t: _plan("size:AAA"))["people"] == 0
    desk_alerts.run(send, MON, "x", plan=lambda u, t: _plan("tax:AAA", optional=("tax:AAA",)))
    ds.mark(1, "size:AAA", "skipped", MON)
    desk_alerts.run(send, MON, "x", plan=lambda u, t: _plan("size:AAA"))
    assert box == []


def test_a_failed_send_is_tried_again(monkeypatch, one_person):
    _, send = one_person
    assert desk_alerts.run(lambda *a: False, MON, "x", plan=lambda u, t: _plan("size:AAA"))["failed"] == 1
    assert desk_alerts.run(send, MON, "x", plan=lambda u, t: _plan("size:AAA"))["sent"] == 1


def test_an_unpriced_ticker_is_not_mistaken_for_a_resolved_one(one_person):
    box, send = one_person
    go = lambda d, p: desk_alerts.run(send, d, "x", plan=lambda u, t: p)
    go(MON, _plan("size:AAA"))
    go(date(2026, 12, 29), {**_plan(), "priced": {"BBB"}})        # AAA's price failed that day
    assert go(date(2026, 12, 30), _plan("size:AAA"))["sent"] == 0


def test_names_from_outside_cannot_inject_markup():
    bad = "<img src=x onerror=alert(1)>"
    p = ap.build_plan([{"ticker": "AAA", "shares": 90, "price": 100, "name": bad, "cost_basis": 150},
                       {"ticker": "SPY", "shares": 10, "price": 100, "is_fund": True}], ap.Rules(), MON)
    html = "".join(dui.action_html({**a, "title": bad}) for a in ap.one_per_stock(p["actions"])) + dui.table_html(p["positions"])
    assert "<img" not in html
    f = pd.DataFrame({k: np.ones(3) for k in ("Open", "High", "Low", "Close", "Volume")}, index=pd.bdate_range("2026-01-01", periods=3))
    assert desk_chart.html("</script><script>x", desk_chart.payload(f)).count("</script>") == 2


def test_the_chart_library_is_ours_to_serve_and_keeps_its_attribution():
    name = desk_chart.LIB.rsplit("/", 1)[1]
    assert (ROOT / "static" / name).exists() and (ROOT / "static" / "lightweight-charts.LICENSE.txt").exists()
    assert "attributionLogo:true" in desk_chart._HTML


WEB = ROOT / "unstructured-alpha-web" / "app"


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_hero_demo_uses_the_desks_own_arithmetic(tmp_path):
    """The landing page's miniature must give the order the real desk would."""
    src = (WEB / "HeroDesk.tsx").read_text(encoding="utf-8")
    ts = src[src.index("type Holding"):src.index("const usd =")]
    f = tmp_path / "h.ts"
    f.write_text(ts + "console.log(JSON.stringify([EXAMPLE, [5,12,20,33,40].map((c)=>plan(c,99).rows.map((r)=>[r.t,r.sell]))]));")
    r = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", str(f)], capture_output=True, text=True)
    if r.returncode and "bad option" in r.stderr:
        pytest.skip("node too old to strip types")
    ex, got = json.loads(r.stdout)
    pos = [{"ticker": h["t"], "shares": h["shares"], "price": h["price"], "is_fund": bool(h.get("fund"))} for h in ex]
    for cap, rows in zip([5, 12, 20, 33, 40], got):
        want = {a["ticker"]: a["shares"] for a in ap.build_plan(pos, ap.Rules(max_position_pct=cap), MON)["actions"] if a["kind"] == "size"}
        assert {t: n for t, n in rows if n} == want, cap
    assert "example prices" in src


def test_a_broker_connection_is_sold_only_where_it_works():
    page = (WEB / "Landing.tsx").read_text(encoding="utf-8")
    live = re.search(r"const BROKER_LIVE = (true|false);", page).group(1)
    assert live == "false" or (ROOT / "docs" / "BROKER_SETUP.md").exists()
    assert "{BROKER_LIVE && <li>" in page
    for p in ("65_Pricing.py", "29_Upgrade.py"):
        assert "_broker_live()" in (ROOT / "pages" / p).read_text(encoding="utf-8")
