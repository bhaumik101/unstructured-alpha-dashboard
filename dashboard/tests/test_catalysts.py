"""Catalysts step 3: ranking, earnings exclusion, dates and the wording rules."""

from datetime import date

import argparse
import numpy as np
import pandas as pd
import pytest

from utils import catalyst_ui as cui
from utils import catalysts as cat
from utils import earnings_dates as ed
from utils import event_calendar as ec
from utils import event_study as es

SUMMARY = {"events": {
    "jobs": {"status": "validated", "market": {"ratio": 1.23, "lo": 1.08, "hi": 1.38, "p": 0.008, "n_events": 140},
             "forces": [{"force": "rates", "ratio": 1.47, "p": 0.0005}]},
    "fomc": {"status": "validated", "market": {"ratio": 1.24, "lo": 0.99, "hi": 1.5, "p": 0.04, "n_events": 72}},
    "gdp": {"status": "provisional", "market": {"ratio": 1.07, "lo": 0.84, "hi": 1.31, "p": 0.36, "n_events": 39}},
    "cpi": {"status": "not_shown", "market": {"ratio": 1.13, "lo": 0.96, "hi": 1.29, "p": 0.08, "n_events": 125}},
}}


def _r(ratio, catalyst=True, lo=None, hi=None, n=60):
    return {"ratio": ratio, "lo": lo or ratio - 0.2, "hi": hi or ratio + 0.2, "p": 0.001, "n_events": n,
            "n_ordinary": 900, "holm": catalyst, "catalyst": catalyst}


# ── ranking ────────────────────────────────────────────────────────────────

def test_ranked_shows_only_validated_or_provisional_catalysts_validated_first():
    reactions = {"jobs": _r(1.3), "fomc": _r(1.6), "gdp": _r(2.4), "cpi": _r(3.0), "fomc_x": _r(9)}
    rows = cat.ranked(reactions, SUMMARY, {"jobs": "2026-12-11", "fomc": None, "gdp": None})
    assert [r["event"] for r in rows] == ["fomc", "jobs", "gdp"]      # CPI never; provisional GDP last
    assert rows[1]["forces"][0]["force"] == "rates"


def test_ranked_drops_reactions_below_the_bar():
    rows = cat.ranked({"jobs": _r(1.8, catalyst=False), "fomc": _r(1.2)}, SUMMARY, {})
    assert [r["event"] for r in rows] == ["fomc"]
    assert cat.unmoved({"jobs": _r(1.8, catalyst=False), "fomc": _r(1.2)}, SUMMARY) == ["jobs"]


def test_next_dates_takes_soonest_official_scheduled_date_only():
    cal = {"jobs": [{"date": "2026-12-04", "kind": "released"}, {"date": "2027-01-08", "kind": "scheduled"},
                    {"date": "2026-12-11", "kind": "scheduled"}],
           "fomc": [{"date": "2026-10-28", "kind": "released"}]}
    got = cat.next_dates(cal, date(2026, 12, 7))
    assert got == {"jobs": "2026-12-11", "fomc": None}
    assert cat.nice_date(None) == "Date not yet published"


def test_next_catalyst_is_the_soonest_dated_row():
    rows = [{"next": None, "ratio": 2}, {"next": "2026-12-20", "ratio": 1.2}, {"next": "2026-12-11", "ratio": 1.1}]
    assert cat.next_catalyst(rows)["next"] == "2026-12-11"
    assert cat.next_catalyst([{"next": None}]) is None


def test_market_rows_call_a_move_clear_only_when_range_above_one_and_p_small():
    rows = {r["event"]: r for r in cat.market_rows(SUMMARY, {})}
    assert rows["jobs"]["clear"] and not rows["fomc"]["clear"] and not rows["cpi"]["clear"]


def test_sector_rollup_counts_catalysts_among_measured_members():
    by = {"A": {"jobs": _r(1.5)}, "B": {"jobs": _r(1.2, catalyst=False)}, "C": {"jobs": _r(1.9)}, "D": {}}
    roll = {r["event"]: r for r in cat.sector_rollup(by, ["A", "B", "C", "D", "Z"], SUMMARY)}
    assert (roll["jobs"]["count"], roll["jobs"]["measured"]) == (2, 3)
    assert [x["ticker"] for x in roll["jobs"]["top"]] == ["C", "A"]
    assert roll["jobs"]["median"] == 1.7
    summ = {"events": {"jobs": {**SUMMARY["events"]["jobs"], "fake_rate": 0.01}}}
    assert cat.sector_rollup(by, ["A", "B", "C"], summ)[0]["chance"] == 0.0     # 1% of 3 stocks, rounded
    html = cui.sector_html("Tech", cat.sector_rollup(by, ["A", "B", "C"], summ), pro=False)
    assert "2 of 3" in html and "expected by chance" in html and "more in Pro" in html and ">A<" not in html


# ── measurement: earnings days are kept out of macro estimates ─────────────

def _world(seed=3):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2015-01-01", "2024-12-31")
    mkt = pd.Series(rng.normal(0, 0.01, len(idx)), index=idx)
    stock = 0.9 * mkt + pd.Series(rng.normal(0, 0.01, len(idx)), index=idx)
    fridays = idx[idx.weekday == 4]
    jobs = fridays[::4]                        # ~ a dozen a year
    earn = jobs[::3]                           # the company reports into a third of jobs days
    stock.loc[earn] += rng.choice([-1, 1], len(earn)) * 0.08
    cal = {"jobs": [{"date": d.date().isoformat(), "kind": "released"} for d in jobs]}
    return idx, mkt, stock, cal, earn


def test_earnings_days_would_fake_a_jobs_catalyst_and_are_excluded():
    idx, mkt, stock, cal, earn = _world()
    sets = es.event_sets(cal, idx)
    excl = pd.DatetimeIndex(sorted(set(earn) | set(earn + pd.offsets.BDay(1))))
    naive = cat.measure_ticker(stock, mkt, sets, np.random.default_rng(1), n_perm=1000, n_boot=200)
    clean = cat.measure_ticker(stock, mkt, sets, np.random.default_rng(1), n_perm=1000, n_boot=200,
                               earnings=(earn, excl))
    assert naive["jobs"]["catalyst"] and naive["jobs"]["ratio"] > 1.5
    assert not clean["jobs"]["catalyst"] and clean["jobs"]["ratio"] < 1.2
    assert clean["earnings"]["catalyst"] and clean["earnings"]["ratio"] > 3     # uncapped, its own row


def test_measure_ticker_finds_a_real_jobs_reaction():
    idx, mkt, stock, cal, earn = _world(5)
    jobs = es.event_sets(cal, idx)["jobs"]
    stock = stock.copy()
    stock.loc[jobs] *= 1.0
    stock.loc[jobs] += np.random.default_rng(9).normal(0, 0.02, len(jobs))
    sets = es.event_sets(cal, idx)
    got = cat.measure_ticker(stock, mkt, sets, np.random.default_rng(1), n_perm=1000, n_boot=200,
                             earnings=(earn, pd.DatetimeIndex(sorted(set(earn) | set(earn + pd.offsets.BDay(1))))))
    assert got["jobs"]["catalyst"]


# ── wording ────────────────────────────────────────────────────────────────

ROWS = [{"event": "fomc", "label": "Fed rate decision", "status": "validated", "ratio": 1.6, "lo": 1.3, "hi": 1.9,
         "p": 0.001, "n_events": 70, "next": None, "forces": []},
        {"event": "jobs", "label": "Jobs report", "status": "validated", "ratio": 1.3, "lo": 1.1, "hi": 1.5,
         "p": 0.001, "n_events": 140, "next": "2026-12-11", "forces": [{"force": "rates"}]},
        {"event": "gdp", "label": "GDP, first estimate", "status": "provisional", "ratio": 1.2, "lo": 1.06,
         "hi": 1.4, "p": 0.001, "n_events": 39, "next": None, "forces": []}]


def test_free_view_shows_only_the_next_catalyst_and_counts_the_rest():
    html = cui.stock_html("JPM", "JPMorgan", ROWS, [], pro=False, measured_on="2026-12-05", today=date(2026, 12, 7))
    assert "Jobs report" in html and "Fed rate decision" not in html
    assert "2 more ranked catalysts" in html and "Investor Pro" in html


def test_pro_view_ranks_all_with_ranges_and_marks_provisional():
    html = cui.stock_html("JPM", "JPMorgan", ROWS, ["cpi"], pro=True, measured_on="2026-12-05", today=date(2026, 12, 7))
    assert html.index("Fed rate decision") < html.index("Jobs report") < html.index("GDP")
    assert html.count("range ") == 3 and "Provisional" in html
    assert "Date not yet published" in html and "in 4 days" in html
    assert "Moves interest rates" in html


def test_no_catalyst_says_so_rather_than_showing_a_weaker_figure():
    html = cui.stock_html("XYZ", "", [], ["jobs", "fomc"], pro=True, measured_on="2026-12-05", today=date(2026, 12, 7))
    assert "No scheduled event has moved XYZ measurably" in html and "×" not in html


def test_copy_never_says_which_way():
    html = cui.stock_html("JPM", "", ROWS, [], pro=True, measured_on="x", today=date(2026, 12, 7)) + \
        cui.upcoming_html(cat.market_rows(SUMMARY, {"jobs": "2026-12-11"}), date(2026, 12, 7))
    for word in ("rise", "fall", "bullish", "bearish", "buy", "sell", "will move"):
        assert word not in html.lower()


# ── earnings dates from EDGAR ──────────────────────────────────────────────

def test_reaction_day_follows_the_new_york_close_across_daylight_saving():
    idx = pd.bdate_range("2026-01-01", "2026-12-31")
    assert ed.reaction_day("2026-07-30T20:30:28.000Z", idx) == pd.Timestamp("2026-07-31")   # 4:30pm EDT
    assert ed.reaction_day("2026-01-29T20:30:00.000Z", idx) == pd.Timestamp("2026-01-29")   # 3:30pm EST
    assert ed.reaction_day("2026-01-29T21:30:00.000Z", idx) == pd.Timestamp("2026-01-30")   # 4:30pm EST
    assert ed.reaction_day("2026-01-29T11:00:00.000Z", idx) == pd.Timestamp("2026-01-29")   # 6am, pre-market
    assert ed.reaction_day("2026-01-31T14:00:00.000Z", idx) == pd.Timestamp("2026-02-02")   # Saturday


def test_exclusion_is_the_acceptance_day_and_the_next():
    idx = pd.bdate_range("2026-01-01", "2026-12-31")
    got = ed.exclusion([{"accepted": "2026-01-29T21:30:00.000Z"}], idx)
    assert list(got) == [pd.Timestamp("2026-01-29"), pd.Timestamp("2026-01-30")]


def test_coverage_requires_most_quarters_and_every_full_year():
    idx = pd.bdate_range("2016-01-01", "2023-12-31")
    q = [{"accepted": f"{d.date().isoformat()}T12:00:00.000Z"} for d in pd.date_range("2016-01-25", "2023-12-31", freq="91D")]
    assert ed.coverage_ok(q, idx)
    assert not ed.coverage_ok(q[: len(q) // 2], idx)                         # half the quarters
    gap = [r for r in q if not r["accepted"].startswith("2019")]
    assert not ed.coverage_ok(gap, idx)                                       # a missing year
    assert not ed.coverage_ok([], idx)


def test_a_new_registrant_is_measured_from_its_first_filing():
    idx = pd.bdate_range("2015-01-01", "2024-12-31")
    q = [{"accepted": f"{d.date().isoformat()}T12:00:00.000Z"} for d in pd.date_range("2019-04-25", "2024-12-31", freq="91D")]
    first, (react, excl) = cat.earnings_inputs(q, idx, fund=False)
    assert pd.Timestamp("2019-04-15") <= first <= pd.Timestamp("2019-04-25") and len(react) == len(q)
    assert cat.earnings_inputs(None, idx, fund=False) is None
    assert cat.earnings_inputs(None, idx, fund=True) == (idx.min(), None)


def test_only_item_202_eight_ks_count():
    block = {"form": ["8-K", "8-K", "8-K/A", "10-Q"], "items": ["2.02,9.01", "5.02", "2.02", ""],
             "filingDate": ["2026-01-29"] * 4, "acceptanceDateTime": ["a", "b", "c", "d"]}
    assert [r["accepted"] for r in ed._results(block)] == ["a"]


# ── calendar additions ─────────────────────────────────────────────────────

def test_options_expiration_moves_off_good_friday_and_juneteenth():
    assert ec.opex_dates(date(2022, 4, 1), date(2022, 4, 30), quarterly=False) == [date(2022, 4, 14)]
    assert ec.opex_dates(date(2026, 6, 1), date(2026, 6, 30), quarterly=True) == [date(2026, 6, 18)]
    assert ec.opex_dates(date(2025, 1, 1), date(2025, 12, 31), quarterly=True) == [
        date(2025, 3, 21), date(2025, 6, 20), date(2025, 9, 19), date(2025, 12, 19)]
    assert len(ec.opex_dates(date(2025, 1, 1), date(2025, 12, 31), quarterly=False)) == 8


def test_fomc_minutes_parser_reads_release_dates():
    html = ('<strong>Minutes:</strong> <a>PDF</a>\n <br> (Released February 18, 2026) '
            'Minutes (Released\n January 6, 2016):')
    assert [r["date"] for r in ec.fomc_minutes(html)] == ["2016-01-06", "2026-02-18"]


# ── the weekly job ─────────────────────────────────────────────────────────

def test_weekly_job_measures_stores_and_stops_on_its_deadline(monkeypatch):
    idx = pd.bdate_range("2015-01-01", "2024-12-31")
    rng = np.random.default_rng(2)
    px = {t: pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(idx)))), index=idx) for t in ("SPY", "A", "B", "C", "D")}
    jobs = idx[idx.weekday == 4][::4]
    cal = {"jobs": [{"date": d.date().isoformat(), "kind": "released"} for d in jobs]}
    stored = []
    from cron import measure_catalysts as mc
    monkeypatch.setattr(mc, "BATCH", 2)
    monkeypatch.setattr(es, "N_PERM", 200)
    quarterly = [{"accepted": f"{d.date().isoformat()}T21:05:00.000Z"} for d in pd.date_range("2015-01-20", "2024-12-31", freq="91D")]
    clock = iter([0, 0, 99])
    stats = mc.measure_all(["A", "B", "C", "D", "SPY"], prices=lambda b, s, e: {t: px[t] for t in b if t in px},
                           calendar=cal, keys=["jobs"], today=date(2025, 1, 2), deadline=50,
                           store_fn=lambda rows: stored.extend(rows) or len(rows), clock=lambda: next(clock),
                           earnings={"A": quarterly, "C": quarterly})
    # A and C measured; B and D have no earnings dates, so their macro figures cannot be
    # cleaned: unranked, not stored. The third batch never starts: past the deadline.
    assert (stats["measured"], stats["unranked"], stats["stopped"], stats["skipped"]) == (2, 2, "deadline", 1)
    assert {r["ticker"] for r in stored} == {"A", "C"}
    assert {r["event_key"] for r in stored} == {"jobs", "earnings"}


def test_load_reactions_falls_back_to_the_bundle(monkeypatch, tmp_path):
    path = tmp_path / "b.json.gz"
    cat.write_bundle({"AAA": {"jobs": _r(1.4)}, "BBB": {"jobs": _r(1.1)}}, "2026-12-05", path)
    monkeypatch.setattr(cat, "_stored", lambda tickers=None: ({}, None))
    monkeypatch.setattr(cat, "BUNDLE", path)
    got, on = cat.load_reactions(["aaa"])
    assert on == "2026-12-05" and list(got) == ["AAA"] and got["AAA"]["jobs"]["ratio"] == 1.4


def test_stored_rows_win_over_the_bundle(monkeypatch):
    monkeypatch.setattr(cat, "_stored", lambda tickers=None: ({"AAA": {"jobs": _r(2.0)}}, "2026-12-08"))
    got, on = cat.load_reactions()
    assert on == "2026-12-08" and got["AAA"]["jobs"]["ratio"] == 2.0


def test_stocks_the_weekly_job_has_not_reached_keep_the_bundled_figures(monkeypatch, tmp_path):
    path = tmp_path / "b.json.gz"
    cat.write_bundle({"AAA": {"jobs": _r(1.4)}, "BBB": {"jobs": _r(1.1)}}, "2026-12-05", path)
    monkeypatch.setattr(cat, "BUNDLE", path)
    monkeypatch.setattr(cat, "_stored", lambda tickers=None: (
        {"AAA": {"jobs": {**_r(2.0), "measured_on": "2026-12-08"}}}, "2026-12-08"))
    got, on = cat.load_reactions()
    assert got["AAA"]["jobs"]["ratio"] == 2.0 and got["BBB"]["jobs"]["ratio"] == 1.1
    assert cat.measured_on(got["AAA"]) == "2026-12-08" and cat.measured_on(got["BBB"]) == "2026-12-05"


def test_weekly_job_starts_with_the_stalest_stocks():
    from cron import measure_catalysts as mc
    last = {"A": "2026-12-08", "B": "2026-11-01", "C": "2026-11-05", "F": "2026-11-20"}   # F: within four weeks
    assert mc.plan(["A", "B", "C", "D", "E", "F"], last, date(2026, 12, 9)) == ["D", "E", "B", "C"]


def test_earnings_row_shows_its_last_date_and_where_it_ranks_among_peers():
    by = {f"S{i}": {"earnings": _r(1 + i / 10)} for i in range(40)}
    assert cat.peer_share(by, "S30") == (77, 40)            # larger than 30 of the other 39
    assert cat.peer_share({"A": {"earnings": _r(2)}}, "A") is None
    rows = cat.ranked({"earnings": _r(4.1)}, {"events": {"earnings": {"status": "validated"}}}, {},
                      {"earnings": "2026-11-02"})
    html = cui.stock_html("AAPL", "", rows, [], pro=False, measured_on="x", today=date(2026, 12, 7), peers=(77, 40))
    assert "Date not yet published · last reported Mon Nov 2" in html and "larger than 77% of the 40" in html
    line = cui.stock_line_html("AAPL", rows, date(2026, 12, 7))
    assert ">Catalyst<" in line and "how it compares" in line and "last reported" in line


def test_a_fund_with_nothing_ranked_says_why():
    html = cui.stock_html("SHY", "", [], [], pro=True, measured_on="x", today=date(2026, 12, 7))
    assert "no earnings of its own" in html and "×" not in html


def test_bar_scale_fits_large_reactions():
    html = cui._bar(4.07, 3.45, 4.75, scale=5.2)
    assert 'left:78.3%' in html and 'left:100.0%' not in html


def test_public_hub_names_types_ranked_per_stock_even_without_a_market_row():
    summ = {"events": {**SUMMARY["events"], "earnings": {"status": "validated"}}}
    for k in ("jobs", "fomc", "gdp"):
        summ["events"][k] = {**summ["events"][k], "status": "not_shown"}
    rows = cat.market_rows(summ, {"jobs": "2026-12-11"})
    html = cui.public_hub_body(rows, date(2026, 12, 7), "x", [cat.label(k) for k in cat.shown_types(summ)])
    assert "Ranked for individual stocks: Its own earnings report" in html
    assert "none yet" not in html and "Jobs report" in html


def test_status_reports_what_the_catalyst_jobs_stored():
    from sqlalchemy import delete

    from seo import main as seo
    from utils import db
    db.metadata.create_all(db.engine, tables=[db.catalyst_reactions, db.event_dates])
    seo._exposure_cache.pop(("status_catalysts",), None)
    with db.engine.begin() as conn:
        conn.execute(delete(db.catalyst_reactions))
        conn.execute(delete(db.event_dates).where(db.event_dates.c.event_key == "zz_test"))
        conn.execute(db.catalyst_reactions.insert(), [
            {"ticker": t, "event_key": "earnings", "ratio": 3.0, "lo": 2.5, "hi": 3.5, "p": 0.001, "n_events": 40,
             "n_ordinary": 900, "holm": True, "catalyst": t != "B", "measured_on": "2026-12-08"} for t in ("A", "B")])
        conn.execute(db.event_dates.insert(), [{"event_key": "zz_test", "event_date": "2026-12-11", "kind": "scheduled",
                                                "source": "x", "updated_at": "2099-01-01T00:00:00"}])
    try:
        got = seo._catalyst_status()
        assert got["reactions_stocks"] == 2 and got["catalysts"] == 1 and got["reactions_measured_on"] == "2026-12-08"
        assert got["calendar_refreshed_at"] == "2099-01-01T00:00:00"
    finally:
        seo._exposure_cache.pop(("status_catalysts",), None)
        with db.engine.begin() as conn:
            conn.execute(delete(db.catalyst_reactions))
            conn.execute(delete(db.event_dates).where(db.event_dates.c.event_key == "zz_test"))


def test_weekly_job_stops_a_pass_at_its_memory_guard(monkeypatch):
    idx = pd.bdate_range("2015-01-01", "2024-12-31")
    rng = np.random.default_rng(4)
    px = {t: pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(idx)))), index=idx) for t in ("SPY", "A", "B", "C")}
    cal = {"jobs": [{"date": d.date().isoformat(), "kind": "released"} for d in idx[idx.weekday == 4][::4]]}
    from cron import measure_catalysts as mc
    monkeypatch.setattr(mc, "BATCH", 1)
    monkeypatch.setattr(es, "N_PERM", 200)
    rss = iter([100, 100, 999])
    stats = mc.measure_all(["A", "B", "C"], prices=lambda b, s, e: {t: px[t] for t in b}, calendar=cal, keys=["jobs"],
                           today=date(2025, 1, 2), deadline=1e18, store_fn=len, earnings=None,
                           over_memory=lambda: next(rss) > 360)
    assert (stats["measured"], stats["stopped"], stats["skipped"]) == (2, "memory", 1)
    # Already over before the first batch (a large parent): measures nothing rather than being killed.
    full = mc.measure_all(["A", "B"], prices=lambda b, s, e: {t: px[t] for t in b}, calendar=cal, keys=["jobs"],
                          today=date(2025, 1, 2), deadline=1e18, store_fn=len, earnings=None, over_memory=lambda: True)
    assert (full["measured"], full["stopped"]) == (0, "memory")


def test_supervisor_keeps_starting_fresh_passes_until_everything_is_fresh():
    from types import SimpleNamespace

    from cron import measure_catalysts as mc
    args = SimpleNamespace(deadline_min=45, passes=12, max_rss_mb=360, limit=None)
    queue = iter([{"targets": 900, "measured": 300, "stopped": "memory", "unmeasured": ["KVUE", "XOM"]},
                  {"targets": 600, "measured": 300, "stopped": "memory"},
                  {"targets": 300, "measured": 300, "stopped": None},
                  {"targets": 0, "measured": 0}])
    calls = []
    total = mc.supervise(args, run_pass=lambda argv, t: calls.append(argv) or next(queue), clock=lambda: 0)
    assert total == {"passes": 3, "measured": 900, "stop": "done"} and all("--one-pass" in a for a in calls)
    assert "--skip" not in calls[0] and calls[1][calls[1].index("--skip") + 1] == "KVUE,XOM"   # not retried this run
    died = mc.supervise(args, run_pass=lambda argv, t: None, clock=lambda: 0)
    assert died["stop"] == "pass_died"
    stuck = iter([{"targets": 900, "measured": 0, "stopped": "memory"}])
    assert mc.supervise(args, run_pass=lambda a, t: next(stuck), clock=lambda: 0)["stop"] == "no_progress"


def test_memory_guard_counts_the_waiting_parent_processes():
    from cron import measure_catalysts as mc
    assert mc.container_mb(300, 250) == 550                     # each alone under 440, together over
    import os
    assert mc._pid_rss_mb(os.getpid()) > 10 and mc._pid_rss_mb(10 ** 9) == 0.0


def test_weekly_jobs_run_each_in_their_own_process_and_failures_still_count(monkeypatch):
    from cron import run_group as rg
    assert "cron.grow_universe" not in rg.GROUPS["weekly-universe"]
    ran = []
    rc = rg.run_group("weekly-universe", run_isolated=lambda m: ran.append(m) or (1 if m.endswith("event_calendar") else 0))
    assert ran == list(rg.GROUPS["weekly-universe"]) and rc == 1          # one failure fails the group
    import importlib
    monkeypatch.setattr(importlib, "import_module", lambda m: (_ for _ in ()).throw(AssertionError("in-process")))
    assert rg.run_group("weekly-universe", run_isolated=lambda m: 0) == 0  # nothing imported in-process


def test_weekly_job_retries_the_market_series_when_yahoo_throttles(monkeypatch):
    idx = pd.bdate_range("2015-01-01", "2024-12-31")
    px = pd.Series(100 * np.exp(np.cumsum(np.random.default_rng(1).normal(0, 0.01, len(idx)))), index=idx)
    from cron import measure_catalysts as mc
    calls, waits = [], []

    def prices(b, s, e):
        calls.append(b)
        return {} if len(calls) < 3 else {t: px for t in b}
    st = mc.measure_all([], prices=prices, calendar={}, keys=["jobs"], today=date(2025, 1, 2), deadline=1e18,
                        store_fn=len, sleep=waits.append)
    assert "error" not in st and len(calls) == 3 and waits == [30, 90]
    st = mc.measure_all([], prices=lambda b, s, e: {}, calendar={}, keys=["jobs"], today=date(2025, 1, 2),
                        deadline=1e18, store_fn=len, sleep=lambda w: None)
    assert st["error"] == "no market series"


def test_a_week_with_only_unmeasurable_stocks_left_is_done_but_an_outage_still_fails():
    from cron import measure_catalysts as mc
    args = argparse.Namespace(passes=3, deadline_min=60, max_rss_mb=440, limit=None)
    left = {"targets": 29, "measured": 0, "unmeasured": [f"T{i}" for i in range(29)], "unranked": 16, "stopped": None}

    def stop(st):
        return mc.supervise(args, run_pass=lambda a, t: st, clock=lambda: 0)["stop"]

    assert stop(left) == "only_unmeasurable"
    assert stop({**left, "unranked": 0}) == "no_progress"                      # no prices for anyone: an outage
    assert stop({**left, "error": "no market series"}) == "no_progress"
    assert stop({**left, "targets": 900}) == "no_progress"
