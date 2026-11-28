"""Proven findings: Clear readings on the forces that held up on unseen weeks."""

from __future__ import annotations

import re
from pathlib import Path

from utils import exposure_pages as xp

ROOT = Path(__file__).resolve().parent.parent


def _stock(t, **exps):
    return {"ticker": t, "name": f"{t} Inc", "as_of": "2026-11-20",
            "exposures": {k: {"impact": v[0], "evidence": v[1], "low": v[0] - .1, "high": v[0] + .1}
                          for k, v in exps.items()}}


STOCKS = [
    _stock("AAA", rates=(-2.0, "clear"), dollar=(-1.0, "clear")),
    _stock("BBB", rates=(-1.0, "tentative"), oil=(3.0, "clear")),
    _stock("CCC", value=(1.2, "clear")),
    _stock("DDD", dollar=(0.8, "clear"), inflation=(1.1, "clear")),
] + [_stock(f"R{i:02d}", rates=(-0.1 * (i + 1), "clear")) for i in range(14)]


def test_the_proven_list_meets_its_own_bar_and_matches_the_research():
    doc = (ROOT / "docs" / "RESEARCH_2026-11.md").read_text(encoding="utf-8")
    assert set(xp.PROVEN) == {"rates", "oil", "value"}
    for k, (held, weeks) in xp.PROVEN.items():
        assert held >= 70 and weeks >= 150, k
        assert f"{held}%" in doc
    assert "dollar" not in xp.PROVEN and "inflation" not in xp.PROVEN and "size" not in xp.PROVEN


def test_only_clear_readings_of_proven_forces_count():
    assert xp.is_proven("rates", {"impact": -1.0, "evidence": "clear"})
    assert not xp.is_proven("rates", {"impact": -1.0, "evidence": "tentative"})
    assert not xp.is_proven("dollar", {"impact": -1.0, "evidence": "clear"})
    assert not xp.is_proven("rates", None)


def test_the_page_lists_each_force_largest_first_and_counts_honestly():
    html = xp.proven_page_html(STOCKS, "https://www.x.com", "https://app.x.com", top=12)
    assert "17 of 18 U.S. stocks have a Clear link" in html             # DDD has none (dollar, inflation)
    rates = html[html.index("<h2>Interest rates</h2>"):html.index("<h2>Oil and energy</h2>")]
    assert "Fell with it · 15" in rates and "Rose with it · 0" in rates  # BBB's Tentative is left out
    tickers = re.findall(r'href="/exposure/([A-Z0-9]+)"', rates)
    assert tickers[0] == "AAA" and len(tickers) == 12                    # largest move first, then capped
    assert "and 3 more" in rates
    assert "/exposure/DDD" not in html and "/exposure/BBB" in html       # BBB is listed for oil, not rates
    assert html.count('<span class="small">held up on unseen weeks</span>') == 3
    assert "<b>78%</b>" in html and "<b>80%</b>" in html


def test_the_hub_filter_only_counts_proven_readings_it_shows():
    grid = xp.hub_grid_html(STOCKS, filters=True)
    p = dict(re.findall(r'data-k="([A-Z0-9]+) [^"]*".*?data-p="(\d)"', grid))
    assert p["AAA"] == "1" and p["BBB"] == "1"
    assert p["CCC"] == "0"                     # value is proven but not a column here; /proven lists it
    assert p["DDD"] == "0"
    assert 'id="hub-proven"' in grid and "Proven only (rates, oil)" in grid
    assert grid.count(' data-pv="1"') == 1 + 1 + 14                 # AAA rates, BBB oil, R00-R13 rates
    assert "prov.checked" in grid and "'p=1'" in grid               # the filter, kept in the address


def test_the_page_is_routed_listed_and_proxied():
    assert '@app.get("/proven"' in (ROOT / "seo" / "main.py").read_text(encoding="utf-8")
    assert any("/proven</loc>" in u for u in xp.sitemap_urls(STOCKS, "https://www.x.com"))
    nxt = (ROOT / "unstructured-alpha-web" / "next.config.ts").read_text(encoding="utf-8")
    assert 'source: "/proven"' in nxt
    assert 'href="/proven"' in xp.hub_page_html(STOCKS, "https://www.x.com", "https://app.x.com")


def test_nothing_on_it_forecasts_or_advises():
    text = re.sub(r"<[^>]+>", " ", xp.proven_page_html(STOCKS, "https://www.x.com", "https://app.x.com"))
    text = re.sub(r"(?:is|are) not a forecast", "", text)
    assert not re.search(r"\b(will|predict\w*|forecast\w*|should|buy|sell|recommend\w*)\b", text, re.I)
