"""Year-round tax losses: the arithmetic, the stand-ins, the holdings list and the emails."""

import re
from datetime import date
from pathlib import Path

import pytest

from utils import action_plan as ap
from utils import desk_alerts, desk_store as ds
from utils import tax_swaps as tx
from utils import tax_ui as tui

T = date(2026, 12, 29)
R = ap.Rules().clean()


def p(t, shares=100, price=80.0, paid=100.0, **k):
    return {"ticker": t, "shares": shares, "price": price, "cost_basis": paid, "is_fund": False, **k}


def swap(**k):
    return {"id": 1, "ticker": "NKE", "shares": 100, "sold_on": "2026-12-01", "price": 60.0, "loss": 2000.0, "standin": "XLY", "standin_shares": 50.0,
            "standin_price": 120.0, "back_on": "2027-01-04", "status": "away", "closed_on": None, "back_result": None, **k}


def test_back_on_is_past_the_window_and_a_trading_day():
    assert tx.back_on(date(2026, 12, 29)) == date(2027, 1, 29)
    assert tx.back_on(date(2026, 12, 30)) == date(2027, 2, 1)         # day 31 is a Saturday
    for d in (date(2026, 11, 13), date(2026, 5, 29), date(2027, 1, 15)):
        assert (tx.back_on(d) - d).days > 30 and ap.is_trading_day(tx.back_on(d))


def test_sessions_left_counts_today():
    assert tx.sessions_left(T) == 3 and tx.sessions_left(date(2026, 12, 31)) == 1


def test_rule_needs_both_ten_percent_and_the_minimum():
    got = tx.find([p("A", price=90.0), p("B", price=91.0), p("C", shares=10, price=80.0), p("D", price=120.0), p("E", paid=None)], {}, T)
    assert [o["ticker"] for o in got] == ["A"]
    assert got[0]["loss"] == pytest.approx(1000) and got[0]["back_on"] == "2027-01-29"


def test_stand_in_never_undoes_another_loss():
    sec = {"NKE": "Consumer Discretionary"}
    pick = lambda pos, sw=(): next(o for o in tx.find(pos, sec, T, sw) if o["ticker"] == "NKE")["standin"]    # noqa: E731
    assert pick([p("NKE")]) == "XLY"
    assert pick([p("NKE"), p("XLY", shares=1, price=99, is_fund=True)]) == "VTI"           # held at a loss, however small
    assert pick([p("NKE"), p("XLY", price=130, is_fund=True)]) == "XLY"                    # held at a gain is fine
    back = swap(ticker="TSLA", status="back", closed_on="2026-12-20")
    assert pick([p("NKE")], [{**back, "back_result": -50.0}]) == "VTI"                     # just sold at a loss
    assert pick([p("NKE")], [{**back, "back_result": 50.0}]) == "XLY"
    assert tx.find([p("AAA")], {}, T)[0]["standin"] == "VTI"                               # sector unknown
    assert tx.find([p("QQQ", is_fund=True)], {}, T)[0]["standin"] is None                  # funds: the reader picks


def test_a_stock_just_bought_back_is_left_alone():
    s = swap(status="back", closed_on="2026-12-15")
    assert tx.find([p("NKE")], {}, T, [s]) == []
    assert tx.find([p("NKE")], {}, T, [{**s, "closed_on": "2026-11-01"}])


def test_what_a_loss_is_worth():
    assert tx.saved(2000, 0, 22, 15) == pytest.approx(440)
    assert tx.saved(9000, 0, 22, 15) == pytest.approx(660)                 # $3,000 a year against other income
    assert tx.saved(9000, 4000, 22, 15) == pytest.approx(600 + 660)        # gains first
    assert tx.worth(2000, 2000, R) == pytest.approx(220)                   # only what is left of the $3,000


def test_year_total_nets_the_fund_and_splits_years():
    s = [swap(), swap(id=2, sold_on="2026-03-02", status="back", closed_on="2026-04-02", back_result=300.0),
         swap(id=3, sold_on="2025-12-20", status="back", closed_on="2026-01-21", back_result=-100.0)]
    assert tx.year_total(s, 2026) == 2000 + 2000 - 300 + 100
    assert tx.year_total(s, 2025) == 2000


def test_holdings_follow_the_swap_and_back():
    rows = [{"ticker": "NKE", "shares": 100, "cost_basis": 100.0, "weight_pct": None}, {"ticker": "XLY", "shares": 10, "cost_basis": 100.0, "weight_pct": None}]
    o = {"ticker": "NKE", "shares": 100, "value": 6000.0, "standin": "XLY"}
    after = tx.rows_after_swap(rows, o, 120.0)
    assert [(r["ticker"], r["shares"]) for r in after] == [("XLY", 60)]
    assert after[0]["cost_basis"] == pytest.approx((1000 + 6000) / 60, abs=1e-3)
    home = {r["ticker"]: r for r in tx.rows_after_return(after, swap(), 126.0, 63.0)}
    assert home["XLY"]["shares"] == 10 and home["NKE"]["shares"] == pytest.approx(100) and home["NKE"]["cost_basis"] == 63.0


def test_swaps_are_stored_per_person():
    from sqlalchemy import insert
    from utils import db
    db.init_db()
    with db.engine.begin() as c:
        a, b = (c.execute(insert(db.users).values(email=f"tax{i}@t.co", password_hash="x", created_at="2026-01-01")).inserted_primary_key[0] for i in "ab")
    o = tx.find([p("NKE", price=60.0)], {"NKE": "Consumer Discretionary"}, T)[0]
    assert ds.add_swap(a, o, 120.0, T)
    s = ds.swaps(a)[0]
    assert (s["standin"], s["standin_shares"], s["status"], ds.swaps(b)) == ("XLY", 50.0, "away", [])
    assert not ds.close_swap(b, s["id"], "back", T) and not ds.drop_swap(b, s["id"])
    assert ds.close_swap(a, s["id"], "back", T, 12.0) and not ds.close_swap(a, s["id"], "kept", T)


# ── the morning email ───────────────────────────────────────────────────────

def _plan(monkeypatch, pos, swaps=(), rules=R):
    monkeypatch.setattr(ds, "swaps", lambda uid: list(swaps))
    plan = {"actions": [], "priced": {x["ticker"] for x in pos}}
    desk_alerts._tax(plan, pos, rules, 1, T)
    return plan


def test_email_for_a_new_loss_and_for_going_back(monkeypatch):
    plan = _plan(monkeypatch, [p("PFE")], [swap(back_on="2026-12-29")])
    assert [a["key"] for a in plan["actions"]] == ["taxback:NKE:1", "taxswap:PFE"]
    m = desk_alerts.build_email(plan["actions"], {"saved_on": "2026-12-28"}, "https://app")
    assert m["subject"] == "You can buy NKE back now, and 1 more"
    for want in ("/taxes?", "Sell 100 PFE", "Buy XLV", "Fri Jan 29", "or tax advice", "$220"):
        assert want in m["html"], want
    assert "limits" not in m["html"] and "crash" not in m["html"].split("Turn this email off")[0]


def test_an_ira_gets_no_tax_email(monkeypatch):
    from dataclasses import replace
    assert _plan(monkeypatch, [p("PFE")], rules=replace(R, taxable=False))["actions"] == []


def test_hovering_at_the_line_emails_once(monkeypatch):
    sent, seen = [], set()
    monkeypatch.setattr(ds, "alert_people", lambda: [(1, "a@b.c")])
    monkeypatch.setattr(ds, "sent_keys", lambda uid: set(seen))
    monkeypatch.setattr(ds, "hidden_keys", lambda uid, d: set())
    monkeypatch.setattr(ds, "rearm", lambda uid, ks: seen.difference_update(ks))
    monkeypatch.setattr(ds, "record_sent", lambda uid, ks: seen.update(ks))
    for price in (89.0, 91.0, 89.0, 97.0, 89.0):
        desk_alerts.run(lambda to, m, key: sent.append(m["subject"]) or True, T, "x", plan=lambda u, d, price=price: _plan(monkeypatch, [p("PFE", price=price)]))
    assert len(sent) == 2                       # the first, and once more after it had really recovered


# ── what the pages claim ────────────────────────────────────────────────────

def test_landing_shows_the_measured_study():
    src = (Path(__file__).parents[1] / "unstructured-alpha-web/app/Landing.tsx").read_text(encoding="utf-8")
    s = tx.study()
    got = [tuple(map(int, m)) for m in re.findall(r"\[(\d+), (\d+), (\d+)\]", src.split("TAX_YEARS: ", 1)[1].split(";\n", 1)[0])]
    assert got == [(int(y) % 100, a, b) for y, (a, b) in s["by_year"].items()]
    assert f"${s['new']['all_year']:,.0f} a year" in src and f"December: ${s['new']['december']:,.0f}" in src
    assert f"ended {abs(s['new']['value_vs_hold_pct']):.1f}% behind" in src


def test_page_states_the_cost_and_the_catch():
    html = tui.study_html() + tui.FINE
    for want in ("0.5% behind", "$8,736", "$4,208", "delay", "IRA", "reinvested dividends", "not tax advice", "companies that failed are missing"):
        assert want in html, want


def test_a_worthless_extra_loss_says_it_carries():
    o = tx.find([p("NKE")], {}, T)[0]
    assert "carries to later years" in tui.swap_html(o, 0.0) and "$0" not in tui.swap_html(o, 0.0)


# ── the page, signed in ─────────────────────────────────────────────────────

def _frames(prices):
    import pandas as pd
    i = pd.bdate_range(end="2026-12-28", periods=30)
    return {t: pd.DataFrame({k: float(v) for k in ("Open", "High", "Low", "Close", "Volume")}, index=i) for t, v in prices.items()}


def _open(monkeypatch, uid, rows, day, prices, pro=True, hour=11):
    from streamlit.testing.v1 import AppTest
    from utils import billing, desk_data, header, week_ahead
    from datetime import datetime
    monkeypatch.setattr(week_ahead, "now_ny", lambda: datetime(day.year, day.month, day.day, hour))
    monkeypatch.setattr(desk_data, "bars", lambda tickers, today: {t: f for t, f in _frames(prices).items() if t in tickers})
    monkeypatch.setattr(billing, "effective_is_pro", lambda u: pro)
    monkeypatch.setattr(header, "render_header", lambda *a, **k: None)
    at = AppTest.from_file(str(Path(__file__).parents[1] / "pages/76_Taxes.py"), default_timeout=60)
    at.session_state["user"] = {"id": uid, "email": "x@y.z"}
    if rows:
        at.session_state["desk_rows"], at.session_state["desk_source"] = rows, "typed"
    at.run()
    assert not at.exception, at.exception
    return at


def test_the_whole_loop_on_the_page(monkeypatch):
    from utils import db
    from utils.portfolio_workspace import get_default_holdings
    db.init_db()
    with db.engine.begin() as c:
        uid = c.execute(db.users.insert().values(email="loop@t.co", password_hash="x", created_at="2026-01-01")).inserted_primary_key[0]
    px = {"NKE": 60.0, "PFE": 80.0, "XLY": 120.0, "XLV": 100.0, "VTI": 300.0, "SPY": 600.0}
    rows = [{"ticker": "NKE", "shares": 100, "cost_basis": 100.0, "is_fund": None}, {"ticker": "PFE", "shares": 50, "cost_basis": 100.0, "is_fund": None}]
    at = _open(monkeypatch, uid, rows, T, px)
    at.button(key="tax_did_NKE").click().run()
    assert not at.exception
    s = ds.swaps(uid)[0]
    assert (s["ticker"], s["standin"], s["back_on"], s["loss"]) == ("NKE", "XLY", "2027-01-29", 4000.0)
    assert {r["ticker"]: r["shares"] for r in get_default_holdings(uid)} == {"XLY": 50, "PFE": 50}
    assert at.button(key=f"tax_back_{s['id']}").disabled
    # A new session, on the day: the account remembers, and the button works.
    at = _open(monkeypatch, uid, None, date(2027, 1, 29), {**px, "XLY": 126.0, "NKE": 63.0})
    at.button(key=f"tax_back_{s['id']}").click().run()
    assert not at.exception
    done = ds.swaps(uid)[0]
    assert (done["status"], done["back_result"]) == ("back", 300.0)
    assert {r["ticker"]: r["shares"] for r in get_default_holdings(uid)} == {"NKE": 100, "PFE": 50}


def test_free_sees_the_total_and_one_swap(monkeypatch):
    rows = [{"ticker": t, "shares": 100, "cost_basis": 100.0, "is_fund": None} for t in ("NKE", "PFE")]
    at = _open(monkeypatch, None, rows, T, {"NKE": 60.0, "PFE": 80.0, "XLY": 120.0, "XLV": 100.0}, pro=False)
    keys = {b.key for b in at.button}
    assert "tax_did_NKE" in keys and "tax_did_PFE" not in keys and "tax_up" in keys


def test_every_page_since_the_redesign_has_the_product_look():
    from utils.app_theme import is_product_page
    from utils.legacy_pages import LEGACY_PAGE_FILES
    for f in (Path(__file__).parents[1] / "pages").glob("[6-9][0-9]_*.py"):
        assert is_product_page(str(f)) or f.name in LEGACY_PAGE_FILES, f.name


def test_after_the_close_dates_count_from_the_next_session():
    from datetime import datetime as D
    assert tx.sale_day(D(2026, 12, 29, 15, 59)) == date(2026, 12, 29)
    assert tx.sale_day(D(2026, 12, 29, 18, 40)) == date(2026, 12, 30)
    assert tx.sale_day(D(2026, 12, 31, 17)) == date(2027, 1, 4)              # next year's loss
    assert tx.sale_day(D(2026, 12, 24, 14)) == date(2026, 12, 28)            # 1pm close
    assert tx.sale_day(D(2026, 11, 27, 14)) == date(2026, 11, 30)
    assert tx.last_session(D(2026, 12, 29, 8)) == date(2026, 12, 28)
    assert tx.last_session(D(2026, 12, 29, 18)) == date(2026, 12, 29)
    for h in range(24):                                                     # never inside the window, whenever it is read
        s = tx.sale_day(D(2026, 12, 29, h))
        assert (tx.back_on(s) - s).days > 30


def test_the_page_after_hours(monkeypatch):
    from utils import db
    db.init_db()
    with db.engine.begin() as c:
        uid = c.execute(db.users.insert().values(email="late@t.co", password_hash="x", created_at="2026-01-01")).inserted_primary_key[0]
    rows = [{"ticker": "NKE", "shares": 100, "cost_basis": 100.0, "is_fund": None}]
    at = _open(monkeypatch, uid, rows, T, {"NKE": 60.0, "XLY": 120.0}, hour=18)
    html = " ".join(str(getattr(h, "body", "") or h.proto) for h in at.get("html"))
    assert "2 trading days left" in html and "Mon Feb 1" in html
    at.button(key="tax_did_NKE").click().run()                              # sold earlier today
    s = ds.swaps(uid)[0]
    assert (s["sold_on"], s["back_on"]) == ("2026-12-29", "2027-01-29")


def test_the_public_calculator_gives_the_same_dates_and_dollars():
    import json
    import shutil
    import subprocess
    if not shutil.which("node"):
        pytest.skip("needs node")
    src = (Path(__file__).parents[1] / "unstructured-alpha-web/app/tax-loss/dates.js").read_text(encoding="utf-8")
    days = [date.fromordinal(n) for n in range(date(2026, 1, 2).toordinal(), date(2028, 1, 1).toordinal())]
    run = src + "\nconsole.log(JSON.stringify([" + json.dumps([d.isoformat() for d in days]) + ".map(backOn), saved(9000,4000,22), backOn('2025-12-31'), backOn(''), saleDay(new Date('2026-12-29T23:40:00Z')), saleDay(new Date('2026-12-29T15:00:00Z')), saleDay(new Date('2027-01-01T01:00:00Z'))]))"
    got, money, early, none, *days_now = json.loads(subprocess.run(["node", "--input-type=module", "-e", run], capture_output=True, text=True, check=True).stdout)
    assert got == [tx.back_on(d).isoformat() for d in days]
    assert money["tax"] == pytest.approx(tx.saved(9000, 4000, 22, 15)) and money["carry"] == 2000
    assert early == none == ""
    assert days_now == ["2026-12-30", "2026-12-29", "2027-01-04"]
