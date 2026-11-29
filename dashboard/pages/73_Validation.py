"""Model validation: every check a reading passes before it is shown.

Replaced the retired signal product's validation page on 2026-11-29 (kept at
/signal-model-validation, marked retired). Settings come from utils/exposure.py
so the page cannot drift from the engine.
"""

from __future__ import annotations

import streamlit as st

st.set_page_config(page_title="Model validation — Unstructured Alpha", layout="wide")

from utils import record_pages as rp  # noqa: E402
from utils import report_ui as ui  # noqa: E402
from utils.app_theme import product_page_header  # noqa: E402
from utils.header import render_header  # noqa: E402

render_header("Model validation")
st.markdown(rp.RECORD_CSS, unsafe_allow_html=True)

product_page_header(
    "Model validation",
    "The checks every reading passes before it is shown: what each one guards against, how it "
    "works, and where it stands now.",
    eyebrow="How readings are checked",
    facts=("Settings read from the engine itself", "Failed data excluded, never invented"),
)

st.markdown(rp.validation_html(rp.load_summary()), unsafe_allow_html=True)
st.markdown(
    '<div class="rp-foot">How the readings have held up is on the <a href="/track-record" target="_self">Track '
    'record</a>; the full method is on <a href="/methodology" target="_self">Methodology</a>. The retired signal '
    'product\'s validation page is kept at <a href="/signal-model-validation" target="_self">its old page</a>.</div>',
    unsafe_allow_html=True)

ui.render_report_footer()
