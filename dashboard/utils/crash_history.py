# utils/crash_history.py
# Unstructured Alpha — every stock on record through the crash test's five crashes
#
# What the public /crash pages read. One row per stock, measured by
# cron/measure_crashes.py from daily closes with dividends, the same prices and
# the same days as the crash test (utils/crash_test.py), so a stock's page and
# the app never disagree.
#
# RULES
#   * Real prices only. A stock that wasn't trading when a crash began, or is
#     missing more than MAX_GAP days inside it, has no figure for that crash.
#   * "Fell" is from the S&P 500's peak to its low. The stock's own worst close in
#     that window, and the day it got back to its starting price, are separate.
#   * No Streamlit here: the SEO service imports this.

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Dict, Iterable, List, Mapping, Optional

# S&P 500 closing peak to closing trough. Keep in step with components/crash/crash-engine.js.
CRASHES = (
    ("y08", "2008", "Financial crisis", "2007-10-09", "2009-03-09"),
    ("y18", "2018", "Rate scare", "2018-09-20", "2018-12-24"),
    ("y20", "2020", "Covid", "2020-02-19", "2020-03-23"),
    ("y22", "2022", "Inflation", "2022-01-03", "2022-10-12"),
    ("y25", "2025", "Tariffs", "2025-02-19", "2025-04-08"),
)
MARKET = "SPY"
MAX_GAP = 5           # trading days a holding may be missing inside a crash (halts) before it doesn't count
PATH_POINTS = 40
STALE_DAYS = 28       # what fell doesn't change; whether it has got back does


def measure(close, market) -> Dict[str, dict]:
    """{crash: {"end", "low", "low_day", "back", "path"}} from two daily close Series starting before
    the first crash. end/low are the value of $1; back is an ISO date, or None if not back yet."""
    out: Dict[str, dict] = {}
    s = close.dropna().sort_index()
    m = market.dropna().sort_index()
    if s.empty or m.empty:
        return out
    for key, _y, _n, start, end in CRASHES:
        days = m.loc[start:end].index
        if len(days) < 2 or str(days[0])[:10] != start or str(days[-1])[:10] != end:
            continue
        w = s.reindex(days)
        first = w.iloc[0]
        if not (first == first and first > 0) or int(w.isna().sum()) > MAX_GAP:
            continue
        v = w.ffill() / first
        low_day = v.idxmin()
        after = s.loc[s.index > low_day]
        back = after[after >= first]
        n = len(v)
        k = min(n, PATH_POINTS)
        at = sorted({round(i * (n - 1) / (k - 1)) for i in range(k)} | {int(v.to_numpy().argmin())})
        out[key] = {"end": round(float(v.iloc[-1]), 4), "low": round(float(v.min()), 4), "low_day": str(low_day)[:10],
                    "back": str(back.index[0])[:10] if len(back) else None,
                    "path": [[i, round(float(v.iloc[i]), 3)] for i in at]}
    return out


# ── storage ─────────────────────────────────────────────────────────────────

def store(rows: Mapping[str, dict], measured_on: str, through: str) -> int:
    """Save {ticker: measure()}. An empty dict is kept too: measured, and in none of the crashes."""
    if not rows:
        return 0
    from sqlalchemy import delete

    from utils import db
    t = db.crash_history
    with db.engine.begin() as conn:
        conn.execute(delete(t).where(t.c.ticker.in_(list(rows))))
        conn.execute(t.insert(), [{"ticker": k, "measured_on": measured_on, "through": through,
                                   "data": json.dumps(v, separators=(",", ":"))} for k, v in rows.items()])
    return len(rows)


def measured() -> Dict[str, str]:
    """{ticker: the day it was last measured}. Raises when the database can't be read."""
    from sqlalchemy import select

    from utils import db
    t = db.crash_history
    with db.engine.begin() as conn:
        return {r[0]: r[1] for r in conn.execute(select(t.c.ticker, t.c.measured_on))}


def every() -> Dict[str, dict]:
    """{ticker: {"through", "crashes"}} for every stock with at least one crash; {} on any error."""
    from sqlalchemy import select

    from utils import db
    t = db.crash_history
    try:
        with db.engine.begin() as conn:
            rows = conn.execute(select(t.c.ticker, t.c.through, t.c.data)).all()
        return {r[0]: {"through": r[1], "crashes": d} for r in rows if (d := json.loads(r[2]))}
    except Exception:
        return {}


def plan(want: Iterable[str], last: Mapping[str, str], today: date) -> List[str]:
    """Never measured first, then the oldest; anything measured in the last STALE_DAYS is left alone."""
    cut = (today - timedelta(days=STALE_DAYS)).isoformat()
    todo = [t for t in dict.fromkeys(want) if last.get(t, "") < cut]
    return sorted(todo, key=lambda t: last.get(t, ""))


def median(xs: Iterable[float]) -> Optional[float]:
    xs = sorted(xs)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2
