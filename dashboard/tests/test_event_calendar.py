"""The catalyst calendar: dates from official sources, checked against each other.

Step 1 of the catalyst system. An event study on the wrong dates measures noise,
so every parser is tested on the real pages' markup and the bundled history is
checked against an independent official series (the Fed's target rate).
"""

from __future__ import annotations

import csv
import re
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from utils import event_calendar as ec

FIX = Path(__file__).resolve().parent / "fixtures" / "calendar"
TODAY = date(2026, 12, 6)


# ── first prints from ALFRED ───────────────────────────────────────────────

def _fake_alfred(releases, revisions=()):
    """An ALFRED stand-in: the vintage on day d holds one observation per release on or before d;
    a revision changes a value without adding a period."""
    def get(url):
        q = parse_qs(urlparse(url).query)
        ids, days = q["id"][0].split(","), q["vintage_date"][0].split(",")
        n_obs = len(releases) + 2
        cols = []
        for d in days:
            dd = date.fromisoformat(d)
            k = 2 + sum(r <= dd for r in releases)
            bump = sum(r <= dd for r in revisions) * 0.1
            cols.append([f"{100 + i + bump:.1f}" if i < k else "" for i in range(n_obs)])
        header = "observation_date," + ",".join(f"{ids[0]}_{d.replace('-', '')}" for d in days)
        rows = [f"2020-{i + 1:02d}-01," + ",".join(c[i] for c in cols) for i in range(n_obs)]
        return header + "\n" + "\n".join(rows) + "\n"
    return get


def test_a_first_print_is_the_day_a_new_period_appears_not_a_revision():
    releases = [date(2024, 1, 11), date(2024, 2, 13)]
    got = ec.first_prints("X", date(2024, 1, 1), date(2024, 3, 1),
                          get=_fake_alfred(releases, revisions=[date(2024, 2, 9)]))
    assert [r["date"] for r in got] == ["2024-01-11", "2024-02-13"]          # Feb 9 revised only
    assert all(r["kind"] == "released" and "ALFRED" in r["source"] for r in got)


def test_two_releases_inside_one_coarse_step_are_both_found():
    """A catch-up after a shutdown can publish two months within days."""
    releases = [date(2025, 11, 12), date(2025, 11, 14), date(2025, 12, 18)]
    got = ec.first_prints("X", date(2025, 11, 1), date(2025, 12, 31), get=_fake_alfred(releases))
    assert [r["date"] for r in got] == ["2025-11-12", "2025-11-14", "2025-12-18"]


# ── the Fed and EIA pages ──────────────────────────────────────────────────

def test_fomc_calendar_page_gives_every_2024_decision_day():
    got = ec.fomc_from_calendar((FIX / "fomc_calendar_2024.html").read_text(encoding="utf-8"))
    assert [r["date"] for r in got] == ["2024-01-31", "2024-03-20", "2024-05-01", "2024-06-12",
                                        "2024-07-31", "2024-09-18", "2024-11-07", "2024-12-18"]


def test_fomc_history_keeps_unscheduled_decisions_and_drops_votes_and_cancellations():
    got = ec.fomc_from_historical((FIX / "fomc_historical_2020.html").read_text(encoding="utf-8"), 2020)
    days = [r["date"] for r in got]
    assert "2020-03-03" in days and "2020-03-15" in days                     # the emergency cuts
    assert [r["date"] for r in got if r["unscheduled"]] == ["2020-03-03", "2020-03-15"]
    assert "2020-03-18" not in days                                           # cancelled meeting
    assert not {"2020-03-19", "2020-03-23", "2020-03-31", "2020-08-27"} & set(days)   # notation votes
    assert len(days) == 9


def test_eia_archive_and_holiday_shifts():
    got = ec.eia_from_archive((FIX / "eia_archive_excerpt.html").read_text(encoding="utf-8"))
    assert "2026-01-22" in [r["date"] for r in got]                           # Thursday after MLK Day
    moved = ec.eia_exceptions((FIX / "eia_schedule.html").read_text(encoding="utf-8"))
    assert moved[date(2026, 11, 11)] == date(2026, 11, 12)                    # Veterans Day
    up = ec.eia_upcoming((FIX / "eia_schedule.html").read_text(encoding="utf-8"), date(2026, 11, 5), weeks=2)
    assert [r["date"] for r in up] == ["2026-11-12", "2026-11-18"]


# ── the bundled history ────────────────────────────────────────────────────

def test_the_bundled_calendar_meets_every_event_types_expectations():
    events = ec.load_snapshot()
    assert set(events) == {e.key for e in ec.EVENT_TYPES}
    assert ec.check(events, TODAY) == []


def test_bundled_cpi_dates_are_first_prints():
    cpi = {r["date"] for r in ec.load_snapshot()["cpi"]}
    assert {"2024-01-11", "2024-02-13"} <= cpi and "2024-02-09" not in cpi


def test_every_fed_rate_change_follows_a_decision_in_the_calendar():
    """Independent check: the Fed's target rate (FRED DFEDTARU) changes on a decision
    day or the next business day. Each of its 32 changes since 2015 must be explained."""
    fomc = {date.fromisoformat(r["date"]) for r in ec.load_snapshot()["fomc"]}
    changes = [date.fromisoformat(r["date"]) for r in csv.DictReader((FIX / "dfedtaru_changes.csv").open())]
    assert len(changes) >= 30
    unexplained = [c for c in changes if not any(c - timedelta(days=k) in fomc for k in range(0, 4))]
    assert unexplained == []


# ── merging, upcoming, cross-check ─────────────────────────────────────────

def test_calendar_merges_and_never_promotes_a_passed_schedule(monkeypatch):
    monkeypatch.setattr(ec, "load_snapshot", lambda path=None: {"cpi": [
        {"date": "2026-11-13", "kind": "released", "source": "ALFRED (St. Louis Fed)"},
        {"date": "2026-12-01", "kind": "scheduled", "source": "FRED release calendar"}]})
    monkeypatch.setattr(ec, "_stored", lambda: {"cpi": [
        {"date": "2026-12-10", "kind": "scheduled", "source": "FRED release calendar"}]})
    cal = ec.calendar(TODAY)
    assert [r["date"] for r in cal["cpi"]] == ["2026-11-13", "2026-12-10"]    # Dec 1 passed, unconfirmed
    up = ec.upcoming(cal, TODAY)
    assert [(r["event"], r["date"]) for r in up] == [("cpi", "2026-12-10")]


def test_cross_check_reports_disagreements_between_the_two_sources():
    ours = [{"date": "2026-01-13", "kind": "released"}, {"date": "2026-02-11", "kind": "released"}]
    official = [{"date": "2026-01-13"}, {"date": "2026-03-11"}]
    r = ec.cross_check(ours, official, date(2026, 6, 1))
    assert r["matched"] == 1 and r["only_alfred"] == ["2026-02-11"] and r["only_official"] == ["2026-03-11"]


def test_the_refresh_runs_in_the_weekly_job_and_fails_loudly():
    src = (Path(__file__).resolve().parent.parent / "cron" / "run_group.py").read_text(encoding="utf-8")
    assert '"cron.refresh_event_calendar"' in src
    cron = (Path(__file__).resolve().parent.parent / "cron" / "refresh_event_calendar.py").read_text(encoding="utf-8")
    assert "return 1 if failed else 0" in cron and "cross_check" in cron


def test_meetings_spanning_two_months_take_the_second_months_day():
    """The 2017-2019 history writes these 'Jan/Feb 31-1'; missing them dropped a decision a year."""
    html = ('<h5 class="x">Jan/Feb 31-1 Meeting - 2017</h5> <a href="/newsevents/pressreleases/monetary20170201a.htm">'
            '<h5 class="x">April/May 30-1 Meeting - 2019</h5>'
            '<h5 class="x">October 4 (unscheduled) - 2019</h5>')
    got = [r["date"] for r in ec.fomc_from_historical(html, 2017)]
    assert got[0] == "2017-02-01"
    later = html[html.index('<h5 class="x">April'):]
    assert [r["date"] for r in ec.fomc_from_historical(later, 2019)] == ["2019-05-01"]   # the call is not a decision


def test_first_prints_from_fred_api_in_one_request():
    import json as _json
    obs = [  # an observation already out when the window opens, a first print, its later revision, a new print
        {"realtime_start": "2026-07-10", "realtime_end": "9999-12-31", "date": "2026-08-01", "value": "320.1"},
        {"realtime_start": "2026-10-15", "realtime_end": "2026-11-12", "date": "2026-09-01", "value": "321.0"},
        {"realtime_start": "2026-11-13", "realtime_end": "9999-12-31", "date": "2026-09-01", "value": "321.2"},
        {"realtime_start": "2026-11-13", "realtime_end": "9999-12-31", "date": "2026-10-01", "value": "322.0"},
        {"realtime_start": "2026-11-20", "realtime_end": "9999-12-31", "date": "2026-11-01", "value": "."},
    ]
    urls = []

    def get(url):
        urls.append(url)
        return _json.dumps({"observations": obs})
    got = ec.first_prints_fred("CPIAUCSL", date(2026, 9, 8), date(2026, 12, 8), "k", get)
    assert [(r["date"], r["period"]) for r in got] == [("2026-10-15", "2026-09-01"), ("2026-11-13", "2026-10-01")]
    assert len(urls) == 1 and "realtime_start=2026-07-10" in urls[0] and "series_id=CPIAUCSL" in urls[0]


def test_an_official_calendar_is_trusted_only_if_it_is_this_events_first_prints():
    assert ec.schedule_trusted({"official": 12, "matched": 12, "only_alfred": []})          # CPI
    assert ec.schedule_trusted({"official": 13, "matched": 12, "only_alfred": []})          # PCE, one shutdown date
    assert not ec.schedule_trusted({"official": 13, "matched": 5, "only_alfred": []})       # GDP's later estimates
    assert not ec.schedule_trusted({"official": 26, "matched": 13, "only_alfred": []})      # durable goods
    assert not ec.schedule_trusted({"official": 12, "matched": 12, "only_alfred": ["2026-05-01"]})
    assert not ec.schedule_trusted({"official": 0, "matched": 0})
