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
  * Each stock is re-measured every four weeks (about a quarter of the universe a week), stalest first.
  * Each company's earnings days (its Item 2.02 8-Ks on EDGAR: the bundled history
    merged with this week's feed) are left out of every macro figure, and measured
    as their own catalyst. A company EDGAR cannot answer for keeps its bundled dates.

Runs as passes, each a fresh process with a memory guard on the pass plus its parents
(CATALYSTS_MAX_RSS_MB, 440, under Render's 512MB):
on 2026-12-08 it ran inside run_group's process and Render killed it at ~600 stocks.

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

BATCH = 20           # a batch's download is the memory peak (~120MB at 50 tickers, live)
MARKET_RETRY_WAITS = (30, 90, 0)   # seconds before each retry of the S&P 500 download
HEADROOM_MB = 90     # room a batch needs: one is started only if the container is this far under the guard
DEADLINE_MIN = 45     # the first run (2026-12-08) reached 584 stocks in 25 minutes, ~2.6s each
FRESH_DAYS = 27      # each stock every four weeks: 12 years of data barely move in a month, and a weekly
                     # pass re-downloaded every stock's prices and SEC filing list (~250MB a week)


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
                deadline: float, store_fn=store, clock=time.monotonic, earnings=None,
                over_memory=lambda: False, sleep=time.sleep) -> dict:
    """prices(tickers_tuple, start, end) -> {ticker: close Series}. earnings(ticker) -> that
    company's Item 2.02 filings (or a dict of them). Returns counts."""
    import numpy as np
    import pandas as pd

    from utils import catalysts as cat
    from utils import event_study as es
    from utils.funds import is_fund

    end = (today + timedelta(days=1)).isoformat()
    spy = None
    for wait in MARKET_RETRY_WAITS:         # Yahoo throttles back-to-back runs (live, 2026-12-09)
        spy = prices(("SPY",), cat.STUDY_START, end).get("SPY")
        if spy is not None and len(spy) >= 500:
            break
        sleep(wait)
    if spy is None or len(spy) < 500:
        return {"measured": 0, "skipped": len(tickers), "rows": 0, "error": "no market series"}
    spy = pd.Series(spy).astype(float)
    spy.index = pd.DatetimeIndex(spy.index).tz_localize(None) if getattr(spy.index, "tz", None) else pd.DatetimeIndex(spy.index)
    mret = spy.sort_index().pct_change().dropna()
    sets = es.event_sets({k: v for k, v in calendar.items() if k in keys}, mret.index)
    stats = {"measured": 0, "skipped": 0, "unranked": 0, "rows": 0, "catalysts": 0, "stopped": None,
             "unmeasured": []}
    for i in range(0, len(tickers), BATCH):
        if clock() > deadline:
            stats["stopped"] = "deadline"
            stats["skipped"] += len(tickers) - i
            break
        if over_memory():                # before every batch, the first too; the next pass, a fresh process, goes on
            stats["stopped"] = "memory"
            stats["skipped"] += len(tickers) - i
            break
        batch = tickers[i:i + BATCH]
        got = prices(tuple(batch), cat.STUDY_START, end) or {}
        rows: List[dict] = []
        for t in batch:
            s = got.get(t)
            if s is None or len(s) < 500:
                stats["skipped"] += 1
                stats["unmeasured"].append(t)
                continue
            s = pd.Series(s).astype(float)
            s.index = pd.DatetimeIndex(s.index).tz_localize(None) if getattr(s.index, "tz", None) else pd.DatetimeIndex(s.index)
            r = s.sort_index().pct_change(fill_method=None).reindex(mret.index)
            f = (earnings.get(t) if isinstance(earnings, dict) else earnings(t)) if earnings is not None else None
            inp = cat.earnings_inputs(f, s.index, is_fund(t)) if earnings is not None else (s.index.min(), None)
            if inp is None:                     # earnings dates too incomplete to clean its macro figures
                stats["unranked"] += 1
                stats["unmeasured"].append(t)
                continue
            first, w = inp
            got_r = cat.measure_ticker(r[r.index >= first], mret, sets, np.random.default_rng(seed(t)), keys=keys,
                                       earnings=w)
            if not got_r:
                stats["skipped"] += 1
                stats["unmeasured"].append(t)
                continue
            rows += rows_for(t, got_r, today.isoformat())
            stats["measured"] += 1
            stats["catalysts"] += sum(1 for k, v in got_r.items() if v["catalyst"])
        stats["rows"] += store_fn(rows)
        del got, rows
        try:
            from utils.memory import release_memory
            release_memory()            # hand the batch's heap back, or RSS only ratchets up
        except Exception:
            pass
        print(f"[catalysts] {min(i + BATCH, len(tickers))}/{len(tickers)} measured={stats['measured']} "
              f"skipped={stats['skipped']}", flush=True)
    return stats


def _rss_mb() -> float:
    from cron.score_universe import _rss_mb as rss
    return rss()


def _pid_rss_mb(pid: int) -> float:
    """Another process's current resident memory (Linux /proc), 0 if unknown."""
    import os
    try:
        with open(f"/proc/{pid}/statm") as fh:
            return int(fh.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1e6
    except Exception:
        return 0.0


def container_mb(own: float, parent: float) -> float:
    """What Render counts: this pass AND the run_group process waiting on it (which holds the
    earlier jobs' imports). The pass alone looked safe on 2026-12-08 while the two together crossed 512MB."""
    return own + parent


def _one_pass(args) -> dict:
    """Measure stalest-first until the memory guard or the deadline; store each batch as it goes."""
    from utils import catalysts as cat
    from utils import event_calendar as ec
    from utils.fetchers import fetch_prices_batch

    today = datetime.now(timezone.utc).date()
    keys = sorted((cat.load_summary().get("events") or {}).keys())
    if not keys:
        return {"error": "no catalyst_summary.json", "targets": 0, "measured": 0}
    skip = {x for x in args.skip.split(",") if x}
    tickers = [t for t in plan(universe(), _last_measured(), today) if t not in skip]
    if args.limit:
        tickers = tickers[:args.limit]
    print(f"[catalysts] pass: {len(tickers)} to measure, rss {_rss_mb():.0f}MB", flush=True)
    if not tickers:
        return {"targets": 0, "measured": 0}

    def prices(batch, start, end):
        try:
            return fetch_prices_batch(batch, start, end)
        finally:
            try:
                fetch_prices_batch.clear()      # a weekly run never reuses a batch
            except Exception:
                pass

    import os
    ppid = os.getppid()

    def parent_mb():        # the supervisor, and above it run_group, when they are this pass's parents
        return _pid_rss_mb(ppid) + _pid_rss_mb(int(open(f"/proc/{ppid}/stat").read().split()[3])) \
            if os.path.exists(f"/proc/{ppid}/stat") else 0.0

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
                        deadline=time.monotonic() + args.deadline_min * 60, earnings=earnings,
                        over_memory=lambda: container_mb(_rss_mb(), parent_mb()) > args.max_rss_mb - HEADROOM_MB)
    stats.update(targets=len(tickers), edgar_failed=len(fresh_fail), rss_mb=round(_rss_mb()),
                 container_mb=round(container_mb(_rss_mb(), parent_mb())))
    print(f"[catalysts] pass done {stats}", flush=True)
    return stats


def _run_pass_subprocess(argv: List[str], timeout_s: float) -> Optional[dict]:
    """One pass in a fresh interpreter (its memory goes back to the OS when it exits)."""
    import json
    import os
    import subprocess
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as fh:
        path = fh.name
    try:
        subprocess.run([sys.executable, "-m", "cron.measure_catalysts", *argv, "--status-file", path],
                       check=False, timeout=timeout_s, cwd=str(_here))
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception as exc:
        print(f"[catalysts] pass failed: {type(exc).__name__}: {str(exc)[:120]}", flush=True)
        return None
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def supervise(args, run_pass=_run_pass_subprocess, clock=time.monotonic) -> dict:
    """Passes in fresh processes until every stock is fresh, a pass makes no progress or dies, or time is up.

    Live on 2026-12-08 the job ran in run_group's process, after five other jobs, and
    Render killed it for memory at ~600 of 948 stocks; nothing after it in the group ran."""
    deadline = clock() + args.deadline_min * 60
    total = {"passes": 0, "measured": 0, "stop": "passes"}
    skip: set = set()
    for n in range(1, args.passes + 1):
        left = (deadline - clock()) / 60
        if left <= 1:
            total["stop"] = "deadline"
            break
        argv = ["--one-pass", "--deadline-min", str(max(1, int(left))), "--max-rss-mb", str(args.max_rss_mb)]
        if skip:        # stocks a pass could not measure (no prices, earnings filings too incomplete): once a run
            argv += ["--skip", ",".join(sorted(skip))]
        if args.limit:
            argv += ["--limit", str(args.limit)]
        st = run_pass(argv, max(60.0, left * 60))
        if st is None:
            total["stop"] = "pass_died"
            break
        total["passes"] = n
        total["measured"] += int(st.get("measured", 0))
        skip |= set(st.get("unmeasured", []))
        if int(st.get("targets", 0)) == 0:
            total["stop"] = "everything_fresh"
            break
        if int(st.get("measured", 0)) == 0:
            # The few stocks left can never be measured (too little history, incomplete filings): every
            # one was tried, prices came back, and that is a finished week, not an outage. Live on
            # 2026-12-29 a run with only 29 of those left was reported as a failure.
            tried = not st.get("error") and not st.get("stopped") and len(st.get("unmeasured", [])) >= int(st.get("targets", 0))
            total["stop"] = "only_unmeasurable" if tried and int(st.get("targets", 0)) <= 40 and st.get("unranked") else "no_progress"
            break
        if st.get("stopped") not in ("memory",):    # it finished its list, or hit the deadline
            total["stop"] = st.get("stopped") or "done"
            break
    print(f"[catalysts] supervisor {total}", flush=True)
    return total


def main(argv: Optional[List[str]] = None) -> int:
    import os
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--deadline-min", type=float, default=DEADLINE_MIN)
    ap.add_argument("--passes", type=int, default=12)
    ap.add_argument("--max-rss-mb", type=float, default=float(os.environ.get("CATALYSTS_MAX_RSS_MB", "440")))
    ap.add_argument("--one-pass", action="store_true")
    ap.add_argument("--status-file", default="")
    ap.add_argument("--skip", default="")
    args = ap.parse_args(argv if argv is not None else [])
    if args.one_pass:
        st = _one_pass(args)
        if args.status_file:
            import json
            with open(args.status_file, "w", encoding="utf-8") as fh:
                json.dump(st, fh)
        return 0
    total = supervise(args)
    return 0 if total["measured"] or total["stop"] in ("everything_fresh", "only_unmeasurable") else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
