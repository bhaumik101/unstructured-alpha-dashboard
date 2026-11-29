"""Track record: how exposure readings held up on data they had never seen.

Replaced the retired signal product's call log on 2026-11-29 (that page lives on
at /signal-track-record, marked retired). Reads utils/data/walkforward_summary.json,
written by scripts/study_walkforward.py.
"""

from __future__ import annotations

import streamlit as st

st.set_page_config(page_title="Track record — Unstructured Alpha", layout="wide")

from utils import record_pages as rp  # noqa: E402
from utils import report_ui as ui  # noqa: E402
from utils.app_theme import product_page_header  # noqa: E402
from utils.header import render_header  # noqa: E402

render_header("Track record")
st.markdown(rp.RECORD_CSS, unsafe_allow_html=True)

try:
    from utils.instrumentation import record_once
    record_once("track_record_viewed")
except Exception:
    pass

product_page_header(
    "Track record",
    "Each reading is measured on three years of data. Here is how readings measured that way "
    "held up over the following year, in three separate test years, whatever the result.",
    eyebrow="Out-of-sample record",
    facts=("Fitted only on weeks before each test year", "Scored against a coin flip", "Past results, not a forecast"),
)

s = rp.load_summary()
if not s:
    st.info("The walk-forward summary is not available right now. The method is on the Model validation page.")
else:
    st.markdown(rp.headline_html(s), unsafe_allow_html=True)
    st.markdown("## Year by year")
    st.markdown(
        '<div class="rp-foot">For each test year: in that year\'s big weeks for a force, how often the move beyond the '
        "market and the other forces went the way the reading said. The grey tick is a coin flip.</div>",
        unsafe_allow_html=True)
    st.markdown(rp.years_html(s), unsafe_allow_html=True)
    st.markdown("## By force")
    st.markdown('<div class="rp-foot">Clear readings only. Forces marked extra are the optional ones a report adds '
                "when they matter; forces with fewer than 100 big weeks are left out, since a rate on so few says little.</div>", unsafe_allow_html=True)
    st.markdown(rp.forces_html(s), unsafe_allow_html=True)
    st.markdown("## What we changed because of it")
    st.markdown(rp.changes_html(), unsafe_allow_html=True)
    st.markdown(
        f'<div class="rp-foot">{s["names"]["funds"]} funds and {s["names"]["stocks"]} stocks, test years ending '
        f'{", ".join(rp._date(y) for y in s["test_years"])}; summary generated {s["generated"]}. '
        'The weekly S&amp;P 500 study is on <a href="/evidence" target="_self">Does it hold up?</a>, the readings that '
        'passed on <a href="https://www.unstructuredalpha.com/proven">Proven findings</a>, and how each check works on '
        '<a href="/model-validation" target="_self">Model validation</a>. The retired signal product\'s call log is '
        'kept at <a href="/signal-track-record" target="_self">its old record</a>.</div>',
        unsafe_allow_html=True)

ui.render_report_footer()
