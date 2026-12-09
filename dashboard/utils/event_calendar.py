# utils/event_calendar.py
# Unstructured Alpha — the catalyst calendar: when each scheduled event happened
# and when it happens next, from official sources only
#
# Step 1 of the catalyst system (docs/CATALYSTS.md). Nothing here measures or
# ranks anything; it only establishes the dates, because an event study on the
# wrong dates measures noise. Every date carries its source.
#
# SOURCES, by kind of event
#   * Data releases (CPI, jobs, PCE, GDP, retail sales, PPI): past dates are
#     FIRST PRINTS read from ALFRED, the St. Louis Fed's real-time archive: the
#     first day a new period of the series appears. That is the release that
#     moves markets; revision-only days (e.g. CPI's February seasonal-factor
#     update) are not events. Upcoming dates come from FRED's release calendar
#     (needs FRED_API_KEY) and, for GDP and PCE, BEA's published schedule.
#   * FOMC decisions: the Federal Reserve's own calendar pages. The event day
#     is the statement date (an unscheduled meeting's announcement can fall the
#     day after, or on a Sunday); notation votes and cancelled meetings are not
#     decisions and are left out; unscheduled decisions are kept and flagged.
#   * EIA crude inventories: the Weekly Petroleum Status Report archive (one
#     dated report per week since 2011) and EIA's schedule of holiday shifts.
#
# RULES
#   * A date the sources do not give is not inferred. A gap stays a gap (a
#     government shutdown cancelled some 2025 releases; they are absent).
#   * Release times are kept only for the day an event belongs to; aligning a
#     date to a trading day is done against actual price dates in step 2.

from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from html import unescape
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

ALFRED_CSV = "https://alfred.stlouisfed.org/graph/alfredgraph.csv?id={ids}&vintage_date={dates}"
FRED_API = "https://api.stlouisfed.org/fred/{path}"
FED_CALENDAR = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
FED_HISTORICAL = "https://www.federalreserve.gov/monetarypolicy/fomchistorical{year}.htm"
EIA_ARCHIVE = "https://www.eia.gov/petroleum/supply/weekly/archive/"
EIA_SCHEDULE = "https://www.eia.gov/petroleum/supply/weekly/schedule.php"
BEA_SCHEDULE = "https://www.bea.gov/news/schedule"
USER_AGENT = "UnstructuredAlpha-Calendar/1.0"
MAX_VINTAGES = 12                 # ALFRED answers at most this many vintages per request
SNAPSHOT = Path(__file__).resolve().parent / "data" / "event_calendar.json.gz"
START = date(2015, 1, 1)


@dataclass(frozen=True)
class EventType:
    key: str
    label: str
    source: str                   # "alfred" | "fomc" | "eia"
    series_id: str = ""           # the series whose first print is the event (alfred)
    forces: Tuple[str, ...] = ()  # exposure.FACTORS keys it is expected to move (tested in step 2)
    per_year: Tuple[int, int] = (0, 99)   # plausible count in a full year, for checks
    weekday: Optional[int] = None         # the usual weekday (Mon=0), for checks
    publisher: str = ""


EVENT_TYPES: Tuple[EventType, ...] = (
    EventType("cpi", "Consumer prices (CPI)", "alfred", "CPIAUCSL", ("inflation", "rates"), (10, 13),
              publisher="Bureau of Labor Statistics"),
    EventType("jobs", "Jobs report", "alfred", "PAYEMS", ("rates", "dollar"), (10, 13), weekday=4,
              publisher="Bureau of Labor Statistics"),
    EventType("pce", "PCE inflation and spending", "alfred", "PCEPI", ("inflation", "rates"), (10, 13),
              publisher="Bureau of Economic Analysis"),
    EventType("gdp", "GDP (first estimate)", "alfred", "GDP", ("rates",), (3, 5),
              publisher="Bureau of Economic Analysis"),
    EventType("retail", "Retail sales", "alfred", "RSAFS", ("rates",), (10, 13), publisher="Census Bureau"),
    EventType("ppi", "Producer prices (PPI)", "alfred", "PPIFIS", ("inflation",), (10, 13),
              publisher="Bureau of Labor Statistics"),
    EventType("fomc", "Fed rate decision (FOMC)", "fomc", "", ("rates", "dollar"), (8, 11),
              publisher="Federal Reserve"),
    EventType("eia_crude", "EIA crude inventories", "eia", "", ("oil",), (50, 54), weekday=2,
              publisher="Energy Information Administration"),
    # Added 2026-12-07 as candidates for step 2's tests; shown only if they pass them.
    EventType("claims", "Jobless claims", "alfred", "ICSA", ("rates",), (50, 54), weekday=3,
              publisher="Department of Labor"),
    EventType("jolts", "Job openings (JOLTS)", "alfred", "JTSJOL", ("rates",), (10, 13),
              publisher="Bureau of Labor Statistics"),
    EventType("durables", "Durable goods orders", "alfred", "DGORDER", ("rates",), (10, 13),
              publisher="Census Bureau"),
    EventType("housing", "Housing starts", "alfred", "HOUST", ("rates",), (10, 13), publisher="Census Bureau"),
    EventType("indpro", "Industrial production", "alfred", "INDPRO", ("rates",), (10, 13),
              publisher="Federal Reserve"),
    EventType("newhome", "New-home sales", "alfred", "HSN1F", ("rates",), (10, 13), publisher="Census Bureau"),
    EventType("fomc_minutes", "Fed meeting minutes", "fomc_minutes", "", ("rates",), (7, 10),
              publisher="Federal Reserve"),
    EventType("opex", "Monthly options expiration", "rule", "", (), (8, 8), weekday=4,
              publisher="Options Clearing Corporation rule: third Friday"),
    EventType("quad_witching", "Quarterly options and futures expiration", "rule", "", (), (4, 4), weekday=4,
              publisher="Options Clearing Corporation rule: third Friday of Mar, Jun, Sep, Dec"),
)
BY_KEY = {e.key: e for e in EVENT_TYPES}

Getter = Callable[[str], str]


def http_get(url: str, *, timeout: float = 30.0, attempts: int = 4) -> str:
    """GET with retries on a server error or dropped connection. ALFRED, under load,
    answers an occasional 502 and even a 404 for a request that succeeds when
    repeated, so for ALFRED those are retried too; other client errors are raised."""
    import time

    import requests
    for i in range(attempts):
        try:
            r = requests.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
            retry_4xx = "alfred.stlouisfed.org" in url and r.status_code in (404, 429)
            if r.status_code < 500 and not retry_4xx:
                r.raise_for_status()
                return r.text
            err: Exception = requests.HTTPError(f"{r.status_code} from {url[:80]}")
        except (requests.ConnectionError, requests.Timeout) as exc:
            err = exc
        if i < attempts - 1:
            time.sleep(2 * 2 ** i)
    raise err


def _event(d: date, kind: str, source: str, **extra) -> dict:
    return {"date": d.isoformat(), "kind": kind, "source": source, **extra}


# ── data releases: first prints from ALFRED ────────────────────────────────

def last_observations(csv_text: str) -> List[Tuple[date, Optional[str]]]:
    """(vintage date, newest observation date in that vintage) per column of an ALFRED CSV."""
    import pandas as pd
    frame = pd.read_csv(io.StringIO(csv_text or ""))
    if frame.shape[1] < 2:
        return []
    frame = frame.set_index(frame.columns[0])
    out = []
    for col in frame.columns:
        stamp = str(col).rsplit("_", 1)[-1]
        v = date(int(stamp[:4]), int(stamp[4:6]), int(stamp[6:8]))
        s = pd.to_numeric(frame[col], errors="coerce").dropna()
        out.append((v, str(s.index[-1])[:10] if len(s) else None))
    return out


def _vintages(series_id: str, days: Sequence[date], get: Getter) -> List[Tuple[date, Optional[str]]]:
    out: List[Tuple[date, Optional[str]]] = []
    for i in range(0, len(days), MAX_VINTAGES):
        chunk = days[i:i + MAX_VINTAGES]
        out += last_observations(get(ALFRED_CSV.format(ids=",".join([series_id] * len(chunk)),
                                                       dates=",".join(d.isoformat() for d in chunk))))
    return out


def first_prints(series_id: str, start: date, end: date, get: Getter = http_get, step: int = 7) -> List[dict]:
    """Each day a NEW period of the series first appeared in ALFRED, between start and end.

    A coarse pass reads the vintage every `step` days; each interval in which
    the newest observation moved is re-read day by day, so two releases inside
    one interval (a catch-up after a shutdown) are still found separately.
    """
    grid = [start + timedelta(days=i) for i in range(0, (end - start).days + 1, step)]
    if grid[-1] != end:
        grid.append(end)
    coarse = _vintages(series_id, grid, get)
    events = []
    for (d0, last0), (d1, last1) in zip(coarse, coarse[1:]):
        if last1 == last0 or last1 is None:
            continue
        inner = [d0 + timedelta(days=k) for k in range(1, (d1 - d0).days + 1)]
        prev = last0
        for d, last in _vintages(series_id, inner, get):
            if last is not None and last != prev and (prev is None or last > prev):
                events.append(_event(d, "released", "ALFRED (St. Louis Fed)", period=last))
            if last is not None:
                prev = last
    return events


def first_prints_fred(series_id: str, start: date, end: date, api_key: str, get: Getter = http_get) -> List[dict]:
    """The same first prints from FRED's API in ONE small request (vs ~18 ALFRED CSVs, each
    the series' whole history: live on 2026-12-08 every ALFRED request from Render timed out).

    With a real-time window, FRED returns each observation's value for each vintage period;
    the earliest realtime_start of an observation is the day it first appeared. The window
    opens 60 days before `start`, so an observation already published then shows the
    window's first day and is not mistaken for a new print."""
    open_ = start - timedelta(days=60)
    q = (f"series/observations?series_id={series_id}&api_key={api_key}&file_type=json"
         f"&realtime_start={open_.isoformat()}&realtime_end=9999-12-31"
         f"&observation_start={(start - timedelta(days=500)).isoformat()}")
    rows = json.loads(get(FRED_API.format(path=q))).get("observations", [])
    first: Dict[str, str] = {}
    for r in rows:
        if r.get("value", ".") == ".":
            continue
        d = r["date"]
        if d not in first or r["realtime_start"] < first[d]:
            first[d] = r["realtime_start"]
    by_day: Dict[str, str] = {}
    for period, day in first.items():
        if day > open_.isoformat() and start.isoformat() <= day <= end.isoformat():
            by_day[day] = max(by_day.get(day, ""), period)       # a catch-up day can print two periods
    return [_event(date.fromisoformat(d), "released", "FRED/ALFRED (St. Louis Fed)", period=p)
            for d, p in sorted(by_day.items())]


# ── upcoming data releases: FRED's release calendar ───────────────────────

def fred_release_dates(series_id: str, api_key: str, get: Getter = http_get,
                       start: Optional[date] = None) -> List[dict]:
    """Official release dates (past and scheduled) of the release that publishes series_id."""
    rel = json.loads(get(FRED_API.format(path=f"series/release?series_id={series_id}&api_key={api_key}"
                                         "&file_type=json")))
    release_id = rel["releases"][0]["id"]
    q = (f"release/dates?release_id={release_id}&api_key={api_key}&file_type=json&sort_order=asc"
         f"&include_release_dates_with_no_data=true&limit=10000"
         + (f"&realtime_start={start.isoformat()}" if start else ""))
    rows = json.loads(get(FRED_API.format(path=q))).get("release_dates", [])
    return [{"date": r["date"], "release_id": release_id} for r in rows]


# ── FOMC decisions: the Federal Reserve's pages ────────────────────────────

_MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
     "november", "december"], 1)}
_STATEMENT = re.compile(r"monetary(\d{4})(\d{2})(\d{2})a\.htm")


def _last_day(year: int, month_text: str, days_text: str) -> date:
    """'January' + '27-28' -> Jan 28; 'Apr/May' + '30-1' -> May 1; 'April 30-May 1' handled by caller."""
    months = [m.strip().lower() for m in month_text.split("/")]
    month = _MONTHS[[k for k in _MONTHS if k.startswith(months[-1][:3])][0]]
    day = int(re.findall(r"\d+", days_text)[-1])
    return date(year, month, day)


def fomc_from_calendar(html: str) -> List[dict]:
    """Meetings on fomccalendars.htm (recent and coming years)."""
    out = []
    for block in re.split(r'<h4><a id="\d+">', html)[1:]:
        m = re.match(r"(\d{4}) FOMC Meetings", block)
        if not m:
            continue
        year = int(m.group(1))
        # One chunk per meeting row: from its month cell to the next row's.
        for row in block.split("fomc-meeting__month")[1:]:
            row = "fomc-meeting__month" + row
            mm = re.search(r'fomc-meeting__month[^>]*><strong>([^<]+)</strong>', row)
            dd = re.search(r'fomc-meeting__date[^>]*>([^<]+)<', row)
            if not mm or not dd:
                continue
            note = dd.group(1).lower()
            if "notation vote" in note or "cancelled" in note:
                continue
            meet = _last_day(year, unescape(mm.group(1)), note)
            st = _STATEMENT.search(row)
            day = date(int(st.group(1)), int(st.group(2)), int(st.group(3))) if st else meet
            if st and abs((day - meet).days) > 2:      # a statement link for something else
                day = meet
            out.append(_event(day, "released" if st else "scheduled", "Federal Reserve",
                              unscheduled="unscheduled" in note))
    return out


def fomc_from_historical(html: str, year: int) -> List[dict]:
    """Meetings on fomchistorical{year}.htm: headings like 'March 2 (unscheduled) Meeting - 2020'."""
    out = []
    parts = re.split(r'<h5[^>]*>', html)
    for part in parts[1:]:
        head, _, body = part.partition("</h5>")
        head = unescape(head).strip()
        # "March 14-15 Meeting", "Jan/Feb 31-1 Meeting", "April/May 30-1 Meeting",
        # "March 2 (unscheduled) Meeting". Sessions the Fed does not title a
        # meeting -- notation votes, and calls such as "October 4 (unscheduled)"
        # 2019 on the balance sheet, with no rate decision -- are not events.
        m = re.match(r"([A-Za-z]+(?:/[A-Za-z]+)?) (\d+)(?:-(?:([A-Za-z]+) )?(\d+))? ?(\([^)]*\))? ?Meeting", head)
        if not m:
            continue
        note = (m.group(5) or "").lower()
        if "cancelled" in note or "notation" in note:
            continue
        meet = _last_day(year, m.group(3) or m.group(1), m.group(4) or m.group(2))
        st = _STATEMENT.search(body)
        day = date(int(st.group(1)), int(st.group(2)), int(st.group(3))) if st else meet
        if abs((day - meet).days) > 2:
            day = meet
        out.append(_event(day, "released", "Federal Reserve", unscheduled="unscheduled" in note))
    return out


_RELEASED = re.compile(r"Released ([A-Z][a-z]+) (\d{1,2}), (\d{4})")


def fomc_minutes(html: str) -> List[dict]:
    """Minutes release dates ('Minutes ... (Released February 18, 2026)') on the Fed's
    calendar or historical pages. Released at 2pm New York time, so the day itself."""
    text = re.sub(r"\s+", " ", html or "")
    days = {date(int(y), _MONTHS[m.lower()], int(d)) for m, d, y in _RELEASED.findall(text) if m.lower() in _MONTHS}
    return [_event(d, "released", "Federal Reserve") for d in sorted(days)]


# ── options expiration: a published rule, not a release ───────────────────

def _good_friday(year: int) -> date:
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = (h + l_ - 7 * m + 114) % 31 + 1
    return date(year, month, day) - timedelta(days=2)


def _exchange_holiday(d: date) -> bool:
    """The two exchange holidays that can fall on a third Friday: Good Friday and Juneteenth (since 2022)."""
    return d == _good_friday(d.year) or (d.year >= 2022 and (d.month, d.day) == (6, 19))


def opex_dates(start: date, end: date, quarterly: bool) -> List[date]:
    """Third Fridays (quarterly: March, June, September, December only; monthly: the
    other eight), moved to the Thursday before when the exchange is closed."""
    out = []
    y, m = start.year, start.month
    while date(y, m, 1) <= end:
        if (m % 3 == 0) == quarterly:
            first = date(y, m, 1)
            d = first + timedelta(days=(4 - first.weekday()) % 7 + 14)
            if _exchange_holiday(d):
                d -= timedelta(days=1)
            if start <= d <= end:
                out.append(d)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def opex_events(start: date, end: date, today: date, quarterly: bool) -> List[dict]:
    src = "OCC expiration rule"
    return [_event(d, "released" if d < today else "scheduled", src) for d in opex_dates(start, end, quarterly)]


# ── EIA crude inventories ─────────────────────────────────────────────────

def eia_from_archive(html: str) -> List[dict]:
    days = sorted({date(int(y), int(m), int(d))
                   for y, m, d in re.findall(r"wpsr_(\d{4})_(\d{2})_(\d{2})", html)})
    return [_event(d, "released", "EIA report archive") for d in days]


def eia_exceptions(html: str) -> Dict[date, date]:
    """{the Wednesday a release would normally fall on: the date EIA moved it to}."""
    text = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html)))
    month = r"(January|February|March|April|May|June|July|August|September|October|November|December)"
    out = {}
    # Each row: "data for the week ending <date> | alternate release date <date> | <day> | <time> | <holiday>"
    for _wm, _wd, _wy, am, ad, ay in re.findall(rf"{month} (\d+), (\d{{4}}) {month} (\d+), (\d{{4}})", text):
        alt = date(int(ay), _MONTHS[am.lower()], int(ad))
        out[alt - timedelta(days=(alt.weekday() - 2) % 7)] = alt
    return out


def eia_upcoming(html: str, today: date, weeks: int = 9) -> List[dict]:
    """Wednesdays (EIA's standard release day) for the coming weeks, moved where EIA lists an exception."""
    moved = eia_exceptions(html)
    out, d = [], today + timedelta(days=(2 - today.weekday()) % 7)
    for _ in range(weeks):
        out.append(_event(moved.get(d, d), "scheduled", "EIA release schedule"))
        d += timedelta(days=7)
    return out


# ── the whole calendar ─────────────────────────────────────────────────────

def merge(*lists: Iterable[dict]) -> List[dict]:
    """One row per date; a released row wins over a scheduled one for the same day."""
    by: Dict[str, dict] = {}
    for rows in lists:
        for r in rows:
            cur = by.get(r["date"])
            if cur is None or (cur["kind"] == "scheduled" and r["kind"] == "released"):
                by[r["date"]] = r
    return [by[k] for k in sorted(by)]


def load_snapshot(path: Path = SNAPSHOT) -> Dict[str, List[dict]]:
    import gzip
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return json.load(fh).get("events", {})
    except Exception:
        return {}


def write_snapshot(events: Dict[str, List[dict]], path: Path = SNAPSHOT) -> None:
    import gzip
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump({"generated": datetime.now(timezone.utc).isoformat()[:19], "events": events}, fh,
                  sort_keys=True)


def _stored() -> Dict[str, List[dict]]:
    try:
        from sqlalchemy import select
        from utils import db
        t = db.event_dates
        with db.engine.begin() as conn:
            got = conn.execute(select(t.c.event_key, t.c.event_date, t.c.kind, t.c.source, t.c.period,
                                      t.c.unscheduled)).all()
    except Exception:
        return {}
    out: Dict[str, List[dict]] = {}
    for key, d, kind, source, period, unsch in got:
        row = {"date": d, "kind": kind, "source": source}
        if period:
            row["period"] = period
        if unsch:
            row["unscheduled"] = True
        out.setdefault(key, []).append(row)
    return out


def calendar(today: Optional[date] = None) -> Dict[str, List[dict]]:
    """Every event type's dates: the bundled history with the weekly refresh's rows merged over it.

    A scheduled date that has passed without a release is dropped, not
    promoted to "released": only a source that shows the release counts."""
    today = today or date.today()
    snap, stored = load_snapshot(), _stored()
    out = {}
    for e in EVENT_TYPES:
        rows = merge(snap.get(e.key, []), stored.get(e.key, []))
        out[e.key] = [r for r in rows if r["kind"] == "released" or date.fromisoformat(r["date"]) >= today]
    return out


def upcoming(events: Dict[str, List[dict]], today: date, days: int = 30) -> List[dict]:
    """Scheduled events in the next `days`, soonest first, each with its type."""
    end = today + timedelta(days=days)
    rows = [{"event": k, "label": BY_KEY[k].label, **r} for k, rs in events.items() for r in rs
            if r["kind"] == "scheduled" and today <= date.fromisoformat(r["date"]) <= end]
    return sorted(rows, key=lambda r: (r["date"], r["event"]))


def cross_check(ours: Iterable[dict], official: Iterable[dict], today: date, days: int = 365) -> dict:
    """ALFRED first prints against the official release calendar over the past `days`.

    Two independent sources for the same dates: every official release day in
    the window should be a first print, and the reverse. Returns the counts."""
    lo = (today - timedelta(days=days)).isoformat()
    hi = today.isoformat()
    a = {r["date"] for r in ours if r.get("kind", "released") == "released" and lo <= r["date"] < hi}
    b = {r["date"] for r in official if lo <= r["date"] < hi}
    return {"official": len(b), "matched": len(a & b), "only_alfred": sorted(a - b), "only_official": sorted(b - a)}


SCHEDULE_MATCH_MIN = 0.9


def schedule_trusted(agree: dict) -> bool:
    """Whether an official release calendar is THIS event's: over the past year, at least 90%
    of its dates were first prints, and none of our first prints is missing from it. Live on
    2026-12-09 FRED's GDP calendar matched 5 of 13 (it lists the second and third estimates
    too), durable goods 13 of 26, housing starts 11 of 21; CPI, jobs, PPI, claims 100%."""
    off = agree.get("official", 0)
    return bool(off) and agree.get("matched", 0) / off >= SCHEDULE_MATCH_MIN and not agree.get("only_alfred")


def check(events: Dict[str, List[dict]], today: date) -> List[str]:
    """Problems with a calendar, against each event type's own expectations. Empty = passes."""
    problems = []
    for e in EVENT_TYPES:
        rows = [r for r in events.get(e.key, []) if r["kind"] == "released"]
        if not rows:
            problems.append(f"{e.key}: no past dates")
            continue
        days = [date.fromisoformat(r["date"]) for r in rows]
        if any(d > today for d in days):
            problems.append(f"{e.key}: a 'released' date is in the future")
        if len(set(days)) != len(days):
            problems.append(f"{e.key}: duplicate dates")
        years = {}
        for d in days:
            years[d.year] = years.get(d.year, 0) + 1
        full = [y for y in years if START.year < y < today.year]
        for y in full:
            lo, hi = e.per_year
            if not lo <= years[y] <= hi and not (e.key in _SHUTDOWN_YEARS and y in _SHUTDOWN_YEARS[e.key]):
                problems.append(f"{e.key}: {years[y]} dates in {y}, expected {lo}-{hi}")
        if e.weekday is not None:
            share = sum(d.weekday() == e.weekday for d in days) / len(days)
            if share < 0.8:
                problems.append(f"{e.key}: only {share:.0%} on the usual weekday")
        if any(d.weekday() >= 5 for d in days) and e.key != "fomc":
            problems.append(f"{e.key}: a release on a weekend")
    return problems


# Releases the 2025 federal shutdown cancelled or delayed past the year, by event type.
# Filled from what ALFRED actually shows, never assumed.
_SHUTDOWN_YEARS: Dict[str, set] = {"housing": {2025}, "newhome": {2025}, "claims": {2025}}
