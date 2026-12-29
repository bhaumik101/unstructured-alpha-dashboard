"""The landing page and the app read as one product, from the first paint.

Found on 2026-09-29 by measuring both surfaces rather than eyeballing them: the
app's full-screen container was still painted by the retired skin, the Sign In
popover matched no theme rule, buttons were rounder on one surface than the
other, and the landing page named a font it never loaded and wore the old
violet hexagon in its nav.
"""

from __future__ import annotations

import re
from pathlib import Path

from utils.app_theme import PRODUCT_CSS, _RADII

_ROOT = Path(__file__).resolve().parent.parent
_WEB = _ROOT / "unstructured-alpha-web" / "app"
_LANDING_CSS = (_WEB / "landing.css").read_text(encoding="utf-8")
_PAGE = (_WEB / "Landing.tsx").read_text(encoding="utf-8")
_LAYOUT = (_WEB / "layout.tsx").read_text(encoding="utf-8")


def _rule(selector_fragment: str) -> str:
    """Declarations of the first PRODUCT_CSS rule whose selector contains the fragment."""
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", PRODUCT_CSS):
        if selector_fragment in sel:
            return body
    raise AssertionError(f"no rule for {selector_fragment!r}")


def test_the_full_screen_container_wears_the_token_ground():
    body = _rule('[data-testid="stAppViewContainer"]')
    assert "background:var(--p-bg)!important" in body


def test_both_surfaces_wear_the_same_face_and_corners():
    from utils.app_theme import GLASS_CSS
    from utils.app_theme import _DARK
    assert f"--k: {_DARK['bg']}" in _LANDING_CSS and "linear-gradient(180deg, #ffe662, #ffc900)" in _LANDING_CSS
    assert "linear-gradient(180deg,#ffe662,#ffc900)" in GLASS_CSS
    fonts = [_WEB.parent / "public/fonts/archivo.woff2", _ROOT / "static/fonts/archivo.woff2", _ROOT / "components/crash/archivo.woff2"]
    assert len({f.read_bytes() for f in fonts}) == 1
    # A comma inside :is() once split this rule in two and the app fell back to Inter.
    assert 'html[data-ua-theme="light"] .stApp h1' in GLASS_CSS and "font-family:Archivo" in GLASS_CSS
    assert "#ffd200" in _LANDING_CSS and "#ffd200" in PRODUCT_CSS


def test_the_sign_in_popover_is_themed():
    # Never a bare white box: dark glass by default, and in the light theme's
    # band the page's own ink on frosted white (utils/app_theme.py, glass bar).
    from utils.app_theme import GLASS_CSS
    dark = _rule('button[data-testid="stPopoverButton"]')
    assert "background-color:rgba(16,24,36,.6)!important" in dark and "color:#eef3f9!important" in dark
    light = GLASS_CSS.split('html[data-ua-theme="light"] .st-key-ua_account_row button[data-testid="stPopoverButton"]{')[1].split("}")[0]
    assert "color:var(--p-ink)!important" in light and "border-color:var(--p-line)!important" in light


def test_captions_are_not_faded_below_contrast():
    """Streamlit's own opacity:.6 on captions took --p-ink3 to 2.45:1."""
    bodies = [body for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", PRODUCT_CSS)
              if sel.strip().endswith('[data-testid="stCaptionContainer"]')]
    assert any("opacity:1!important" in b for b in bodies)
