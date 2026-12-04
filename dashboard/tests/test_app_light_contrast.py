"""Light mode (the app's default) inherits a dark base Streamlit theme
(.streamlit/config.toml), so anything the product theme does not restyle keeps
dark fills or dark-theme text. A contrast scan of every product page on
2026-12-04 found five such places; each is pinned here.
"""

from __future__ import annotations

import re
from pathlib import Path

from utils import app_theme
from utils import record_pages as rp
from utils import walkforward_ui as wf

ROOT = Path(__file__).resolve().parent.parent
CSS = app_theme.PRODUCT_CSS


def test_the_featured_price_card_keeps_its_navy_under_the_glass_finish():
    """The card glass gradient (white in light mode) replaced the Advisor pilot's
    navy, leaving its white text, price included, on white."""
    for theme_rule in re.findall(r"[^{}]*\.uar-card[^{}]*\{background-image:[^}]*\}", CSS):
        assert ".uar-card:not(.uar-tier-feature)" in theme_rule, theme_rule[:120]
        assert re.search(r"\.uar-card(?!:not)[,{]", theme_rule) is None, theme_rule[:120]


def test_notice_boxes_are_light_in_light_mode_for_every_kind():
    assert re.search(r'html\[data-ua-theme="light"\] \.stApp \[data-testid="stAlertContainer"\]\{background:#eef4fb', CSS)
    for kind in ("Warning", "Error", "Success"):
        assert f':has([data-testid="stAlertContent{kind}"])' in CSS, kind
    assert 'html[data-ua-theme="light"] .stApp [data-testid="stAlertContainer"] p{color:var(--p-ink)' in CSS


def test_expander_headers_are_light_in_light_mode():
    assert 'html[data-ua-theme="light"] .stApp [data-testid="stExpander"] summary{background:var(--p-surface)' in CSS


def test_the_walk_forward_charts_sit_inside_the_themed_wrapper():
    """Outside .uar the --uar-ink fallbacks are the dark theme's: pale labels on white."""
    html = wf.section_html()
    assert html.startswith('<div class="uar">') and html.endswith("</div>")


def test_record_page_footer_links_are_readable_in_both_themes():
    assert ".rp-foot a{color:var(--ux-teal,#6ce5d2);}" in rp.RECORD_CSS
    assert 'html[data-ua-theme="light"] .rp-foot a{color:#0b6f64;}' in rp.RECORD_CSS


def test_the_integrity_callout_follows_the_theme():
    src = (ROOT / "pages" / "48_Data_Trust.py").read_text(encoding="utf-8")
    assert 'class="ua-integ"' in src and 'html[data-ua-theme="light"] .ua-integ{' in src
    assert "background:#0F141C;border" not in src.split("<style>")[0]     # no inline dark fill left
