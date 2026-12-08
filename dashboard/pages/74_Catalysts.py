"""Catalysts: the scheduled events that have measurably moved a stock, fund or sector, ranked.

Step 3 of the catalyst system (docs/CATALYSTS.md). Reads the weekly job's
measurements (cron/measure_catalysts.py, or the bundled research run before its
first week), the research summary (utils/data/catalyst_summary.json) and the
official calendar. Free: the coming events and each stock's next catalyst. Pro:
the full ranked list and every sector's names.
"""

from __future__ import annotations

from datetime import date

import streamlit as st

st.set_page_config(page_title="Catalysts — Unstructured Alpha", layout="wide")

from utils import catalyst_ui as cui  # noqa: E402
from utils import catalysts as cat  # noqa: E402
from utils import event_calendar as ec  # noqa: E402
from utils import report_ui as ui  # noqa: E402
from utils.app_theme import product_page_header  # noqa: E402
from utils.header import render_header  # noqa: E402

render_header("Catalysts")
st.markdown(cui.CAT_CSS, unsafe_allow_html=True)

try:
    from utils.instrumentation import record_once
except Exception:  # pragma: no cover
    def record_once(*a, **k):
        return False

user = st.session_state.get("user")
try:
    from utils.billing import effective_is_pro
    pro = bool(effective_is_pro(user)) if user else False
except Exception:
    pro = False

product_page_header(
    "Catalysts",
    "Search a stock, fund or sector: the scheduled events that have moved it beyond the market, ranked by "
    "how much, with when each happens next. Measured on prices since 2015 and tested on fake calendars.",
    eyebrow="Scheduled events, measured",
    facts=("How much, never which way", "Earnings days kept out of every macro figure", "Not a forecast"),
)

today = date.today()
summary = cat.load_summary()


@st.cache_data(ttl=3600, show_spinner=False)
def _calendar(day: str) -> dict:
    return ec.calendar(date.fromisoformat(day))


@st.cache_data(ttl=3600, show_spinner=False)
def _reactions():
    return cat.load_reactions()


calendar = _calendar(today.isoformat())
nexts = cat.next_dates(calendar, today)
by_ticker, measured_on = _reactions()

st.markdown("## Coming up")
st.markdown(cui.upcoming_html(cat.market_rows(summary, nexts), today), unsafe_allow_html=True)

universe = cat.universe()
sectors = cat.sectors()
q = str(st.query_params.get("t", "") or "").strip()
left, right = st.columns([3, 2])
with left:
    typed = st.text_input("Stock, fund or sector", value=q, placeholder="e.g. JPM, TLT, Financials",
                          key="cat_q").strip()
with right:
    pick = st.selectbox("Or a sector", ["—"] + sectors, index=0, key="cat_sector")

target = pick if pick != "—" else typed
sector = next((s for s in sectors if s.lower() == target.lower()), None)

if sector:
    members = [t for t, (_, s) in universe.items() if s == sector]
    st.markdown(cui.sector_html(sector, cat.sector_rollup(by_ticker, members, summary), pro=pro),
                unsafe_allow_html=True)
    record_once("catalysts_sector_viewed", dedupe_key=f"catalysts_sector_viewed:{sector}", sector=sector)
elif target:
    sym = target.upper()
    if sym not in by_ticker and sym in universe:
        st.info(f"{sym} is left unranked: its results filings on SEC EDGAR do not cover its price history "
                "(a foreign issuer, a company that announces results another way, or too short a record), so its "
                "earnings days could not be kept out of the other figures. Nothing is shown rather than a "
                "figure that might be an earnings move in disguise.")
    elif sym not in by_ticker:
        st.info(f"{sym} isn't in the measured set yet. Catalysts are measured weekly for the S&P 500, the "
                "MidCap 400 and the funds on record.")
    else:
        name = universe.get(sym, ("", ""))[0]
        rows = cat.ranked(by_ticker[sym], summary, nexts, {cat.EARNINGS: cat.last_earnings(sym)})
        st.markdown(cui.stock_html(sym, name, rows, cat.unmoved(by_ticker[sym], summary), pro=pro,
                                   measured_on=cat.measured_on(by_ticker[sym]), today=today, peers=cat.peer_share(by_ticker, sym)),
                    unsafe_allow_html=True)
        record_once("catalysts_stock_viewed", dedupe_key=f"catalysts_stock_viewed:{sym}", ticker=sym, ranked=len(rows))
        if not pro and len(rows) > 1:
            if st.button("See Investor Pro", key="cat_upgrade"):
                st.switch_page("pages/29_Upgrade.py")
else:
    record_once("catalysts_landing")

st.markdown(
    '<div class="ct-foot">A figure is how much larger a stock\'s move beyond the S&amp;P 500 has been on that event\'s '
    'days than on ordinary days (1.00× = no different), with a 90% range from resampling. An event type is ranked '
    'per stock only if, across the whole universe, its reactions could be told apart from fake calendars and held '
    'up on later years; a stock\'s reaction must also clear a bar set on those fake calendars. Dates are official '
    'schedules; a date not yet published is not guessed. The full method and every result, including the event '
    'types that failed, are on <a href="/research" target="_self">the research record</a>. It describes the past; '
    'it is not a forecast or a recommendation.</div>',
    unsafe_allow_html=True)
ui.render_report_footer()
