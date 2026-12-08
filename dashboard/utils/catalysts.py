# utils/catalysts.py
# Unstructured Alpha — catalysts, step 3: rank a stock's scheduled catalysts
#
# Search a stock, fund or sector and see the scheduled events that have
# measurably moved it beyond the market, ranked by how much, with the next date
# of each. Built on the calendar (utils/event_calendar, step 1) and the event
# study (utils/event_study, step 2); the design is docs/CATALYSTS.md and the
# evidence docs/RESEARCH_CATALYSTS.md.
#
# RULES
#   * Only event types the research validated (or marked provisional) are
#     ranked per stock, read from utils/data/catalyst_summary.json. A type that
#     could not be told from fake calendars is shown only as the market's own
#     reaction, never as a stock's catalyst.
#   * A stock's reaction is shown as a catalyst only if it clears the
#     calibrated rule (event_study.is_catalyst). Below it, the page says no
#     measurable reaction; it never shows a weaker figure as if it counted.
#   * Ranking is the measured ratio: validated types first, then provisional,
#     each by ratio. Nothing is assigned by hand.
#   * The next date is an official scheduled date from the calendar. A date
#     the sources have not published is shown as not yet published, never
#     inferred.
#   * How much, never which way. It is not a forecast.

from __future__ import annotations

import csv
import gzip
import json
from datetime import date
from functools import lru_cache
from pathlib import Path
from statistics import median
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd

from utils import event_study as es

DATA = Path(__file__).resolve().parent / "data"
SUMMARY = DATA / "catalyst_summary.json"
BUNDLE = DATA / "catalyst_reactions.json.gz"
SHOWN = ("validated", "provisional")
STUDY_START = "2015-01-01"        # the research window; the weekly job measures the same span
_CRON = Path(__file__).resolve().parent.parent / "cron"

LABELS = {
    "cpi": "Consumer prices (CPI)", "jobs": "Jobs report", "pce": "PCE inflation", "gdp": "GDP, first estimate",
    "retail": "Retail sales", "ppi": "Producer prices (PPI)", "fomc": "Fed rate decision", "eia_crude": "EIA crude inventories",
    "earnings": "Its own earnings report",
}
SHORT = {"cpi": "CPI", "jobs": "Jobs", "pce": "PCE", "gdp": "GDP", "retail": "Retail sales", "ppi": "PPI",
         "fomc": "Fed decision", "eia_crude": "EIA crude"}


def label(key: str) -> str:
    try:
        from utils.event_calendar import BY_KEY
        if key in BY_KEY and key not in LABELS:
            return BY_KEY[key].label
    except Exception:
        pass
    return LABELS.get(key, key)


# ── what the research allows ───────────────────────────────────────────────

@lru_cache(maxsize=1)
def load_summary(path: Path = SUMMARY) -> dict:
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return {}


def statuses(summary: dict) -> Dict[str, str]:
    return {k: v.get("status", "not_shown") for k, v in (summary.get("events") or {}).items()}


def shown_types(summary: dict) -> Dict[str, str]:
    """{event key: 'validated' | 'provisional'} for the types that may be ranked per stock."""
    return {k: s for k, s in statuses(summary).items() if s in SHOWN}


# ── measuring one stock (the weekly job and the research share this) ───────

EARNINGS = "earnings"


def earnings_inputs(filings: Optional[List[dict]], index: pd.DatetimeIndex, fund: bool):
    """What a stock's measurement needs from its earnings dates, or None to leave it unranked.

    Returns (first day to measure from, (reaction days, exclusion days) or None). A fund has
    no earnings: measured over the whole window. A company is measured from its first
    Item 2.02 filing under its current SEC registrant (a new holding company starts a new
    record), and only if its filings cover that span (earnings_dates.coverage_ok)."""
    from utils import earnings_dates as ed
    if fund:
        return index.min(), None
    if not filings:
        return None
    start = pd.Timestamp(ed.ny_time(filings[0]["accepted"]).date()) - pd.Timedelta(days=7)
    span = index[index >= start]
    if len(span) < 500 or not ed.coverage_ok(filings, span):
        return None
    return span.min(), (ed.days(filings, index), ed.exclusion(filings, index))


def measure_ticker(stock: pd.Series, market: pd.Series, sets: Dict[str, pd.DatetimeIndex],
                   rng: np.random.Generator, n_perm: int = es.N_PERM, n_boot: int = es.N_BOOT,
                   keys: Optional[Iterable[str]] = None,
                   earnings: Optional[Tuple[pd.DatetimeIndex, pd.DatetimeIndex]] = None) -> Dict[str, dict]:
    """Per event type: the reaction beyond the market, whether it survives Holm
    across the types measured, and whether it clears the calibrated rule.

    stock, market: daily returns. sets: es.event_sets(...) over the market's days.
    earnings: (reaction days, exclusion days) from utils/earnings_dates. The
    exclusion days are left out of every macro estimate and of the market fit;
    earnings get their own row, uncapped and outside the macro Holm family."""
    excl = earnings[1] if earnings else pd.DatetimeIndex([])
    # Fitted on days with no monthly release and no earnings: weekly reports (EIA on
    # Wednesdays, claims on Thursdays) would otherwise remove two weekdays from the fit.
    ordinary = sets["__ordinary_major__"].difference(excl)
    moves = es.beyond_market(stock, market, ordinary)
    if moves.empty:
        return {}
    macro = moves.copy()
    macro.loc[macro.index.intersection(excl)] = np.nan
    keys = [k for k in (keys or [k for k in sets if not k.startswith("__")])]
    rows = {k: es.reaction(macro, sets[k], es.baseline(sets, k), rng, n_perm, n_boot) for k in keys if k in sets}
    rows = {k: r for k, r in rows.items() if r}
    passed = es.holm({k: r.p for k, r in rows.items()}) if rows else {}
    out = {k: {**r.as_dict(), "holm": bool(passed[k]), "catalyst": es.is_catalyst(r, passed[k])}
           for k, r in rows.items()}
    if earnings is not None and len(earnings[0]):
        r = es.reaction(moves, earnings[0], ordinary, rng, n_perm, n_boot, cap_pct=None)
        if r:
            out[EARNINGS] = {**r.as_dict(), "holm": True, "catalyst": es.is_catalyst(r, True)}
    return out


# ── stored reactions ───────────────────────────────────────────────────────

def read_bundle(path: Optional[Path] = None) -> Tuple[Dict[str, Dict[str, dict]], Optional[str]]:
    try:
        with gzip.open(path or BUNDLE, "rt", encoding="utf-8") as fh:
            d = json.load(fh)
        return d.get("reactions", {}), d.get("measured_on")
    except Exception:
        return {}, None


def write_bundle(reactions: Dict[str, Dict[str, dict]], measured_on: str, path: Optional[Path] = None) -> None:
    with gzip.open(path or BUNDLE, "wt", encoding="utf-8") as fh:
        json.dump({"measured_on": measured_on, "window_start": STUDY_START, "reactions": reactions}, fh,
                  sort_keys=True, separators=(",", ":"))


_FIELDS = ("ratio", "lo", "hi", "p", "n_events", "n_ordinary", "holm", "catalyst")


def _stored(tickers: Optional[Iterable[str]] = None) -> Tuple[Dict[str, Dict[str, dict]], Optional[str]]:
    try:
        from sqlalchemy import select
        from utils import db
        t = db.catalyst_reactions
        q = select(t)
        if tickers is not None:
            q = q.where(t.c.ticker.in_([x.upper() for x in tickers]))
        with db.engine.begin() as conn:
            got = conn.execute(q).mappings().all()
    except Exception:
        return {}, None
    out: Dict[str, Dict[str, dict]] = {}
    newest = None
    for r in got:
        out.setdefault(r["ticker"], {})[r["event_key"]] = {**{f: r[f] for f in _FIELDS}, "measured_on": r["measured_on"]}
        newest = max(newest or "", r["measured_on"])
    return out, newest


def load_reactions(tickers: Optional[Iterable[str]] = None) -> Tuple[Dict[str, Dict[str, dict]], Optional[str]]:
    """({ticker: {event: reaction}}, the newest date measured).

    The weekly job's rows, over the bundled research measurement for any stock the
    job has not reached yet (its first run, on 2026-12-08, stopped on its deadline
    after 584 stocks, and the rest showed nothing). Every reaction carries its own
    measured_on, so a page can say which date a stock's figures come from."""
    stored, on = _stored(tickers)
    bundle, bon = read_bundle()
    if tickers is not None:
        want = {x.upper() for x in tickers}
        bundle = {t: v for t, v in bundle.items() if t in want}
    merged = {t: {k: {**r, "measured_on": r.get("measured_on") or bon} for k, r in v.items()}
              for t, v in bundle.items()}
    merged.update(stored)
    return merged, (on or bon)


def measured_on(reactions: Dict[str, dict]) -> Optional[str]:
    """The date one stock's figures were measured."""
    return max((r.get("measured_on") or "" for r in reactions.values()), default="") or None


# ── dates ──────────────────────────────────────────────────────────────────

def next_dates(calendar: Dict[str, List[dict]], today: date) -> Dict[str, Optional[str]]:
    """The soonest official scheduled date on or after today, per event type (None: not published)."""
    out: Dict[str, Optional[str]] = {}
    for k, rows in calendar.items():
        future = sorted(r["date"] for r in rows if r.get("kind") == "scheduled" and r["date"] >= today.isoformat())
        out[k] = future[0] if future else None
    return out


def nice_date(iso: Optional[str], today: Optional[date] = None) -> str:
    if not iso:
        return "Date not yet published"
    d = date.fromisoformat(iso)
    s = f"{d:%a} {d:%b} {d.day}"
    if today is not None:
        n = (d - today).days
        s += " · today" if n == 0 else " · tomorrow" if n == 1 else f" · in {n} days"
    return s


# ── ranking ────────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _earnings_history() -> Dict[str, List[dict]]:
    from utils import earnings_dates as ed
    return ed.load_snapshot()


def last_earnings(symbol: str) -> Optional[str]:
    """The New York date of the company's most recent Item 2.02 8-K on record."""
    from utils import earnings_dates as ed
    rows = _earnings_history().get(symbol.upper()) or []
    return ed.ny_time(rows[-1]["accepted"]).date().isoformat() if rows else None


def ranked(reactions: Dict[str, dict], summary: dict, nexts: Dict[str, Optional[str]],
           last: Optional[Dict[str, Optional[str]]] = None) -> List[dict]:
    """A stock's catalysts: shown types whose reaction clears the rule, validated
    first then provisional, each by measured ratio (largest first).
    last: {event: the latest past date}, shown where no future date is published."""
    shown = shown_types(summary)
    rows = []
    for k, status in shown.items():
        r = reactions.get(k)
        if not r or not r.get("catalyst"):
            continue
        rows.append({"event": k, "label": label(k), "status": status, "ratio": r["ratio"], "lo": r["lo"],
                     "hi": r["hi"], "p": r["p"], "n_events": r["n_events"], "next": nexts.get(k),
                     "last": (last or {}).get(k), "forces": moved_forces(summary, k)})
    rows.sort(key=lambda x: (x["status"] != "validated", -x["ratio"], -x["lo"]))
    return rows


def unmoved(reactions: Dict[str, dict], summary: dict) -> List[str]:
    """Shown types the stock was measured on but did not clear the rule for."""
    return [k for k in shown_types(summary) if k in reactions and not reactions[k].get("catalyst")]


def next_catalyst(rows: List[dict]) -> Optional[dict]:
    """The soonest-dated of a stock's ranked catalysts (the free line)."""
    dated = [r for r in rows if r.get("next")]
    return min(dated, key=lambda r: r["next"]) if dated else None


def moved_forces(summary: dict, key: str) -> List[dict]:
    """The core forces measured to move more on this event's days (Holm across event types)."""
    return list(((summary.get("events") or {}).get(key) or {}).get("forces") or [])


def market_rows(summary: dict, nexts: Dict[str, Optional[str]]) -> List[dict]:
    """Every event type: the S&P 500's own reaction, its status per stock, and its next date."""
    rows = []
    for k, e in (summary.get("events") or {}).items():
        m = e.get("market") or {}
        if not m:
            continue
        clear = m.get("lo", 0) > 1 and m.get("p", 1) <= es.ALPHA
        rows.append({"event": k, "label": label(k), "status": e.get("status", "not_shown"), "ratio": m["ratio"],
                     "lo": m["lo"], "hi": m["hi"], "p": m["p"], "n_events": m["n_events"], "clear": clear,
                     "next": nexts.get(k), "forces": moved_forces(summary, k)})
    rows.sort(key=lambda r: (r["next"] or "9999", -r["ratio"]))
    return rows


# ── sectors ────────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def universe() -> Dict[str, Tuple[str, str]]:
    """{ticker: (name, sector)} for the S&P 500 and MidCap 400; funds have sector 'Funds'."""
    out: Dict[str, Tuple[str, str]] = {}
    for f in ("sp500.csv", "sp400.csv"):
        try:
            with open(_CRON / f, newline="", encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    out.setdefault(r["ticker"].strip().upper(), (r["name"].strip(), (r.get("sector") or "").strip()))
        except OSError:
            pass
    try:
        from utils.funds import funds
        for t, (n, _) in funds().items():
            out.setdefault(t.upper(), (n, "Funds"))
    except Exception:
        pass
    return out


def sectors() -> List[str]:
    return sorted({s for _, s in universe().values() if s})


def sector_rollup(by_ticker: Dict[str, Dict[str, dict]], members: Iterable[str], summary: dict,
                  top: int = 6) -> List[dict]:
    """Per shown event type: how many of the sector's measured stocks it is a catalyst
    for, the median ratio among those, and the largest reactions."""
    members = [m for m in members if m in by_ticker]
    rows = []
    for k, status in shown_types(summary).items():
        measured = [m for m in members if k in by_ticker[m]]
        hits = sorted(((m, by_ticker[m][k]) for m in measured if by_ticker[m][k].get("catalyst")),
                      key=lambda x: -x[1]["ratio"])
        fake = ((summary.get("events") or {}).get(k) or {}).get("fake_rate")
        rows.append({"event": k, "label": label(k), "status": status, "measured": len(measured), "count": len(hits),
                     "chance": round(fake * len(measured), 1) if fake is not None else None,
                     "median": round(median(r["ratio"] for _, r in hits), 2) if hits else None,
                     "top": [{"ticker": m, "ratio": r["ratio"], "lo": r["lo"], "hi": r["hi"]} for m, r in hits[:top]]})
    rows.sort(key=lambda r: (r["status"] != "validated", -(r["count"] / max(1, r["measured"]))))
    return rows


def for_ticker(symbol: str, today: Optional[date] = None) -> Tuple[List[dict], Optional[str]]:
    """(ranked rows, measured on) for one stock, from stored rows and the live calendar."""
    from utils import event_calendar as ec
    today = today or date.today()
    got, on = load_reactions([symbol])
    reactions = got.get(symbol.upper())
    if not reactions:
        return [], on
    return ranked(reactions, load_summary(), next_dates(ec.calendar(today), today),
                  {EARNINGS: last_earnings(symbol)}), on


def peer_share(by_ticker: Dict[str, Dict[str, dict]], symbol: str, key: str = EARNINGS) -> Optional[Tuple[int, int]]:
    """(percent of other measured stocks whose reaction to `key` is smaller, how many were measured)."""
    mine = (by_ticker.get(symbol.upper()) or {}).get(key)
    others = [v[key]["ratio"] for t, v in by_ticker.items() if key in v and t != symbol.upper()]
    if not mine or len(others) < 20:
        return None
    return round(100 * sum(x < mine["ratio"] for x in others) / len(others)), len(others) + 1


def fmt_ratio(x: float) -> str:
    return f"{x:.2f}×"
