"""Data trust: where every number comes from, how current it is, and what
happens when a source fails.

Rewritten on 2026-12-04 for the exposure product; it used to describe the
retired signal product (signal counts, provider circuits, Google Trends).
Inputs are read from utils/exposure.py, so the list cannot drift from what is
measured (utils/data_trust.py).
"""

from __future__ import annotations

import streamlit as st

st.set_page_config(page_title="Data trust — Unstructured Alpha", layout="wide")

from utils import data_trust as dt  # noqa: E402
from utils import record_pages as rp  # noqa: E402
from utils import report_ui as ui  # noqa: E402
from utils.app_theme import product_page_header  # noqa: E402
from utils.header import render_header  # noqa: E402

render_header("Data trust")
st.markdown(rp.RECORD_CSS, unsafe_allow_html=True)
st.markdown(dt.DT_CSS, unsafe_allow_html=True)

product_page_header(
    "Data trust",
    "Where every number comes from, how current the stored data is, and what happens when a source fails.",
    eyebrow="Sources and freshness",
    facts=("Public sources only", "Failed data excluded, never invented", "Every series linked"),
)


@st.cache_data(ttl=3600, show_spinner=False)
def _freshness() -> dict:
    try:
        from utils import stock_library as lib
        from utils import track_record as tr
        stocks = lib.latest_for_page(limit=5000)
        try:
            study = tr.latest()
        except Exception:
            study = None
        return dt.freshness(stocks, study)
    except Exception:
        return dt.freshness([], None)


st.markdown("## How current it is")
st.markdown(dt.freshness_html(_freshness()), unsafe_allow_html=True)

st.markdown("## Every input and its source")
st.markdown('<div class="rp-foot">Each reading measures a portfolio&#39;s weekly returns against the stock market '
            'and these forces over the same weeks. Open any series to see the published data.</div>',
            unsafe_allow_html=True)
st.markdown(dt.inputs_html(), unsafe_allow_html=True)

st.markdown("## Second sources")
st.markdown('<div class="rp-foot">Used to check the readings or add context, never to fill a gap in them.</div>',
            unsafe_allow_html=True)
st.markdown(dt.checks_html(), unsafe_allow_html=True)

st.markdown("## When a source fails")
st.markdown(dt.rules_html(), unsafe_allow_html=True)

st.markdown(
    """
    <style>
    .ua-integ{background:#0F141C;border:1px solid rgba(var(--ua-cyan-rgb),.18);border-radius:9px;
      padding:16px 18px;margin:14px 0 22px;font-family:Inter,sans-serif;}
    .ua-integ .k{font-size:.68rem;color:#8ECAD3;text-transform:uppercase;letter-spacing:.10em;font-weight:750;}
    .ua-integ .t{font-size:.86rem;color:#D9E0EC;line-height:1.6;margin-top:6px;}
    .ua-integ strong{color:#B7DCE2;}
    html[data-ua-theme="light"] .ua-integ{background:#eef4fb;border-color:rgba(11,111,100,.22);}
    html[data-ua-theme="light"] .ua-integ .k{color:#0b6f64;}
    html[data-ua-theme="light"] .ua-integ .t,html[data-ua-theme="light"] .ua-integ strong{color:#152033;}
    </style>
    <div class="ua-integ">
      <div class="k">Integrity standard</div>
      <div class="t">
        Unstructured Alpha never fills a missing observation with a fabricated value. A series that fails is
        excluded and named; during an outage the last <strong>stored readings</strong> are shown with the week
        they run through.
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)
st.markdown('<div class="rp-foot">How each reading is checked is on <a href="/model-validation" target="_self">'
            'Model validation</a>; how readings have held up on unseen weeks is on the '
            '<a href="/track-record" target="_self">Track record</a>.</div>', unsafe_allow_html=True)

ui.render_report_footer()
