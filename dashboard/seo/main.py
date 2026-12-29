#!/usr/bin/env python3
# seo/main.py
# Unstructured Alpha — SEO Web Service
#
# A lightweight FastAPI server that renders server-side HTML for Google to
# crawl. Each ticker and signal gets a properly titled, described, JSON-LD-
# annotated page. Streamlit is an SPA and cannot serve crawlable pages;
# this service fills that gap.
#
# Deployed as a SEPARATE Render web service (see render.yaml).
# Uses the same DATABASE_URL and utils/ package as the main Streamlit app.
#
# Routes:
#   GET /                        → 200 health check (plain text)
#   GET /ticker/{symbol}         → ticker SEO page
#   GET /signals/report          → weekly signal report page
#   GET /signal/{signal_id}      → individual signal SEO page
#   GET /sitemap.xml             → dynamic XML sitemap
#   GET /robots.txt              → robots.txt
#
# Run locally (from dashboard/):
#   uvicorn seo.main:app --reload --port 8502

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from html import escape as _esc   # the brief body is model-written prose from
                                  # the DB, not static config -- it is the one
                                  # thing on these pages that must be escaped
from pathlib import Path

# ── sys.path: ensure dashboard/ is importable ─────────────────────────────────
_here = Path(__file__).resolve().parent.parent   # dashboard/
if str(_here) not in sys.path:
    sys.path.insert(0, str(_here))

# Canonical category display — fixes the "Ai_Infrastructure" raw-enum leak on
# public pages (was `category.title()`). taxonomy is dependency-light.
from utils.taxonomy import category_display, factor_family_name_of  # noqa: E402
from utils.coverage import coverage_tier      # noqa: E402  (honest coverage states, no "—/100 Unknown")
from utils.product_metrics import ACTIVE_SIGNAL_COUNT  # noqa: E402  (metrics SSOT)

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import HTMLResponse, PlainTextResponse, Response, JSONResponse

# ── lazy imports from utils/ (deferred to avoid heavy Streamlit dep at startup)
def _get_config():
    from utils.config import TICKERS, SIGNALS
    return TICKERS, SIGNALS

# init_db() runs create_all + table inspection, which is SLOW (~seconds). It only
# needs to run ONCE per process — not on every request. Calling it per request was
# the dominant cost of the ~4.7s SEO ticker/signal page render. Memoize so the
# first request (or a startup warm-up) pays for it and all later requests reuse
# the already-created pooled engine directly.
_ENGINE_READY = False


def _get_engine():
    global _ENGINE_READY
    from utils.db import engine, score_snapshots, signal_snapshots
    if not _ENGINE_READY:
        from utils.db import init_db
        try:
            init_db()
        except Exception as exc:
            # A fresh process with the database unreachable: 503 (come back),
            # not a 500 -- and not ready, so the next request tries again.
            logging.getLogger(__name__).error("init_db failed: %s", str(exc)[:200])
            raise _db_unavailable() from exc
        _ENGINE_READY = True
    return engine, score_snapshots, signal_snapshots

# ── Constants ─────────────────────────────────────────────────────────────────
BASE_URL      = os.environ.get("SEO_BASE_URL", "https://seo.unstructuredalpha.com")
APP_URL       = os.environ.get("APP_URL", "https://app.unstructuredalpha.com")
SITE_NAME     = "Unstructured Alpha"
BRAND_COLOR   = "#7C3AED"
GREEN         = "#00875A"
RED           = "#C53030"
AMBER         = "#D97706"

app = FastAPI(title="Unstructured Alpha SEO", docs_url=None, redoc_url=None)

from seo.pro_api import router as pro_api_router  # noqa: E402

app.include_router(pro_api_router)

# Public analytics beacon for the marketing site. Kept out of the /api/v1
# namespace on purpose: that prefix is the authenticated Pro API, and this is an
# unauthenticated endpoint anyone may call.
from seo.track_api import router as track_router  # noqa: E402

app.include_router(track_router)

# The weekly public email: sign-up, confirmation, unsubscribe (double opt-in).
from seo.subscribe_api import router as subscribe_router  # noqa: E402

app.include_router(subscribe_router)


# ── Edge caching for the public pages ─────────────────────────────────────────
# Every page here was rendered on every request (0.45-0.9s measured at www on
# 2026-10-07, x-vercel-cache: MISS every time) although the data under them
# changes once a week. Vercel's edge may now keep a public HTML page for a few
# minutes and serve a stale copy while it fetches a fresh one, so a visitor
# almost never waits on the render; browsers still revalidate every time.
# Only successful GET HTML with no Authorization header, and never over a
# route's own Cache-Control (/status says no-store, /og a day).
PAGE_CACHE = "public, max-age=0, s-maxage=600, stale-while-revalidate=86400"


@app.middleware("http")
async def _edge_cache_public_pages(request, call_next):
    response = await call_next(request)
    if (request.method == "GET" and response.status_code == 200
            and "authorization" not in request.headers
            and response.headers.get("content-type", "").startswith("text/html")
            and "cache-control" not in response.headers):
        response.headers["Cache-Control"] = PAGE_CACHE
    return response


# ── Structured logging + per-request correlation id ───────────────────────────
# Installs the JSON stdout handler (idempotent) and tags every request with a
# short correlation id so all log lines for one HTTP request share a `cid`.
# The health probes (/healthz, /readyz) are high-frequency and low-value, so
# their access line is emitted at DEBUG to avoid drowning the logs.
try:
    from utils.observability import (
        configure_logging, set_correlation_id, new_correlation_id, log_event,
        log_startup_diagnostics,
    )
    configure_logging()
    log_startup_diagnostics("seo")  # once-per-process; logs real cgroup CPU/RAM

    @app.middleware("http")
    async def _correlation_and_access_log(request, call_next):
        import time as _t
        import logging as _lg
        cid = request.headers.get("x-request-id") or new_correlation_id()
        set_correlation_id(cid)
        _t0 = _t.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["X-Request-ID"] = cid
            return response
        finally:
            path = request.url.path
            level = _lg.DEBUG if path in ("/healthz", "/readyz") else _lg.INFO
            log_event(
                "http_request", level=level,
                method=request.method, path=path, status=status,
                ms=round((_t.perf_counter() - _t0) * 1000, 1),
            )
except Exception:  # observability must never break the SEO service
    pass


# Warm the DB engine once at startup, in a daemon thread so it never blocks boot
# or the liveness probe. This pays the one-time init_db() cost up front so the
# first real ticker/signal request is already fast (not ~4s slower than the rest).
def _warm_engine_bg():
    try:
        _get_engine()
    except Exception:
        pass


import threading as _threading

if os.getenv("SEO_DISABLE_DB_WARMUP", "").strip().lower() not in {"1", "true", "yes"}:
    _threading.Thread(target=_warm_engine_bg, daemon=True).start()


# ── HTML helpers ──────────────────────────────────────────────────────────────

def _score_color(score: float) -> str:
    if score >= 60:
        return GREEN
    if score <= 40:
        return RED
    return AMBER


def _case_label(score: float) -> str:
    if score >= 65:
        return "Bullish"
    if score <= 35:
        return "Bearish"
    return "Neutral"


def _html_head(
    title: str,
    description: str,
    canonical: str,
    json_ld: str = "",
    robots: str = "",
    archive: bool = False,
) -> str:
    """archive: a page from the retired macro-signal product -- kept for old
    links and subscriber emails, noindex, with a notice pointing to the
    current product."""
    if archive:
        robots = _NOINDEX
    robots_meta = f'\n  <meta name="robots" content="{robots}">' if robots else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="google-site-verification" content="yo8oBRWmMzqG-7dqyFvVGvlR2XzmeofREFA3__o4ZLQ">
  <title>{title}</title>{robots_meta}
  <meta name="description" content="{description}">
  <link rel="canonical" href="{canonical}">

  <!-- Open Graph -->
  <meta property="og:type"        content="website">
  <meta property="og:title"       content="{title}">
  <meta property="og:description" content="{description}">
  <meta property="og:url"         content="{canonical}">
  <meta property="og:site_name"   content="{SITE_NAME}">

  <!-- Twitter Card -->
  <meta name="twitter:card"        content="summary">
  <meta name="twitter:title"       content="{title}">
  <meta name="twitter:description" content="{description}">

  {json_ld}

  <style>
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif;
      background: #0B0D12;
      color: #C8D0E4;
      line-height: 1.6;
    }}
    a {{ color: {BRAND_COLOR}; text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}

    .nav {{
      background: #12151E;
      border-bottom: 1px solid #1E2535;
      padding: 14px 24px;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }}
    .nav-brand {{
      font-size: 0.65rem;
      font-weight: 700;
      letter-spacing: 0.14em;
      text-transform: uppercase;
      color: {BRAND_COLOR};
    }}
    .nav-cta {{
      background: {BRAND_COLOR};
      color: #fff;
      padding: 7px 18px;
      border-radius: 6px;
      font-size: 0.82rem;
      font-weight: 600;
    }}
    .nav-cta:hover {{ text-decoration: none; background: #6D28D9; }}

    .container {{
      max-width: 800px;
      margin: 0 auto;
      padding: 40px 24px 80px;
    }}

    .hero {{
      text-align: center;
      padding: 48px 0 32px;
    }}
    .hero-eyebrow {{
      font-size: 0.65rem;
      font-weight: 700;
      letter-spacing: 0.14em;
      text-transform: uppercase;
      color: #6B7A95;
      margin-bottom: 12px;
    }}
    .hero-ticker {{
      font-size: 2.6rem;
      font-weight: 900;
      color: #E8EEFF;
      letter-spacing: -0.02em;
    }}
    .hero-name {{
      font-size: 1rem;
      color: #6B7A95;
      margin-top: 4px;
    }}

    .score-card {{
      background: #12151E;
      border: 1px solid #1E2535;
      border-radius: 16px;
      padding: 32px;
      text-align: center;
      margin: 32px 0;
    }}
    .score-label {{
      font-size: 0.60rem;
      font-weight: 700;
      letter-spacing: 0.12em;
      text-transform: uppercase;
      color: #6B7A95;
      margin-bottom: 8px;
    }}
    .score-value {{
      font-size: 5rem;
      font-weight: 900;
      line-height: 1;
      letter-spacing: -0.04em;
    }}
    .score-denom {{
      font-size: 1.2rem;
      color: #4A5280;
      font-weight: 600;
    }}
    .score-case {{
      font-size: 1rem;
      font-weight: 700;
      margin-top: 10px;
      text-transform: uppercase;
      letter-spacing: 0.08em;
    }}
    .score-updated {{
      font-size: 0.68rem;
      color: #4A5280;
      margin-top: 10px;
    }}

    .signal-grid {{
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 12px;
      margin: 32px 0;
    }}
    .signal-stat {{
      background: #12151E;
      border: 1px solid #1E2535;
      border-radius: 10px;
      padding: 18px 14px;
      text-align: center;
    }}
    .signal-stat .val {{
      font-size: 1.8rem;
      font-weight: 800;
    }}
    .signal-stat .lbl {{
      font-size: 0.65rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.1em;
      color: #6B7A95;
      margin-top: 4px;
    }}

    .section-head {{
      font-size: 0.60rem;
      font-weight: 700;
      letter-spacing: 0.12em;
      text-transform: uppercase;
      color: #6B7A95;
      margin-bottom: 14px;
      margin-top: 36px;
    }}

    .signal-table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.88rem;
    }}
    .signal-table th {{
      text-align: left;
      font-size: 0.60rem;
      font-weight: 700;
      letter-spacing: 0.10em;
      text-transform: uppercase;
      color: #4A5280;
      padding: 6px 10px;
      border-bottom: 1px solid #1E2535;
    }}
    .signal-table td {{
      padding: 10px 10px;
      border-bottom: 1px solid #1A1E2A;
      color: #B8C0D4;
    }}
    .signal-table tr:last-child td {{ border-bottom: none; }}
    .badge {{
      display: inline-block;
      font-size: 0.65rem;
      font-weight: 700;
      padding: 2px 8px;
      border-radius: 999px;
      text-transform: uppercase;
      letter-spacing: 0.08em;
    }}
    .badge-bull {{ background: #064E3B; color: #34D399; }}
    .badge-bear {{ background: #7F1D1D; color: #FCA5A5; }}
    .badge-neut {{ background: #1E2535; color: #6B7A95; }}
    .badge-na   {{ background: #2A2417; color: #E0B252; }}  /* no data != neutral */

    .cta-block {{
      background: linear-gradient(135deg, #1A1340 0%, #0B0D12 100%);
      border: 1px solid {BRAND_COLOR}44;
      border-radius: 16px;
      padding: 36px 32px;
      text-align: center;
      margin-top: 48px;
    }}
    .cta-block h2 {{
      font-size: 1.3rem;
      font-weight: 800;
      color: #E8EEFF;
      margin-bottom: 10px;
    }}
    .cta-block p {{
      font-size: 0.88rem;
      color: #8892AA;
      margin-bottom: 24px;
      line-height: 1.7;
    }}
    .cta-btn {{
      display: inline-block;
      background: {BRAND_COLOR};
      color: #fff;
      padding: 14px 36px;
      border-radius: 8px;
      font-size: 0.92rem;
      font-weight: 700;
    }}
    .cta-btn:hover {{ text-decoration: none; background: #6D28D9; }}

    .disclaimer {{
      font-size: 0.68rem;
      color: #4A5280;
      text-align: center;
      margin-top: 48px;
      line-height: 1.7;
    }}

    @media (max-width: 600px) {{
      .signal-grid {{ grid-template-columns: 1fr 1fr; }}
      .hero-ticker {{ font-size: 1.8rem; }}
      .score-value  {{ font-size: 3.5rem; }}
    }}
  </style>
</head>
<body>
<nav class="nav">
  <span class="nav-brand">Unstructured Alpha</span>
  <a href="{APP_URL}" class="nav-cta">Open App →</a>
</nav>
""" + (_ARCHIVE_NOTICE if archive else "")


_ARCHIVE_NOTICE = (
    '<aside role="note" style="max-width:780px;margin:18px auto 0;padding:14px 18px;border:1px solid #3a4a6b;'
    'border-radius:12px;background:#121a2c;color:#c9d4ea;font-size:0.9rem;line-height:1.6">'
    '<b style="color:#fff">Archive.</b> This page is from Unstructured Alpha&#39;s earlier macro-signal '
    'product. It is kept for existing links and is not part of the current product, which measures how '
    'stocks and portfolios have moved with interest rates, inflation, the dollar, oil and credit, with '
    'the uncertainty shown. Nothing here is a recommendation. '
    '<a href="/tools" style="color:#9ec1f7">See the current tools</a> · '
    '<a href="/exposure" style="color:#9ec1f7">Every stock&#39;s exposure</a></aside>')


def _html_foot() -> str:
    return f"""
  <p class="disclaimer">
    Scores are derived from macro signals (FRED, EIA, SEC filings, FINRA short interest)
    and updated as new data arrives. This is not financial advice. Past signal accuracy
    does not guarantee future results.<br>
    <a href="{APP_URL}">unstructuredalpha.com</a> · Not financial advice
  </p>
</div></body></html>"""


# ── DB helpers ────────────────────────────────────────────────────────────────

def _latest_ticker_score(engine, score_snapshots, ticker: str) -> dict | None:
    """Return {score, case, snapshot_date} for the most recent snapshot."""
    from sqlalchemy import select
    try:
        with engine.begin() as conn:
            row = conn.execute(
                select(
                    score_snapshots.c.score,
                    score_snapshots.c.case,
                    score_snapshots.c.snapshot_date,
                )
                .where(score_snapshots.c.ticker == ticker.upper())
                .order_by(score_snapshots.c.snapshot_date.desc())
                .limit(1)
            ).mappings().fetchone()
        if row:
            return dict(row)
    except Exception:
        pass
    return None


# Process-local TTL cache for the latest signal statuses. This result is IDENTICAL
# for every ticker/signal page within a snapshot window (snapshots refresh daily
# via cron), yet it was re-queried on every request. 5-min TTL collapses that to
# one query per window per process. Bounded (single entry) — no unbounded growth.
_SIG_STATUS_CACHE: dict[str, object] = {"ts": 0.0, "val": None}
_SIG_STATUS_TTL = 300  # seconds


# A signal can be bullish, bearish or neutral -- or it can have no usable data.
# Only the first three are readings. Collapsing the rest into "neutral" states a
# market view the data does not support, which is worse than saying nothing:
# utils/regime.py exists precisely so these numbers reconcile instead of hiding.
_READINGS = ("bullish", "bearish", "neutral")


def _is_reading(status: str | None) -> bool:
    return status in _READINGS


def _status_badge(status: str | None) -> str:
    if status == "bullish":
        return '<span class="badge badge-bull">&#9650; Bullish</span>'
    if status == "bearish":
        return '<span class="badge badge-bear">&#9660; Bearish</span>'
    if status == "neutral":
        return '<span class="badge badge-neut">&#9679; Neutral</span>'
    return '<span class="badge badge-na">&#9675; No data</span>'


def _latest_signal_statuses(engine, signal_snapshots) -> dict[str, str]:
    """Return {signal_id: status} for the most recent snapshot of each signal.
    Cached process-locally for _SIG_STATUS_TTL seconds (shared across all pages)."""
    import time as _t
    now = _t.time()
    cached = _SIG_STATUS_CACHE.get("val")
    if cached is not None and (now - float(_SIG_STATUS_CACHE["ts"])) < _SIG_STATUS_TTL:
        return cached  # type: ignore[return-value]

    from sqlalchemy import text
    try:
        with engine.begin() as conn:
            # Get the latest row per signal_id using a subquery approach
            rows = conn.execute(
                text("""
                    SELECT DISTINCT ON (signal_id) signal_id, status
                    FROM signal_snapshots
                    ORDER BY signal_id, snapshot_date DESC
                """)
            ).fetchall()
        val = {r[0]: r[1] for r in rows}
        _SIG_STATUS_CACHE["ts"] = now
        _SIG_STATUS_CACHE["val"] = val
        return val
    except Exception:
        # On error, serve slightly-stale cache if we have it rather than empty.
        if cached is not None:
            return cached  # type: ignore[return-value]
        return {}


def _signal_history_30d(engine, signal_snapshots, signal_id: str) -> list[dict]:
    """Return [{snapshot_date, score, status}] for the last 30 days."""
    from sqlalchemy import select
    cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%d")
    try:
        with engine.begin() as conn:
            rows = conn.execute(
                select(
                    signal_snapshots.c.snapshot_date,
                    signal_snapshots.c.score,
                    signal_snapshots.c.status,
                )
                .where(signal_snapshots.c.signal_id == signal_id)
                .where(signal_snapshots.c.snapshot_date >= cutoff)
                .order_by(signal_snapshots.c.snapshot_date.asc())
            ).mappings().fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
def health() -> str:
    return """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="google-site-verification" content="yo8oBRWmMzqG-7dqyFvVGvlR2XzmeofREFA3__o4ZLQ">
  <title>Unstructured Alpha SEO</title>
</head>
<body>OK</body>
</html>"""


# ── Health / readiness / version (observability) ──────────────────────────────
# Liveness ≠ readiness on purpose: /healthz must NEVER depend on the DB or any
# provider, so a data-store hiccup can't make a healthy process look dead and
# trigger a restart loop. /readyz reports dependency health (DB required, Redis
# degraded-not-fatal since the limiter fails open) with STRICT timeouts so the
# check itself can't hang.
def _check_db(timeout: float = 3.0) -> bool:
    import concurrent.futures as _cf
    from sqlalchemy import text

    def _q() -> bool:
        # Use the already-created pooled engine directly — do NOT call init_db()
        # (create_all's table inspection is too slow for a strict health check).
        from utils.db import engine
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        return True

    try:
        with _cf.ThreadPoolExecutor(max_workers=1) as ex:
            ok = bool(ex.submit(_q).result(timeout=timeout))
        _DB_ERROR["kind"] = None
        return ok
    except _cf.TimeoutError:
        _DB_ERROR["kind"] = "timeout"
        return False
    except Exception as exc:
        _DB_ERROR["kind"] = db_error_kind(exc)
        _DB_ERROR["detail"] = scrub_db_error(exc) if _DB_ERROR["kind"].startswith("other") else None
        return False


# Why the database is down, as a fixed category: on 2026-10-27 it was down for
# more than a day and "db: down" was all the service would say. Only the label
# is ever exposed -- never the message, host, user or anything from the URL.
_DB_ERROR: dict = {"kind": None}
_DB_ERROR_KINDS = (
    ("compute_quota_exceeded", ("compute time quota",)),
    # Neon's plan-limit wording seen live on 2026-10-27 (which allowance is in
    # the Neon console: Usage).
    ("quota_exceeded", ("exceeded the quota",)),
    ("data_transfer_quota_exceeded", ("data transfer quota",)),
    ("storage_quota_exceeded", ("storage quota", "project size limit", "disk full", "no space left")),
    ("endpoint_disabled", ("endpoint is disabled", "endpoint has been disabled", "endpoint is suspended")),
    ("auth_failed", ("password authentication failed", "authentication failed", 'role "', "no pg_hba")),
    ("project_not_found", ("endpoint could not be found", "endpoint not found", "project not found",
                           'database "')),
    ("dns", ("could not translate host name", "name or service not known", "nodename nor servname")),
    ("too_many_connections", ("too many connections", "too many clients", "remaining connection slots")),
    ("ssl", ("ssl",)),
    ("refused", ("connection refused",)),
    ("timeout", ("timeout expired", "timed out", "timeout")),
)


def scrub_db_error(exc: BaseException) -> str:
    """The error's own words with every identifier removed: anything quoted,
    URLs, hostnames, IP addresses, Neon endpoint ids, ports, user= / key=value
    pairs. Shown only for an unrecognised error, so it can be named and added
    to _DB_ERROR_KINDS. libpq never puts a password in these messages."""
    import re as _re
    s = str(getattr(exc, "orig", None) or exc)
    s = _re.sub(r"\(Background on this error.*", "", s, flags=_re.S)
    s = _re.sub(r'"[^"]*"|\'[^\']*\'', "<x>", s)
    s = _re.sub(r"\b[a-z][a-z0-9+.-]*://\S+", "<url>", s, flags=_re.I)
    s = _re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}\b|\b[0-9a-f:]{6,}:[0-9a-f:]+\b", "<ip>", s, flags=_re.I)
    s = _re.sub(r"\bep-[a-z0-9-]+", "<endpoint>", s, flags=_re.I)
    s = _re.sub(r"\b(?:[a-z0-9-]+\.)+[a-z]{2,}\b", "<host>", s, flags=_re.I)
    s = _re.sub(r"\b\w+=\S+", "<kv>", s)
    s = _re.sub(r"\bport \d+", "port <n>", s, flags=_re.I)
    return " ".join(s.split())[:200]


def db_error_kind(exc: BaseException) -> str:
    """A fixed label for a database connection error; 'other' if unrecognised."""
    msg = f"{type(exc).__name__}: {exc}".lower()
    for kind, needles in _DB_ERROR_KINDS:
        if any(n in msg for n in needles):
            return kind
    return "other:" + type(exc).__name__[:40]


@app.get("/healthz")
def healthz() -> dict:
    """Liveness — the process is up. No external dependencies."""
    return {"status": "ok"}


@app.get("/readyz")
def readyz() -> JSONResponse:
    """Readiness — can we serve real traffic? DB is required; Redis down is
    degraded (limiter fails open) but not fatal."""
    db_ok = _check_db(3.0)
    try:
        from utils.ratelimit import redis_ping
        r = redis_ping(1.5)  # True / False / None
    except Exception:
        r = None
    redis_state = "up" if r else ("not_configured" if r is None else "down")
    ready = db_ok  # DB is the hard requirement
    body = {"ready": ready, "db": "up" if db_ok else "down", "redis": redis_state}
    if not db_ok and _DB_ERROR.get("kind"):
        body["db_error"] = _DB_ERROR["kind"]
        if _DB_ERROR.get("detail"):
            body["db_error_detail"] = _DB_ERROR["detail"]
    return JSONResponse(body, status_code=200 if ready else 503)


@app.get("/version")
def version() -> dict:
    """Deployment diagnostic — current commit SHA (Render injects it)."""
    return {
        "service": "unstructured-alpha-seo",
        "commit": (os.getenv("RENDER_GIT_COMMIT", "") or "unknown")[:12],
        "signals": ACTIVE_SIGNAL_COUNT,
    }


@app.get("/status")
def pipeline_status() -> JSONResponse:
    """Where the weekly pipelines actually are, readable without Render access.

    Added after a run that "succeeded" left the library at 152 of ~500
    companies, all a week old, and the only way to tell was opening pages one
    by one. Counts and dates only -- no readings, no prices.
    """
    from cron.measure_library import load_constituents, load_midcaps
    from utils import stock_library
    from utils import track_record as tr

    _get_engine()
    # Five minutes, not hours: this is what is checked right after a run.
    stocks = _cached(("status_latest",), lambda: stock_library.latest(limit=5000), ttl=300)
    index = {t for t, _ in load_constituents()}
    midcaps = {t for t, _ in load_midcaps()}
    from utils.funds import funds as _funds
    measured = [str(s.get("measured_at") or "") for s in stocks if s.get("measured_at")]
    data_through = [str(s.get("as_of") or "") for s in stocks if s.get("as_of")]
    try:
        study = _cached(("status_study",), tr.latest, ttl=300)
    except Exception:
        study = None
    body = {
        "library": {
            "stocks": len(stocks),
            "index_size": len(index),
            "index_measured": len(index & {s["ticker"] for s in stocks}),
            "midcap_size": len(midcaps),
            "midcap_measured": len(midcaps & {s["ticker"] for s in stocks}),
            "funds_size": len(_funds()),
            "funds_measured": len(set(_funds()) & {s["ticker"] for s in stocks}),
            "newest_measured_at": max(measured) if measured else None,
            "oldest_measured_at": min(measured) if measured else None,
            "data_through": max(data_through) if data_through else None,
        },
        "track_record": ({
            "published": bool(study.get("available")),
            "computed_at": study.get("computed_at"),
            "stocks": study.get("n_stocks"),
            "universe": study.get("universe"),
            "stopped": study.get("stopped"),
        } if study else {"published": False}),
        "calendar": _calendar_status(),
        "catalysts": _catalyst_status(),
        "commit": (os.getenv("RENDER_GIT_COMMIT", "") or "unknown")[:12],
    }
    return JSONResponse(body, headers={"Cache-Control": "no-store"})


def _calendar_status() -> dict:
    """Per catalyst event type: how many past dates, the latest and the next (utils/event_calendar)."""
    try:
        from datetime import date as _date

        from utils import event_calendar as ec
        today = _date.today()
        cal = _cached(("status_calendar",), lambda: ec.calendar(today), ttl=300)
        out = {}
        for key, rows in cal.items():
            past = [r["date"] for r in rows if r["kind"] == "released"]
            nxt = [r["date"] for r in rows if r["kind"] == "scheduled" and r["date"] >= today.isoformat()]
            out[key] = {"past": len(past), "last": max(past) if past else None, "next": min(nxt) if nxt else None}
        return out
    except Exception as exc:
        return {"error": type(exc).__name__}


def _catalyst_status() -> dict:
    """What the weekly catalyst jobs last stored: the calendar refresh's newest write
    (cron/refresh_event_calendar.py) and the reactions (cron/measure_catalysts.py).
    None where a job has not stored anything yet, so a run that silently did nothing shows."""
    try:
        from sqlalchemy import func, select

        from utils import db

        def q():
            with db.engine.begin() as conn:
                cal = conn.execute(select(func.max(db.event_dates.c.updated_at))).scalar()
                t = db.catalyst_reactions
                rows, stocks, hits, on = conn.execute(select(
                    func.count(), func.count(func.distinct(t.c.ticker)),
                    func.sum(func.cast(t.c.catalyst, db.Integer)), func.max(t.c.measured_on))).one()
            return {"calendar_refreshed_at": cal, "reactions_rows": int(rows or 0), "reactions_stocks": int(stocks or 0),
                    "catalysts": int(hits or 0), "reactions_measured_on": on}
        return _cached(("status_catalysts",), q, ttl=300)
    except Exception as exc:
        return {"error": type(exc).__name__}


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots_txt() -> str:
    # /compare?a=X&b=Y is one page per pair of 545 tickers -- a crawl trap
    # (2,759 crawler requests in one day, 2026-11-09). Each pair page already
    # names /compare as its canonical; /compare itself stays crawlable.
    return f"""User-agent: *
Allow: /
Disallow: /compare?

Sitemap: {BASE_URL}/sitemap.xml
"""


@app.get("/sitemap.xml")
def sitemap_xml():
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    urls = [
        f"  <url><loc>{BASE_URL}/</loc><changefreq>daily</changefreq><priority>1.0</priority></url>",
    ]
    # The macro-signal pages (/signals/report, /signal/*, /brief) are the
    # retired product: still served for old links and subscriber emails, but
    # noindex and not listed. See _ARCHIVE_NOTICE.

    # With the library unreadable, every stock, force and sector URL would drop
    # out of the list; a 503 keeps search engines on the last good sitemap.
    _exposure_stocks()
    try:
        _get_engine()
        from utils.exposure_pages import sitemap_urls
        urls.extend(sitemap_urls(_exposure_stocks(), BASE_URL))
    except Exception:
        pass  # a sitemap without the exposure pages still beats a 500

    try:
        _get_engine()
        from utils import earnings_pages as _ep
        from utils.week_ahead import today_ny as _tny
        _ern = _earnings_data()[1]
        if _ern:
            urls.extend(_ep.sitemap_urls(_ern, BASE_URL, _tny()))
    except Exception:
        pass  # the earnings pages are an addition; the rest of the sitemap stands without them
    try:
        _get_engine()
        from utils.force_pages import force_sitemap_urls
        urls.extend(force_sitemap_urls(_exposure_stocks(), BASE_URL))
        from utils.when_pages import when_sitemap_urls
        urls.extend(when_sitemap_urls(_exposure_stocks(), BASE_URL))
    except Exception:
        pass
    urls.append(f"  <url><loc>{BASE_URL}/tax-loss</loc><changefreq>monthly</changefreq><priority>0.9</priority></url>")   # www's own page
    try:
        from utils import crash_pages as _cp
        urls.extend(_cp.sitemap_urls(_crashes(), BASE_URL, _fund_set()))
    except Exception:
        pass  # likewise for the force pages
    try:
        if _exposure_stocks():   # an empty explorer is noindex
            urls.append(f"  <url><loc>{BASE_URL}/xray</loc><lastmod>{today}</lastmod>"
                        "<changefreq>weekly</changefreq><priority>0.9</priority></url>")
            urls.append(f"  <url><loc>{BASE_URL}/explore</loc><lastmod>{today}</lastmod>"
                        "<changefreq>weekly</changefreq><priority>0.8</priority></url>")
            urls.append(f"  <url><loc>{BASE_URL}/scenario</loc><lastmod>{today}</lastmod>"
                        "<changefreq>weekly</changefreq><priority>0.7</priority></url>")
            urls.append(f"  <url><loc>{BASE_URL}/heatmap</loc><lastmod>{today}</lastmod>"
                        "<changefreq>weekly</changefreq><priority>0.7</priority></url>")
            urls.append(f"  <url><loc>{BASE_URL}/map</loc><lastmod>{today}</lastmod>"
                        "<changefreq>weekly</changefreq><priority>0.7</priority></url>")
            urls.append(f"  <url><loc>{BASE_URL}/compare</loc><lastmod>{today}</lastmod>"
                        "<changefreq>weekly</changefreq><priority>0.6</priority></url>")
            urls.append(f"  <url><loc>{BASE_URL}/guess</loc><lastmod>{today}</lastmod>"
                        "<changefreq>daily</changefreq><priority>0.6</priority></url>")
            urls.append(f"  <url><loc>{BASE_URL}/quiz</loc><lastmod>{today}</lastmod>"
                        "<changefreq>daily</changefreq><priority>0.6</priority></url>")
    except Exception:
        pass
    try:
        from utils.funds import funds as _funds
        if set(_funds()) & {s["ticker"] for s in _exposure_stocks()}:   # an empty /etfs is noindex
            urls.append(f"  <url><loc>{BASE_URL}/etfs</loc><lastmod>{today}</lastmod>"
                        "<changefreq>weekly</changefreq><priority>0.8</priority></url>")
        from utils.funds import MARKET_TRACKERS
        for t in sorted(MARKET_TRACKERS):   # pages that explain why they have no readings
            urls.append(f"  <url><loc>{BASE_URL}/exposure/{t}</loc>"
                        "<changefreq>monthly</changefreq><priority>0.5</priority></url>")
    except Exception:
        pass
    urls.append(f"  <url><loc>{BASE_URL}/tools</loc><lastmod>{today}</lastmod>"
                "<changefreq>weekly</changefreq><priority>0.8</priority></url>")
    urls.append(f"  <url><loc>{BASE_URL}/learn</loc>"
                "<changefreq>monthly</changefreq><priority>0.7</priority></url>")
    try:
        from utils.sector_pages import members_of as _members, sectors as _sectors, slug as _slug
        _st = _exposure_stocks()
        _live = [x for x in _sectors() if _members(x, _st)]
        if _live:   # an empty sector page is noindex; don't advertise it
            urls.append(f"  <url><loc>{BASE_URL}/sectors</loc><lastmod>{today}</lastmod>"
                        "<changefreq>weekly</changefreq><priority>0.7</priority></url>")
            urls.extend(f"  <url><loc>{BASE_URL}/sectors/{_slug(x)}</loc><lastmod>{today}</lastmod>"
                        "<changefreq>weekly</changefreq><priority>0.6</priority></url>" for x in _live)
    except Exception:
        pass
    try:
        from utils import stock_library as _lib
        from utils.changes_page import changes as _changes
        _c = _changes(_exposure_stocks(), _previous())
        if _c["compared"]:   # with nothing to compare the page is noindex
            urls.append(f"  <url><loc>{BASE_URL}/changes</loc><lastmod>{_c['as_of']}</lastmod>"
                        "<changefreq>weekly</changefreq><priority>0.6</priority></url>")
    except Exception:
        pass
    try:
        _run = _study()
        if _run and _run.get("available"):   # an unpublished page is noindex
            urls.append(f"  <url><loc>{BASE_URL}/evidence</loc>"
                        f"<lastmod>{str(_run.get('computed_at') or today)[:10]}</lastmod>"
                        "<changefreq>monthly</changefreq><priority>0.8</priority></url>")
    except Exception:
        pass

    # /ticker/* is not listed: those pages are the retired Confluence Score.
    # A measured stock's /ticker URL 301s to its /exposure page (listed above);
    # the rest are noindex. See ticker_page. /signal/* likewise: archive pages.

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls)
        + "\n</urlset>"
    )
    return Response(content=xml, media_type="application/xml")


# ── Exposure pages: the current product, one crawlable page per measured stock ──
# Read from the stock library (utils/stock_library.py). Only a stock that has
# been measured gets a page; anything else is a 404, never an estimated one.
# The library changes once a week (the Tuesday run), so reads are cached for
# hours, not minutes. On 2026-10-27 Neon refused all connections: "Your account
# or project has exceeded the quota". With every stock page, preview image and
# embed querying the database per request and the shared copy expiring every
# 15 minutes, crawler traffic left the compute almost never idle long enough to
# scale to zero. A fresh run shows within _LIB_TTL.
_LIB_TTL = 24 * 3600     # the library changes weekly; a Tuesday run shows within a day
_EXPOSURE_TTL = _LIB_TTL
_exposure_cache: dict = {}

# ...and no later than this, without asking the database anything: a copy taken
# before the weekly run (grow-universe, Tuesday 03:00 UTC; ~45 minutes measured
# on 2026-12-01, 75 at most, then the smaller jobs) is dropped once this time
# has passed. On 2026-12-01 the run had 941 stocks stored by 03:32 while every
# public page, /proven and /exposure.csv still served 545 from the previous
# day's copy. A late or failed run still falls back to _LIB_TTL.
LIB_REFRESH_WEEKDAY, LIB_REFRESH_HOUR = 1, 5     # Tuesday 05:30 UTC
LIB_REFRESH_MINUTE = 30


def _last_refresh(now):
    """The most recent weekly refresh boundary at or before `now` (aware UTC)."""
    from datetime import timedelta
    b = now.replace(hour=LIB_REFRESH_HOUR, minute=LIB_REFRESH_MINUTE, second=0, microsecond=0)
    b -= timedelta(days=(now.weekday() - LIB_REFRESH_WEEKDAY) % 7)
    return b if b <= now else b - timedelta(days=7)


def _lib_fresh(stored_mono: float, ttl: float = _LIB_TTL, *, mono=None, now=None) -> bool:
    """A library copy stored at monotonic time `stored_mono` is still good: younger
    than ttl and not taken before the latest weekly refresh boundary."""
    import time
    from datetime import datetime, timedelta, timezone
    mono = time.monotonic() if mono is None else mono
    now = datetime.now(timezone.utc) if now is None else now
    age = mono - stored_mono
    if age >= ttl:
        return False
    return now - timedelta(seconds=age) >= _last_refresh(now)


def _cached(key, fn, ttl: float = _LIB_TTL):
    """fn() through the shared cache. Empty answers are not kept: they may be an
    outage, and a stock measured a minute later must not stay hidden."""
    import time
    hit = _exposure_cache.get(key)
    if hit and (_lib_fresh(hit[0], ttl) if ttl >= _LIB_TTL else time.monotonic() - hit[0] < ttl):
        return hit[1]
    val = fn()
    if val:
        _exposure_cache[key] = (time.monotonic(), val)
    return val


def _history(symbol: str) -> list:
    """One stock's weeks, from a single daily read of every stock's history.
    Crawlers fetch the 545 stock pages at all hours; a query per page (even
    cached per stock) kept Neon awake about 60% of the day and on course to
    exhaust its monthly quota again (measured 2026-11-09). A stock not in the
    daily copy -- measured since -- is looked up on its own."""
    from utils import stock_library
    found = _cached(("all_histories",), stock_library.all_histories).get(symbol)
    return found or _cached(("history", symbol), lambda: stock_library.history(symbol))


def _study():
    from utils import track_record as _tr
    return _cached(("track_record",), _tr.latest)


def _previous() -> list:
    from utils import stock_library
    return _cached(("previous",), stock_library.previous)


_NOINDEX = "noindex, follow"


def _measured(symbol: str) -> bool:
    """True if the stock library has an exposure page for this symbol."""
    try:
        _get_engine()
        return any(s["ticker"] == symbol for s in _exposure_stocks())
    except Exception:
        return False   # a library outage must not take the old pages down too


# A database outage must never read as "nothing has been measured". The library
# functions return [] on any error, so an empty answer is checked against the
# database: if it cannot be reached, the last good copy is served (stale beats a
# false empty page), and with no copy the answer is 503 + Retry-After -- which
# tells search engines to come back, where a 404 or an empty 200 tells them the
# pages are gone. Live on 2026-10-27 the database was unreachable and every
# stock page answered 404.
def _db_unavailable() -> HTTPException:
    return HTTPException(status_code=503, headers={"Retry-After": "600"},
                         detail="Temporarily unavailable: the data store cannot be reached. Please try again shortly.")


def _set_snapshot_notice(stocks: list[dict] | None) -> None:
    """Say on every page that the stored copy is being served, and through when."""
    from utils.exposure_pages import SITE_NOTICE, _date, data_week
    if stocks is None:
        SITE_NOTICE["html"] = ""
        return
    week = data_week(s.get("as_of") for s in stocks)
    SITE_NOTICE["html"] = ("<b>Live data is temporarily unavailable.</b> These are the stored readings"
                           + (f" with data through {_date(week)}" if week else "")
                           + "; they will update when the service is back.")


def _exposure_stocks() -> list[dict]:
    """Newest stored week of every measured stock, cached for a few minutes.
    Through a database outage: the in-memory copy, else the last good copy in
    Redis (utils/library_snapshot.py) with a notice, else 503."""
    import time

    from utils import library_snapshot

    hit = _exposure_cache.get("__all__")
    if hit and _lib_fresh(hit[0], _EXPOSURE_TTL):
        return hit[1]
    from utils import stock_library
    stocks = stock_library.latest(limit=5000)
    if not stocks and not _check_db(2.0):
        if hit and hit[1]:
            return hit[1]
        snap = library_snapshot.load()
        if snap:
            _set_snapshot_notice(snap[1])
            _exposure_cache["__all__"] = (time.monotonic(), snap[1])
            return snap[1]
        raise _db_unavailable()
    _set_snapshot_notice(None)
    _exposure_cache["__all__"] = (time.monotonic(), stocks)
    library_snapshot.save(stocks)     # refreshed at most once per cache period
    return stocks


@app.get("/landing.json")
def landing_json():
    """The landing page's live demo: per core force, the stocks that moved
    most each way in a way that held up. Small, cached at the edge."""
    from fastapi.responses import JSONResponse
    from utils.landing_data import landing_data

    _get_engine()
    return JSONResponse(landing_data(_exposure_stocks()), headers={
        "Cache-Control": "public, max-age=300, s-maxage=600, stale-while-revalidate=86400"})


@app.get("/palette.js")
def palette_script():
    """The command palette, one script for the landing and every public page
    (utils/palette.py). Its lists come from the code, so it changes with a deploy."""
    from fastapi.responses import Response
    from utils.palette import palette_js

    return Response(palette_js(), media_type="application/javascript", headers={
        "Cache-Control": "public, max-age=600, s-maxage=3600, stale-while-revalidate=86400"})


@app.get("/xray.json")
def xray_json():
    """What the landing page's live X-ray needs: every stock and fund's five
    core readings (with whether each held up) and the S&P 500 trackers."""
    from fastapi.responses import JSONResponse
    from utils.xray_page import xray_data

    _get_engine()
    return JSONResponse(xray_data(_exposure_stocks()), headers={
        "Cache-Control": "public, max-age=300, s-maxage=3600, stale-while-revalidate=86400"})


@app.get("/exposure.csv")
def exposure_csv():
    """Every reading on record, one row per stock and force, for anyone who
    wants to work with the numbers. Same figures as the pages: nothing
    unmeasured is filled in, and the evidence label travels with each row."""
    import csv
    import io

    from fastapi.responses import Response
    from utils.force_pages import ALL_FORCES
    from utils.sector_pages import sector_by_ticker

    _get_engine()
    order = {f.key: i for i, f in enumerate(ALL_FORCES)}
    sectors = sector_by_ticker()
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["ticker", "name", "sector", "data_through", "force", "force_label", "shock",
                "typical_weekly_move_pct", "range90_low_pct", "range90_high_pct", "evidence"])
    labels = {f.key: (f.label, f.shock_phrase) for f in ALL_FORCES}
    for s in sorted(_exposure_stocks(), key=lambda s: s["ticker"]):
        for key, e in sorted((s.get("exposures") or {}).items(), key=lambda kv: order.get(kv[0], 99)):
            if key not in labels:
                continue
            w.writerow([s["ticker"], s.get("name") or "", sectors.get(s["ticker"], ""),
                        str(s.get("as_of") or "")[:10], key, labels[key][0], labels[key][1],
                        f'{e["impact"]:.4f}', f'{e["low"]:.4f}', f'{e["high"]:.4f}', e.get("evidence") or ""])
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": 'attachment; filename="unstructured-alpha-exposures.csv"',
        "Cache-Control": "public, max-age=0, s-maxage=3600, stale-while-revalidate=86400"})


@app.get("/exposure", response_class=HTMLResponse)
def exposure_hub():
    from utils.exposure_pages import hub_page_html

    _get_engine()
    return HTMLResponse(hub_page_html(_exposure_stocks(), BASE_URL, APP_URL))


@app.get("/proven", response_class=HTMLResponse)
def proven_page():
    """Proven findings: Clear readings on the forces that held up on unseen weeks."""
    from utils.exposure_pages import proven_page_html

    _get_engine()
    return HTMLResponse(proven_page_html(_exposure_stocks(), BASE_URL, APP_URL))


@app.get("/exposure/{symbol}", response_class=HTMLResponse)
def exposure_page(symbol: str):
    from utils import stock_library
    from utils.exposure_pages import SYMBOL_RE, lead_factor, stock_page_html

    canonical = symbol.upper().strip()
    if not SYMBOL_RE.match(canonical):
        raise HTTPException(status_code=404, detail="Not a ticker symbol.")
    if symbol != canonical:
        # One URL per stock: /exposure/xom and /exposure/XOM must not be two pages.
        from fastapi.responses import RedirectResponse
        return RedirectResponse(f"/exposure/{canonical}", status_code=301)
    symbol = canonical
    _get_engine()
    from utils.funds import MARKET_TRACKERS
    if symbol in MARKET_TRACKERS:
        # Never measured, by design: the market is the baseline. A page that
        # says so, rather than a 404 for the most-searched tickers there are.
        from utils.ticker_fallback import tracker_page_html
        return HTMLResponse(tracker_page_html(symbol, _exposure_stocks(), BASE_URL, APP_URL))
    history = _history(symbol)
    if not history and not _check_db(2.0):
        # An outage is not "not measured": the stored copy if there is one
        # (its newest week only), otherwise 503.
        history = [s for s in _exposure_stocks() if s.get("ticker") == symbol][:1]
    if not history:
        from utils.ticker_fallback import missing_page_html
        return HTMLResponse(missing_page_html(symbol, _exposure_stocks(), BASE_URL, APP_URL), status_code=404)
    rec = history[0]
    lead = lead_factor(rec)
    related = []
    if lead:
        ranked = stock_library.ranked(lead, n=6, stocks=_exposure_stocks())
        related = [r for side in ("up", "down")
                   for r in [r for r in ranked[side] if r["ticker"] != symbol][:5]]
    try:
        from utils import track_record as _tr
        held = _tr.persistence(_study())
    except Exception:
        held = {}
    try:
        from utils.compare_page import similar
        alike = similar(symbol, _exposure_stocks())
    except Exception:
        alike = []
    try:
        from utils.sector_pages import peer_medians
        peers = peer_medians(symbol, _exposure_stocks())
    except Exception:
        peers = None
    from utils.exposure_pages import data_week
    week = data_week(s.get("as_of") for s in _exposure_stocks())
    try:
        from datetime import date as _date

        from utils import catalyst_ui as _cui
        from utils import catalysts as _cat
        from utils.exposure_pages import app_link
        _rows, _ = _cached(f"catalysts:{symbol}", lambda: _cat.for_ticker(symbol), ttl=3600)
        catalyst = _cui.public_line_html(symbol, _rows, _date.today(),
                                         app_link(APP_URL, "/catalysts", f"{BASE_URL}/exposure/{symbol}", t=symbol))
    except Exception:
        catalyst = ""
    try:
        from utils import crash_pages as _cp
        _every = _crashes()
        catalyst += _cp.exposure_line_html(symbol, _every.get(symbol), {})
    except Exception:
        pass
    return HTMLResponse(stock_page_html(symbol, rec, history, related, BASE_URL, APP_URL, held, alike,
                                        peers, library_week=week, universe=_exposure_stocks(), catalyst=catalyst))


@app.get("/catalysts", response_class=HTMLResponse)
def catalysts_page():
    """Scheduled catalysts: coming events with the market's own reaction, and what passed the tests."""
    from datetime import date as _date

    from utils import catalyst_ui as _cui
    from utils import catalysts as _cat
    from utils import event_calendar as _ec
    from utils.exposure_pages import _shell, app_link

    today = _date.today()
    canonical = f"{BASE_URL}/catalysts"
    rows = _cat.market_rows(_cat.load_summary(), _cat.next_dates(_cached("catalysts:calendar",
                                                                         lambda: _ec.calendar(today), ttl=3600), today))
    summary = _cat.load_summary()
    body = _cui.public_hub_body(rows, today, app_link(APP_URL, "/catalysts", canonical),
                                [_cat.label(k) for k in _cat.shown_types(summary)])
    title = "Scheduled catalysts, measured — Unstructured Alpha"
    desc = ("Which scheduled events (jobs reports, Fed decisions, earnings) have measurably moved individual stocks "
            "beyond the market since 2015, how much, and when each happens next.")
    ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc, "url": canonical}
    return HTMLResponse(_shell(title, desc, canonical, ld, body, APP_URL))


def _earnings_data():
    """(published dates, every stock's reactions, {ticker: (name, sector)}): the
    earnings pages' inputs, each cached so a page view makes no database call."""
    from utils import catalysts as _cat
    from utils import earnings_calendar as _ecal
    rows = _cached("earnings:rows", lambda: _ecal.all_rows(cached=False), ttl=1800)
    reactions = _cached("earnings:reactions", lambda: {t: v for t, v in _cat.load_reactions()[0].items()
                                                       if "earnings" in v}, ttl=3600)
    return rows, reactions, _cat.universe()


@app.get("/earnings", response_class=HTMLResponse)
def earnings_hub():
    """Measured stocks reporting in the next 30 days, with their earnings-day moves."""
    from utils import earnings_pages as ep
    from utils.week_ahead import today_ny

    _get_engine()
    rows, reactions, uni = _earnings_data()
    today = today_ny()
    names = {t: v[0] for t, v in uni.items()}
    return HTMLResponse(ep.hub_page_html(ep.hub_rows(rows, reactions, names, today), today, BASE_URL, APP_URL))


@app.get("/earnings/{symbol}", response_class=HTMLResponse)
def earnings_page(symbol: str):
    """One stock's next earnings date and how much it has moved on earnings."""
    from utils import catalysts as _cat
    from utils import earnings_pages as ep
    from utils.exposure_pages import SYMBOL_RE
    from utils.week_ahead import today_ny

    canonical = symbol.upper().strip()
    if not SYMBOL_RE.match(canonical):
        raise HTTPException(status_code=404, detail="Not a ticker symbol.")
    if symbol != canonical:
        from fastapi.responses import RedirectResponse
        return RedirectResponse(f"/earnings/{canonical}", status_code=301)
    _get_engine()
    rows, reactions, uni = _earnings_data()
    if canonical not in reactions:
        raise HTTPException(status_code=404, detail=f"{canonical}'s earnings moves have not been measured.")
    name, sector = uni.get(canonical, ("", ""))
    row = rows.get(canonical)
    upcoming = row if row and row["date"] >= today_ny().isoformat() else None
    try:
        last = _cat.last_earnings(canonical)
    except Exception:
        last = None
    try:
        from utils.earnings_watch import form_html
        signup = form_html(canonical, bool(upcoming and upcoming.get("confirmed") is True
                                           and not upcoming.get("end_date")))
    except Exception:
        signup = ""
    return HTMLResponse(ep.stock_page_html(canonical, name, sector, upcoming, reactions[canonical]["earnings"], last,
                                           _cat.peer_share(reactions, canonical), BASE_URL, APP_URL, signup))


@app.get("/calendar/{name}")
def calendar_feed(name: str):
    """Investor Pro's private calendar feed (utils/calendar_feed.py). The token in the
    URL is the only key: unknown tokens get a 404, and nothing here logs the token."""
    from fastapi.responses import Response
    from utils import calendar_feed as cf
    from utils import catalysts as _cat
    from utils import event_calendar as _ec
    from utils.week_ahead import today_ny

    if not name.endswith(".ics"):
        raise HTTPException(status_code=404, detail="Not a calendar.")
    _get_engine()
    today = today_ny()
    rows, reactions, uni = _earnings_data()
    body = cf.feed_for(name[:-4], today, APP_URL, earnings=rows, reactions=reactions, summary=_cat.load_summary(),
                       calendar=_cached("catalysts:calendar", lambda: _ec.calendar(today), ttl=3600),
                       names={t: v[0] for t, v in uni.items()})
    if body is None:
        raise HTTPException(status_code=404, detail="No such calendar.")
    return Response(body, media_type="text/calendar; charset=utf-8", headers={
        "Cache-Control": "private, max-age=1800", "X-Robots-Tag": "noindex, nofollow",
        "Content-Disposition": 'inline; filename="unstructured-alpha.ics"'})


@app.get("/embed/{symbol}", response_class=HTMLResponse)
def embed_card(symbol: str):
    """A small, script-free card for one stock that other sites can iframe."""
    from utils import stock_library
    from utils.embed_page import embed_card_html
    from utils.exposure_pages import SYMBOL_RE

    canonical = symbol.upper().strip()
    if not SYMBOL_RE.match(canonical):
        raise HTTPException(status_code=404, detail="Not a ticker symbol.")
    if symbol != canonical:
        from fastapi.responses import RedirectResponse
        return RedirectResponse(f"/embed/{canonical}", status_code=301)
    _get_engine()
    history = _history(canonical)
    if not history:
        raise HTTPException(status_code=404, detail=f"{canonical} has not been measured yet.")
    return HTMLResponse(embed_card_html(canonical, history[0], BASE_URL))


_og_cache: dict = {}


def _crash_og(what: str):
    from fastapi.responses import Response
    from utils import crash_pages as cp
    from utils.og_image import crash_og_png
    every = _crashes_or_503()
    market = (every.get(cp.MARKET) or {}).get("crashes") or {}
    rec = every.get(cp.MARKET if what in cp.YEARS else what)
    if not rec or not market:
        raise HTTPException(status_code=404, detail="No crash history for that.")
    key = ("crash", what, rec["through"])
    png = _og_cache.get(key)
    if png is None:
        png = crash_og_png("S&P 500" if what in cp.YEARS else what, rec["crashes"], market, cp.YEARS.get(what))
        if len(_og_cache) >= 64:
            _og_cache.pop(next(iter(_og_cache)))
        _og_cache[key] = png
    return Response(png, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/og/{name}")
def og_image(name: str):
    """The 1200x630 preview a stock page shows when shared. Cached in memory
    per stock and week (a few dozen KB each, capped), and by browsers and
    link-preview crawlers for a day."""
    from fastapi.responses import Response
    from utils import stock_library
    from utils.exposure_pages import SYMBOL_RE
    from utils.og_image import stock_og_png

    if not name.endswith(".png"):
        raise HTTPException(status_code=404, detail="Not an image.")
    # Page cards, not tickers: /proven and the evidence the app links share.
    if name in ("proven.png", "evidence.png"):
        from utils.og_image import evidence_og_png, proven_og_png
        if name == "evidence.png":
            png = evidence_og_png()
        else:
            _get_engine()
            stocks = _exposure_stocks()
            key = ("__proven__", max((str(x.get("as_of") or "") for x in stocks), default=""), len(stocks))
            png = _og_cache.get(key)
            if png is None:
                png = proven_og_png(stocks)
                _og_cache[key] = png
        return Response(png, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})
    if name.startswith("crash-"):
        return _crash_og(name[6:-4])
    symbol = name[:-4]
    canonical = symbol.upper().strip()
    if not SYMBOL_RE.match(canonical):
        raise HTTPException(status_code=404, detail="Not a ticker symbol.")
    if symbol != canonical:
        from fastapi.responses import RedirectResponse
        return RedirectResponse(f"/og/{canonical}.png", status_code=301)
    _get_engine()
    history = _history(canonical)
    if not history:
        raise HTTPException(status_code=404, detail=f"{canonical} has not been measured yet.")
    rec = history[0]
    key = (canonical, str(rec.get("as_of")))
    png = _og_cache.get(key)
    if png is None:
        png = stock_og_png(canonical, rec)
        if len(_og_cache) >= 64:
            _og_cache.pop(next(iter(_og_cache)))
        _og_cache[key] = png
    return Response(png, media_type="image/png",
                    headers={"Cache-Control": "public, max-age=86400"})


# ── Force pages: every stock on record, read one economic force at a time ────
@app.get("/heatmap", response_class=HTMLResponse)
def heatmap_page():
    """The market heatmap: every stock as a tile, coloured by one force."""
    from utils.heatmap_page import heatmap_page_html

    _get_engine()
    return HTMLResponse(heatmap_page_html(_exposure_stocks(), BASE_URL, APP_URL))


@app.get("/map", response_class=HTMLResponse)
def map_page():
    """The stock map: every stock placed on any two forces at once."""
    from utils.map_page import map_page_html

    _get_engine()
    return HTMLResponse(map_page_html(_exposure_stocks(), BASE_URL, APP_URL))


@app.get("/scenario", response_class=HTMLResponse)
def scenario_page():
    """Build a scenario: move all five core forces at once."""
    from utils.scenario_page import scenario_page_html

    _get_engine()
    return HTMLResponse(scenario_page_html(_exposure_stocks(), BASE_URL, APP_URL))


@app.get("/mylist", response_class=HTMLResponse)
def my_list_page():
    """My list: saved stocks side by side, kept in the visitor's browser."""
    from utils.list_page import list_page_html

    _get_engine()
    return HTMLResponse(list_page_html(_exposure_stocks(), BASE_URL, APP_URL))


@app.get("/explore", response_class=HTMLResponse)
def explore_page():
    """What if? Move one force, see which stocks moved most with it."""
    from utils import track_record as tr
    from utils.explore_page import explore_page_html

    _get_engine()
    try:
        r = tr.latest()
        carry = float(r["shrinkage_slope"]) if r and r.get("available") and r.get("shrinkage_slope") is not None else None
    except Exception:
        carry = None
    return HTMLResponse(explore_page_html(_exposure_stocks(), BASE_URL, APP_URL, carry))


@app.get("/guess", response_class=HTMLResponse)
def guess_page(g: str = "", d: str = ""):
    """Whose fingerprint? Match a mystery stock's profile, five rounds a day.
    ?g=&d= is a shared result: the page and its card show the score."""
    from utils.guess_page import guess_page_html

    _get_engine()
    return HTMLResponse(guess_page_html(_exposure_stocks(), BASE_URL, APP_URL, g=g[:20], d=d[:10]))


@app.get("/guess/og.png")
def guess_og(g: str = "", d: str = ""):
    """The card a shared fingerprint-game result previews with."""
    from fastapi.responses import Response
    from utils import quiz_share as qs

    shared = qs.parse(g, d)
    if not shared:
        raise HTTPException(status_code=404, detail="Not a game result.")
    return Response(qs.quiz_og_png(*shared, game="guess"), media_type="image/png",
                    headers={"Cache-Control": "public, max-age=604800, immutable"})


@app.get("/quiz", response_class=HTMLResponse)
def quiz_page(g: str = "", d: str = ""):
    """Which way did it move? Ten questions a day, the same for everyone.
    ?g=&d= is a shared result: the page and its preview card show the score."""
    from utils.quiz_page import quiz_page_html

    _get_engine()
    return HTMLResponse(quiz_page_html(_exposure_stocks(), BASE_URL, APP_URL, g=g[:20], d=d[:10]))


@app.get("/quiz/og.png")
def quiz_og(g: str = "", d: str = ""):
    """The card a shared quiz result previews with: the score and its squares."""
    from fastapi.responses import Response
    from utils import quiz_share as qs

    shared = qs.parse(g, d)
    if not shared:
        raise HTTPException(status_code=404, detail="Not a quiz result.")
    png = qs.quiz_og_png(*shared)
    return Response(png, media_type="image/png", headers={"Cache-Control": "public, max-age=604800, immutable"})


@app.get("/compare", response_class=HTMLResponse)
def compare_page(a: str = "", b: str = ""):
    """Two stocks side by side, force by force. Only the bare page is indexable."""
    from utils.compare_page import compare_page_html

    _get_engine()
    return HTMLResponse(compare_page_html(_exposure_stocks(), a, b, BASE_URL, APP_URL))


@app.get("/changes", response_class=HTMLResponse)
def changes_page():
    """What changed in this week's measurements, stock by stock."""
    from utils import stock_library
    from utils.changes_page import changes_page_html

    _get_engine()
    return HTMLResponse(changes_page_html(_exposure_stocks(), _previous(),
                                          BASE_URL, APP_URL))


@app.get("/when", response_class=HTMLResponse)
def when_hub():
    """What moved when: every force, both directions."""
    from utils.when_pages import when_hub_html

    _get_engine()
    return HTMLResponse(when_hub_html(_exposure_stocks(), BASE_URL, APP_URL))


@app.get("/when/{slug}", response_class=HTMLResponse)
def when_page(slug: str):
    """Stocks that went up when <force> rose / fell -- measured, not predicted."""
    from utils.exposure_pages import data_week
    from utils.when_pages import when_page_html

    canonical = slug.strip().lower()
    if canonical != slug:
        from fastapi.responses import RedirectResponse
        return RedirectResponse(f"/when/{canonical}", status_code=301)
    _get_engine()
    stocks = _exposure_stocks()
    week = data_week(s.get("as_of") for s in stocks)
    html = _cached(("when_html", slug, week, len(stocks)),
                   lambda: when_page_html(slug, stocks, BASE_URL, APP_URL) or "")
    if not html:
        raise HTTPException(status_code=404, detail="Not a question answered here.")
    return HTMLResponse(html)


@app.get("/learn", response_class=HTMLResponse)
def learn_page():
    from utils.learn_page import learn_page_html

    return HTMLResponse(learn_page_html(BASE_URL, APP_URL))


@app.get("/tools", response_class=HTMLResponse)
def tools_page():
    from utils.tools_page import tools_page_html

    _get_engine()
    return HTMLResponse(tools_page_html(_exposure_stocks(), BASE_URL, APP_URL))


@app.get("/go")
def go(t: str = ""):
    """The header's ticker box. A stock on record opens its page; any other
    ticker opens the app, which measures it (and files it here); anything
    that is not a ticker goes to the list of stocks on record."""

    from fastapi.responses import RedirectResponse
    from utils.exposure_pages import SYMBOL_RE

    sym = (t or "").strip().upper().replace(".", "-")
    if not SYMBOL_RE.match(sym):
        return RedirectResponse("/exposure", status_code=302)
    _get_engine()
    from utils.funds import MARKET_TRACKERS
    if sym in MARKET_TRACKERS or any(s["ticker"] == sym for s in _exposure_stocks()):
        return RedirectResponse(f"/exposure/{sym}", status_code=302)
    # Tagged like every other link into the app, so a ticker-box arrival is
    # counted as coming from the public pages rather than from nowhere.
    from utils.exposure_pages import app_link
    return RedirectResponse(app_link(APP_URL, "/stock", f"{BASE_URL}/go", t=sym), status_code=302)


@app.get("/xray", response_class=HTMLResponse)
def xray(p: str = ""):
    """Click holdings; see the mix's economic fingerprint. ?p= is a shared mix:
    the page and its preview card are titled for it (utils/xray_share)."""
    from utils.xray_page import xray_page_html

    _get_engine()
    return HTMLResponse(xray_page_html(_exposure_stocks(), BASE_URL, APP_URL, p=p[:600]))


_xray_og_cache: dict = {}


@app.get("/xray/og.png")
def xray_og(p: str = ""):
    """The 1200x630 card a shared X-ray mix previews with. Only tickers on
    record are drawn; no valid mix is a 404."""
    from fastapi.responses import Response
    from utils import xray_share as xs
    from utils.xray_page import xray_data

    _get_engine()
    data = _cached(("xray_data",), lambda: xray_data(_exposure_stocks()))
    mix = xs.parse_mix(p, data)
    if not mix:
        raise HTTPException(status_code=404, detail="Not a mix of stocks on record.")
    key = (xs.mix_query(mix), data.get("as_of"))
    png = _xray_og_cache.get(key)
    if png is None:
        png = xs.xray_og_png(mix, xs.blend(data, mix), data.get("as_of") or "")
        if len(_xray_og_cache) >= 64:
            _xray_og_cache.pop(next(iter(_xray_og_cache)))
        _xray_og_cache[key] = png
    return Response(png, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


# ── Crash pages: every stock through five real crashes (utils/crash_pages.py) ──

def _crashes() -> dict:
    """Every stock's crash history. {} until cron/measure_crashes.py has run.

    Read once a day, but hourly while the job is still filling it in: on 2026-12-29 the first
    copy was taken two minutes into the first run and held 50 stocks of 948."""
    from utils import crash_history
    _get_engine()
    hit = _exposure_cache.get(("crashes",))
    full = hit and len(hit[1]) >= 0.9 * len(_crash_names())
    return _cached(("crashes",), crash_history.every, ttl=_LIB_TTL if full else 3600)


def _crashes_or_503() -> dict:
    got = _crashes()
    if not got and not _check_db(2.0):       # an outage must not read as "no such stock"
        raise _db_unavailable()
    return got


def _fund_set() -> set:
    from utils.funds import MARKET_TRACKERS, funds
    return set(funds()) | set(MARKET_TRACKERS)


def _crash_names() -> dict:
    try:
        return {s["ticker"]: s.get("name") or "" for s in _exposure_stocks()}
    except HTTPException:
        return {}


@app.get("/crash", response_class=HTMLResponse)
def crash_hub():
    from utils.crash_pages import crash_hub_html
    return HTMLResponse(crash_hub_html(_crashes_or_503(), _crash_names(), BASE_URL, APP_URL))


@app.get("/crash/{name}", response_class=HTMLResponse)
def crash_page(name: str):
    """/crash/2008 is a crash; /crash/NVDA is a stock."""
    from utils import crash_pages as cp
    from utils.exposure_pages import SYMBOL_RE
    from utils.sector_pages import sector_by_ticker
    if name in cp.YEARS:
        return HTMLResponse(cp.crash_year_html(name, _crashes_or_503(), _crash_names(), sector_by_ticker(), BASE_URL, APP_URL, _fund_set()))
    symbol = name.upper().strip().replace(".", "-")
    if not SYMBOL_RE.match(symbol):
        raise HTTPException(status_code=404, detail="Not a ticker symbol.")
    if name != symbol:
        from fastapi.responses import RedirectResponse
        return RedirectResponse(f"/crash/{symbol}", status_code=301)
    every = _crashes_or_503()
    rec = every.get(symbol)
    if not rec:
        return HTMLResponse(cp.missing_html(symbol, BASE_URL, APP_URL), status_code=404)
    names, sectors = _crash_names(), sector_by_ticker()
    market = (every.get(cp.MARKET) or {}).get("crashes") or {}
    k, mine = cp.lead_crash(rec["crashes"]), rec["crashes"][cp.lead_crash(rec["crashes"])]["end"]
    peers = [(r["t"], r["name"], r["end"]) for r in cp.rows_for(k, every, names, sectors, _fund_set())
             if r["t"] != symbol and r["sector"] and r["sector"] == sectors.get(symbol)]
    peers = sorted(sorted(peers, key=lambda p: abs(p[2] - mine))[:8], key=lambda p: -p[2])
    return HTMLResponse(cp.stock_crash_html(symbol, names.get(symbol, ""), rec, market, BASE_URL, APP_URL, related=peers,
                                            has_exposure=symbol in names))


@app.get("/etfs", response_class=HTMLResponse)
def etfs_hub():
    """Widely held ETFs, by kind, against the five core forces."""
    from utils.etf_page import etfs_page_html

    _get_engine()
    return HTMLResponse(etfs_page_html(_exposure_stocks(), BASE_URL, APP_URL))


@app.get("/sectors", response_class=HTMLResponse)
def sectors_hub():
    from utils.sector_pages import sectors_hub_html

    _get_engine()
    return HTMLResponse(sectors_hub_html(_exposure_stocks(), BASE_URL, APP_URL))


@app.get("/sectors/{name}", response_class=HTMLResponse)
def sector_page(name: str):
    from utils.sector_pages import by_slug, sector_page_html

    sector = by_slug(name.strip().lower())
    if sector is None:
        raise HTTPException(status_code=404, detail="Not an S&P 500 sector.")
    if name != name.strip().lower():
        from fastapi.responses import RedirectResponse
        return RedirectResponse(f"/sectors/{name.strip().lower()}", status_code=301)
    _get_engine()
    return HTMLResponse(sector_page_html(sector, _exposure_stocks(), BASE_URL, APP_URL))


@app.get("/evidence", response_class=HTMLResponse)
def evidence_page():
    """The published track record, as a page anyone can open or index."""
    from utils import track_record as tr
    from utils.evidence_page import evidence_page_html

    _get_engine()
    try:
        result = tr.latest()
    except Exception:
        result = None
    return HTMLResponse(evidence_page_html(result, BASE_URL, APP_URL))


@app.get("/forces", response_class=HTMLResponse)
def forces_hub():
    from utils.force_pages import forces_hub_html

    _get_engine()
    return HTMLResponse(forces_hub_html(_exposure_stocks(), BASE_URL, APP_URL))


@app.get("/forces/{key}", response_class=HTMLResponse)
def force_page(key: str):
    from utils.force_pages import FORCE_BY_KEY, force_page_html

    canonical = key.strip().lower()
    if canonical not in FORCE_BY_KEY:
        raise HTTPException(status_code=404, detail="Not an economic force measured here.")
    if key != canonical:
        from fastapi.responses import RedirectResponse
        return RedirectResponse(f"/forces/{canonical}", status_code=301)
    _get_engine()
    # Rendered once per force and data week (0.5-3.6s each when built per
    # request, Nov 2026). Keyed on the week and library size, so a refresh or
    # a newly measured stock builds a fresh page instead of serving the old one.
    from utils.exposure_pages import data_week
    stocks = _exposure_stocks()
    week = data_week(s.get("as_of") for s in stocks)
    html = _cached(("force_html", canonical, week, len(stocks)),
                   lambda: force_page_html(canonical, stocks, BASE_URL, APP_URL))
    return HTMLResponse(html)


@app.get("/ticker/{symbol}", response_class=HTMLResponse)
def ticker_page(symbol: str):
    symbol = symbol.upper().strip()

    # Retired surface. These pages show the old Confluence Score and bullish/
    # bearish counts -- the "stock pick" framing the product now disclaims.
    # A stock with an exposure page is sent there permanently, so its search
    # ranking carries over; any other stays reachable for old links but is
    # kept out of the index (noindex, and no longer in the sitemap).
    if _measured(symbol):
        from fastapi.responses import RedirectResponse
        return RedirectResponse(f"/exposure/{symbol}", status_code=301)
    TICKERS, SIGNALS = _get_config()

    meta = TICKERS.get(symbol)
    if not meta:
        raise HTTPException(status_code=404, detail=f"Ticker {symbol} not tracked.")

    name    = meta.get("name", symbol)
    sector  = meta.get("sector", "")
    rel_ids = set(meta.get("signals", list(SIGNALS.keys())))

    engine, score_snapshots, signal_snapshots = _get_engine()

    # Latest score from DB
    snap       = _latest_ticker_score(engine, score_snapshots, symbol)
    score      = float(snap["score"]) if snap else None
    snap_date  = snap["snapshot_date"] if snap else None

    # Signal statuses
    all_statuses = _latest_signal_statuses(engine, signal_snapshots)
    rel_statuses = {sid: all_statuses[sid] for sid in rel_ids if sid in all_statuses}

    bull = sum(1 for s in rel_statuses.values() if s == "bullish")
    bear = sum(1 for s in rel_statuses.values() if s == "bearish")
    neut = len(rel_statuses) - bull - bear

    # Coverage-aware, HONEST score states — never a "—/100 Unknown" box.
    # Distinguishes: enough relevant signals + a score (show it) · too few
    # relevant signals (no composite, say so) · enough signals but no snapshot
    # yet (score updating).
    cov       = coverage_tier(len(rel_statuses))
    has_score = cov["generates_score"] and score is not None
    if has_score:
        case       = _case_label(score)
        score_col  = _score_color(score)
        score_disp = f"{score:.0f}"
    elif not cov["generates_score"]:
        case       = "Insufficient macro coverage"
        score_col  = "#8892AA"
        score_disp = None
    else:
        case       = "Score updating"
        score_col  = "#8892AA"
        score_disp = None

    # SEO metadata — honest about coverage, no over-claimed source list.
    if has_score:
        seo_desc = (
            f"{symbol} ({name}) scores {score_disp}/100 on the Unstructured Alpha Confluence "
            f"Score — a macro-context read from {len(rel_statuses)} relevant macro signals "
            f"({cov['label']}). {bull} of {len(rel_statuses)} are currently supportive."
        )
    else:
        seo_desc = (
            f"Unstructured Alpha maps {len(rel_ids)} macro factors relevant to {symbol} ({name}). "
            f"Coverage: {cov['label']}. See the live macro context on the app."
        )

    page_title = (
        f"{symbol} Confluence Score: {score_disp}/100 — {SITE_NAME}"
        if has_score else
        f"{symbol} ({name}) Macro Signal Analysis — {SITE_NAME}"
    )

    canonical = f"{BASE_URL}/ticker/{symbol}"

    # JSON-LD
    json_ld = f"""<script type="application/ld+json">
{{
  "@context": "https://schema.org",
  "@type": "Article",
  "headline": "{page_title}",
  "description": "{seo_desc}",
  "url": "{canonical}",
  "publisher": {{
    "@type": "Organization",
    "name": "{SITE_NAME}",
    "url": "{APP_URL}"
  }},
  "dateModified": "{snap_date or datetime.now(timezone.utc).strftime('%Y-%m-%d')}",
  "about": {{
    "@type": "FinancialProduct",
    "name": "{name}",
    "tickerSymbol": "{symbol}"
  }}
}}
</script>"""

    # Build relevant signal rows
    signal_rows = ""
    for sig_id in sorted(rel_ids):
        cfg    = SIGNALS.get(sig_id, {})
        status = rel_statuses.get(sig_id, "—")
        badge = _status_badge(status)

        signal_rows += f"""
        <tr>
          <td>{cfg.get("name", sig_id)}</td>
          <td style="color:#6B7A95;font-size:0.78rem;">{category_display(cfg.get("category",""))}</td>
          <td>{badge}</td>
        </tr>"""

    updated_str = f"Updated {snap_date}" if snap_date else "No snapshot data yet"

    # Coverage-aware score card — shows a real number only when there's coverage
    # AND a snapshot; otherwise an honest state (never "—/100 Unknown").
    if score_disp is not None:
        score_card_html = (
            '<div class="score-card">'
            '<div class="score-label">Confluence Score</div>'
            f'<div class="score-value" style="color:{score_col};">{score_disp}'
            '<span class="score-denom">/100</span></div>'
            f'<div class="score-case" style="color:{score_col};">{case}</div>'
            f'<div class="score-updated">{updated_str} · {cov["label"]}</div>'
            '</div>'
        )
    else:
        score_card_html = (
            '<div class="score-card">'
            '<div class="score-label">Macro Coverage</div>'
            f'<div class="score-case" style="color:{score_col};font-size:1.3rem;margin:8px 0 2px;">{case}</div>'
            f'<div class="score-updated">{len(rel_statuses)} relevant macro signal(s) tracked</div>'
            f'<div class="score-updated" style="margin-top:8px;color:#8892AA;">{cov["note"]}</div>'
            '</div>'
        )

    html = _html_head(page_title, seo_desc, canonical, json_ld, archive=True)
    html += f"""
<div class="container">

  <div class="hero">
    <div class="hero-eyebrow">Confluence Score · {sector or "Equity"}</div>
    <div class="hero-ticker">{symbol}</div>
    <div class="hero-name">{name}</div>
  </div>

  {score_card_html}

  <div class="signal-grid">
    <div class="signal-stat">
      <div class="val" style="color:{GREEN};">{bull}</div>
      <div class="lbl">Bullish Signals</div>
    </div>
    <div class="signal-stat">
      <div class="val" style="color:{RED};">{bear}</div>
      <div class="lbl">Bearish Signals</div>
    </div>
    <div class="signal-stat">
      <div class="val" style="color:{AMBER};">{neut}</div>
      <div class="lbl">Neutral Signals</div>
    </div>
  </div>

  <div class="section-head">Tracked Macro Signals for {symbol}</div>
  <table class="signal-table">
    <thead>
      <tr>
        <th>Signal</th>
        <th>Category</th>
        <th>Current Status</th>
      </tr>
    </thead>
    <tbody>
      {signal_rows}
    </tbody>
  </table>

  <div class="cta-block">
    <h2>See {symbol}'s live macro context</h2>
    <p>
      Unstructured Alpha maps the {len(rel_ids)} macro factors that actually matter for {symbol}
      and flags when the backdrop around it changes — with per-signal contribution and honest
      coverage, not a black-box number.
    </p>
    <a class="cta-btn" href="{APP_URL}/ticker-deep-dive?ticker={symbol}">
      See why {symbol}'s factors moved &rarr;
    </a>
  </div>
"""
    html += _html_foot()
    return HTMLResponse(html, headers={"X-Robots-Tag": _NOINDEX})


@app.get("/signal/{signal_id}", response_class=HTMLResponse)
def signal_page(signal_id: str):
    TICKERS, SIGNALS = _get_config()

    cfg = SIGNALS.get(signal_id)
    if not cfg:
        raise HTTPException(status_code=404, detail=f"Signal {signal_id} not tracked.")

    sig_name   = cfg.get("name", signal_id)
    category   = category_display(cfg.get("category", "macro"))
    description= cfg.get("description", "")
    lag_weeks  = cfg.get("lag_weeks", 0)
    relevant_t = cfg.get("relevant_tickers", [])
    # model-card metadata (Phase 10)
    factor_fam = factor_family_name_of(signal_id)
    mechanism  = cfg.get("causal_mechanism", "")
    freq       = (cfg.get("frequency", "") or "").title()
    tier       = cfg.get("tier", 2)
    weight_lbl = {1: "Core", 2: "Supporting", 3: "Experimental"}.get(tier, "Supporting")
    src        = (cfg.get("source", "") or "").upper()
    src_url    = cfg.get("source_url", "")

    engine, _, signal_snapshots = _get_engine()

    history  = _signal_history_30d(engine, signal_snapshots, signal_id)
    cur_status = history[-1]["status"] if history else "unknown"
    cur_score  = float(history[-1]["score"]) if history else None
    snap_date  = history[-1]["snapshot_date"] if history else None

    status_badge = _status_badge(cur_status)
    status_word  = cur_status if _is_reading(cur_status) else None

    page_title = f"{sig_name} — Macro Signal Analysis — {SITE_NAME}"
    # Only claim a reading when there is one. Saying nothing beats publishing
    # "is currently neutral" for a signal whose data did not arrive.
    _lede = (
        f"{sig_name} is currently {status_word}. " if status_word
        else f"{sig_name} has no current reading -- its latest data is unavailable. "
    )
    seo_desc   = (
        f"{_lede}"
        f"{description[:160].rstrip('.')}. "
        f"Tracked by Unstructured Alpha as part of its {category} signal library."
    )
    canonical  = f"{BASE_URL}/signal/{signal_id}"

    json_ld = f"""<script type="application/ld+json">
{{
  "@context": "https://schema.org",
  "@type": "Article",
  "headline": "{page_title}",
  "description": "{seo_desc}",
  "url": "{canonical}",
  "publisher": {{
    "@type": "Organization",
    "name": "{SITE_NAME}",
    "url": "{APP_URL}"
  }},
  "dateModified": "{snap_date or datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
}}
</script>"""

    # Relevant ticker links
    ticker_links = " · ".join(
        f'<a href="{BASE_URL}/{"exposure" if _measured(t) else "ticker"}/{t}">{t}</a>'
        for t in relevant_t[:10]
    )

    # 30-day history table (last 7 rows)
    history_rows = ""
    for h in reversed(history[-7:]):
        st  = h["status"]
        b = _status_badge(st)
        sc = f"{float(h['score']):.0f}" if h.get("score") is not None else "—"
        history_rows += f"""
        <tr>
          <td style="color:#6B7A95;font-size:0.80rem;">{h['snapshot_date']}</td>
          <td>{sc}/100</td>
          <td>{b}</td>
        </tr>"""

    # ── Model-card sections (Phase 10). Honest about modeling CHOICE vs
    # validated finding — the old "leads price by ~N weeks based on historical
    # correlation analysis" overstated the evidence; the lead is a design
    # assumption and is labelled as such.
    _why = (
        '<div class="section-head" style="margin-top:24px;">Why the model watches it</div>'
        f'<p style="color:#B8C0D4;line-height:1.8;font-size:0.92rem;">{mechanism}</p>'
    ) if mechanism else ""
    _rows = [("Factor family", factor_fam), ("Relative weight", weight_lbl)]
    if freq:
        _rows.append(("Update cadence", freq))
    if lag_weeks:
        _rows.append(("Modeled lead", f"~{lag_weeks} weeks (a modeling assumption, not a validated finding)"))
    if src:
        _rows.append(("Data source", f'<a href="{src_url}">{src}</a>' if src_url else src))
    _treat_rows = "".join(
        f'<tr><td style="color:#6B7A95;font-size:0.82rem;width:38%;">{k}</td>'
        f'<td style="color:#E8EEFF;">{v}</td></tr>'
        for k, v in _rows
    )
    model_treatment_html = (
        _why +
        '<div class="section-head" style="margin-top:24px;">How the model treats this signal</div>'
        f'<table class="signal-table"><tbody>{_treat_rows}</tbody></table>'
        '<div class="section-head" style="margin-top:24px;">Known limitations</div>'
        '<p style="color:#8892AA;line-height:1.75;font-size:0.88rem;">'
        f'The lead time above is a design assumption, not an out-of-sample-validated relationship '
        f'for a specific security or index. This is one {factor_fam} input among '
        f'{ACTIVE_SIGNAL_COUNT}; it measures macro context, not a full investment thesis.</p>'
    )

    html = _html_head(page_title, seo_desc, canonical, json_ld, archive=True)
    html += f"""
<div class="container">

  <div class="hero">
    <div class="hero-eyebrow">{category} Signal</div>
    <div class="hero-ticker" style="font-size:1.8rem;line-height:1.3;">{sig_name}</div>
  </div>

  <div class="score-card">
    <div class="score-label">Current Status</div>
    <div style="font-size:1.6rem;font-weight:800;color:#E8EEFF;margin:12px 0;">{status_badge}</div>
    {"<div class='score-value' style='font-size:3rem;color:" + _score_color(cur_score) + ";'>" + f"{cur_score:.0f}" + "<span class='score-denom'>/100</span></div>" if cur_score is not None else ""}
    <div class="score-updated">{"Updated " + snap_date if snap_date else "No snapshot data yet"}</div>
  </div>

  <div class="section-head">About This Signal</div>
  <p style="color:#B8C0D4;line-height:1.8;font-size:0.92rem;">{description}</p>

  {model_treatment_html}

  {"<div class='section-head'>Relevant Tickers</div><p style='color:#B8C0D4;font-size:0.88rem;'>" + ticker_links + "</p>" if ticker_links else ""}

  {"<div class='section-head'>Recent History (30 days)</div><table class='signal-table'><thead><tr><th>Date</th><th>Score</th><th>Status</th></tr></thead><tbody>" + history_rows + "</tbody></table>" if history_rows else ""}

  <div class="cta-block">
    <h2>Track This Signal in Real Time</h2>
    <p>
      Unstructured Alpha weighs {sig_name} alongside {ACTIVE_SIGNAL_COUNT - 1} other macro
      signals to build a Confluence Score for each stock. See how this signal is currently
      shaping the macro backdrop for the tickers you follow.
    </p>
    <a class="cta-btn" href="{APP_URL}/signal-dashboard">
      Open Signal Dashboard →
    </a>
  </div>
"""
    html += _html_foot()
    return html


# ── Weekly brief ──────────────────────────────────────────────────────────────
# macro_narratives holds the generated weekly note: a 550-700 word macro read
# ending in a "Bottom Line:" paragraph. It was previously reachable only by
# email, and #162 had to strip a "continue reading" link because the page it
# promised existed solely in an undeployed copy of this service.

_BRIEF_CACHE: dict = {}
_BRIEF_TTL = 900


def _brief_rows(engine, limit: int = 12) -> list[dict]:
    """Most recent notes, newest first. Cached process-locally."""
    import time as _t
    now = _t.time()
    hit = _BRIEF_CACHE.get("rows")
    if hit is not None and (now - float(_BRIEF_CACHE["ts"])) < _BRIEF_TTL:
        return hit
    from sqlalchemy import text
    try:
        with engine.begin() as conn:
            rows = conn.execute(text("""
                SELECT id, note_date, regime, headline, body, bull_count, bear_count
                FROM macro_narratives
                WHERE note_date IS NOT NULL AND body IS NOT NULL
                ORDER BY note_date DESC
                LIMIT :lim
            """), {"lim": limit}).mappings().fetchall()
        out = [dict(r) for r in rows]
        _BRIEF_CACHE["ts"], _BRIEF_CACHE["rows"] = now, out
        return out
    except Exception:
        return hit if hit is not None else []


def _brief_paragraphs(body: str) -> list[str]:
    return [p.strip() for p in (body or "").split("\n\n") if p.strip()]


def _brief_date(note_date) -> str:
    try:
        return datetime.strptime(str(note_date)[:10], "%Y-%m-%d").strftime("%B %-d, %Y")
    except Exception:
        return str(note_date)[:10]


def _render_brief(note: dict, archive: list[dict]) -> str:
    """One note, plus links to the others. Shared by /brief and /brief/{id}."""
    paras   = _brief_paragraphs(note.get("body"))
    date_s  = _brief_date(note.get("note_date"))
    regime  = note.get("regime") or "MIXED / TRANSITION"
    bull    = note.get("bull_count") or 0
    bear    = note.get("bear_count") or 0
    head    = note.get("headline") or "Weekly Macro Signal Brief"

    body_html = ""
    for para in paras:
        # The closing paragraph is the actionable one; give it the emphasis the
        # email version gives it rather than burying it in the run of text.
        if para.lower().startswith("bottom line"):
            body_html += (
                f'<p style="color:#E8EEFF;font-size:1.02rem;line-height:1.8;'
                f'margin:26px 0 16px;padding:14px 0 14px 18px;'
                f'border-left:3px solid {BRAND_COLOR};">{_esc(para)}</p>'
            )
        else:
            body_html += (
                f'<p style="color:#B8C0D4;font-size:1.02rem;line-height:1.8;'
                f'margin:0 0 16px;">{_esc(para)}</p>'
            )

    arch_html = ""
    if archive:
        items = "".join(
            f'<tr><td style="white-space:nowrap;color:#6B7A95;font-size:0.80rem;">'
            f'{_brief_date(r["note_date"])}</td>'
            f'<td><a href="{BASE_URL}/brief/{r["id"]}" style="color:#B8C0D4;">'
            f'{_esc(r.get("headline") or "Weekly Macro Signal Brief")}</a></td></tr>'
            for r in archive
        )
        arch_html = (
            '<div class="section-head">Earlier Briefs</div>'
            f'<table class="signal-table"><tbody>{items}</tbody></table>'
        )

    page_title = f"{head} — Weekly Macro Brief — {SITE_NAME}"
    seo_desc = (
        f"{date_s}: {head} Regime {regime}, {bull} bullish and {bear} bearish "
        f"signals of {ACTIVE_SIGNAL_COUNT}. Read the full macro brief."
    )
    canonical = f"{BASE_URL}/brief/{note['id']}" if note.get("id") else f"{BASE_URL}/brief"
    json_ld = f"""<script type="application/ld+json">
{{
  "@context": "https://schema.org",
  "@type": "Article",
  "headline": {json.dumps(head)},
  "datePublished": {json.dumps(str(note.get("note_date"))[:10])},
  "author": {{"@type": "Organization", "name": {json.dumps(SITE_NAME)}}},
  "publisher": {{"@type": "Organization", "name": {json.dumps(SITE_NAME)}}},
  "mainEntityOfPage": {json.dumps(canonical)}
}}
</script>"""

    html = _html_head(page_title, seo_desc, canonical, json_ld, archive=True)
    html += f"""
<div class="container">
  <div class="hero">
    <div class="hero-eyebrow">Weekly Macro Brief &middot; {date_s}</div>
    <h1 class="hero-name">{_esc(head)}</h1>
    <div style="margin-top:10px;color:#6B7A95;font-size:0.86rem;">
      Regime <strong style="color:#B8C0D4;">{_esc(regime)}</strong>
      &nbsp;&middot;&nbsp; {bull} bullish &nbsp;&middot;&nbsp; {bear} bearish
      &nbsp;of {ACTIVE_SIGNAL_COUNT} signals
    </div>
  </div>

  <div style="max-width:720px;">
    {body_html}
  </div>

  {arch_html}

  <div class="cta-block">
    <h2>See the signals behind this brief</h2>
    <p>
      Every claim above is derived from {ACTIVE_SIGNAL_COUNT} macro signals scored
      against public data from FRED, SEC EDGAR, FINRA, EIA and CBOE. The daily
      report shows each one, including the ones with no reading.
    </p>
    <a class="cta-btn" href="{BASE_URL}/signals/report">
      Open the signal report &rarr;
    </a>
  </div>
</div>
"""
    html += _html_foot()
    return html


@app.get("/signals/report", response_class=HTMLResponse)
def signals_report():
    TICKERS, SIGNALS = _get_config()
    engine, _, signal_snapshots = _get_engine()

    statuses = _latest_signal_statuses(engine, signal_snapshots)

    bull_sigs = [(sid, SIGNALS[sid]) for sid, st in statuses.items() if st == "bullish" and sid in SIGNALS]
    bear_sigs = [(sid, SIGNALS[sid]) for sid, st in statuses.items() if st == "bearish" and sid in SIGNALS]
    neut_sigs = [(sid, SIGNALS[sid]) for sid, st in statuses.items() if st == "neutral" and sid in SIGNALS]
    # Everything the scorer could not read. Previously folded into neut_sigs by a
    # `st not in ("bullish", "bearish")` catch-all, which published signals with
    # no data as a neutral market reading -- by name, in the report's table.
    # Keyed on SIGNALS, not on statuses. The common real case is a signal with no
    # row in signal_snapshots at all -- live, 44 of 47 had one -- and iterating
    # statuses would skip exactly the three that are missing, which is the
    # silent-omission half of this bug. statuses.get() returns None for those,
    # and None is not a reading.
    na_sigs   = [(sid, cfg) for sid, cfg in SIGNALS.items()
                 if not _is_reading(statuses.get(sid))]

    # One regime implementation for the whole product. utils/regime.py divides by
    # signals actually scored, and derives `excluded` as total - scored so the
    # numbers reconcile to the advertised count instead of quietly dropping
    # whatever failed this cycle.
    from utils.regime import compute_macro_regime
    _regime = compute_macro_regime(
        {sid: {"status": st} for sid, st in statuses.items() if sid in SIGNALS},
        total=ACTIVE_SIGNAL_COUNT,
    )
    regime       = _regime.label
    regime_color = _regime.color

    today_str  = datetime.now(timezone.utc).strftime("%B %-d, %Y")
    page_title = f"Macro Signal Report — {today_str} — {SITE_NAME}"
    seo_desc   = (
        f"Daily macro signal report from Unstructured Alpha. As of {today_str}: "
        f"{len(bull_sigs)} bullish, {len(bear_sigs)} bearish, {len(neut_sigs)} neutral"
        f"{f', {len(na_sigs)} awaiting data' if na_sigs else ''} "
        f"of {ACTIVE_SIGNAL_COUNT} signals. Overall regime: {regime}."
    )
    canonical  = f"{BASE_URL}/signals/report"

    json_ld = f"""<script type="application/ld+json">
{{
  "@context": "https://schema.org",
  "@type": "Article",
  "headline": "{page_title}",
  "description": "{seo_desc}",
  "url": "{canonical}",
  "datePublished": "{datetime.now(timezone.utc).strftime('%Y-%m-%d')}",
  "publisher": {{
    "@type": "Organization",
    "name": "{SITE_NAME}",
    "url": "{APP_URL}"
  }}
}}
</script>"""

    def _sig_rows(pairs: list, badge_class: str, sym: str) -> str:
        rows = ""
        for sid, cfg in sorted(pairs, key=lambda x: x[1].get("name", "")):
            rows += f"""
            <tr>
              <td><a href="{BASE_URL}/signal/{sid}" style="color:#B8C0D4;">{cfg.get("name", sid)}</a></td>
              <td style="color:#6B7A95;font-size:0.78rem;">{category_display(cfg.get("category",""))}</td>
              <td><span class="badge {badge_class}">{sym}</span></td>
            </tr>"""
        return rows

    html = _html_head(page_title, seo_desc, canonical, json_ld, archive=True)
    html += f"""
<div class="container">

  <div class="hero">
    <div class="hero-eyebrow">Daily Signal Report · {today_str}</div>
    <div class="hero-ticker" style="font-size:1.8rem;">Macro Signal Report</div>
  </div>

  <div class="score-card">
    <div class="score-label">Overall Macro Regime</div>
    <div style="font-size:2.8rem;font-weight:900;color:{regime_color};">{regime}</div>
  </div>

  <div class="signal-grid">
    <div class="signal-stat">
      <div class="val" style="color:{GREEN};">{len(bull_sigs)}</div>
      <div class="lbl">Bullish</div>
    </div>
    <div class="signal-stat">
      <div class="val" style="color:{RED};">{len(bear_sigs)}</div>
      <div class="lbl">Bearish</div>
    </div>
    <div class="signal-stat">
      <div class="val" style="color:{AMBER};">{len(neut_sigs)}</div>
      <div class="lbl">Neutral</div>
    </div>
    {f'<div class="signal-stat"><div class="val" style="color:#E0B252;">{len(na_sigs)}</div><div class="lbl">Awaiting data</div></div>' if na_sigs else ''}
  </div>
  <div style="color:#6B7A95;font-size:0.78rem;margin-top:6px;">
    {len(bull_sigs) + len(bear_sigs) + len(neut_sigs)} of {ACTIVE_SIGNAL_COUNT} signals scored this cycle.
  </div>

  {"<div class='section-head'>Bullish Signals (" + str(len(bull_sigs)) + ")</div><table class='signal-table'><thead><tr><th>Signal</th><th>Category</th><th>Status</th></tr></thead><tbody>" + _sig_rows(bull_sigs, "badge-bull", "▲ Bullish") + "</tbody></table>" if bull_sigs else ""}

  {"<div class='section-head'>Bearish Signals (" + str(len(bear_sigs)) + ")</div><table class='signal-table'><thead><tr><th>Signal</th><th>Category</th><th>Status</th></tr></thead><tbody>" + _sig_rows(bear_sigs, "badge-bear", "▼ Bearish") + "</tbody></table>" if bear_sigs else ""}

  {"<div class='section-head'>Neutral Signals (" + str(len(neut_sigs)) + ")</div><table class='signal-table'><thead><tr><th>Signal</th><th>Category</th><th>Status</th></tr></thead><tbody>" + _sig_rows(neut_sigs, "badge-neut", "● Neutral") + "</tbody></table>" if neut_sigs else ""}

  {"<div class='section-head'>Awaiting Data (" + str(len(na_sigs)) + ")</div><div style='color:#6B7A95;font-size:0.80rem;margin:-6px 0 10px;'>These signals have no usable reading in the latest scoring cycle. They are excluded from the regime calculation rather than counted as neutral.</div><table class='signal-table'><thead><tr><th>Signal</th><th>Category</th><th>Status</th></tr></thead><tbody>" + _sig_rows(na_sigs, "badge-na", "○ No data") + "</tbody></table>" if na_sigs else ""}

  <div class="cta-block">
    <h2>Get the Full Signal Dashboard</h2>
    <p>
      See how today's macro signals affect the individual equities you follow.
      Unstructured Alpha's Confluence Score aggregates {len(SIGNALS)} macro signals
      into a single 0–100 number, updated as FRED, EIA, and SEC data arrives.
    </p>
    <a class="cta-btn" href="{APP_URL}/today-s-brief">
      Open Today's Brief →
    </a>
  </div>
"""
    html += _html_foot()
    return html


@app.get("/brief", response_class=HTMLResponse)
def brief_latest():
    engine, _, _ = _get_engine()
    rows = _brief_rows(engine)
    if not rows:
        return HTMLResponse(
            _html_head("Weekly Macro Brief — " + SITE_NAME,
                       "The weekly macro brief has not been published yet.",
                       f"{BASE_URL}/brief", archive=True)
            + '<div class="container"><div class="hero"><h1 class="hero-name">'
              'No brief published yet</h1><div style="color:#6B7A95;margin-top:10px;">'
              'The weekly note is generated each Sunday. Check back shortly.</div>'
              '</div></div>' + _html_foot(),
            status_code=503,
        )
    return _render_brief(rows[0], rows[1:7])


@app.get("/brief/{note_id}", response_class=HTMLResponse)
def brief_by_id(note_id: int):
    engine, _, _ = _get_engine()
    rows = _brief_rows(engine)
    note = next((r for r in rows if int(r["id"]) == int(note_id)), None)
    if note is None:
        raise HTTPException(status_code=404, detail="Brief not found")
    return _render_brief(note, [r for r in rows if int(r["id"]) != int(note_id)][:6])


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("seo.main:app", host="0.0.0.0", port=int(os.environ.get("PORT", 8502)), reload=False)
