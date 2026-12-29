"""/xray.json serves what the X-ray page embeds, cached, and is proxied on www."""

from __future__ import annotations

from pathlib import Path

from tests.test_explore_page import client  # noqa: F401  (fixture)

WEB = Path(__file__).resolve().parent.parent / "unstructured-alpha-web"


def test_the_feed_is_served_cached_and_proxied(client):  # noqa: F811
    c, _one, lib, M = client
    assert lib.record(_one("BANK"), "Bank")
    M._exposure_cache.clear()
    r = c.get("/xray.json")
    d = r.json()
    assert r.status_code == 200 and "BANK" in d["s"] and "VOO" in d["mkt"] and len(d["f"]) == 5
    assert "s-maxage" in r.headers["cache-control"]
    assert 'source: "/xray.json"' in (WEB / "next.config.ts").read_text(encoding="utf-8")


FEED = {"f": [["rates", "Interest rates", "r"], ["oil", "Oil and energy", "o"]],
        "s": {"AAA": ["A", "", [[-2.0, 1], [1.0, 0]]], "BBB": ["B", "", [[1.0, 0], None]]},
        "mkt": ["VOO"], "as_of": "2026-11-06"}
