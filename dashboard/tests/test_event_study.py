"""The event-study engine: finds a planted reaction at its true size, and finds
nothing in noise at the rate it promises, including when volatility differs by weekday."""

from __future__ import annotations

import numpy as np
import pandas as pd

from utils import event_study as es

DAYS = pd.bdate_range("2015-01-02", "2026-11-30")


def _series(rng, event_days, effect=1.0, friday=1.0):
    m = pd.Series(rng.normal(0, 0.01, len(DAYS)), index=DAYS)
    e = rng.standard_t(4, len(DAYS)) * 0.011
    e = pd.Series(e, index=DAYS)
    e[DAYS.weekday == 4] *= friday
    e.loc[event_days] *= effect
    return 0.0002 + 1.1 * m + e, m


def _events(every=21, offset=3):
    return DAYS[offset::every]


def test_a_planted_reaction_is_found_at_its_true_size():
    rng = np.random.default_rng(1)
    ev = _events()
    stock, market = _series(rng, ev, effect=1.6)
    ordinary = DAYS.difference(ev)
    moves = es.beyond_market(stock, market, ordinary)
    r = es.reaction(moves, ev, ordinary, rng)
    assert r.p < 0.01 and r.lo < 1.6 < r.hi and 1.35 < r.ratio < 1.9
    assert r.n_events == len(ev)


def test_noise_is_flagged_at_the_promised_rate():
    rng = np.random.default_rng(2)
    ev = _events()
    ordinary = DAYS.difference(ev)
    hits = 0
    for _ in range(300):
        stock, market = _series(rng, ev)
        r = es.reaction(es.beyond_market(stock, market, ordinary), ev, ordinary, rng, n_perm=400, n_boot=50)
        hits += r.p <= 0.05
    assert 0.02 <= hits / 300 <= 0.09


def test_a_weekday_effect_is_not_mistaken_for_an_event():
    """Fridays are 50% more volatile and every event is a Friday, but events add nothing."""
    rng = np.random.default_rng(3)
    ev = DAYS[DAYS.weekday == 4][::4]
    ordinary = DAYS.difference(ev)
    hits = 0
    for _ in range(200):
        stock, market = _series(rng, ev, friday=1.5)
        r = es.reaction(es.beyond_market(stock, market, ordinary), ev, ordinary, rng, n_perm=400, n_boot=50)
        hits += r.p <= 0.05
    assert hits / 200 <= 0.10                       # unmatched, nearly every run would be flagged


def test_the_market_adjustment_is_fitted_on_ordinary_days_only():
    rng = np.random.default_rng(4)
    ev = _events()
    stock, market = _series(rng, ev)
    stock.loc[ev] = 0.05 * np.sign(market.loc[ev])          # event days: huge moves with the market
    ordinary = DAYS.difference(ev)
    moves = es.beyond_market(stock, market, ordinary)
    fit = np.polyfit(market.loc[ordinary], stock.loc[ordinary] - moves.loc[ordinary], 1)
    assert abs(fit[0] - 1.1) < 0.05                          # beta is the ordinary days' 1.1


def test_too_few_events_gives_no_figure():
    rng = np.random.default_rng(5)
    ev = DAYS[:es.MIN_EVENTS - 1]
    stock, market = _series(rng, ev)
    assert es.reaction(stock, ev, DAYS.difference(ev), rng) is None


def test_event_sets_align_to_trading_days_and_drop_coinciding_major_events():
    idx = pd.bdate_range("2024-01-01", "2024-03-29")
    cal = {"cpi": [{"date": "2024-01-11", "kind": "released"}, {"date": "2024-02-13", "kind": "released"}],
           "ppi": [{"date": "2024-02-13", "kind": "released"}, {"date": "2024-03-14", "kind": "released"}],
           "fomc": [{"date": "2024-03-17", "kind": "released"}],                         # a Sunday
           "eia_crude": [{"date": "2024-01-10", "kind": "released"}, {"date": "2024-03-14", "kind": "released"}],
           "jobs": [{"date": "2024-04-05", "kind": "scheduled"}]}
    s = es.event_sets(cal, idx)
    assert list(s["cpi"].strftime("%m-%d")) == ["01-11"]                # Feb 13 clashed with PPI
    assert list(s["ppi"].strftime("%m-%d")) == ["03-14"]
    assert list(s["fomc"].strftime("%m-%d")) == ["03-18"]               # Sunday -> Monday
    assert list(s["eia_crude"].strftime("%m-%d")) == ["01-10"]          # Mar 14 carried PPI
    assert list(s["jobs"]) == []                                         # scheduled is not an event yet
    o = set(s["__ordinary__"].strftime("%m-%d"))
    assert not o & {"01-10", "01-11", "02-13", "03-14", "03-18"} and "01-12" in o


def test_holm_and_the_fake_calendar():
    assert es.holm({"a": 0.001, "b": 0.02, "c": 0.04}) == {"a": True, "b": True, "c": True}
    assert es.holm({"a": 0.001, "b": 0.03, "c": 0.04}) == {"a": True, "b": False, "c": False}
    idx = pd.bdate_range("2020-01-01", "2022-12-30")
    cal = {"cpi": [{"date": d.date().isoformat(), "kind": "released"} for d in idx[5::21]],
           "eia_crude": [{"date": d.date().isoformat(), "kind": "released"} for d in idx[idx.weekday == 2]]}
    fake = es.placebo_calendar(cal, idx, np.random.default_rng(6))
    real_days = es.real_event_days(cal, idx)
    for key in cal:
        real = es.event_sets(cal, idx)[key]
        f = pd.DatetimeIndex([r["date"] for r in fake[key]])
        clash = real_days["major"] if key in es.MAJOR else real_days["all"]
        assert not set(f) & set(clash)                                   # never on a real event day it is compared with
        assert sorted(f.year) == sorted(real.year)                       # same count in each year
        if key == "cpi":                                                 # weekdays matched where possible
            assert sorted(zip(f.year, f.weekday)) == sorted(zip(real.year, real.weekday))


# ── the calibrated rule and the published summary ──────────────────────────

def _r(p, lo):
    return es.Reaction(ratio=1.3, lo=lo, hi=1.6, p=p, n_events=60, n_ordinary=2000)


def test_the_catalyst_bar_needs_holm_a_small_p_and_a_range_above_1_05():
    assert es.is_catalyst(_r(0.001, 1.10), True)
    assert not es.is_catalyst(_r(0.001, 1.10), False)     # failed Holm
    assert not es.is_catalyst(_r(0.004, 1.10), True)      # p above 0.002
    assert not es.is_catalyst(_r(0.001, 1.04), True)      # range reaches too close to 1x
    assert es.N_PERM >= 10 / es.P_MAX                     # enough draws to resolve the bar


def test_event_status_follows_its_written_criteria():
    assert es.event_status(0.03, 0.77, 136, 5) == "validated"
    assert es.event_status(0.0, 0.80, 92, 1) == "provisional"
    assert es.event_status(0.36, 0.77, 136, 5) == "not_shown"     # too many false positives, alone
    assert es.event_status(0.36, 0.61, 70, 5) == "not_shown"
    assert es.event_status(0.03, 0.60, 136, 5) == "not_shown"     # did not hold up
    assert es.event_status(0.03, 0.77, 30, 5) == "not_shown"      # too little evidence
    assert es.event_status(None, None, 0, 0) == "not_shown"


def test_the_published_summary_matches_its_own_rule_and_the_research():
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    s = json.loads((root / "utils" / "data" / "catalyst_summary.json").read_text())
    assert s["rule"] == {"holm_alpha": es.ALPHA, "p_max": es.P_MAX, "lo_min": es.LO_MIN, "min_events": es.MIN_EVENTS}
    for k, e in s["events"].items():
        o = e["out_of_sample"]
        assert e["status"] == es.event_status(e["false_share"], o["held_up"], o["pairs"], o["windows"]), k
    shown = {k for k, e in s["events"].items() if e["status"] != "not_shown"}
    # Since 2026-12-07 (earnings days excluded, 17 event types): only a company's own
    # earnings pass per stock; every macro release is shown as the market's reaction only.
    assert shown == {"earnings"} and s["events"]["earnings"]["status"] == "validated"
    assert s["events"]["jobs"]["status"] == "not_shown"
    assert s["calibration"]["fake_mean"] < s["holm_only"]["fake_mean"]          # the stricter rule is stricter
    doc = (root / "docs" / "RESEARCH_CATALYSTS.md").read_text(encoding="utf-8")
    for k in shown:
        assert f'{round(100 * s["events"][k]["out_of_sample"]["held_up"])}%' in doc, k


def test_sector_rule_needs_holm_p_range_and_later_years():
    assert es.sector_passes(0.001, 1.06, True)
    assert not es.sector_passes(0.005, 1.10, True)          # p above 0.002 (JPM, 2026-12-09)
    assert not es.sector_passes(0.001, 1.03, True)          # range reaches below 1.05x
    assert not es.sector_passes(0.001, 1.10, False)         # fails Holm across sectors
    assert es.sector_status(True, 5, 0.8) == "validated"
    assert es.sector_status(True, 4, 1.0) == "not_shown"    # too few windows
    assert es.sector_status(True, 6, 0.6) == "not_shown"    # held up too rarely
    assert es.sector_status(False, 9, 1.0) == "not_shown"
