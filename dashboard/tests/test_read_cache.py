"""The page-read memo: each uncached read is several Oregon -> us-east-1 round trips."""
import pathlib

from utils import read_cache

ROOT = pathlib.Path(__file__).resolve().parents[1]


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def setup_function(_):
    read_cache.clear()


def test_reads_once_within_ttl_and_again_after():
    calls, clock = [], Clock()
    load = lambda: calls.append(1) or [{"ticker": "AAPL"}]
    assert read_cache.remember("k", load, ttl=300, clock=clock) == [{"ticker": "AAPL"}]
    clock.t += 299
    read_cache.remember("k", load, ttl=300, clock=clock)
    assert len(calls) == 1
    clock.t += 2
    read_cache.remember("k", load, ttl=300, clock=clock)
    assert len(calls) == 2


def test_an_empty_or_failed_read_is_never_kept():
    # The readers return [] / 0 / None when the database is down. Keeping that
    # would hide the data for the whole TTL after one hiccup.
    answers = iter([[], 0, None, [{"ticker": "MSFT"}]])
    calls = []

    def load():
        calls.append(1)
        return next(answers)

    for _ in range(4):
        last = read_cache.remember("k", load)
    assert len(calls) == 4 and last == [{"ticker": "MSFT"}]
    read_cache.remember("k", load)
    assert len(calls) == 4


def test_callers_get_a_copy():
    read_cache.remember("k", lambda: [{"ticker": "AAPL", "exposures": {"rates": {"impact": 1}}}])
    got = read_cache.remember("k", lambda: None)
    got[0]["exposures"]["rates"]["impact"] = 99
    got.append("x")
    assert read_cache.remember("k", lambda: None) == [
        {"ticker": "AAPL", "exposures": {"rates": {"impact": 1}}}]


def test_keys_are_separate():
    read_cache.remember(("a", 1), lambda: [1])
    assert read_cache.remember(("a", 2), lambda: [2]) == [2]


def test_page_wrappers_go_through_the_memo(monkeypatch):
    from utils import report_cache, stock_library as lib
    n = {"latest": 0, "count": 0, "newest": 0}
    monkeypatch.setattr(lib, "latest", lambda limit=500: n.__setitem__("latest", n["latest"] + 1) or [{"t": limit}])
    monkeypatch.setattr(lib, "count", lambda: n.__setitem__("count", n["count"] + 1) or 941)
    monkeypatch.setattr(report_cache, "newest", lambda: n.__setitem__("newest", n["newest"] + 1) or {"status": "ok"})
    for _ in range(3):
        assert lib.latest_for_page(limit=7) == [{"t": 7}]
        assert lib.count_for_page() == 941
        assert report_cache.newest_for_page() == {"status": "ok"}
    assert n == {"latest": 1, "count": 1, "newest": 1}


def test_app_pages_use_the_cached_reads_and_crons_do_not():
    main = (ROOT / "pages/60_Exposure_Report.py").read_text()
    assert "lib.latest_for_page()" in main and "lib.count_for_page()" in main
    assert "report_cache.newest_for_page()" in main
    for page in ("pages/60_Exposure_Report.py", "pages/69_Stock.py", "pages/48_Data_Trust.py"):
        src = (ROOT / page).read_text()
        assert "lib.latest(" not in src and "lib.count(" not in src, page
    for cron in (ROOT / "cron").glob("*.py"):
        assert "_for_page(" not in cron.read_text(), cron.name


def test_websocket_frames_are_compressed():
    cfg = (ROOT / ".streamlit/config.toml").read_text()
    assert "\nenableWebsocketCompression = true" in cfg
