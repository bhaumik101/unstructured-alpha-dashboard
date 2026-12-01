"""The public pages' library copy is dropped once the weekly run has landed.

On 2026-12-01 the Tuesday run stored 941 stocks by 03:32 UTC while /proven,
/exposure and /exposure.csv kept serving 545 from a copy taken the day before:
the cache was 24 hours from whenever it was filled. It now also expires at a
fixed weekly boundary after the run, which costs no database query.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import seo.main as M

UTC = timezone.utc
TUE_0530 = datetime(2026, 12, 1, 5, 30, tzinfo=UTC)           # a Tuesday


def _fresh(stored_at: datetime, checked_at: datetime, ttl: float = M._LIB_TTL) -> bool:
    mono = 1_000_000.0
    return M._lib_fresh(mono - (checked_at - stored_at).total_seconds(), ttl, mono=mono, now=checked_at)


def test_the_boundary_is_tuesday_after_the_run():
    assert TUE_0530.weekday() == M.LIB_REFRESH_WEEKDAY
    assert M._last_refresh(TUE_0530) == TUE_0530
    assert M._last_refresh(TUE_0530 - timedelta(minutes=1)) == TUE_0530 - timedelta(days=7)
    assert M._last_refresh(TUE_0530 + timedelta(days=6, hours=23)) == TUE_0530
    assert (M.LIB_REFRESH_HOUR, M.LIB_REFRESH_MINUTE) >= (4, 30)       # 03:00 start + 75-min deadline + jobs


def test_a_copy_from_before_the_run_is_dropped_once_it_has_landed():
    monday = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
    assert _fresh(monday, TUE_0530 - timedelta(minutes=1))       # the run may still be going
    assert not _fresh(monday, TUE_0530 + timedelta(minutes=1))   # 19.5 hours old, but pre-run
    run_hour = datetime(2026, 12, 1, 3, 15, tzinfo=UTC)
    assert not _fresh(run_hour, datetime(2026, 12, 1, 6, 0, tzinfo=UTC))   # mid-run copy, too


def test_a_copy_from_after_the_run_lasts_its_full_day():
    after = TUE_0530 + timedelta(minutes=5)
    assert _fresh(after, after + timedelta(hours=23))
    assert not _fresh(after, after + timedelta(hours=24, seconds=1))      # the 24-hour ceiling stays


def test_short_lived_entries_keep_their_own_ttl():
    """/status reads with a 5-minute ttl; the weekly boundary only applies to day-long copies."""
    import inspect
    src = inspect.getsource(M._cached)
    assert "_lib_fresh(hit[0], ttl) if ttl >= _LIB_TTL" in src
    assert "_lib_fresh(hit[0], _EXPOSURE_TTL)" in inspect.getsource(M._exposure_stocks)


def test_the_boundary_follows_the_scheduled_run():
    """If grow-universe moves, this boundary must move with it."""
    from pathlib import Path
    yaml = (Path(__file__).resolve().parent.parent / "render.yaml").read_text(encoding="utf-8")
    block = yaml[yaml.index("name: unstructured-alpha-grow-universe"):]
    assert 'schedule: "0 3 * * 2"' in block[:block.index("startCommand")]
