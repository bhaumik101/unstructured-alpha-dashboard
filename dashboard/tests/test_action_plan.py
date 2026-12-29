"""The Action Desk's arithmetic, on cases whose answer can be worked out by hand.

A wrong share count here becomes a real sell order, so each rule is checked three
ways: the order it proposes satisfies the rule, one share fewer would not, and a
portfolio inside the limit gets no order at all.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from utils import action_plan as ap

TODAY = date(2026, 12, 28)
R = ap.Rules(max_position_pct=20, max_event_loss_pct=1, exit_atr=3, min_harvest_loss=200, taxable=True)


def pos(t, shares, price, cost=None, fund=False):
    return {"ticker": t, "shares": shares, "price": price, "cost_basis": cost, "is_fund": fund}


def plan(rows, rules=R, **k):
    return ap.build_plan(rows, rules, TODAY, **k)


def kinds(p):
    return [(a["kind"], a["ticker"]) for a in p["actions"]]


def test_an_oversized_position_is_cut_to_the_limit_and_no_further():
    p = plan([pos("AAA", 100, 100), pos("SPY", 300, 100, fund=True)])       # 25% of $40,000
    a, = p["actions"]
    assert a["kind"] == "size" and a["shares"] == 20                          # $8,000 is 20%
    left = lambda n: (100 - n) * 100 / 40_000
    assert left(a["shares"]) <= 0.20 < left(a["shares"] - 1)


def test_a_position_inside_the_limit_gets_no_order():
    p = plan([pos("AAA", 80, 100), pos("SPY", 320, 100, fund=True)])
    assert p["actions"] == [] and any("No company is over" in c for c in p["clear"])


def test_a_broad_fund_is_never_called_oversized():
    assert plan([pos("VOO", 10, 500, fund=True)])["actions"] == []


def test_cash_counts_as_part_of_the_account():
    rows = [pos("AAA", 100, 100)]
    assert kinds(plan(rows, cash=0)) == [("size", "AAA")]
    assert plan(rows, cash=90_000)["actions"] == []


@pytest.mark.parametrize("held,price,excess,want", [
    (10, 100, 1, 1), (10, 100, 100, 1), (10, 100, 100.01, 2), (10, 100, 5000, 10), (10, 100, 0, 0), (10, 100, -5, 0),
    (2.5, 100, 33.35, 0.334), (2.5, 100, 1e9, 2.5)])
def test_shares_to_shed(held, price, excess, want):
    assert ap.shares_to_shed(held, price, excess) == pytest.approx(want)


MOVES = {"AAA": {"typical": 5.0, "worst": 10.0, "n": 8, "moves": []}}


def test_an_earnings_report_is_sized_to_the_loss_limit():
    rows = [pos("AAA", 150, 100), pos("SPY", 850, 100, fund=True)]            # $15,000 of $100,000
    p = plan(rows, earnings={"AAA": {"date": "2027-01-04", "confirmed": True}}, moves=MOVES)
    a, = p["actions"]                                                         # 10% costs $1,500; the limit is $1,000
    assert a["kind"] == "earnings" and a["shares"] == 50
    assert (150 - 50) * 100 * 0.10 <= 1000 < (150 - 49) * 100 * 0.10
    assert a["by"] == "2026-12-31", "Jan 1 is a holiday and the 2nd and 3rd a weekend"


def test_a_report_inside_the_limit_or_out_of_range_asks_for_nothing():
    rows = [pos("AAA", 90, 100), pos("SPY", 910, 100, fund=True)]
    near = plan(rows, earnings={"AAA": {"date": "2027-01-04", "confirmed": True}}, moves=MOVES)
    assert near["actions"] == [] and any("AAA reports soon" in c for c in near["clear"])
    rows = [pos("AAA", 150, 100), pos("SPY", 850, 100, fund=True)]
    assert plan(rows, earnings={"AAA": {"date": "2027-03-04"}}, moves=MOVES)["actions"] == []


def test_a_report_without_history_is_named_not_guessed():
    rows = [pos("AAA", 150, 100), pos("SPY", 850, 100, fund=True)]
    p = plan(rows, earnings={"AAA": {"date": "2027-01-04"}})
    assert p["actions"] == [] and p["skipped"][0]["ticker"] == "AAA"


def test_an_estimated_date_says_so():
    rows = [pos("AAA", 150, 100), pos("SPY", 850, 100, fund=True)]
    a, = plan(rows, earnings={"AAA": {"date": "2027-01-04", "confirmed": False}}, moves=MOVES)["actions"]
    assert "not confirmed" in a["note"]


def test_two_rules_on_one_stock_become_one_order_that_satisfies_both():
    rows = [pos("AAA", 250, 100), pos("SPY", 750, 100, fund=True)]
    p = plan(rows, earnings={"AAA": {"date": "2027-01-04", "confirmed": True}}, moves=MOVES)
    assert {a["kind"] for a in p["actions"]} == {"size", "earnings"}
    o, = p["orders"]
    assert o["shares"] == max(a["shares"] for a in p["actions"]) == 150 and len(o["rules"]) == 2 and o["by"] == "2026-12-31"


def frame(close, spread=1.0, end="2026-12-28"):
    c = pd.Series(np.asarray(close, float), index=pd.bdate_range(end=end, periods=len(close)))
    return pd.DataFrame({"Open": c, "High": c + spread, "Low": c - spread, "Close": c, "Volume": 1e6})


def test_the_exit_line_is_the_high_less_k_average_ranges():
    f = frame([100] * 60)                                                     # range is 2 every day
    assert ap.atr(f) == pytest.approx(2) and ap.exit_line(f, 3) == pytest.approx(101 - 6)
    assert ap.exit_line(f, 0) is None and ap.exit_line(f.iloc[:10], 3) is None


def test_only_a_close_below_the_line_asks_for_an_exit():
    spy = pos("SPY", 1000, 100, fund=True)
    ok, broken = frame([100] * 60), frame([100] * 59 + [80])
    assert plan([pos("AAA", 10, 100), spy], ohlc={"AAA": ok})["actions"] == []
    a, = plan([pos("AAA", 10, 80), spy], ohlc={"AAA": broken})["actions"]
    assert (a["kind"], a["shares"]) == ("exit", 10) and "does not improve returns" in a["note"]
    off = ap.Rules(exit_atr=0)
    assert plan([pos("AAA", 10, 80), spy], off, ohlc={"AAA": broken})["actions"] == []


def test_twins_are_found_and_unrelated_holdings_are_not():
    rng = np.random.default_rng(3)
    base = rng.normal(0, .01, 300)
    walk = lambda r: frame(100 * np.cumprod(1 + r), .5)
    f = {"VOO": walk(base), "VTI": walk(base + rng.normal(0, .0005, 300)), "XYZ": walk(rng.normal(0, .01, 300))}
    p = plan([pos("VOO", 30, 100, fund=True), pos("VTI", 10, 100, fund=True), pos("XYZ", 5, 100, fund=True)], ohlc=f)
    a, = p["actions"]
    assert (a["kind"], a["ticker"]) == ("twin", "VTI"), "the smaller of the pair"
    assert a["optional"] and p["orders"] == [], "merging is the reader's choice, never in the order sheet"


def test_a_tax_loss_needs_a_cost_a_taxable_account_and_enough_of_a_loss():
    spy = pos("SPY", 1000, 100, fund=True)
    p = plan([pos("AAA", 10, 70, cost=100), spy])
    a, = p["actions"]
    assert a["kind"] == "tax" and "$300" in a["title"] and a["by"] == "2026-12-31" and "Wash-sale" in a["note"]
    assert a["realised"] == pytest.approx(-300)
    assert plan([pos("AAA", 10, 70), spy])["actions"] == []
    assert plan([pos("AAA", 10, 90, cost=100), spy])["actions"] == []
    assert plan([pos("AAA", 10, 70, cost=100), spy], ap.Rules(taxable=False))["actions"] == []


def test_missing_prices_are_reported_and_never_counted_as_zero():
    p = plan([pos("AAA", 10, None), pos("BBB", 10, float("nan")), pos("SPY", 10, 100, fund=True)])
    assert {s["ticker"] for s in p["skipped"]} == {"AAA", "BBB"} and p["total"] == 1000
    assert plan([])["actions"] == []


def test_earnings_moves_use_the_companys_own_days():
    r = np.zeros(300)
    at = [20, 60, 100, 140, 180, 220, 260]
    r[at] = [.02, -.03, .04, -.05, .06, -.12, .08]
    c = frame(100 * np.cumprod(1 + r))["Close"]
    m = ap.earnings_moves(c, [c.index[i] for i in at])
    assert m["n"] == 7 and m["worst"] == pytest.approx(12) and m["typical"] == pytest.approx(5)
    assert ap.earnings_moves(c, [c.index[i] for i in at[:5]]) is None


@pytest.mark.parametrize("d,trading", [
    (date(2026, 12, 25), False), (date(2027, 1, 1), False), (date(2026, 7, 3), False), (date(2027, 3, 26), False),
    (date(2026, 11, 26), False), (date(2026, 12, 26), False), (date(2026, 12, 31), True),
    (date(2021, 12, 31), True)])            # New Year 2022 fell on a Saturday; NYSE traded that Friday
def test_the_exchange_calendar(d, trading):
    assert ap.is_trading_day(d) is trading


def test_rules_survive_a_round_trip_and_bad_input():
    assert ap.rules_from_dict(ap.rules_to_dict(ap.PRESETS["Careful"])) == ap.PRESETS["Careful"]
    r = ap.rules_from_dict({"max_position_pct": "nope", "max_event_loss_pct": 900, "junk": 1})
    assert r.max_position_pct == 20 and r.max_event_loss_pct == 25


def test_every_action_names_the_readers_rule_and_only_ever_sells():
    rows = [pos("AAA", 400, 70, cost=100), pos("SPY", 750, 100, fund=True)]
    p = plan(rows, earnings={"AAA": {"date": "2027-01-04"}}, moves=MOVES, ohlc={"AAA": frame([100] * 59 + [70])})
    assert len(p["actions"]) == 4
    assert all(a["rule"] and a["side"] == "SELL" and 0 < a["shares"] <= a["held"] for a in p["actions"])


def test_two_rules_on_one_stock_are_shown_as_one_decision():
    rows = [pos("AAA", 250, 100), pos("SPY", 750, 100, fund=True)]
    p = plan(rows, earnings={"AAA": {"date": "2027-01-04", "confirmed": True}}, moves=MOVES)
    card, = ap.one_per_stock(p["actions"])
    assert card["shares"] == p["orders"][0]["shares"] == 150 and [a["kind"] for a in card["also"]] == ["size"]
    assert set(card["keys"]) == {a["key"] for a in p["actions"]}


def test_a_tax_sale_bigger_than_the_trim_stays_its_own_choice():
    p = plan([pos("AAA", 400, 70, cost=100), pos("SPY", 750, 100, fund=True)])
    cards = ap.one_per_stock(p["actions"])
    assert [(c["kind"], c["optional"]) for c in cards] == [("size", False), ("tax", True)]


def test_the_trailing_exit_is_off_until_someone_chooses_it():
    assert ap.Rules().exit_atr == 0 and ap.PRESETS["Balanced"].exit_atr == 0 and ap.PRESETS["Careful"].exit_atr == 0


# ── one price missing ───────────────────────────────────────────────────────

GAP = [pos("AAA", 10, 100), pos("BBB", 90, None)]           # $1,000 of a $10,000 account; BBB's price didn't load


def test_a_missing_price_never_makes_a_small_holding_look_like_the_whole_account():
    """Reported 2026-12-29: this said "AAA is 100% of your account" and to sell 8 shares."""
    whole = plan([pos("AAA", 10, 100), pos("BBB", 90, 100, fund=True)], ap.Rules(max_position_pct=20))
    assert whole["actions"] == [] and whole["partial"] == [] and round(whole["positions"][-1]["weight"]) == 10
    p = plan(GAP, ap.Rules(max_position_pct=20))
    assert p["actions"] == [] and p["orders"] == [] and p["partial"] == ["BBB"]
    assert p["positions"][0]["weight"] is None and p["clear"] == []           # not "inside your limit" either


def test_earnings_risk_waits_too_but_rules_about_one_stock_do_not():
    soon = {"AAA": {"date": "2026-12-30", "confirmed": True}}
    m = {"AAA": {"worst": 30.0, "typical": 9.0, "n": 8}}
    assert ("earnings", "AAA") in kinds(plan([pos("AAA", 10, 100)], earnings=soon, moves=m))
    assert kinds(plan(GAP, earnings=soon, moves=m)) == []
    loss = [pos("AAA", 10, 100, cost=400), pos("BBB", 90, None)]
    assert kinds(plan(loss, ap.Rules(max_position_pct=20, min_harvest_loss=500, taxable=True))) == [("tax", "AAA")]


def test_a_holding_known_by_its_dollars_keeps_the_total_right_and_none_held_is_no_gap():
    p = plan([pos("AAA", 10, 100), {"ticker": "BBB", "shares": None, "price": None, "known_value": 9000.0}], ap.Rules(max_position_pct=20))
    assert p["total"] == 10_000 and p["partial"] == [] and p["actions"] == [] and p["positions"][0]["weight"] == 10
    assert plan([pos("AAA", 10, 100), pos("OLD", 0, None)])["partial"] == []
