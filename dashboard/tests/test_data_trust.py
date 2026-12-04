"""/data-trust describes the exposure product's own inputs, not the retired signal product."""

from __future__ import annotations

import re
from pathlib import Path

from utils import data_trust as dt
from utils import exposure as ex

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "pages" / "48_Data_Trust.py").read_text(encoding="utf-8")


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<style.*?</style>|<[^>]+>", " ", html, flags=re.S))


def test_every_input_the_engine_measures_is_listed_with_a_checkable_source():
    rows = dt.inputs_rows()
    forces = tuple(ex.FACTORS) + tuple(ex.EXTRA_FACTORS)
    assert len(rows) == 1 + len(forces)                                   # the market, then every force
    assert ex.MARKET_TICKER in rows[0]["series"]
    html = dt.inputs_html()
    for f in forces:
        assert f.label in html, f.key
        if f.source == "fred":
            assert f'href="https://fred.stlouisfed.org/series/{f.series_id}"' in html, f.key
        else:
            for t in f.series_id.split("/"):
                assert f'href="https://finance.yahoo.com/quote/{t}"' in html, f.key
    assert html.count("core five") == len(ex.FACTORS)


def test_freshness_is_what_the_stored_library_shows():
    stocks = [{"ticker": "A", "as_of": "2026-11-27", "measured_at": "2026-12-01T03:30:00+00:00"},
              {"ticker": "B", "as_of": "2026-11-27", "measured_at": "2026-12-01T03:31:00+00:00"},
              {"ticker": "C", "as_of": "2026-11-20", "measured_at": "2026-11-28T01:00:00+00:00"}]
    f = dt.freshness(stocks, {"available": True, "computed_at": "2026-12-01T03:45:00+00:00"})
    assert (f["stocks"], f["current"], f["as_of"]) == (3, 2, "2026-11-27")
    html = _text(dt.freshness_html(f))
    assert "Nov 27, 2026" in html and "2 of 3" in html and "Dec 1, 2026" in html
    empty = _text(dt.freshness_html(dt.freshness([], None)))
    assert "could not be read" in empty and "of" not in empty.replace("Nothing", "")    # no invented counts


def test_second_sources_are_checks_never_gap_fillers():
    names = [r["name"] for r in dt.checks_rows()]
    assert any("Cleveland Fed" in n for n in names) and any("French" in n for n in names)
    assert ex.INFLATION_MODEL.series_id in dt.checks_html()
    assert "never to fill a gap" in PAGE


def test_the_failure_rules_quote_the_engine():
    text = _text(dt.rules_html())
    assert f"{ex.SPIKE_RATIO:g}x" in text
    assert "Nothing is filled in" in text and "not routinely revised" in text
    assert "trade-weighted dollar can be revised" in text                  # the exception is stated


def test_nothing_left_from_the_signal_product():
    body = PAGE.split('"""', 2)[2]                                      # what renders, not the docstring
    html = _text(dt.inputs_html() + dt.checks_html() + dt.rules_html()) + " " + _text(body)
    for stale in ("signal", "Signal", "47", "Google Trends", "circuit", "Provider Health", "Revision Bias"):
        assert stale not in html, stale
    plain = re.sub(r"not a forecast", "", html)
    assert not re.search(r"\b(will|predict\w*|should|buy|sell|recommend\w*)\b", plain, re.I)


def test_the_page_renders():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "pages" / "48_Data_Trust.py"), default_timeout=60)
    at.run()
    assert not at.exception, list(at.exception)
    md = " ".join(m.value for m in at.markdown)
    assert "Every input and its source" in md and "When a source fails" in md
