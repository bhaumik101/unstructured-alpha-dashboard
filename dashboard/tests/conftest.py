"""
Shared fixtures for the Unstructured Alpha regression suite.

Run with:  pytest tests/  (from the dashboard/ directory)

These tests run fully offline-safe: pages that fetch live data (FRED, EIA,
yfinance) are expected to fall back to explicitly unavailable empty results
when network access is unavailable, and that fallback path itself is part
of what's under test — a page should never raise, even with zero network
access and zero API keys configured.

KNOWN BLIND SPOT — st.fragment bodies are NOT exercised by AppTest:
Confirmed empirically (not assumed) while wiring up live-price auto-refresh:
a real NameError inside an `@st.fragment(run_every=...)`-decorated function
(pages/5_Market_Overview.py's _render_live_index_quote, caused by a bad
import placement) did not surface during `at.run()` -- `at.exception` was
empty and none of the fragment's expected output appeared in `at.markdown`.
AppTest does not invoke fragment bodies at all; it only renders the parts of
the script that run unconditionally on a normal rerun. Every page test in
test_pages_render.py can pass cleanly while a fragment elsewhere on that same
page is silently broken. There is no test-suite-only fix for this (it is a
limitation of AppTest itself, not a gap in how these tests are written) --
any code living inside an st.fragment needs a live browser check before
trusting it, the same way it had to be caught here. Currently two fragments
exist in this codebase: Ticker Deep Dive's and Market Overview's live-price
auto-refresh. If you add another, verify it live; pytest passing is not
evidence it works.

KNOWN BLIND SPOT — the "remember me" cookie round-trip is NOT exercised by
AppTest, for the same underlying reason: streamlit-cookies-manager-v2's
CookieManager.ready() only becomes True after a real browser executes the
component's JS side and reports back. AppTest has no browser attached, so
cookies.ready() is always False there -- require_login()'s not-logged-in
path will reliably call st.stop() in tests without ever reaching the
remember-token check. tests/test_auth_and_multitenancy_unit.py unit-tests
issue_remember_token()/verify_remember_token()/revoke_remember_token()
directly (pure DB functions, no Streamlit involved), which is real
coverage -- but whether a cookie actually gets set in a browser, survives
a restart, and gets read back correctly has to be checked against a live,
deployed app in a real browser; this suite cannot confirm it.

KNOWN GAP — the "Run validated lead-time scan" button on Ticker Deep Dive
(insider activity / short interest) is NOT exercised end-to-end by any
test, for a different reason than the two blind spots above: it's not an
AppTest limitation, it's the classic "from module import name" footgun
this project has hit before. The page's own `from utils.fetchers import
fetch_insider_transactions_detail` re-resolves fresh on every AppTest
.run() (pages get fully re-executed, imports included), so mocking
utils.fetchers before a run WOULD reach the page-level call site -- but
utils/ticker_score.py imported the same function once, at first module
load, and keeps that original reference for the rest of the test session;
mocking utils.fetchers after that point does not reach it. Properly
testing the button's full handler therefore needs monkeypatching BOTH
utils.fetchers and utils.ticker_score's already-bound name, done with
real care -- not attempted yet. What IS tested directly and thoroughly:
every pure function the button's handler calls (lag_scan_with_validation,
pooled_lag_scan_across_sector, compute_signal_reliability_score, the
weekly-series adapters -- see tests/test_lead_time_research_unit.py).
What is NOT tested: that wiring those functions together behind a real
button click, with real fetcher data, doesn't raise. That needs either a
careful multi-module mock or a live check against a real ticker with
actual insider/short-interest history before trusting it in production.

KNOWN GAP — Ticker Deep Dive's Volume + RSI section (added 2026-06-22)
hits the SAME "from module import name" footgun as above, but even more
directly: utils/ticker_score.py's compute_full_ticker_score() (which
produces price_series, gating the entire price chart/stats/Volume/RSI
block behind `if not price_series.empty:`) keeps its own bound reference
to fetch_price from whenever it was first imported in the test session.
On top of that, this sandbox genuinely has no live network access at all
for yfinance (confirmed directly: every fetch attempt fails with a
blocked-outbound-proxy error, not a code bug) -- so price_series is
empty in EVERY AppTest run here, for EVERY ticker, regardless of any
monkeypatch. compute_rsi() itself is thoroughly unit-tested with
synthetic ground truth (tests/test_technical_indicators_unit.py); the
on-page rendering of real Volume/RSI charts has not been seen render
with real data in any environment yet and needs a live-browser check
before trusting it, the same as this page's price/index fragments.
"""

import os
import sys
import tempfile
from pathlib import Path

import pytest

# Make the dashboard root importable (tests/ is one level below it).
DASHBOARD_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DASHBOARD_ROOT))
os.chdir(DASHBOARD_ROOT)

# Every AppTest-driven test runs the WHOLE app (app.py), which now calls
# utils.db.init_db() and gates every page behind a login -- point that at a
# throwaway file-based SQLite DB for the test session rather than the real
# local ~/.unstructured_alpha/data/app.db a developer might have data in,
# and rather than an in-memory DB (whose per-connection-pool semantics are
# less predictable across AppTest's script-execution model than a real,
# if temporary, file). Must be set before any test imports utils.db, since
# that module resolves its connection string once at import time.
_TEST_DB_FD, _TEST_DB_PATH = tempfile.mkstemp(suffix=".db", prefix="ua_test_")
os.environ["UNSTRUCTURED_ALPHA_DATABASE_URL"] = f"sqlite:///{_TEST_DB_PATH}"

# Every routed page, exactly as registered in app.py's st.navigation() call.
# If this list and app.py drift apart, test_app_structure.py will fail loudly
# rather than silently testing the wrong set of pages.
ROUTED_PAGES = [
    "pages/home_page.py",
    "pages/74_Catalysts.py",
    "pages/75_Desk.py",
    "pages/76_Taxes.py",
    "pages/1_Signal_Dashboard.py",
    "pages/2_Today_Digest.py",
    "pages/3_Ticker_Deep_Dive.py",
    "pages/4_Power_Supercycle.py",
    "pages/5_Market_Overview.py",
    "pages/6_Stock_Screener.py",
    "pages/8_About.py",
    "pages/9_AI_Assistant.py",
    "pages/10_Watchlist.py",
    "pages/11_Model_Validation.py",
    "pages/14_Stock_Chart.py",
    "pages/27_Factor_Exposure.py",
    "pages/28_Export.py",
    "pages/29_Upgrade.py",
    "pages/30_Track_Record_Live.py",
    "pages/32_Profile.py",
    "pages/35_Share_Watchlist.py",
    "pages/35_Signal_Strategy.py",
    "pages/37_Legal.py",
    "pages/38_Admin.py",
    "pages/39_How_Signals_Work.py",
    "pages/40_Stock_Recommender.py",
    "pages/41_Alternative_Data.py",
    "pages/42_Sector_View.py",
    "pages/43_Events_Forecasts.py",
    "pages/44_Portfolio_Suite.py",
    "pages/45_Options_Flow.py",
    "pages/46_Thesis_Journal.py",
    "pages/47_Account_Setup.py",
    "pages/48_Data_Trust.py",
    "pages/49_Decision_Queue.py",
    "pages/50_Investor_Checkup.py",
    "pages/51_Signal_Research.py",
    "pages/60_Exposure_Report.py",
    "pages/61_What_Changed.py",
    "pages/62_Alerts.py",
    "pages/63_Methodology.py",
    "pages/64_Research.py",
    "pages/65_Pricing.py",
    "pages/66_Compare.py",
    "pages/67_Portfolios.py",
    "pages/68_Summary.py",
    "pages/69_Stock.py",
    "pages/70_Scenarios.py",
    "pages/71_Evidence.py",
    "pages/72_Track_Record.py",
    "pages/73_Validation.py",
]

# pages/2_Signal_Analysis.py and pages/7_Macro_Monitor.py used to be kept
# around as harmless "this page moved" redirect stubs (consolidated into
# Ticker Deep Dive and Market Overview respectively) because an earlier
# sandbox environment couldn't delete files. They were genuinely deleted
# once a real filesystem could do it -- RETIRED_STUB_PAGES and its test no
# longer apply and were removed along with the files.


def _is_local_host(host) -> bool:
    """Loopback / unix-socket destinations stay reachable during tests."""
    if not isinstance(host, str):
        return False
    return host in {"localhost", "127.0.0.1", "::1", "0.0.0.0", ""} or host.startswith("/")


@pytest.fixture(scope="session", autouse=True)
def _schema_exists():
    """Create the schema once, before any test runs.

    The temp file above is an EMPTY sqlite database. Nothing created tables in
    it -- they appeared only if some earlier test happened to drive app.py
    through AppTest, which calls utils.db.init_db() as a side effect. So whether
    a query worked depended on what ran before it in the same worker.

    Measured: tests/test_ticker_deep_dive_sections.py passes in the full suite
    and fails on its own with "no such table: score_snapshots" -- the page reads
    score history, and on its own nothing had built the table. Same
    order-dependence class as the sys.modules stubs in #171, one layer down.

    init_db() is idempotent (CREATE TABLE IF NOT EXISTS), so a test that also
    calls it is unaffected.
    """
    from utils.db import init_db
    init_db()


@pytest.fixture(autouse=True)
def _no_live_network(monkeypatch, request):
    """
    Make the suite hermetic: no test may reach the public internet.

    WHY THIS EXISTS. This conftest was written for a sandbox with genuinely no
    network, where every live fetch failed instantly and pages exercised their
    "data unavailable" fallback — which is the behaviour under test. On a machine
    that *does* have network (a laptop, a CI runner), those same fetches really
    dial out: yfinance walks a ticker universe at ~10s of connect timeout each and
    arXiv read-times-out at 25s, so pages/6_Stock_Screener.py blew the 120s AppTest
    timeout and the suite failed for reasons that had nothing to do with the code
    under test. Blocking the network restores the intended semantics — fail fast,
    take the fallback path — and makes the result identical everywhere.

    Two transports must be blocked, not one:
      * Python sockets — requests / urllib3 / feedparser / arXiv.
      * curl_cffi — yfinance >= 1.x drives libcurl through cffi and never touches
        Python's socket module, so a socket-only patch silently misses it (this is
        exactly the 'curl: (28) Connection timed out' seen in the failing run).

    getaddrinfo is blocked too: DNS itself can hang, so failing before resolution
    is what actually makes this fast rather than merely deterministic.

    Opt out for a genuinely network-dependent test with @pytest.mark.allow_network.
    """
    if request.node.get_closest_marker("allow_network"):
        return

    import socket

    _real_connect = socket.socket.connect
    _real_conn_ex = socket.socket.connect_ex
    _real_getaddr = socket.getaddrinfo

    def _blocked(*_a, **_k):
        raise OSError("Live network is disabled during tests (see conftest._no_live_network)")

    def _guard_connect(self, address, *a, **k):
        host = address[0] if isinstance(address, (tuple, list)) else address
        if _is_local_host(host):
            return _real_connect(self, address, *a, **k)
        _blocked()

    def _guard_connect_ex(self, address, *a, **k):
        host = address[0] if isinstance(address, (tuple, list)) else address
        if _is_local_host(host):
            return _real_conn_ex(self, address, *a, **k)
        return 111  # ECONNREFUSED

    def _guard_getaddrinfo(host, *a, **k):
        if _is_local_host(host):
            return _real_getaddr(host, *a, **k)
        raise socket.gaierror("DNS disabled during tests")

    monkeypatch.setattr(socket.socket, "connect", _guard_connect, raising=False)
    monkeypatch.setattr(socket.socket, "connect_ex", _guard_connect_ex, raising=False)
    monkeypatch.setattr(socket, "getaddrinfo", _guard_getaddrinfo, raising=False)
    monkeypatch.setattr(socket, "create_connection", _blocked, raising=False)

    # curl_cffi (yfinance). Patch the Session methods rather than the module-level
    # helpers, because yfinance holds a long-lived Session instance.
    try:
        from curl_cffi import requests as _curl_requests
    except Exception:
        _curl_requests = None
    if _curl_requests is not None:
        for _attr in ("request", "get", "post", "head"):
            if hasattr(_curl_requests.Session, _attr):
                monkeypatch.setattr(_curl_requests.Session, _attr, _blocked, raising=False)
        for _attr in ("request", "get", "post", "head"):
            if hasattr(_curl_requests, _attr):
                monkeypatch.setattr(_curl_requests, _attr, _blocked, raising=False)


@pytest.fixture
def app_test(monkeypatch):
    """
    Returns a factory that directly executes the requested page.

    Before the first .run(), this injects a fake Pro user directly into
    session_state. Authentication, free-tier gates, and anonymous behavior are
    tested separately; page behavior tests must be able to reach every paid
    workflow instead of stopping at an upgrade prompt.

    IMPORTANT: AppTest.switch_page() no longer changes the active script for
    this app's st.navigation setup in the installed Streamlit release. It
    silently leaves Home rendered, creating false passes and false failures.
    Page behavior is therefore tested by executing the page file directly;
    app.py routing and anonymous-session behavior have separate tests.

    Direct page execution has no navigation registry, so st.page_link and
    st.switch_page cannot resolve internal pages. Links are covered
    structurally in app.py; switch intents are recorded in session state so
    action tests can still verify the exact destination.
    """
    from streamlit.testing.v1 import AppTest
    import streamlit as st

    monkeypatch.setattr(st, "page_link", lambda *args, **kwargs: None)

    def _record_page_switch(page_path: str, *args, **kwargs) -> None:
        st.session_state["_test_switch_page"] = page_path

    monkeypatch.setattr(st, "switch_page", _record_page_switch)

    def _make(page_path: str = None, timeout: int = 120):
        target = DASHBOARD_ROOT / (page_path or "app.py")
        at = AppTest.from_file(str(target), default_timeout=timeout)
        at.session_state["user"] = {"id": 1, "email": "test@example.com"}
        at.session_state["_tier_1"] = "pro"
        at.session_state["_sync_done_1"] = True
        at.run()
        return at

    return _make


def query_param(app, key):
    """One URL query parameter from an AppTest, as the app itself reads it.

    AppTest.query_params held each value as a list up to Streamlit 1.64 and as
    a plain string from 1.65; st.query_params in the app is a string in both.
    """
    value = app.query_params[key]
    return value[-1] if isinstance(value, list) else value


@pytest.fixture(autouse=True)
def _fresh_page_reads():
    """utils/read_cache.py keeps page reads for minutes per process. A test that
    patches stock_library.latest must not be served what an earlier test cached."""
    from utils import read_cache
    read_cache.clear()
    yield
    read_cache.clear()
