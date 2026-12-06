"""Streamlit's primaryColor paints sliders (as an inline gradient, which CSS
cannot recolour), radio dots, checkboxes, toggles and focus rings. It was the
retired violet #6470F5; it is the product's teal, readable in both themes."""

from __future__ import annotations

import re
from pathlib import Path

CONFIG = (Path(__file__).resolve().parent.parent / ".streamlit" / "config.toml").read_text(encoding="utf-8")


def _lum(hex_: str) -> float:
    rgb = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    f = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]


def _ratio(a: str, b: str) -> float:
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def test_primary_color_is_teal_and_readable_in_both_themes():
    color = re.search(r'^primaryColor\s*=\s*"(#[0-9a-fA-F]{6})"', CONFIG, re.M).group(1)
    assert color.lower() != "#6470f5"
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    assert g > r and b > r and g >= b                       # a teal, not the old violet
    assert _ratio(color, "#ffffff") >= 3.0                  # a control on the light page
    assert _ratio(color, "#0b0d12") >= 3.0                  # and on the dark one
    assert _ratio(color, "#ffffff") >= 4.5                  # white text on a primary button
