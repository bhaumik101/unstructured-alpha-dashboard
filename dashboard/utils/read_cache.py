"""
In-process memo for database reads that every visitor shares.

WHY
    The web service runs in Render's Oregon region and the database (Neon) in
    us-east-1, about 70ms apart. A read through SQLAlchemy costs several round
    trips: the pool's pre-ping, BEGIN, the query, COMMIT. The main page's first
    visit made four such reads (stock_library.latest twice over, count,
    report_cache.newest) on the script thread before the builder could appear.
    Measured live 2026-12-10, that was a 1.5s gap between the header arriving and
    the page body arriving.

    These values are the same for every visitor and change at most a few times
    a week (the stock library is refreshed weekly), so they are read once per
    process per few minutes instead of once per page view.

RULES
    * Page reads only. Crons call the uncached functions: a cron that writes and
      then reads must see its own writes.
    * An empty or failed read is never kept. The underlying readers return []
      / 0 / None when the database is unavailable; keeping that would hide the
      data for the whole TTL after one hiccup. The next caller simply reads again.
    * Callers get a copy. A caller that edits a row must not change what the next
      visitor sees.
"""

from __future__ import annotations

import copy
import threading
import time
from typing import Any, Callable, Dict, Hashable, Tuple

TTL_SECONDS = 300

_lock = threading.Lock()
_memo: Dict[Hashable, Tuple[float, Any]] = {}


def remember(key: Hashable, load: Callable[[], Any], *, ttl: float = TTL_SECONDS,
             clock: Callable[[], float] = time.monotonic) -> Any:
    """load() at most once per ttl seconds for this key, keeping only non-empty results."""
    now = clock()
    with _lock:
        hit = _memo.get(key)
    if hit is not None and now - hit[0] < ttl:
        return copy.deepcopy(hit[1])
    value = load()
    if value:
        with _lock:
            _memo[key] = (now, value)
    return copy.deepcopy(value)


def clear() -> None:
    with _lock:
        _memo.clear()
