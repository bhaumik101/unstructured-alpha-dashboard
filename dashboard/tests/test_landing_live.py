"""/landing.json: only readings that held up, largest first, capped, counted, cached and proxied."""

from __future__ import annotations

import re
from pathlib import Path

from tests.test_explore_page import _stock, client  # noqa: F401  (fixture)
from utils.landing_data import PER_SIDE, landing_data

WEB = Path(__file__).resolve().parent.parent / "unstructured-alpha-web"


def test_only_held_up_readings_largest_first_with_counts():
    stocks = ([_stock(f"U{i}", f"Up {i}", oil=(1 + i, "clear")) for i in range(8)]
              + [_stock("D1", "Down", oil=(-2.0, "tentative")), _stock("Z", "Zero", oil=(0.3, "indistinct"))])
    d = landing_data(stocks)
    oil = next(f for f in d["forces"] if f["key"] == "oil")
    assert [r[0] for r in oil["up"]] == ["U7", "U6", "U5", "U4", "U3", "U2"]       # largest first, capped
    assert len(oil["up"]) == PER_SIDE and oil["held_up"] == 8
    assert oil["down"] == [["D1", "Down", -2.0, "tentative"]]
    assert "Z" not in str(oil["up"] + oil["down"]) and oil["none"] == 1 and oil["measured"] == 10
    assert oil["lower"] == "oil and energy" and d["stocks"] == 10
    assert next(f for f in landing_data([_stock("A", "", dollar=(1.0, "clear"))])["forces"])["lower"] == "U.S. dollar"


def test_an_empty_library_gives_no_forces():
    assert landing_data([])["forces"] == [] and landing_data([])["forces_measured"] == 0


def test_the_force_count_is_counted_from_the_readings_not_written_in():
    # The stats strip says how many forces have readings; it comes from the
    # library, so a force with no reading anywhere is not counted.
    d = landing_data([_stock("A", "", oil=(1.0, "clear"), gold=(0.2, "indistinct")),
                      _stock("B", "", oil=(0.5, "indistinct"))])
    assert d["forces_measured"] == 2


def test_route_is_cached_and_proxied(client):  # noqa: F811
    c, *_ = client
    r = c.get("/landing.json")
    assert r.status_code == 200 and r.json()["forces"] == []
    assert "s-maxage=600" in r.headers["cache-control"]
    cfg = (WEB / "next.config.ts").read_text(encoding="utf-8")
    assert re.search(r'source: "/landing\.json", destination: `\$\{SEO_ORIGIN\}/landing\.json`', cfg)


def test_the_feed_carries_the_out_of_sample_record_from_the_summary_file():
    from utils import record_pages as rp
    from utils.landing_data import landing_data
    d = landing_data([])
    s = rp.load_summary()
    assert d["record"] == {"clear_held_up": rp.pooled(s, "clear"), "test_years": len(s["test_years"])}
