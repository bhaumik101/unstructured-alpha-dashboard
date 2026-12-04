"""The public pages' content uses the same width as their header, and stays readable.

Before 2026-12-04 the content column was capped at 980px inside a 1160px header,
so on a laptop screen every table and card grid sat in a column with wide empty
margins, and the sector table wrapped each cell onto three lines.
"""

from __future__ import annotations

import re

from utils import exposure_pages as xp
from utils import sector_pages as sp


def _px(rule: str) -> int:
    m = re.search(r"max-width:(\d+)px", rule)
    assert m, rule
    return int(m.group(1))


def test_content_band_and_footer_share_the_header_width():
    css = xp._CSS
    header = _px(re.search(r"\.bar-in\{[^}]*\}", css).group(0))
    for sel in (r"main\{", r"\.pband-in\{", r"\.site-foot-in\{"):
        assert _px(re.search(sel + r"[^}]*\}", css).group(0)) == header, sel


def test_prose_keeps_a_readable_measure_but_grids_do_not():
    """A bare `main>ul` cap squeezed the /forces card grid and /changes tiles,
    which are lists, into two-thirds of the page."""
    rule = re.search(r"main>p[^{]*\{max-width:75ch\}", xp._CSS).group(0)
    assert "main>ul:not([class])" in rule and "main>ol:not([class])" in rule
    assert "main>ul," not in rule and "main>ol{" not in rule


def test_cards_get_the_glass_finish_in_dark_mode_but_the_hero_band_does_not():
    m = re.search(r"@media \(prefers-color-scheme:dark\)\{\.card:not\(\.sh\)[^{]*\{([^}]*)\}\}", xp._CSS)
    assert m and "linear-gradient" in m.group(1) and "inset 0 1px 0" in m.group(1)


def test_a_sector_cell_is_one_compact_line_with_the_sentence_on_hover():
    c = {"median": -0.012, "up": 2, "down": 28, "n": 76}
    cell = sp._cell_html(c)
    assert '2↑ 28↓ <i>of 76</i></span>' in cell
    assert 'title="2 moved up and 28 down with it in a way that held up, of 76 measured"' in cell
    assert "td .shock{white-space:nowrap}" in sp._HM_CSS
    assert "of how many on record" in sp._FOOT               # the footnote still explains the counts
