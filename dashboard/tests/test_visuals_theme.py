"""The walk-forward charts, the stock-library landscape, and the theme on every page."""

from __future__ import annotations

import re
from pathlib import Path

from utils import app_theme, explain as xp, exposure as ex
from utils import stock_ui as sui
from utils import walkforward_ui as wf

ROOT = Path(__file__).resolve().parent.parent


# ── walk-forward charts ─────────────────────────────────────────────────────

def test_the_evidence_charts_read_the_track_record_summary():
    """/evidence, /track-record, the proven list and the extra-force verdicts quote one set of numbers."""
    from utils import exposure_pages as xpg
    from utils import record_pages as rp
    summ = rp.load_summary()
    rated, few = rp.force_rates(summ)
    assert wf.FORCES == [(r["label"], r["pct"], r["big"], "extra" if r["extra"] else "core") for r in rated]
    for label, tier in (("Clear", "clear"), ("Clear, 5-yr confirmed", "confirmed"), ("Tentative", "tentative")):
        row = next(t for t in wf.TIERS if t[0] == label)
        assert row[1:] == (summ["tiers"]["fund"][tier]["pct"], summ["tiers"]["stock"][tier]["pct"]), label
    pooled = {r["key"]: (r["pct"], r["big"]) for r in rated + few}
    for key, rec in xp.EXTRA_TRACK.items():
        assert pooled[key] == rec, key                               # extra verdicts: same numbers
    for key, (held, weeks) in xpg.PROVEN.items():
        st = summ["by_force"][key]["stock"]
        assert (st["pct"], st["big"]) == (held, weeks), key          # proven list: the single-stock record
    assert f'{summ["tiers"]["fund"]["clear"]["pct"]}%' in xp.TRACK_RECORD
    assert f'{summ["tiers"]["stock"]["confirmed"]["pct"]}%' in xp.TRACK_RECORD_STOCKS
    keys = {r["key"]: r["label"] for r in rated}
    assert {keys[k] for k in ex.OOS_REQUIRED if k in keys} == wf.EXTRA_TESTED   # the flag matches the rule
    html = wf.forces_html()
    for r in few:                                                   # thin forces are named, not dropped
        assert r["label"].lower() in html, r["key"]


def test_each_bar_has_its_number_a_word_and_the_coin_flip_line():
    html = wf.forces_html()
    assert html.count('class="wf-frow"') == len(wf.FORCES)
    assert html.count('class="wf-coin"') == len(wf.FORCES)
    best, worst = wf.FORCES[0][1], wf.FORCES[-1][1]
    assert f"{best}%</b><span class=\"wf-word wf-w-ok\">holds up" in html
    assert f"{worst}%</b><span class=\"wf-word wf-w-bad\">coin flip" in html
    assert html.count('class="wf-flag"') == len(wf.EXTRA_TESTED)
    assert wf._tone(70)[0] == "ok" and wf._tone(69)[0] == "mid" and wf._tone(54)[0] == "bad"
    tiers = wf.tiers_html()
    assert tiers.count('class="wf-coin"') == 2 * len(wf.TIERS)


def test_the_charts_never_forecast_or_advise():
    text = re.sub(r"<[^>]+>", " ", wf.section_html() + sui.landscape_html(_stocks()))
    text = re.sub(r"(?:is|are) not a forecast", "", text)
    assert not re.search(r"\b(will|predict\w*|forecast\w*|should|buy|sell|recommend\w*)\b", text, re.I)


def test_the_evidence_page_always_shows_the_studies():
    page = (ROOT / "pages" / "71_Evidence.py").read_text(encoding="utf-8")
    assert "wf.section_html()" in page and page.index("wf.section_html()") < page.index("tr.latest()")


# ── the stock-library landscape ─────────────────────────────────────────────

def _stocks(n=30):
    out = []
    for i in range(n):
        out.append({"ticker": f"S{i}", "exposures": {
            "rates": {"impact": -0.5, "evidence": "clear" if i < 12 else "tentative"},
            "value": {"impact": 0.4 if i % 2 else -0.4, "evidence": "clear"},
            "oil": {"impact": 0.9, "evidence": "indistinct"}}})
    return out


def test_the_landscape_counts_clear_readings_by_direction():
    html = sui.landscape_html(_stocks())
    assert "What 30 stocks moved with" in html
    assert re.search(r'title="Interest rates: 0 stocks rose with it, 12 fell', html)
    assert re.search(r'title="Value vs growth: 15 stocks rose with it, 15 fell', html)
    assert "Oil and energy" not in html                              # nothing Clear, no row
    assert "<b>100%</b> have at least one Clear link" in html
    assert sui.landscape_html(_stocks(10)) == ""                     # too few to draw


def test_the_stock_landing_draws_it():
    page = (ROOT / "pages" / "69_Stock.py").read_text(encoding="utf-8")
    assert "_library = lib.latest_for_page(limit=5000)" in page
    assert "sui.landscape_html(_library)" in page


# ── one theme everywhere ────────────────────────────────────────────────────

def test_account_legal_and_evidence_pages_carry_the_product_theme():
    for name in ("72_Track_Record.py", "73_Validation.py", "48_Data_Trust.py", "32_Profile.py",
                 "37_Legal.py", "47_Account_Setup.py", "29_Upgrade.py"):
        assert app_theme.is_product_page(str(ROOT / "pages" / name)), name
    assert not app_theme.is_product_page(str(ROOT / "pages" / "1_Signal_Dashboard.py"))


def test_the_section_menu_and_form_buttons_are_restyled_for_it():
    css = app_theme.PRODUCT_CSS
    assert css.count("<style>") == 1
    assert "body:has(.st-key-ua_page_section_rail) .ua-topnav{left:0!important" in css
    assert ".stFormSubmitButton > button{" in css and "var(--p-accent)" in css


def test_old_page_titles_become_the_glass_band_on_themed_pages():
    import inspect

    from utils import header
    src = inspect.getsource(header.render_page_header)
    assert "is_product_page(" in src and "product_page_header(title, subtitle)" in src
    setup = (ROOT / "pages" / "47_Account_Setup.py").read_text(encoding="utf-8")
    assert "st.markdown(css_link(PRODUCT_CSS), unsafe_allow_html=True)" in setup
