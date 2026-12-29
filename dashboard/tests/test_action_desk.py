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
from utils import desk_keep as keep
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
    (r,), bad = dd.parse_positions_text(line)
    assert (r["ticker"], r["shares"], r["cost_basis"]) == want and not bad


def test_holdings_text_names_what_it_left_out_and_survives_a_round_trip():
    rows, bad = dd.parse_positions_text("AAPL\nMSFT 0\nhello world\nKO 5 @ 60\n")
    assert [r["ticker"] for r in rows] == ["KO"] and bad == ["AAPL", "MSFT 0", "hello world"]
    assert dd.parse_positions_text(dd.positions_text(rows))[0] == rows


def test_two_lots_of_one_stock_add_up():
    rows, bad = dd.parse_positions_text("AAPL 10 @ 100\nKO 1\nAAPL 30 @ 200\nKO 2 @ 60")
    assert not bad and [(r["ticker"], r["shares"], r["cost_basis"]) for r in rows] == [("AAPL", 40, 175), ("KO", 3, None)]


def test_no_holding_is_dropped_for_being_small():
    """A broker account over the plan's limit lost its smallest holdings, and with them the account's real size."""
    text = "\n".join(f"T{chr(65 + i // 26)}{chr(65 + i % 26)} {i + 1}" for i in range(80))
    assert len(dd.parse_positions_text(text)[0]) == 80
    page = (ROOT / "pages" / "75_Desk.py").read_text(encoding="utf-8")
    assert "[:limit]" not in page and "FREE_MAX_HOLDINGS" not in page
    assert page.count("> MAX_ACCOUNT_HOLDINGS") == 3          # link, typed, broker: refused whole, never cut short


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


def test_a_broker_connection_is_sold_only_where_it_works():
    page = (WEB / "Landing.tsx").read_text(encoding="utf-8")
    live = re.search(r"const BROKER_LIVE = (true|false);", page).group(1)
    assert live == "false" or (ROOT / "docs" / "BROKER_SETUP.md").exists()
    assert "{BROKER_LIVE && <li>" in page
    for p in ("65_Pricing.py", "29_Upgrade.py"):
        assert "_broker_live()" in (ROOT / "pages" / p).read_text(encoding="utf-8")


def test_a_day_with_a_missing_price_does_not_send_the_same_action_again(one_person):
    box, send = one_person
    go = lambda d, p: desk_alerts.run(send, d, "x", plan=lambda u, t: p)
    go(MON, _plan("size:AAA"))
    go(date(2026, 12, 29), {**_plan(), "priced": {"AAA"}, "paused": desk_alerts.SHARE_RULES})   # AAA priced, BBB not
    assert go(date(2026, 12, 30), _plan("size:AAA"))["sent"] == 0


def test_the_morning_check_counts_a_holding_it_cannot_size(monkeypatch, db_):
    from utils import desk_data as dd
    from utils import portfolio_workspace as pw
    monkeypatch.setattr(pw, "get_default_holdings", lambda _u: [{"ticker": "AAA", "shares": 10, "weight_pct": 10}, {"ticker": "BBB", "shares": None, "weight_pct": 90}])
    monkeypatch.setattr(ds, "load_rules", lambda _u: (ap.Rules(max_position_pct=20, max_crash_loss=50), 0.0))
    f = pd.DataFrame({k: np.full(300, 100.0) for k in ("Open", "High", "Low", "Close", "Volume")}, index=pd.bdate_range(end="2026-12-28", periods=300))
    monkeypatch.setattr(dd, "bars", lambda t, d: {"AAA": f})
    monkeypatch.setattr(dd, "earnings_context", lambda *a: ({}, {}, {}))
    p = desk_alerts.plan_for(1, MON)
    assert p["partial"] == ["BBB"] and p["actions"] == [] and p["paused"] == desk_alerts.SHARE_RULES


def test_the_trade_sheet_says_none_needed_only_when_the_test_ran():
    assert "None needed" in dui.sheet_html([], 0) and "None needed" not in dui.sheet_html([], 0, paused=True)
    page = (Path(__file__).resolve().parent.parent / "pages" / "75_Desk.py").read_text(encoding="utf-8")
    assert "paused=not tested" in page and page.index('if plan["partial"]:\n        got = None') < page.index("tested = True")


@pytest.fixture
def account(monkeypatch, db_):
    """One account's saved portfolio, in memory, with every ticker priced at $100 except ZZZZ."""
    from utils import desk_data as dd
    from utils import portfolio_workspace as pw
    box = {"held": []}
    monkeypatch.setattr(pw, "get_default_holdings", lambda _u: box["held"])
    monkeypatch.setattr(pw, "replace_default_holdings", lambda _u, rows: box.update(held=list(rows)))
    f = pd.DataFrame({"Close": [100.0]}, index=[pd.Timestamp("2026-12-28")])
    monkeypatch.setattr(dd, "bars", lambda t, d: {x: f for x in t if x != "ZZZZ"})
    monkeypatch.setattr(dd, "is_fund", lambda *a: False)
    return box


def _typed(**kw):
    return {"desk_rows": [{"ticker": "AAA", "shares": 10, "cost_basis": None}, {"ticker": "BBB", "shares": 30, "cost_basis": 90}],
            "desk_source": "typed", "desk_cash": 500.0, "crash_state": {"limit": 1200, "crash": "y20", "mode": "even"}, **kw}


def test_a_portfolio_typed_before_signing_up_is_in_the_account_after(account):
    s = _typed()
    assert keep.claim(s, None, MON) == "" and account["held"] == []
    assert keep.claim(s, 1, MON) == "saved" and [r["shares"] for r in account["held"]] == [10, 30]
    rules, cash = ds.load_rules(1)
    # The limit on the screen is saved too: with none, the paid morning email never had a line to watch.
    assert (rules.max_crash_loss, rules.crash, rules.crash_mode, cash) == (1200, "y20", "even", 500)
    assert keep.claim(s, 1, MON) == ""                                     # once


def test_an_account_with_a_portfolio_is_asked_first(account):
    account["held"] = [{"ticker": "OLD", "shares": 1}]
    s = _typed()
    assert keep.claim(s, 1, MON) == "ask" and keep.claim(s, 1, MON) == "ask" and account["held"][0]["ticker"] == "OLD"
    assert keep.claim(s, 1, MON, asked=True) == "saved" and account["held"][0]["ticker"] == "AAA"


def test_someone_elses_link_is_not_saved_unasked_but_an_unlocked_one_is(account):
    link = {"desk_rows": [{"ticker": "AAA", "weight_pct": 40, "shares": None}, {"ticker": "BBB", "weight_pct": 60, "shares": None}], "desk_source": "link", "desk_worth": 50000.0}
    assert keep.claim(dict(link), 1, MON) == "ask" and account["held"] == []
    s = {**link, "desk_wants_pro": "crash_repair"}
    assert keep.claim(s, 1, MON) == "saved" and [r["shares"] for r in account["held"]] == [200, 300]
    assert s["desk_rows"][0]["shares"] == 200 and s["desk_source"] == "saved"


def test_saving_waits_rather_than_deleting_a_holding_without_a_price(account):
    account["held"] = [{"ticker": "OLD", "shares": 1}]
    s = _typed(desk_rows=[{"ticker": "AAA", "shares": 10}, {"ticker": "ZZZZ", "shares": 5}])
    assert keep.claim(s, 1, MON, asked=True) == "missing" and s["desk_unsaved"] == ["ZZZZ"]
    assert account["held"] == [{"ticker": "OLD", "shares": 1}] and not s.get("desk_saved")
    assert "Your last saved portfolio is unchanged" in (ROOT / "pages" / "75_Desk.py").read_text(encoding="utf-8")


def test_unlock_stays_in_the_session():
    """A link loaded a new page, and the holdings on this one were gone."""
    frame = (ROOT / "components" / "crash" / "index.html").read_text(encoding="utf-8")
    page = (ROOT / "pages" / "75_Desk.py").read_text(encoding="utf-8")
    assert "window.open" not in frame and "unlock: Date.now()" in frame
    assert "/upgrade-to-pro" not in page and 'st.switch_page("pages/29_Upgrade.py")' in page


def _crash_action(**kw):
    return {"key": "crash:ALL", "kind": "crash", "ticker": "", "optional": False, "by": None, "shares": 0, "dollars": 2330,
            "title": "Your 2008 crash loss is $17,240, over your $15,875 limit", "why": "That is what would have gone. It covers 98% of their value.",
            "year": "2008", "loss": 17240.0, "limit": 15875.0, "fixed": 15700.0, "was": {"loss": 15610.0, "day": "2026-12-22"},
            "trades": [("AAA", 8, 1520), ("BBB", 3, 810)], "sells": ["8 AAA", "3 BBB"], "after": "x", **kw}


def test_the_morning_email_leads_with_the_number_and_what_changed():
    e = desk_alerts.build_email([_crash_action()], {"saved_on": "2026-12-28"}, "https://app")
    assert e["subject"] == "Your 2008 crash loss is $17,240, over your $15,875 limit"
    for x in ("&minus;$17,240", "$1,365 over it", "It was $15,610 on Tue Dec 22", "It covers 98%", "Sell 8 AAA", "Sell 3 BBB", "back to $15,700",
              "not a forecast", "https://app/desk?"):
        assert x in e["html"], x
    assert "It was" not in desk_alerts.build_email([_crash_action(was=None)], {}, "x")["html"]


def test_the_email_never_asks_for_the_same_shares_twice():
    size = _plan("size:AAA")["actions"][0]
    inside = desk_alerts.build_email([_crash_action(), {**size, "shares": 5.0}], {}, "x")
    assert "Also past" not in inside["html"] and "and 1 more" not in inside["subject"]
    more = desk_alerts.build_email([_crash_action(), {**size, "shares": 12.0}], {}, "x")
    assert "Sell 12 AAA" in more["html"] and "already sell 8 of them" in more["html"] and more["subject"].endswith("and 1 more")


def test_markup_in_a_name_cannot_reach_the_email():
    bad = "<img src=x>"
    a = {**_plan("size:AAA")["actions"][0], "title": bad, "why": bad, "after": bad}
    assert "<img" not in desk_alerts.build_email([a], {"saved_on": bad}, "https://app")["html"]
