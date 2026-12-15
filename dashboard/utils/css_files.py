"""
Serve the app's big <style> blocks as cached files instead of re-sending them.

WHY
    Every Streamlit script run re-sends every st.markdown body over the
    websocket. The product theme (PRODUCT_CSS, ~71KB), the report styles
    (REPORT_CSS, ~40KB, twice on the main page: top and footer) and a few smaller
    blocks (and the top nav's ~20KB, header.TOPNAV_CSS) went out on every run of every page: measured live 2026-12-10 at
    ~180KB of a first visit's 270KB of frames. Websocket compression does not
    help: Cloudflare in front of Render does not negotiate it.

HOW
    css_link(block) writes the block's CSS once per process to Streamlit's own
    static folder under a content-hashed name, and returns a one-line
    <link rel="stylesheet"> for the page to emit IN PLACE of the <style>.

    * Same position in the page, so the cascade is unchanged: the link sits
      exactly where the inline <style> sat (after Streamlit's own head styles).
      A link-only markdown element takes the same space as a style-only one
      (measured locally).
    * Streamlit's own static handler serves every existing file there as
      "public, immutable, max-age=31536000" (starlette_static_routes.py). The
      app's ./static folder (/app/static/) sends no cache header at all, which
      is why this does not use it.
    * The name is the content hash, so a changed stylesheet is a new URL: no
      visitor can be served the previous deploy's CSS (the ua-global.css lesson,
      CLAUDE.md "merged != live").
    * scripts/inject_boot_splash.py writes the same files at build time and
      preloads them in index.html's <head>, so they are already in the browser's
      cache when the page first draws, and nothing flashes unstyled.

FALLBACK
    If the file cannot be written, or the block is not exactly one <style>
    element, the block is returned unchanged and injected inline as before.
    A slow page is acceptable; an unstyled one is not. A missing file here would
    be worse than slow: Streamlit answers an unknown path with index.html (200),
    which a browser refuses as a stylesheet.
"""

from __future__ import annotations

import functools
import hashlib
import os
import re

URL_DIR = "ua-css"
_ONE_STYLE = re.compile(r"\A\s*<style>(.*)</style>\s*\Z", re.S)


def _static_dir() -> str:
    from streamlit import file_util
    return file_util.get_static_dir()


def css_body(block: str) -> str | None:
    """The CSS inside a block that is exactly one <style> element, else None."""
    m = _ONE_STYLE.match(block or "")
    if not m or "<style" in m.group(1) or "</style" in m.group(1):
        return None
    return m.group(1)


def filename(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:16] + ".css"


def href(body: str) -> str:
    return f"/{URL_DIR}/{filename(body)}"


def write(body: str, static_dir: str | None = None) -> bool:
    """Write the file if it is not already there with this content. True when it is."""
    try:
        folder = os.path.join(static_dir or _static_dir(), URL_DIR)
        path = os.path.join(folder, filename(body))
        data = body.encode("utf-8")
        if os.path.isfile(path):
            with open(path, "rb") as fh:
                if fh.read() == data:
                    return True
        os.makedirs(folder, exist_ok=True)
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
        with open(path, "rb") as fh:
            return fh.read() == data
    except Exception:
        return False


@functools.lru_cache(maxsize=64)
def _link_for(block: str) -> str:
    body = css_body(block)
    if body is None or not write(body):
        return block
    return f'<link rel="stylesheet" href="{href(body)}">'


def css_link(block: str) -> str:
    """A <link> to a cached file holding this <style> block, or the block itself."""
    try:
        return _link_for(block)
    except Exception:
        return block


def preload_blocks() -> list[str]:
    """Every block the pages emit through css_link, for the build to write and preload."""
    blocks: list[str] = []
    for mod, name in (("utils.header", "TOPNAV_CSS"), ("utils.app_theme", "PRODUCT_CSS"), ("utils.report_ui", "REPORT_CSS"),
                      ("utils.report_charts", "CHART_CSS"), ("utils.dashboard_ui", "DASHBOARD_CSS"),
                      ("utils.auth_ui", "_AUTH_CSS"),
                      ("utils.week_ahead", "WEEK_AHEAD_CSS")):
        try:
            import importlib
            value = getattr(importlib.import_module(mod), name)
            if css_body(value) is not None:
                blocks.append(value)
        except Exception:
            continue
    return blocks
