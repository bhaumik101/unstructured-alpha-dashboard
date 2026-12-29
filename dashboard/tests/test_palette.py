"""The command palette: only pages that exist, and the same /palette.js everywhere."""

from __future__ import annotations

import json
from pathlib import Path

from tests.test_explore_page import client  # noqa: F401  (fixture)

WEB = Path(__file__).resolve().parent.parent / "unstructured-alpha-web" / "app"


def test_the_palette_offers_only_pages_that_exist():
    from utils import exposure as ex
    from utils.palette import palette_data, palette_js
    from utils.tools_page import _TOOLS
    from utils.when_pages import BY_SLUG

    d = palette_data()
    assert [f[0] for f in d["forces"]] == [f.key for f in (*ex.FACTORS, *ex.EXTRA_FACTORS)]
    assert [t[0] for t in d["tools"]] == [t[0] for t in _TOOLS]
    assert {w[0] for w in d["when"]} == set(BY_SLUG)
    js = palette_js()
    assert "__DATA__" not in js and json.dumps(d, separators=(",", ":")) in js
    # reads the visitor's own stores, writes none of them
    assert "localStorage.getItem('ua-seen-v1')" in js and "localStorage.setItem" not in js


def test_the_palette_is_served_and_loaded_everywhere(client):  # noqa: F811
    c = client[0]
    r = c.get("/palette.js")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/javascript")
    assert "max-age" in r.headers["cache-control"]
    from utils.exposure_pages import _shell
    html = _shell("t", "d", "https://www.x/forces", {}, "<p>x</p>", "https://app.x")
    assert '<script src="/palette.js" defer></script>' in html and "data-ua-palette-input" in html
    layout = (WEB / "layout.tsx").read_text(encoding="utf-8")
    assert '<Script src="/palette.js"' in layout
    cfg = (WEB.parent / "next.config.ts").read_text(encoding="utf-8")
    assert 'source: "/palette.js", destination: `${SEO_ORIGIN}/palette.js`' in cfg
