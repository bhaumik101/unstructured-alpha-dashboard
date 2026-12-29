#!/usr/bin/env python3
# cron/measure_crashes.py
# Unstructured Alpha — every stock through five crashes, for the public /crash pages
#
# Daily, last in the "health" group. The first runs fill the ~950 stocks; after that it
# refreshes each about once a month, because the only thing that changes is whether a
# stock has got back to where it started.
#
# Stops on its deadline or memory guard and carries on the next day. Exits 1 when it had
# stocks to measure and stored none, so a price outage shows red.
#
# Run manually from dashboard/:   python -m cron.measure_crashes

from __future__ import annotations

import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, List

_here = Path(__file__).resolve().parent.parent
if str(_here) not in sys.path:
    sys.path.insert(0, str(_here))

from utils import crash_history as ch  # noqa: E402

BATCH = 25
DEADLINE_MIN = 12
MAX_RSS_MB = 380
START = "2007-10-01"
WAITS = (20, 60, 0)          # Yahoo throttles back-to-back jobs; the market series is asked for again


def targets() -> List[str]:
    from utils import stock_library
    from utils.funds import MARKET_TRACKERS
    return [ch.MARKET, *sorted(MARKET_TRACKERS), *(s["ticker"] for s in stock_library.latest(limit=5000))]


def closes(tickers: List[str], today: date) -> Dict[str, object]:
    """{ticker: daily closes with dividends}. Raises when the request itself fails."""
    import pandas as pd
    import yfinance as yf
    df = yf.download(tickers, start=START, end=(today + timedelta(days=1)).isoformat(), auto_adjust=True, progress=False,
                     group_by="column", threads=True, timeout=45)["Close"]
    if isinstance(df, pd.Series):
        df = df.to_frame(tickers[0])
    df.index = pd.DatetimeIndex(df.index).tz_localize(None).normalize()
    return {t: df[t].dropna() for t in df.columns}


def _rss() -> float:
    try:
        from cron.score_universe import _rss_mb
        return _rss_mb()
    except Exception:
        return 0.0


def run(want: List[str], last: Dict[str, str], today: date, *, fetch: Callable = closes, store: Callable = ch.store,
        rss: Callable[[], float] = _rss, clock: Callable[[], float] = time.monotonic, sleep: Callable = time.sleep) -> dict:
    todo = ch.plan(want, last, today)
    stats = {"todo": len(todo), "stored": 0, "in_a_crash": 0, "no_prices": 0, "stopped": ""}
    if not todo:
        return stats
    end, market = clock() + DEADLINE_MIN * 60, None
    for wait in WAITS:
        try:
            market = fetch([ch.MARKET], today).get(ch.MARKET)
        except Exception:
            market = None
        if market is not None and len(market) > 1000:
            break
        market = None
        sleep(wait)
    if market is None:
        return {**stats, "stopped": "no market prices"}
    for i in range(0, len(todo), BATCH):
        if clock() > end or rss() > MAX_RSS_MB:
            stats["stopped"] = "deadline" if clock() > end else "memory"
            break
        batch = todo[i:i + BATCH]
        try:
            got = fetch(batch, today)
        except Exception as exc:
            print(f"[crashes] a batch failed: {type(exc).__name__}", flush=True)
            continue
        # A stock with no prices stays unmeasured, so an outage is never stored as "wasn't trading".
        rows = {t: ch.measure(got[t], market) for t in batch if t in got and len(got[t])}
        stats["no_prices"] += len(batch) - len(rows)
        stats["stored"] += store(rows, today.isoformat(), str(market.index[-1])[:10])
        stats["in_a_crash"] += sum(1 for r in rows.values() if r)
        del got, rows
        from utils.memory import release_memory
        release_memory()
    return stats


def main() -> int:
    from utils.db import init_db
    init_db()
    today = datetime.now(timezone.utc).date()
    stats = run(targets(), ch.measured(), today)
    print(f"[crashes] {stats} rss={_rss():.0f}MB", flush=True)
    # A handful of tickers Yahoo has nothing for (renamed, delisted) is a finished run, not an outage.
    return 1 if stats["stopped"] == "no market prices" or (stats["todo"] > 40 and not stats["stored"]) else 0


if __name__ == "__main__":
    sys.exit(main())
