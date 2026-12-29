"""One company's exposure to the economic forces, and its stored history.

The same engine and the same method as a portfolio report: the stock is
measured as a one-holding portfolio at 100%, over three years of weekly
returns, with the stock market's own movement removed first. What this page
adds is the stock library -- every stock measured here is kept, one row per
data week, so a company's history builds up as it is viewed and the main page
can rank everything that has been measured.

Free, like the report. Reached from the report's "look at a single company"
buttons, from the nav, and by URL: /stock?t=XOM.
"""

from __future__ import annotations

import streamlit as st

from utils.css_files import css_link  # noqa: E402

st.set_page_config(page_title="Stock exposure — Unstructured Alpha", layout="wide")

from utils import report_charts as charts  # noqa: E402
from utils import report_ui as ui  # noqa: E402
from utils import stock_library as lib  # noqa: E402
from utils import stock_ui as sui  # noqa: E402
from utils.app_theme import product_page_header  # noqa: E402
from utils.header import render_header  # noqa: E402

render_header("Stock exposure")
st.markdown(css_link(ui.REPORT_CSS), unsafe_allow_html=True)
st.markdown(css_link(charts.CHART_CSS), unsafe_allow_html=True)
st.markdown(sui.STOCK_CSS, unsafe_allow_html=True)

try:
    from utils.instrumentation import record, record_once
except Exception:  # measurement must never break the page
    def record(*_a, **_k):
        return None

    def record_once(*_a, **_k):
        return None

NAMES = dict(ui.SINGLE_STOCKS)
# Handed over by the report's single-company buttons. Session state rather than
# switch_page(query_params=...), which requirements.txt's Streamlit floor lacks.
_handoff = st.session_state.pop("ua_stock_ticker", None)
if _handoff:
    st.query_params["t"] = _handoff

product_page_header(
    "Stock exposure",
    "How one company has moved with interest rates, inflation, the dollar, oil and credit "
    "spreads — measured the same way as a portfolio, with the uncertainty shown.",
    eyebrow="One company",
)


def _open(ticker: str, name: str = "") -> None:
    st.query_params["t"] = ticker
    if name:
        st.session_state[f"ua_stock_name_{ticker}"] = name
    st.rerun()


# ── choose a stock ──────────────────────────────────────────────────────────
query = st.text_input("Look up a company by name or ticker",
                      placeholder="Exxon · Apple · JPM · Caterpillar", key="usl_query")
if query and len(query.strip()) >= 2:
    from utils import symbol_search as sym

    results, source = sym.search_symbols(query, limit=6)
    if source == "offline":
        st.caption("The name lookup is unavailable right now; these are matches from a short "
                   "built-in list. Any ticker can still be typed directly.")
    stocks = [r for r in results if r.get("kind", "Stock") == "Stock"] or results
    if not stocks:
        typed = query.strip().upper()
        if ui._TICKER_RE.match(typed):
            if st.button(f"Measure {typed}", key="usl_typed", type="primary"):
                _open(typed)
        else:
            st.caption("Nothing matched. Try a shorter phrase, or the ticker itself.")
    for row in stocks:
        label_col, go_col = st.columns([5, 1])
        label_col.markdown(ui.search_result_html(row), unsafe_allow_html=True)
        if go_col.button("View", key=f"usl_view_{row['ticker']}", width="stretch"):
            record("stock_page_searched", ticker=row["ticker"])
            _open(row["ticker"], row.get("name", ""))

ticker = str(st.query_params.get("t", "") or "").strip().upper()

if not ticker:
    # The library at a glance: what its stocks moved with, Clear only.
    # One read serves both panels: latest() is newest-measured first, so its first
    # 24 rows are the "already measured" chips.
    _library = lib.latest_for_page(limit=5000)
    try:
        _land = sui.landscape_html(_library)
    except Exception:
        _land = ""
    # The whole library as a cloud you can turn (components/forces); tapping a stock opens it.
    try:
        from utils import forces_3d as _f3
        _cloud = _f3.cloud(_library)
        _got = _f3.scene(props=_cloud, key="usl_cloud", default=None) if _cloud else None
    except Exception:
        _got = None
    if _got and _got.get("n") != st.session_state.get("usl_cloud_n") and ui._TICKER_RE.match(str(_got.get("open") or "")):
        st.session_state["usl_cloud_n"] = _got["n"]
        record("stock_cloud_opened", ticker=_got["open"])
        _open(_got["open"], str(_got.get("name") or "")[:80])
    if _land:
        st.markdown(_land, unsafe_allow_html=True)
    st.markdown("## Common examples")
    st.caption("Examples, not suggestions.")
    for _row_start in range(0, len(ui.SINGLE_STOCKS), 4):
        for col, (t, company) in zip(st.columns(4), ui.SINGLE_STOCKS[_row_start:_row_start + 4]):
            if col.button(f"{t} · {company}", key=f"usl_pick_{t}", width="stretch"):
                _open(t, company)
    measured = _library[:24]
    if measured:
        st.markdown("## Already measured here")
        st.markdown(sui.library_chips_html(measured, limit=24), unsafe_allow_html=True)
    record_once("stock_page_landing")
    ui.render_report_footer()
    st.stop()

if not ui._TICKER_RE.match(ticker):
    st.error(f"“{ticker}” doesn't look like a ticker symbol.")
    ui.render_report_footer()
    st.stop()

name = st.session_state.get(f"ua_stock_name_{ticker}") or NAMES.get(ticker, "")
key = ((ticker, 100.0),)
with st.spinner(f"Measuring {ticker} against five economic forces…"):
    report = ui.get_report(key, ui.FREE_MAX_HOLDINGS)

if report.get("status") != "ok":
    st.markdown(ui.error_html(report), unsafe_allow_html=True)
    ui.render_report_footer()
    st.stop()

# File it. Never blocks the page: record() returns False rather than raising.
lib.record(report, name)
record_once("stock_page_viewed", dedupe_key=f"stock_page_viewed:{ticker}", ticker=ticker)

st.markdown(sui.stock_header_html(ticker, name, report), unsafe_allow_html=True)
# Its soonest measured catalyst, free (utils/catalysts; the ranked list is /catalysts).
try:
    from datetime import date as _date

    from utils import catalyst_ui as _cui
    from utils import catalysts as _cat
    _cat_rows, _ = _cat.for_ticker(ticker)
    _cat_line = _cui.stock_line_html(ticker, _cat_rows, _date.today())
    if _cat_line:
        st.markdown(_cui.CAT_CSS + _cat_line, unsafe_allow_html=True)
except Exception:
    pass
# The answer first, in plain English and dollars, with whether each reading
# held up on weeks it had never seen (utils/evidence.py) -- as on the report.
from utils import evidence as _ev  # noqa: E402
from utils import explain as _xp  # noqa: E402
try:
    _proof = _ev.evidence(report)
except Exception:
    _proof = {}
st.markdown(ui.plain_english_html(report, _proof, stock=ticker), unsafe_allow_html=True)
try:
    from utils import forces_3d as _f3
    _pillars = _f3.pillars(report, ticker)
    if _pillars:
        _f3.scene(props=_pillars, key=f"usl_forces_{ticker}", default=None)
except Exception:
    pass
st.markdown(f'<div class="uar"><p class="uar-lead">{sui.as_stock(ui.summary_text(report))}</p></div>', unsafe_allow_html=True)
st.markdown(sui.as_stock(ui.exposure_table_html(report)), unsafe_allow_html=True)
_proof_html = ui.proof_html(report, _proof, stock=ticker)
if _proof_html:
    st.markdown(_proof_html, unsafe_allow_html=True)
_extras = ui.extras_html(report, subject="stock")
if _extras:
    st.markdown(f"## {ticker} and more forces")
    st.markdown(_extras, unsafe_allow_html=True)

order = ui.ordered_keys(report)
_rolling = charts.rolling_charts_html(report, order)
if _rolling:
    st.markdown(f"## How {ticker}'s exposures have moved")
    st.markdown(sui.as_stock(_rolling), unsafe_allow_html=True)

st.markdown(f"## {ticker} on record")
_history = lib.history(ticker)
_table = sui.history_html(_history, order)
if _table:
    st.markdown(_table, unsafe_allow_html=True)
else:
    st.caption(f"This is the first week of {ticker} on record here. Each week it is viewed adds "
               "a row, so how its exposures shift can be followed over time.")

st.markdown(_xp.glossary_html(
    [_xp.FORCE_TERM[k] for k in order if k in _xp.FORCE_TERM]
    + ["market", "beta", "range90", "clear", "tentative", "indistinct", "smb", "hml", "risk", "diversification"]),
    unsafe_allow_html=True)

st.markdown("## Use it")
_port_col, _cmp_col, _stress_col, _ = st.columns([1.3, 1.3, 1.3, 0.7])
if _port_col.button("Build a portfolio around it", key="usl_to_report", type="primary",
                    width="stretch"):
    # Opens the report on this one stock with the holdings panel seeded from
    # it, which is where more holdings are added. A leftover draft from an
    # earlier visit would otherwise be what the panel shows.
    st.session_state.update(uar_holdings=[{"ticker": ticker, "weight_pct": 100}],
                            uar_name=name or ticker, uar_editing=False,
                            uar_draft=[{"ticker": ticker, "name": name, "weight_pct": 100.0}],
                            uar_mode="percent", uar_weights_touched=True)
    record("stock_page_to_report", ticker=ticker)
    st.switch_page("pages/60_Exposure_Report.py")
if _stress_col.button("Crash-test this stock", key="usl_to_crash", width="stretch"):
    from utils.desk_data import hand_over
    hand_over([{"ticker": ticker, "weight_pct": 100}])
    record("stock_page_to_crash", ticker=ticker)
    st.switch_page("pages/75_Desk.py")
if _cmp_col.button("Compare with a portfolio", key="usl_to_compare", width="stretch"):
    st.session_state.update(uar_holdings=[{"ticker": ticker, "weight_pct": 100}],
                            uar_name=name or ticker)
    record("stock_page_to_compare", ticker=ticker)
    st.switch_page("pages/66_Compare.py")

ui.render_report_footer()
