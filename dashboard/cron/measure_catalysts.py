"""Weekly: measure every stock's reaction to each scheduled event type (catalysts, step 3).

For each stock and fund in the library's universe (S&P 500, MidCap 400, funds):
daily returns since 2015, its move beyond the S&P 500, and on each event type's
days how much larger that move was than on ordinary days, with a placebo
p-value, a range, Holm across the event types and the calibrated rule
(utils/event_study, utils/catalysts.measure_ticker). One row per stock and
event type goes into catalyst_reactions, replacing last week's.

The event types measured are the research's family (utils/data/catalyst_summary.json),
so Holm corrects over exactly what the calibration did. Runs in the
"weekly-universe" group after the calendar refresh, so a release from the past
week is already in the calendar.

RULES
  * A stock without enough history is skipped and counted, never filled in.
  * Each stock's random draws are seeded by its ticker: a rerun reproduces the figures.
  * A run that measured nothing exits non-zero, so Render shows a provider outage.
  * Stocks measured in the last 6 days are left alone (a rerun the same week does nothing).
  * Each company's earnings days (its Item 2.02 8-Ks on EDGAR: the bundled history
    merged with this week's feed) are left out of every macro figure, and measured
    as their own catalyst. A company EDGAR cannot answer for keeps its bundled dates.

Run manually from dashboard/:  python -m cron.measure_catalysts --limit 20
"""

from __future__ import annotations

import argparse
import sys
import time
import zlib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

_here = Path(__file__).resolve().parent.parent
if str(_here) not in sys.path:
    sys.path.insert(0, str(_here))

BATCH = 50
DEADLINE_MIN = 45     # the first run (2026-12-08) reached 584 stocks in 25 minutes, ~2.6s each
FRESH_DAYS = 6


def universe() -> List[str]:
    from cron.measure_library import load_constituents, load_midcaps
    from utils.funds import load_funds
    return list(dict.fromkeys(t for t, _ in load_constituents() + load_midcaps() + load_funds()))


def seed(ticker: str) -> int:
    return zlib.crc32(ticker.upper().encode())


def rows_for(ticker: str, reactions: Dict[str, dict], measured_on: str) -> List[dict]:
    return [{"ticker": ticker.upper(), "event_key": k, "measured_on": measured_on,
             **{f: r[f] for f in ("ratio", "lo", "hi", "p", "n_events", "n_ordinary", "holm", "catalyst")}}
            for k, r in reactions.items()]


def _last_measured() -> Dict[str, str]:
    """{ticker: the date its stored rows were measured}."""
    from sqlalchemy import func, select
    from utils import db
    t = db.catalyst_reactions
    try:
        with db.engine.begin() as conn:
            return {r[0]: r[1] for r in conn.execute(select(t.c.ticker, func.max(t.c.measured_on)).group_by(t.c.ticker))}
    except Exception:
        return {}


def plan(universe_: List[str], last: Dict[str, str], today: date) -> List[str]:
    """Stalest first: never measured, then the oldest; anything measured in the last
    FRESH_DAYS left alone. A run that stops on its deadline is picked up where it
    stopped next week, instead of redoing the same head of the list."""
    cut = (today - timedelta(days=FRESH_DAYS)).isoformat()
    todo = [t for t in universe_ if last.get(t.upper(), "") < cut]
    return sorted(todo, key=lambda t: last.get(t.upper(), ""))     # stable: list order breaks ties


def store(rows: List[dict]) -> int:
    if not rows:
        return 0
    from sqlalchemy import delete
    from utils import db
    t = db.catalyst_reactions
    tickers = sorted({r["ticker"] for r in rows})
    with db.engine.begin() as conn:
        # Replace each stock's rows whole: an event type it no longer has enough days for disappears.
        conn.execute(delete(t).where(t.c.ticker.in_(tickers)))
        conn.execute(t.insert(), rows)
    return len(rows)


def measure_all(tickers: List[str], *, prices, calendar: dict, keys: List[str], today: date,
                deadline: float, store_fn=store, clock=time.monotonic, earnings=None) -> dict:
    """prices(tickers_tuple, start, end) -> {ticker: close Series}. earnings(ticker) -> that
    company's Item 2.02 filings (or a dict of them). Returns counts."""
    import numpy as np
    import pandas as pd

    from utils import catalysts as cat
    from utils import event_study as es
    from utils.funds import is_fund

    end = (today + timedelta(days=1)).isoformat()
    spy = prices(("SPY",), cat.STUDY_START, end).get("SPY")
    if spy is None or len(spy) < 500:
        return {"measured": 0, "skipped": len(tickers), "rows": 0, "error": "no market series"}
    spy = pd.Series(spy).astype(float)
    spy.index = pd.DatetimeIndex(spy.index).tz_localize(None) if getattr(spy.index, "tz", None) else pd.DatetimeIndex(spy.index)
    mret = spy.sort_index().pct_change().dropna()
    sets = es.event_sets({k: v for k, v in calendar.items() if k in keys}, mret.index)
    stats = {"measured": 0, "skipped": 0, "unranked": 0, "rows": 0, "catalysts": 0, "stopped": None}
    for i in range(0, len(tickers), BATCH):
        if clock() > deadline:
            stats["stopped"] = "deadline"
            stats["skipped"] += len(tickers) - i
            break
        batch = tickers[i:i + BATCH]
        got = prices(tuple(batch), cat.STUDY_START, end) or {}
        rows: List[dict] = []
        for t in batch:
            s = got.get(t)
            if s is None or len(s) < 500:
                stats["skipped"] += 1
                continue
            s = pd.Series(s).astype(float)
            s.index = pd.DatetimeIndex(s.index).tz_localize(None) if getattr(s.index, "tz", None) else pd.DatetimeIndex(s.index)
            r = s.sort_index().pct_change(fill_method=None).reindex(mret.index)
            f = (earnings.get(t) if isinstance(earnings, dict) else earnings(t)) if earnings is not None else None
            inp = cat.earnings_inputs(f, s.index, is_fund(t)) if earnings is not None else (s.index.min(), None)
            if inp is None:                     # earnings dates too incomplete to clean its macro figures
                stats["unranked"] += 1
                continue
            first, w = inp
            got_r = cat.measure_ticker(r[r.index >= first], mret, sets, np.random.default_rng(seed(t)), keys=keys,
                                       earnings=w)
            if not got_r:
                stats["skipped"] += 1
                continue
            rows += rows_for(t, got_r, today.isoformat())
            stats["measured"] += 1
            stats["catalysts"] += sum(1 for k, v in got_r.items() if v["catalyst"])
        stats["rows"] += store_fn(rows)
        print(f"[catalysts] {min(i + BATCH, len(tickers))}/{len(tickers)} measured={stats['measured']} "
              f"skipped={stats['skipped']}", flush=True)
    return stats


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--deadline-min", type=float, default=DEADLINE_MIN)
    args = ap.parse_args(argv if argv is not None else [])

    from utils import catalysts as cat
    from utils import event_calendar as ec
    from utils.fetchers import fetch_prices_batch

    today = datetime.now(timezone.utc).date()
    keys = sorted((cat.load_summary().get("events") or {}).keys())
    if not keys:
        print("[catalysts] no catalyst_summary.json: nothing to measure", file=sys.stderr, flush=True)
        return 1
    last = _last_measured()
    tickers = plan(universe(), last, today)
    done = [t for t in universe() if t.upper() in last and t not in tickers]
    if args.limit:
        tickers = tickers[:args.limit]
    print(f"[catalysts] {len(tickers)} to measure ({len(done)} already this week), event types {keys}", flush=True)
    if not tickers:
        return 0

    def prices(batch, start, end):
        try:
            return fetch_prices_batch(batch, start, end)
        finally:
            try:
                fetch_prices_batch.clear()      # a weekly run never reuses a batch; keep memory flat
            except Exception:
                pass

    from utils import earnings_dates as ed
    history = ed.load_snapshot()
    try:
        ciks = ed.cik_map()
    except Exception as exc:            # the bundled history still covers all but the newest quarter
        print(f"[catalysts] EDGAR ticker map: {type(exc).__name__}; using bundled earnings dates", flush=True)
        ciks = {}
    fresh_fail = []

    def earnings(t):
        rows = history.get(t, [])
        if t in ciks:
            try:
                rows = ed.merge(rows, ed.filings(ciks[t], older=False))
            except Exception:
                fresh_fail.append(t)
        return rows

    stats = measure_all(tickers, prices=prices, calendar=ec.calendar(today), keys=keys, today=today,
                        deadline=time.monotonic() + args.deadline_min * 60, earnings=earnings)
    stats["edgar_failed"] = len(fresh_fail)
    print(f"[catalysts] done {stats}", flush=True)
    return 0 if stats["measured"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
