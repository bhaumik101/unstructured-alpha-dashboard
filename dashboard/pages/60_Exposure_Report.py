"""Exposure report — the product's front door.

One journey: enter holdings (or open a sample) -> a plain-English report of
which economic forces the portfolio is exposed to, which holdings cause it, and
how sure we can be -> save it. No account is needed for the first report.

All numbers come from utils/exposure.py; all wording from utils/report_ui.py.
"""

from __future__ import annotations

import streamlit as st

from utils.css_files import css_link  # noqa: E402

st.set_page_config(page_title="Exposure report — Unstructured Alpha", layout="wide")

from utils import exposure as ex  # noqa: E402
from utils import holdings as hold  # noqa: E402
from utils import holdings_panel as panel  # noqa: E402
from utils import report_charts as charts  # noqa: E402
from utils import report_ui as ui  # noqa: E402
from utils.app_theme import product_page_header  # noqa: E402
from utils.header import render_header  # noqa: E402

render_header("Exposure report")
st.markdown(css_link(ui.REPORT_CSS), unsafe_allow_html=True)
st.markdown(css_link(charts.CHART_CSS), unsafe_allow_html=True)

try:
    from utils.instrumentation import record, record_once
except Exception:  # measurement must never break the page
    def record(*_a, **_k):
        return None

    def record_once(*_a, **_k):
        return None

record_once("exposure_report_viewed")

user = st.session_state.get("user")
try:
    from utils.billing import effective_is_pro
    is_pro = bool(effective_is_pro(user))
except Exception:
    is_pro = False
max_holdings = ui.PRO_MAX_HOLDINGS if is_pro else ui.FREE_MAX_HOLDINGS

# ── where the holdings come from ────────────────────────────────────────────
sample = str(st.query_params.get("sample", "") or "").lower()
if sample in ui.SAMPLE_KEYS and st.session_state.get("uar_loaded_sample") != sample:
    st.session_state["uar_loaded_sample"] = sample
    st.session_state["uar_holdings"] = ex.SAMPLE_PORTFOLIOS[ui.SAMPLE_KEYS[sample]]
    st.session_state["uar_name"] = f"Sample: {ui.SAMPLE_KEYS[sample]}"
    st.session_state["uar_editing"] = False
    record("exposure_sample_opened", sample=sample, source="link")

shared = str(st.query_params.get(ui.HOLDINGS_PARAM, "") or "")
if shared and st.session_state.get("uar_loaded_link") != shared:
    linked = ui.parse_holdings_param(shared)
    if linked:
        reopened = str(st.query_params.get("reopened", "") or "") == "1"
        st.session_state["uar_loaded_link"] = shared
        st.session_state["uar_holdings"] = linked
        st.session_state["uar_name"] = "Your portfolio" if reopened else "Shared portfolio"
        st.session_state["uar_editing"] = False
        st.session_state["uar_reopened"] = reopened
        record("exposure_reopened" if reopened else "exposure_link_opened", n=len(linked))

if user and "uar_holdings" not in st.session_state:
    try:
        from utils.portfolio_workspace import get_default_holdings
        saved = get_default_holdings(int(user["id"]))
    except Exception:
        saved = []
    if saved:
        st.session_state["uar_holdings"] = [
            {"ticker": r["ticker"], "weight_pct": r["weight_pct"]} for r in saved
        ]
        st.session_state["uar_name"] = "Your saved portfolio"

holdings = st.session_state.get("uar_holdings") or []
# Names the visitor's holdings carried (search results include them), so the
# report can print a full name beside every ticker (utils/holding_names.py).
from utils import holding_names as _hn  # noqa: E402
_hn.remember(holdings)
_hn.remember(st.session_state.get("uar_draft"))
editing = st.session_state.get("uar_editing", False) or not holdings

# The banner introduces the page; once a report is on screen the findings take
# its place (2026-11 redesign), under a compact workspace header further down.
if editing:
    product_page_header(
        "Exposure report",
        "See which economic forces a portfolio is exposed to, which holdings cause it, and how sure we can be.",
        eyebrow="Measure a portfolio",
    )

# ── dashboard: what a first visit sees before choosing a portfolio ──────────
# Only with nothing loaded. Someone changing their holdings gets the editor,
# not a dashboard. Every panel reads what is already stored (the stock library
# and the report cache), so opening the page never starts a measurement.
first_visit = not holdings
if first_visit:
    from utils import dashboard_ui as dash
    from utils import report_cache
    from utils import stock_library as lib

    st.markdown(css_link(dash.DASHBOARD_CSS), unsafe_allow_html=True)
    _stocks = lib.latest_for_page()
    _on_record = lib.count_for_page()
    _recent = report_cache.newest_for_page()
    _as_of = dash.latest_as_of(_stocks, _recent)
    _saved_n = None
    if user:
        try:
            from utils.portfolio_workspace import list_portfolios
            _saved_n = len(list_portfolios(int(user["id"])))
        except Exception:
            _saved_n = None
    st.markdown(dash.kpi_tiles_html([
        (f"{_on_record:,}", "Stocks on record", "Each kept week by week — open one", "/stock"),
        (str(len(ex.FACTORS)), "Economic forces", "Measured weekly over three years", "/methodology"),
        (ui.fmt_date(_as_of) if _as_of else "—", "Latest data week",
         "Prices from Yahoo Finance, series from FRED", ""),
        ((str(_saved_n), "Your saved portfolios", "See them all", "/portfolios") if _saved_n is not None
         else ("Free", "Your first report", "No account needed", "")),
    ]), unsafe_allow_html=True)
    # The dashboard row: the five forces themselves, from the newest stored
    # report -- real published series, or a plain note until one exists.
    _paths = charts.factor_paths_html(_recent, [f.key for f in ex.FACTORS]) if _recent else ""
    # There is no portfolio on this page yet.
    _paths = _paths.replace("not what this portfolio did", "not what any one holding did")
    # The forces' own paths now sit under the builder (2026-12-09): measuring a portfolio is
    # the page's one job, and on a laptop the builder was below the fold.

# ── onboarding / edit ───────────────────────────────────────────────────────
# One primary job on this page: measure a portfolio. The builder comes first,
# in the glass card; the samples are the quick way into it; everything the
# record already knows (most exposed stocks, the forces' paths, single
# companies) sits below in tabs, there to explore, not competing for the eye.
if editing:
    with st.container(key="uar_build"):
        st.markdown("## Measure a portfolio")
        st.caption(f"Add up to {max_holdings} U.S.-listed stocks, ETFs or mutual funds, each with at least "
                   "two years of price history. Nothing is saved unless you choose to save it.")
        method = st.radio(
            "How would you like to add holdings?",
            ("Search by name", "Upload a statement", "Paste a list"),
            horizontal=True, key="uar_method", label_visibility="collapsed",
        )
        text, upload = "", None

        if method == "Search by name":
            # The primary path. Typing a ticker assumes the visitor knows it; most
            # people know the fund's name, and a workplace-plan statement often
            # prints no symbol at all. The panel is the same one the report carries,
            # so the surface used to build a portfolio is the one used to change it.
            if panel.render_search(max_holdings):
                record("exposure_holding_added")
                st.rerun()
            record_once("exposure_symbol_searched")
            panel.render(max_holdings,
                         empty_hint="Search above and add holdings one at a time. Amounts can "
                                    "be percentages, dollar values or share counts.")

        elif method == "Upload a statement":
            # A workplace plan often offers nothing but a PDF, and "export
            # positions" is three menus deep at most brokers. What comes out of a
            # statement is a GUESS, so it lands in the same editable list as
            # everything else and is measured only after someone has looked at it.
            from utils import statement_import as si

            upload = st.file_uploader(
                "A PDF statement, or a CSV or text positions export. Most brokerage "
                "statements work. Nothing is uploaded anywhere else — the file is read "
                "here and discarded.",
                type=list(si.SUPPORTED),
                key="uar_file",
            )
            if upload is not None:
                signature = (upload.name, upload.size)
                if st.session_state.get("uar_upload_sig") != signature:
                    st.session_state["uar_upload_sig"] = signature
                    data = upload.getvalue()
                    if upload.name.lower().endswith(".csv"):
                        # The CSV reader understands brokerage exports column by
                        # column, which beats parsing them as loose text.
                        rows, rejected = ui.parse_holdings_csv(data)
                        found = ui.equalize([{"ticker": r["ticker"], "name": "",
                                              "weight_pct": 0.0} for r in rows]) if rows else []
                        if rows and any(r.get("weight_pct") for r in rows):
                            total = sum(float(r.get("weight_pct") or 0) for r in rows)
                            if total > 0:
                                found = [{"ticker": r["ticker"], "name": "",
                                          "weight_pct": round(100.0 * float(r.get("weight_pct") or 0) / total, 1)}
                                         for r in rows]
                        notes = rejected
                    else:
                        found, notes = si.read_statement(upload.name, data)
                    st.session_state["uar_draft"] = found[:max_holdings]
                    st.session_state["uar_upload_notes"] = notes
                    st.session_state["uar_weights_touched"] = False
                    st.session_state["uar_gen"] = st.session_state.get("uar_gen", 0) + 1
                    record("exposure_statement_imported", n=len(found),
                           kind=upload.name.rsplit(".", 1)[-1].lower())
                    st.rerun()

            for note in st.session_state.get("uar_upload_notes", []):
                st.caption(note)
            if st.session_state.get("uar_draft"):
                st.info("Check these before measuring. A statement is read, not understood — "
                        "remove anything that does not belong and correct any weight.")
            panel.render(max_holdings, empty_hint="Upload a statement or positions export above.",
                         show_mode=False)

        elif method == "Paste a list":
            text = st.text_area(
                "One holding per line: the ticker, then its weight in percent. Weights are optional; "
                "without them every holding counts equally.",
                value=ui.holdings_to_text(holdings),
                placeholder="VTI 40\nBND 30\nVXUS 20\nGLD 10",
                height=180,
                key="uar_text",
            )

        submit_col, cancel_col, _ = st.columns([1.3, 1, 3])
        with submit_col:
            submitted = st.button("Measure exposure", type="primary", key="uar_submit", width="stretch")
        with cancel_col:
            if holdings and st.button("Cancel", key="uar_cancel", width="stretch"):
                st.session_state["uar_editing"] = False
                st.rerun()

        if submitted:
            if method in ("Search by name", "Upload a statement"):
                _draft = st.session_state.get("uar_draft", [])
                _mode = st.session_state.get("uar_mode", "percent")
                _prices = hold.latest_closes([r["ticker"] for r in _draft]) if _mode == "shares" else {}
                rows = panel.draft_to_holdings(_draft, _mode, _prices)
                rejected = []
            else:
                rows, rejected = ui.parse_holdings_text(text)
            if rejected:
                st.warning("These lines weren't understood and were skipped: " + "; ".join(rejected[:8])
                           + (" …" if len(rejected) > 8 else ""))
            if not rows:
                # "for example VTI 60 and BND 40" is pasting advice, and it was shown
                # to someone standing in the search tab with nowhere to type it.
                st.error({
                    "Search by name": "Nothing has been added yet. Search for a holding above "
                                      "and press Add.",
                    "Upload a statement": "No holdings were read from that file. Try the search "
                                          "box, or paste the tickers.",
                }.get(method, "No holdings found. Add at least one ticker, for example "
                              "VTI 60 and BND 40."))
            else:
                st.session_state.update(uar_holdings=rows, uar_name="Your portfolio", uar_editing=False)
                record("exposure_holdings_entered", n=len(rows), source="csv" if upload is not None else "paste")
                st.rerun()

        st.markdown("### Start from a sample")
        sample_cols = st.columns(len(ui.SAMPLE_KEYS))
        for col, (key, name) in zip(sample_cols, ui.SAMPLE_KEYS.items()):
            with col:
                if st.button(name, key=f"uar_sample_{key}", width="stretch"):
                    st.session_state.update(
                        uar_holdings=ex.SAMPLE_PORTFOLIOS[name], uar_name=f"Sample: {name}",
                        uar_editing=False,
                    )
                    record("exposure_sample_opened", sample=key, source="button")
                    st.rerun()
                st.caption(" · ".join(f"{h['weight_pct']:g}% {h['ticker']}" for h in ex.SAMPLE_PORTFOLIOS[name]))

    if first_visit:
        with st.container(key="uar_forces"):
            st.markdown("### What the forces themselves did")
            st.markdown(_paths or dash.forces_empty_html(), unsafe_allow_html=True)
        # Relaunches the walkthrough (utils/tour.py runs in the served page).
        st.markdown('<p class="uar-tour-link"><a href="#tour" data-ua-tour-start>Take the one-minute tour</a></p>',
                    unsafe_allow_html=True)
        with st.container(key="uar_explore"):
            st.markdown("## Explore the record")
            _t_rank, _t_one = st.tabs(["Most exposed stocks", "Single companies"])
            with _t_rank:
                st.markdown("### Most exposed stocks on record")
                _factor = st.radio(
                    "Economic force", [f.key for f in ex.FACTORS],
                    format_func=lambda k: ui.FACTOR_BY_KEY[k].label,
                    horizontal=True, key="udb_factor", label_visibility="collapsed",
                )
                st.markdown(dash.ranked_panel_html(_factor, lib.ranked(_factor, n=4, stocks=_stocks),
                                                   _on_record), unsafe_allow_html=True)
            with _t_one:
                st.markdown("### Or look at a single company")
                st.caption("The same measurement, run on one name, on its own page with its history. "
                           "These are common examples, not suggestions.")
                for _row_start in range(0, len(ui.SINGLE_STOCKS), 4):
                    for col, (ticker, company) in zip(
                        st.columns(4), ui.SINGLE_STOCKS[_row_start:_row_start + 4]
                    ):
                        if col.button(f"{ticker} · {company}", key=f"uar_one_{ticker}", width="stretch"):
                            # One company has its own page now, with its stored history.
                            st.session_state["ua_stock_ticker"] = ticker
                            st.session_state[f"ua_stock_name_{ticker}"] = company
                            record("exposure_single_stock_opened", ticker=ticker)
                            st.switch_page("pages/69_Stock.py")
        record_once("dashboard_viewed", stocks_on_record=_on_record, forces_shown=bool(_paths))

    ui.render_report_footer()
    st.stop()

# ── the report ──────────────────────────────────────────────────────────────
key, cleaning_notes = ui.prepare_holdings(holdings, max_holdings)
name = st.session_state.get("uar_name") or "Your portfolio"

allowed = True
if st.session_state.get("uar_last_key") != key:
    try:
        from utils.ratelimit import guard
        allowed, _retry = guard("exposure_report")
    except Exception:
        allowed = True

if not allowed:
    report = {"status": "error", "message": "You've run a lot of reports in a short time. Please wait "
                                            "a few minutes and try again."}
else:
    # A skeleton of the report, not a spinner on an empty page. It is replaced
    # the moment the report arrives (instantly when it is cached).
    _skeleton = st.empty()
    _skeleton.markdown(ui.report_skeleton_html(
        "Measuring three years of weekly returns against five economic series. "
        "A new portfolio usually takes 10 to 20 seconds."), unsafe_allow_html=True)
    report = ui.get_report(key, max_holdings)
    _skeleton.empty()

if st.session_state.get("uar_last_key") != key:
    st.session_state["uar_last_key"] = key
    record("exposure_report_generated", status=report.get("status"), n=len(key),
           sample=st.session_state.get("uar_loaded_sample") or "", signed_in=bool(user))

# The report on screen is fully described by its ?h= parameter, so put it in the
# address bar. A refresh, a bookmark, the back button and the browser's own
# memory of the last portfolio (scripts/inject_boot_splash.py) all follow from
# this one line; without it a reload dropped the visitor back on an empty form.
# uar_loaded_link is set alongside it so the shared-link branch above does not
# then treat our own URL as somebody else's portfolio and rename it.
if report.get("status") == "ok":
    # The "we reopened your last one" line describes a specific portfolio, so it
    # is tied to that portfolio's key rather than to the URL string: the stored
    # link and the normalised key can spell the same holdings in a different
    # order, and comparing the text made the line vanish on a correct reopen.
    if st.session_state.get("uar_reopened"):
        st.session_state.setdefault("uar_reopened_key", key)
        if st.session_state["uar_reopened_key"] != key:
            st.session_state["uar_reopened"] = False
            st.session_state.pop("uar_reopened_key", None)

    _param = ui.holdings_param([{"ticker": t, "weight_pct": w} for t, w in key])
    if str(st.query_params.get(ui.HOLDINGS_PARAM, "") or "") != _param:
        st.session_state["uar_loaded_link"] = _param
        st.query_params[ui.HOLDINGS_PARAM] = _param
        for _stale in ("sample", "reopened"):
            if _stale in st.query_params:
                del st.query_params[_stale]

# Read, not popped. Streamlit reruns the script on its own several times during
# a normal load, and a one-shot pop meant the line was drawn on the first run
# and gone by the time anyone saw the page. It is a statement about the report
# on screen, so it lives as long as that report does.
if st.session_state.get("uar_reopened", False):
    st.markdown(ui.reopened_html(), unsafe_allow_html=True)
    record_once("exposure_reopened_shown")

# A fourth action made the three button columns narrow enough to wrap
# "Change holdings" onto two lines; the header column gives back the room.
head_col, edit_col, save_col, csv_col = st.columns([2.6, 1.45, 0.9, 1.15], vertical_alignment="center")
with head_col:
    st.markdown(ui.workspace_header_html(name, report), unsafe_allow_html=True)
with edit_col:
    if st.button("Change holdings", key="uar_edit", width="stretch", type="primary"):
        st.session_state["uar_editing"] = True
        st.rerun()
with save_col:
    save_clicked = st.button("Save", key="uar_save", width="stretch",
                             help="Save this portfolio to your account.",
                             disabled=report.get("status") != "ok")
with csv_col:
    # An adviser puts these figures next to their own; a web page does not go
    # into a client review. The evidence label travels with every row, because
    # a number lifted out of here without it is the misuse the report exists
    # to prevent.
    if report.get("status") == "ok" and is_pro:
        st.download_button(
            "Download CSV", data=ui.report_csv(report, name),
            file_name=ui.csv_filename(name, report.get("as_of")),
            mime="text/csv", key="uar_csv", width="stretch",
            on_click=lambda: record("exposure_csv_downloaded", n=len(key)),
        )
    elif report.get("status") == "ok":
        st.button("Download CSV", key="uar_csv_locked", width="stretch", disabled=True,
                  help="Investor Pro downloads the report's numbers as a spreadsheet.")

_rows_to_save = [{"ticker": t, "weight_pct": w} for t, w in key]

if save_clicked:
    if not user:
        record("exposure_save_needs_account")
        st.info("Create a free account or sign in (top right) to save this portfolio. "
                "Your holdings stay on this page while you do.")
    elif is_pro:
        # Pro names its portfolios, so saving asks what to call this one.
        st.session_state["uar_naming"] = True
    else:
        try:
            from utils.portfolio_workspace import replace_default_holdings
            replace_default_holdings(int(user["id"]), _rows_to_save)
            st.session_state["uar_name"] = "Your saved portfolio"
            record("exposure_portfolio_saved", n=len(key))
            st.success("Saved. This portfolio loads automatically when you sign in.")
        except Exception:
            st.error("Couldn't save right now. Your report is still here; please try again.")

# ── Pro: several portfolios, switched from here ─────────────────────────────
# An adviser looking at four client portfolios was retyping three of them every
# time. The table has always had a name column; only one row per user was ever
# written to it.
if user and is_pro and report.get("status") == "ok":
    from utils.billing import saved_portfolio_limit
    from utils.portfolio_workspace import (
        delete_portfolio, get_holdings, list_portfolios, save_named_portfolio,
    )

    _limit = saved_portfolio_limit(user)          # None for the Advisor pilot

    try:
        _saved = list_portfolios(int(user["id"]))
    except Exception:
        _saved = []

    if st.session_state.pop("uar_naming", False):
        st.session_state["uar_show_saved"] = True

    _cap_label = f"{len(_saved)} of {_limit}" if _limit else f"{len(_saved)} saved"
    with st.expander(f"Saved portfolios ({_cap_label})",
                     expanded=st.session_state.pop("uar_show_saved", False)):
        _name_col, _save_col = st.columns([3, 1])
        _new_name = _name_col.text_input(
            "Save the portfolio on screen as", value=name if name != "Your portfolio" else "",
            placeholder="Client — Smith IRA", key="uar_save_name",
        )
        if _save_col.button("Save", key="uar_save_named", width="stretch", type="primary"):
            try:
                saved_row = save_named_portfolio(int(user["id"]), _new_name, _rows_to_save,
                                                 limit=_limit)
                st.session_state["uar_name"] = saved_row["name"]
                record("exposure_portfolio_saved", n=len(key), named=True)
                st.success(f"Saved as “{saved_row['name']}”.")
                st.rerun()
            except ValueError as limit_reached:
                st.warning(str(limit_reached))
            except Exception:
                st.error("Couldn't save right now. Your report is still here; please try again.")

        if _saved:
            st.caption("Open one to measure it again with today's data.")
        for _row in _saved:
            _open_col, _del_col = st.columns([4, 1])
            if _open_col.button(f"Open “{_row['name']}”", key=f"uar_open_{_row['id']}",
                                width="stretch"):
                _holdings = get_holdings(int(user["id"]), int(_row["id"]))
                if not _holdings:
                    st.warning("That portfolio has no holdings saved in it.")
                else:
                    st.session_state.update(
                        uar_holdings=[{"ticker": h["ticker"], "weight_pct": h["weight_pct"]}
                                      for h in _holdings],
                        uar_name=_row["name"], uar_editing=False, uar_reopened=False,
                    )
                    st.session_state.pop("uar_reopened_key", None)
                    record("exposure_portfolio_opened")
                    st.rerun()
            if _del_col.button("Delete", key=f"uar_del_{_row['id']}", width="stretch"):
                delete_portfolio(int(user["id"]), int(_row["id"]))
                st.rerun()

if report.get("status") != "ok":
    st.markdown(ui.error_html(report), unsafe_allow_html=True)
    if report.get("retryable") and st.button("Try again", key="uar_retry"):
        st.rerun()
    ui.render_report_footer()
    st.stop()

# The answer in plain English, in dollars, before any number or chart.
from utils import evidence as _ev  # noqa: E402
try:                                       # the week-by-week proof; a failed check shows nothing
    _proof = _ev.evidence(report)
except Exception:
    _proof = {}
st.markdown(ui.plain_english_html(report, _proof), unsafe_allow_html=True)
st.markdown(ui.summary_tiles_html(report), unsafe_allow_html=True)
st.markdown(ui.takeaway_html(report), unsafe_allow_html=True)
# How each force's readings held up out of sample, from the published study
# (utils/track_record.py). Cached an hour; no study means no line.
_held = ui.held_up()
st.markdown(ui.exposure_table_html(report, _held), unsafe_allow_html=True)
# The proof: did each reading show up in its biggest weeks, and on weeks it never saw?
_proof_html = ui.proof_html(report, _proof)
if _proof_html:
    st.markdown(_proof_html, unsafe_allow_html=True)
# ── the week ahead (utils/week_ahead.py) ─────────────────────────────────────
# What is scheduled soon that has moved these holdings, or the forces they are
# exposed to, and by how much in the past. Free: the next 7 days. Investor Pro:
# four weeks, and the same every Sunday by email for each saved portfolio.
from utils import week_ahead as _wa  # noqa: E402
try:
    _wa_result = _wa.for_report(report, _wa.today_ny(), _wa.PRO_DAYS if is_pro else _wa.FREE_DAYS)
except Exception:
    _wa_result = None
if _wa_result is not None:
    st.markdown("## The week ahead" if not is_pro else "## The weeks ahead")
    st.markdown(css_link(_wa.WEEK_AHEAD_CSS), unsafe_allow_html=True)
    st.markdown(_wa.html(_wa_result, pro=is_pro), unsafe_allow_html=True)
    record_once("week_ahead_shown")
# Deeper checks, side by side on a wide screen: the inflation reading against
# the Cleveland Fed's model, and interest rates split by the NY Fed's model.
_icheck = ui.inflation_check_html(report)
_rsplit = ui.rates_split_html(report)
_checks = [h for h in (_rsplit, _icheck) if h]
if len(_checks) == 2:
    _c1, _c2 = st.columns(2, gap="small")
    _c1.markdown(_checks[0], unsafe_allow_html=True)
    _c2.markdown(_checks[1], unsafe_allow_html=True)
elif _checks:
    st.markdown(_checks[0], unsafe_allow_html=True)
_ff = ui.ff_check_html(report)        # the market adjustment against Fama-French
if _ff:
    st.markdown(_ff, unsafe_allow_html=True)
# The question that follows "what is it exposed to": what if those forces move?
# ── one glass action bar under the findings: stress-test, the weekly email,
# and the Pro note, side by side instead of three loose rows of open space ──
with st.container(key="uar_actions"):
    if st.button("Crash-test this portfolio", key="uar_to_crash", width="content",
                 help="Replay it through 2008, 2020 and three more real crashes."):
        from utils.desk_data import hand_over
        hand_over(holdings)
        record("crash_opened_from_report")
        st.switch_page("pages/75_Desk.py")

    # ── keeping up with this portfolio: account utilities, after the findings ───
    if user and report.get("status") == "ok":
        from utils.exposure_email import get_weekly_opt_in, set_weekly_opt_in
        _opt_key = f"uar_weekly_{user['id']}"
        if _opt_key not in st.session_state:
            st.session_state[_opt_key] = get_weekly_opt_in(int(user["id"]))
        _wants_weekly = st.checkbox(
            "Email me a weekly summary of what changed in this portfolio",
            value=st.session_state[_opt_key], key="uar_weekly_optin",
            help="Sundays. Most weeks nothing changes measurably, and the email says so.",
        )
        if _wants_weekly != st.session_state[_opt_key]:
            if set_weekly_opt_in(int(user["id"]), _wants_weekly):
                st.session_state[_opt_key] = _wants_weekly
                record("exposure_weekly_opt_in" if _wants_weekly else "exposure_weekly_opt_out")
                st.caption("Saved." if _wants_weekly else "Turned off.")
    elif report.get("status") == "ok":
        # Signed out: the weekly email was invisible, so the one reason to come
        # back was never offered to the people who could use it.
        st.caption("**Want to hear when this changes?** A free account saves this portfolio and emails "
                   "a weekly summary of what changed. Sign in at the top right.")
    if user and report.get("status") == "ok" and is_pro:
        # Investor Pro: an email when a holding's earnings date is confirmed
        # (utils/earnings_alerts.py, sent daily by the lifecycle job). Opt-in.
        from utils import earnings_alerts as _ea
        _ea_key = f"uar_earn_alert_{user['id']}"
        if _ea_key not in st.session_state:
            st.session_state[_ea_key] = _ea.get_opt_in(int(user["id"]))
        _wants_ea = st.checkbox(
            "Email me when a holding's earnings date is confirmed",
            value=st.session_state[_ea_key], key="uar_earn_alert_optin",
            help="For every saved portfolio. Once per company and date, with how much its earnings days have "
                 "moved it before. Not a forecast.",
        )
        if _wants_ea != st.session_state[_ea_key]:
            if _ea.set_opt_in(int(user["id"]), _wants_ea):
                st.session_state[_ea_key] = _wants_ea
                record("earnings_alert_opt_in" if _wants_ea else "earnings_alert_opt_out")
                st.caption("Saved." if _wants_ea else "Turned off.")
    if user and report.get("status") == "ok" and not is_pro:
        st.caption("Investor Pro: get an email when an exposure crosses a line you set, or when a holding's "
                   "earnings date is confirmed, and your holdings' earnings dates in your own calendar.")

# ── Investor Pro: the calendar feed (utils/calendar_feed.py) ────────────────
if user and is_pro and report.get("status") == "ok":
    with st.expander("Add your holdings' earnings dates to your calendar", expanded=False):
        try:
            from utils import calendar_feed as _cf
            _cal_token = _cf.get_or_create_token(int(user["id"]))
            _cal_url = f"https://www.unstructuredalpha.com/calendar/{_cal_token}.ics"
            st.caption("Subscribe once in Google Calendar (Other calendars → From URL), Apple Calendar "
                       "(File → New Calendar Subscription) or Outlook (Add calendar → From internet). It lists "
                       "the next 90 days: every saved portfolio's earnings dates, confirmed or estimated, and the "
                       "economic releases that have moved them, with past move sizes. Your calendar refreshes it "
                       "on its own. Not a forecast.")
            st.code(_cal_url, language=None)
            st.link_button("Open in Apple Calendar", "webcal://" + _cal_url.split("://", 1)[1])
            st.caption("This link is private to you. Anyone with it can see your holdings' tickers.")
            if st.button("Reset the link", key="uar_cal_reset",
                         help="Makes a new link; the old one stops working at once."):
                _cf.reset_token(int(user["id"]))
                record("calendar_feed_reset")
                st.rerun()
            record_once("calendar_feed_shown")
        except Exception:
            st.caption("The calendar link isn't available right now. Please try again shortly.")

# ── Investor Pro: exposure alerts (utils/exposure_alerts.py) ────────────────
# Checked by the weekly job after each week's measurement; an alert emails once
# when this portfolio's reading crosses the line, not every week it stays past.
if user and is_pro and report.get("status") == "ok":
    from utils import exposure_alerts as xa
    with st.expander("Exposure alerts", expanded=False):
        st.caption("Get an email when this portfolio's reading for a force crosses a line you set. "
                   "Checked weekly, after the new data. It fires once when the reading crosses, not "
                   "every week it stays past.")
        _alerts = xa.list_alerts(int(user["id"]))
        _readings = (report.get("portfolio") or {}).get("readings") or {}
        for _a in _alerts:
            _a_col, _x_col = st.columns([5, 1])
            _now = _readings.get(_a["factor"], {}).get("impact")
            _a_col.markdown(f"When **{xa.describe(_a)}**"
                            + (f" · now {ui.fmt_pct(_now)}" if _now is not None else ""))
            if _x_col.button("Remove", key=f"uar_alert_del_{_a['id']}"):
                xa.delete_alert(int(user["id"]), int(_a["id"]))
                record("exposure_alert_removed")
                st.rerun()
        if len(_alerts) < xa.MAX_ALERTS:
            _f_col, _d_col, _t_col, _b_col = st.columns([3, 2, 2, 1.4])
            _factor = _f_col.selectbox("Force", list(xa.FORCES), format_func=xa.FORCES.get,
                                       key="uar_alert_factor")
            _direction = _d_col.selectbox("When it", list(xa.DIRECTIONS), format_func=xa.DIRECTIONS.get,
                                          key="uar_alert_dir")
            _default = float(_readings.get(_factor, {}).get("impact") or 0.0)
            _threshold = _t_col.number_input("Threshold (%)", value=round(_default, 1), step=0.1,
                                             format="%.2f", key="uar_alert_thr")
            _b_col.write("")
            if _b_col.button("Add alert", key="uar_alert_add", width="stretch"):
                _ok, _msg = xa.add_alert(int(user["id"]), _factor, _direction, _threshold)
                if _ok:
                    record("exposure_alert_added", factor=_factor)
                    st.rerun()
                st.warning(_msg)


readings = report["portfolio"]["readings"]
detail_keys = ui.ordered_keys(report)

st.markdown("## Which holdings drive each exposure")
_flow = ui.flow_svg(report)
if _flow:
    st.markdown(_flow, unsafe_allow_html=True)
chosen = st.radio(
    "Choose an economic force",
    detail_keys,
    format_func=lambda k: readings[k]["label"],
    horizontal=True,
    key="uar_factor",
    label_visibility="collapsed",
)
st.markdown(ui.factor_detail_html(report, chosen, _held), unsafe_allow_html=True)
_bars = charts.contribution_bars_svg(report, chosen)
if _bars:
    st.markdown(f'<div class="uar"><div class="uac-panel">{_bars}</div></div>',
                unsafe_allow_html=True)
st.markdown(ui.holdings_matrix_html(report), unsafe_allow_html=True)

# Look-through: what each fund holds, from its SEC Form N-PORT filing, and the
# plain reason it carries an exposure here (utils/lookthrough.py).
from utils import lookthrough as _lt  # noqa: E402
_look = _lt.lookthrough_html(report)
if _look:
    st.markdown("## What your funds hold")
    st.markdown(_lt.LOOKTHROUGH_CSS + _look, unsafe_allow_html=True)
_map = ui.exposure_map_html(report)
if _map:
    with st.expander("See the exposures as a diagram"):
        st.markdown(_map, unsafe_allow_html=True)
        st.caption("Line weight follows the measured size; dashed lines are readings that could not "
                   "be told apart from zero. The table above gives the same figures.")

# How each exposure has moved, then what the forces themselves did. The
# product says it shows "how those exposures are changing"; this is where it
# does, as a picture with its uncertainty drawn in rather than a paragraph.
_rolling_html = charts.rolling_charts_html(report, detail_keys)
if _rolling_html:
    st.markdown("## How these exposures have moved")
    st.markdown(ui.window_note_html(report), unsafe_allow_html=True)
    st.markdown(_rolling_html, unsafe_allow_html=True)
_paths_html = charts.factor_paths_html(report, detail_keys)
if _paths_html:
    st.markdown("## What the forces themselves did")
    st.markdown(_paths_html, unsafe_allow_html=True)

# ── the holdings themselves, editable here ──────────────────────────────────
# Changing one holding used to mean leaving the report, finding the row in a
# form, and measuring again, so nobody did it — and "what if I take this one
# out" is the question people actually have once they have read the numbers.
st.markdown("## Your holdings")
if not st.session_state.get("uar_draft"):
    # The report may have arrived from a link, a sample or a saved portfolio,
    # none of which went through the panel. Seed it from what was measured.
    st.session_state["uar_draft"] = [
        {"ticker": t, "name": "", "weight_pct": round(w, 2)} for t, w in key
    ]
    st.session_state["uar_mode"] = "percent"
    st.session_state["uar_weights_touched"] = True

_added = panel.render_search(max_holdings, key_prefix="uar_live")
if _added:
    st.rerun()
panel.render(max_holdings, key_prefix="uar_live",
             empty_hint="Add a holding above to start building a portfolio.")

if panel.is_stale():
    st.info("These holdings no longer match the report above.")
    if st.button("Measure the new list", type="primary", key="uar_remeasure"):
        _draft = st.session_state.get("uar_draft", [])
        _mode = st.session_state.get("uar_live_mode", "percent")
        _prices = hold.latest_closes([r["ticker"] for r in _draft]) if _mode == "shares" else {}
        _rows = panel.draft_to_holdings(_draft, _mode, _prices)
        if not _rows:
            st.error("Nothing measurable in that list yet.")
        else:
            panel.clear_stale()
            st.session_state.update(uar_holdings=_rows, uar_name="Your portfolio",
                                    uar_editing=False)
            record("exposure_remeasured", n=len(_rows), mode=_mode)
            st.rerun()

# ── what a change would have done ──────────────────────────────────────────
# The honest form of "which stocks should I buy", which this product does not
# answer and never will: testing found no way to predict returns from this
# data. What it can do is measure, so this measures the same three years with
# the candidate in the portfolio and shows the difference.
st.markdown("## Try a holding against this portfolio")
st.caption("Pick anything and see what the past three years would have measured with it in. "
           "These are examples of things to try, not suggestions to hold them.")

_pick_col, _weight_col, _go_col = st.columns([3, 1.3, 1.2])
_candidate = _pick_col.text_input(
    "Ticker to try", value=st.session_state.get("uar_try_ticker", ""),
    placeholder="GLD · TLT · XLE · a ticker you are considering",
    key="uar_try_ticker", label_visibility="collapsed",
)
_try_weight = _weight_col.number_input(
    "Weight to try (%)", min_value=1.0, max_value=90.0, value=10.0, step=5.0,
    key="uar_try_weight", label_visibility="collapsed",
)
_try_clicked = _go_col.button("Measure it", key="uar_try_go", width="stretch")

_example_cols = st.columns(len(ui.CANDIDATE_EXAMPLES))
for _col, (_ticker, _what) in zip(_example_cols, ui.CANDIDATE_EXAMPLES):
    if _col.button(f"{_ticker} · {_what}", key=f"uar_try_{_ticker}", width="stretch"):
        st.session_state["uar_try_pending"] = _ticker
        st.rerun()

_pending = st.session_state.pop("uar_try_pending", None) or (
    _candidate.strip().upper() if _try_clicked else None)
if _pending:
    _blend = ui.blend_for_candidate(key, _pending, _try_weight)
    if _blend == key:
        st.warning(f"{_pending} is already this portfolio, so there is nothing to compare.")
    else:
        with st.spinner(f"Measuring the same three years with {_try_weight:g}% {_pending}…"):
            _after = ui.get_report(_blend, max_holdings)
        if _after.get("status") != "ok":
            st.error(f"Couldn't measure {_pending} alongside this portfolio. "
                     f"{_after.get('message', '')}")
        else:
            record("exposure_candidate_tried", ticker=_pending, weight=float(_try_weight))
            st.markdown(ui.candidate_delta_html(report, _after, _pending, _try_weight),
                        unsafe_allow_html=True)

st.markdown("## What changed")
st.markdown(ui.shifts_html(report), unsafe_allow_html=True)

# What drove the portfolio's returns, over a window the reader picks. The
# market is counted, and what no force explains is shown, never hidden.
from utils import attribution as attr  # noqa: E402
from utils import attribution_ui as attr_ui  # noqa: E402

if attr.available(report):
    st.markdown("## What drove returns")
    st.markdown(attr_ui.ATTRIBUTION_CSS, unsafe_allow_html=True)
    _win = st.radio("Window", attr.WINDOWS, index=1, horizontal=True, key="uar_attr_window",
                    format_func=lambda w: f"Last {w} weeks")
    _att = attr.attribute(report, int(_win))
    if _att:
        st.markdown(attr_ui.waterfall_html(_att), unsafe_allow_html=True)
else:
    st.markdown(ui.recent_moves_html(report), unsafe_allow_html=True)

st.markdown("## Economic growth")
st.markdown(ui.growth_html(report), unsafe_allow_html=True)

_extras = ui.extras_html(report)
if _extras:
    st.markdown("## More forces")
    st.markdown(_extras, unsafe_allow_html=True)

# Every term the report used, in one place: tap one for a plain definition.
from utils import explain as _xp  # noqa: E402
st.markdown(_xp.glossary_html(
    [_xp.FORCE_TERM[k] for k in ui.ordered_keys(report) if k in _xp.FORCE_TERM]
    + ["market", "beta", "range90", "clear", "tentative", "indistinct", "term_premium", "breakeven",
       "smb", "hml", "etf", "mutual_fund", "index_fund", "bonds", "interest_rate_risk", "diversification", "risk"]),
    unsafe_allow_html=True)
st.markdown(ui.notes_html(report, cleaning_notes), unsafe_allow_html=True)

with st.expander("Export or share this report", expanded=False):
    _report_col, _holdings_col = st.columns(2)
    with _report_col:
        st.caption("**The report's numbers** — one row per force, and per holding, "
                   "each with its evidence label.")
        if is_pro:
            st.download_button(
                "Download the report (CSV)", data=ui.report_csv(report, name),
                file_name=ui.csv_filename(name, report.get("as_of")),
                mime="text/csv", key="uar_csv_full", width="stretch",
                on_click=lambda: record("exposure_csv_downloaded", n=len(key), where="export"),
            )
        else:
            st.button("Download the report (CSV)", key="uar_csv_full_locked",
                      width="stretch", disabled=True,
                      help="Investor Pro downloads the report's numbers as a spreadsheet.")
    with _holdings_col:
        # Their own holdings are their own data, so this is not gated. Only the
        # measurement is the paid part.
        st.caption("**Just the holdings** — the list you typed, to keep or re-import.")
        st.download_button(
            "Download the holdings (CSV)",
            data=ui.holdings_csv(st.session_state.get("uar_draft") or
                                 [{"ticker": t, "weight_pct": w} for t, w in key],
                                 st.session_state.get("uar_live_mode", "percent")),
            file_name=ui.csv_filename(name + " holdings", report.get("as_of")),
            mime="text/csv", key="uar_csv_holdings", width="stretch",
            on_click=lambda: record("exposure_holdings_downloaded", n=len(key)),
        )
    # The one-page version is what goes into a review meeting; the full report
    # printed as eight pages of everything.
    if is_pro:
        if st.button("One-page client summary (print or PDF)", type="primary",
                     key="uar_to_summary", width="stretch"):
            record("client_summary_opened_from_report")
            st.switch_page("pages/68_Summary.py")
    else:
        st.button("One-page client summary (print or PDF)", key="uar_to_summary_locked",
                  width="stretch", disabled=True,
                  help="Investor Pro turns any report into one page to print or attach.")
    st.caption("A link to this exact portfolio. Anyone who opens it gets the same report, "
               "measured fresh, with no account.")
    st.code(ui.share_url([{"ticker": t, "weight_pct": w} for t, w in key]), language=None)

_cmp_col, _bench_col, _ = st.columns([1.4, 1.4, 1.2])
if _cmp_col.button("Compare this portfolio with another", key="uar_to_compare", width="stretch"):
    # Side A defaults to "the portfolio on the report", which is this one.
    st.session_state.pop("cmp_pending", None)
    record("compare_opened_from_report")
    st.switch_page("pages/66_Compare.py")
if _bench_col.button("Compare with a 60/40 benchmark", key="uar_to_benchmark", width="stretch"):
    # Opens straight into the comparison: this portfolio against the default
    # benchmark, measured the same way over the same weeks.
    st.session_state["cmp_pending"] = (
        [{"ticker": t, "weight_pct": w} for t, w in key], name,
        list(ex.BENCHMARK_PORTFOLIOS[ex.DEFAULT_BENCHMARK]), ex.DEFAULT_BENCHMARK)
    record("benchmark_compare_opened_from_report")
    st.switch_page("pages/66_Compare.py")

with st.expander("How to read this report"):
    st.markdown(ui.HOW_TO_READ)

ui.render_report_footer()
