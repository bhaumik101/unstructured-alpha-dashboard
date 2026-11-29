"""The Track record and Model validation pages describe the exposure product's own evidence."""

from __future__ import annotations

import re
from pathlib import Path

from utils import exposure as ex
from utils import record_pages as rp
from utils import walkforward_ui as wf

ROOT = Path(__file__).resolve().parent.parent


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_the_summary_agrees_with_the_published_walk_forward_figures():
    s = rp.load_summary()
    assert s and len(s["by_year"]) == 3 and s["readings"] > 1000
    published = {label: (f, st) for label, f, st in wf.TIERS}
    for kind in ("fund", "stock"):
        t = s["tiers"][kind]
        assert t["clear"]["pct"] - t["tentative"]["pct"] >= 10, kind            # Clear means something
        assert t["confirmed"]["pct"] > t["unconfirmed"]["pct"], kind            # so does confirmation
        assert abs(t["indistinct"]["pct"] - 50) <= 3, kind                      # noise scores a coin flip
        for tier in ("clear", "confirmed", "unconfirmed", "tentative"):
            r = t[tier]
            assert r["pct"] == round(100 * r["hits"] / r["big"])
    for label, tier in (("Clear", "clear"), ("Clear, 5-yr confirmed", "confirmed"), ("Tentative", "tentative")):
        for i, kind in enumerate(("fund", "stock")):
            assert abs(s["tiers"][kind][tier]["pct"] - published[label][i]) <= 2, (label, kind)


def test_every_test_year_is_shown_with_the_coin_flip_line():
    s = rp.load_summary()
    html = rp.years_html(s)
    assert html.count('class="rp-card"') == 3
    assert html.count('class="rp-coin"') == 3 * 6
    for y in s["by_year"]:
        assert f'Year to {rp._date(y["year_end"])}' in html
        assert f'width:{y["stock"]["indistinct"]["pct"]}%' in html


def test_the_headline_reports_weak_readings_too_and_the_worst_year():
    s = rp.load_summary()
    text = _text(rp.headline_html(s))
    per_year = [round(100 * sum(y[k]["clear"]["hits"] for k in ("fund", "stock"))
                      / sum(y[k]["clear"]["big"] for k in ("fund", "stock"))) for y in s["by_year"]]
    assert f"{min(per_year)}-{max(per_year)}%" in text
    assert "weaker readings" in text and f'{s["readings"]:,}' in text


def test_the_force_table_shows_bad_forces_as_well_as_good_ones():
    s = rp.load_summary()
    html = rp.forces_html(s)
    assert "Inflation expectations" in html and "rp-t-bad" in html          # the coin flip is shown, not hidden
    assert "Japanese yen" not in html and "Short-term rates" not in html    # too few weeks to say anything
    for big in re.findall(r'</b> <small>([\d,]+)</small>', html):
        assert int(big.replace(",", "")) >= rp.MIN_FORCE_WEEKS
    order = re.findall(r'<b>(\d+)%</b>', html)
    assert [int(x) for x in order] == sorted((int(x) for x in order), reverse=True)


def test_validation_settings_come_from_the_engine():
    cards = rp.validation_cards(rp.load_summary())
    text = " ".join(" ".join(c) for c in cards)
    assert f"{ex.CLEAR_T:.2f}" in text and f"{ex.OOS_PASS:.0%}" in text and str(ex.CONFIRM_WEEKS) in text
    assert f"{ex.NEWEY_WEST_LAGS}-lag" in text
    for k in ex.OOS_REQUIRED:
        label = {f.key: f.label.lower() for f in ex.FACTORS + ex.EXTRA_FACTORS}[k]
        assert label in text, k
    conf = rp.pooled(rp.load_summary(), "confirmed")
    assert f"held up {conf}%" in text


def test_nothing_on_either_page_forecasts_or_advises():
    s = rp.load_summary()
    blob = " ".join([rp.headline_html(s), rp.years_html(s), rp.forces_html(s), rp.changes_html(),
                     rp.validation_html(s)] + [(ROOT / "pages" / p).read_text() for p in
                                               ("72_Track_Record.py", "73_Validation.py")])
    text = re.sub(r"not a forecast", "", _text(blob))
    assert not re.search(r"\b(will|predict\w*|should|buy|sell|recommend\w*|47 signals?)\b", text, re.I)


def test_the_routes_point_at_the_new_pages_and_retire_the_old():
    app = (ROOT / "app.py").read_text()
    assert re.search(r'72_Track_Record\.py".*url_path="track-record"', app)
    assert re.search(r'73_Validation\.py".*url_path="model-validation"', app)
    assert re.search(r'30_Track_Record_Live\.py".*url_path="signal-track-record"', app)
    assert re.search(r'11_Model_Validation\.py".*url_path="signal-model-validation"', app)
    from utils.app_theme import is_product_page
    from utils.legacy_pages import LEGACY_PAGE_FILES
    assert {"30_Track_Record_Live.py", "11_Model_Validation.py"} <= set(LEGACY_PAGE_FILES)
    assert is_product_page("72_Track_Record.py") and is_product_page("73_Validation.py")


def test_every_page_quotes_the_walk_forward_summary_not_typed_numbers():
    """Methodology, the report's proof footer, the confirmed tooltip and /proven read the summary."""
    f = rp.facts()
    s = rp.load_summary()
    rated, few = rp.force_rates(s)
    by = {r["key"]: r["pct"] for r in rated + few}
    for k in ("rates", "dollar", "oil", "inflation"):
        assert f"{by[k]}%" in f["core_forces"], k
    assert f["confirmed"] == rp.pooled(s, "confirmed") and f["fund_confirmed"] == s["tiers"]["fund"]["confirmed"]["pct"]

    from utils import explain as xp
    from utils import report_ui as ui
    assert f["core_forces"] in ui._wf_force_sentence()
    conf = xp.confirmed_note({"confirmed_5y": True})
    assert f'{f["confirmed"]}%' in conf and f'{f["unconfirmed"]}%' in conf

    # the 14-portfolio figures that used to be typed into these files are gone
    stale = re.compile(r"14 (?:test )?portfolios|matched 90%|90% of big|dollar 78%|oil 66%|in 75% of the next")
    for path in ("pages/63_Methodology.py", "utils/report_ui.py", "utils/explain.py", "utils/exposure.py",
                 "utils/exposure_pages.py"):
        assert not stale.search((ROOT / path).read_text(encoding="utf-8")), path
    src = (ROOT / "pages" / "63_Methodology.py").read_text(encoding="utf-8")
    for key in ("core_forces", "extras_clear", "extras_good", "must_pass_range", "fund_confirmed"):
        assert f'wf_facts["{key}"]' in src, key
