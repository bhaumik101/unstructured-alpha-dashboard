"""Share cards for /proven, the evidence the app links share, and the PROVEN mark on stock cards."""

from __future__ import annotations

import io

from PIL import Image

from tests.test_explore_page import _stock, client  # noqa: F401  (fixture)
from utils import exposure as ex
from utils import og_image as og
from utils.exposure_pages import proven_page_html


def _png(b: bytes) -> Image.Image:
    im = Image.open(io.BytesIO(b))
    im.load()
    return im


def _badge_pixels(im, key: str) -> int:
    """Pixels of the PROVEN badge's outline colour on that force's row."""
    rgb = im.convert("RGB")
    y0 = 276 + [f.key for f in ex.FACTORS].index(key) * 56
    target = (0x2f, 0x7f, 0x75)
    return sum(1 for x in range(120, 520) for y in range(y0, y0 + 30) if rgb.getpixel((x, y)) == target)


def test_a_proven_reading_carries_the_badge_and_others_do_not():
    rec = _stock("XOM", "Exxon Mobil", oil=(2.4, "clear"), rates=(-2.4, "tentative"), dollar=(-1.0, "clear"))
    im = _png(og.stock_og_png("XOM", rec))
    assert _badge_pixels(im, "oil") > 50              # Clear oil: proven
    assert _badge_pixels(im, "rates") == 0            # Tentative rates: not proven
    assert _badge_pixels(im, "dollar") == 0           # Clear, but the dollar is not on the proven list


def test_the_cards_are_1200_by_630_pngs():
    stocks = [_stock("XOM", "Exxon Mobil", oil=(2.4, "clear")), _stock("DHI", "D.R. Horton", rates=(-4.0, "clear"))]
    for png in (og.proven_og_png(stocks), og.evidence_og_png()):
        im = _png(png)
        assert im.format == "PNG" and im.size == (og.W, og.H)


def test_the_proven_page_and_the_app_point_at_their_cards():
    html = proven_page_html([_stock("XOM", "Exxon Mobil", oil=(2.4, "clear"))], "https://www.x", "https://app.x")
    assert '<meta property="og:image" content="https://www.x/og/proven.png">' in html
    import scripts.inject_boot_splash as inj
    assert inj.META_IMAGE == "https://www.unstructuredalpha.com/og/evidence.png"


def test_the_routes_serve_the_page_cards_before_any_ticker(client):  # noqa: F811
    c, _one, lib, M = client
    M._og_cache.clear()
    assert lib.record(_one("BANK"), "Bank Co")
    for name in ("proven", "evidence"):
        r = c.get(f"/og/{name}.png")
        assert r.status_code == 200 and r.headers["content-type"] == "image/png", name
        assert r.headers["cache-control"] == "public, max-age=86400"
        assert _png(r.content).size == (1200, 630)
    assert c.get("/og/proven.png").content == c.get("/og/proven.png").content     # cached per data week
    assert any(k[0] == "__proven__" for k in M._og_cache)
    assert c.get("/og/BANK.png").status_code == 200                            # tickers unaffected
