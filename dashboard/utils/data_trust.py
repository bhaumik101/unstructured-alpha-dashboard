# utils/data_trust.py
# Unstructured Alpha — the Data trust page: where every number comes from
#
# Until 2026-12-04 /data-trust described the retired signal product: "43/47
# available signals", provider circuit breakers, Google Trends. This describes
# the exposure product's own inputs, read from the engine's definitions
# (utils/exposure.FACTORS / EXTRA_FACTORS) so the list cannot drift from what
# is measured, with how current the stored data is and what happens when a
# source fails.
#
# RULES
#   * State what is observed. Freshness comes from the stored library; nothing
#     here claims a source is up unless the stored data shows it.
#   * No forecasts, no advice.

from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from typing import Iterable, List, Optional

FRED = "https://fred.stlouisfed.org/series/{}"
YAHOO = "https://finance.yahoo.com/quote/{}"

# Where each kind of input comes from, in words a reader can check.
SOURCE_NAME = {"fred": "Federal Reserve Bank of St. Louis (FRED)", "price": "Yahoo Finance",
               "spread": "Yahoo Finance"}


def _link(url: str, text: str) -> str:
    return f'<a href="{escape(url)}" target="_blank" rel="noopener">{escape(text)}</a>'


def series_html(f) -> str:
    """The series behind one force, as links a reader can open."""
    if f.source == "fred":
        return _link(FRED.format(f.series_id), f.series_id)
    if f.source == "spread":
        a, b = f.series_id.split("/")
        return f'{_link(YAHOO.format(a), a)} vs {_link(YAHOO.format(b), b)}'
    return _link(YAHOO.format(f.series_id), f.series_id)


def what_html(f) -> str:
    if f.source == "spread":
        a, b = f.series_id.split("/")
        return f"weekly return of {escape(a)} minus {escape(b)}"
    if f.transform == "diff":
        return "weekly change"
    return "weekly % change"


def inputs_rows() -> List[dict]:
    """Every input a reading uses: the market baseline, then each force."""
    from utils import exposure as ex
    rows = [{"label": "The stock market (baseline)", "group": "held fixed in every reading",
             "series": _link(YAHOO.format(ex.MARKET_TICKER), ex.MARKET_TICKER) + " (S&amp;P 500)",
             "what": "weekly return", "source": "Yahoo Finance"}]
    for f in tuple(ex.FACTORS) + tuple(ex.EXTRA_FACTORS):
        rows.append({"label": f.label, "group": "core five" if f in ex.FACTORS else "extra",
                     "series": series_html(f), "what": what_html(f), "source": SOURCE_NAME[f.source]})
    return rows


def inputs_html() -> str:
    body = "".join(
        f'<tr><th scope="row">{escape(r["label"])} <span class="rp-tag">{escape(r["group"])}</span></th>'
        f'<td>{r["series"]}</td><td>{r["what"]}</td><td>{escape(r["source"])}</td></tr>'
        for r in inputs_rows())
    return ('<div class="rp-tablewrap" tabindex="0" role="region" aria-label="Every input and its source">'
            '<table class="rp-table"><thead><tr><th scope="col">Input</th><th scope="col">Series</th>'
            '<th scope="col">Measured as</th><th scope="col">Source</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def _date(x) -> str:
    try:
        d = x if isinstance(x, datetime) else datetime.fromisoformat(str(x)[:19])
        return d.strftime("%b %-d, %Y")
    except Exception:
        return "—"


def _last_index(fn) -> Optional[str]:
    """The newest date in a stored series (ACM, Fama-French), or None."""
    try:
        frame = fn()
        return None if frame is None or frame.empty else str(frame.index.max())[:10]
    except Exception:
        return None


def checks_rows() -> List[dict]:
    """Second sources: used to check the readings or to add context, never to fill gaps."""
    from utils import acm, famafrench, gdpnow
    from utils import exposure as ex
    infl_id = ex.INFLATION_MODEL.series_id
    return [
        {"name": "Cleveland Fed inflation expectations", "use": "checks every inflation reading against a "
         "second measure", "link": _link(FRED.format(infl_id), infl_id), "latest": None},
        {"name": "Kenneth French&#39;s weekly market factor", "use": "checks the market adjustment: the two "
         "betas must agree", "link": _link(famafrench.SOURCE_PAGE, "Data library"),
         "latest": _last_index(famafrench.weekly)},
        {"name": "New York Fed term premium (ACM)", "use": "splits interest rates into expected rates and the "
         "term premium", "link": _link(acm.SOURCE_PAGE, "Term premia"), "latest": _last_index(acm.daily)},
        {"name": "Atlanta Fed GDPNow", "use": "context on the report: the current-quarter growth estimate",
         "link": _link(gdpnow.SOURCE_PAGE, "GDPNow"), "latest": None},
        {"name": "SEC Form N-PORT filings", "use": "what each fund holds, for its look-through",
         "link": _link("https://www.sec.gov/edgar/search/", "EDGAR"), "latest": None},
    ]


def checks_html() -> str:
    body = "".join(
        f'<tr><th scope="row">{r["name"]}</th><td>{escape(r["use"])}</td><td>{r["link"]}</td>'
        f'<td>{_date(r["latest"]) if r["latest"] else "—"}</td></tr>' for r in checks_rows())
    return ('<div class="rp-tablewrap" tabindex="0" role="region" aria-label="Second sources">'
            '<table class="rp-table"><thead><tr><th scope="col">Source</th><th scope="col">Used to</th>'
            '<th scope="col">Where</th><th scope="col">Newest stored</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def freshness(stocks: Iterable[dict], study: Optional[dict] = None) -> dict:
    stocks = list(stocks)
    as_of = max((str(s.get("as_of") or "") for s in stocks), default="")
    measured = [str(s.get("measured_at") or "") for s in stocks if s.get("measured_at")]
    current = sum(1 for s in stocks if str(s.get("as_of") or "") == as_of) if as_of else 0
    return {"stocks": len(stocks), "as_of": as_of, "current": current,
            "newest": max(measured, default=""),
            "study": str((study or {}).get("computed_at") or "") if (study or {}).get("available") else ""}


def freshness_html(f: dict) -> str:
    if not f["stocks"]:
        return ('<div class="rp-hero"><div><b>—</b><span>The stock library could not be read just now. '
                'Nothing is shown in its place.</span></div></div>')
    return (f'<div class="rp-hero"><div><b>{_date(f["as_of"])}</b><span>data through: the newest complete '
            'week in the stored readings</span></div>'
            f'<div><b>{f["current"]:,} of {f["stocks"]:,}</b><span>stocks and funds on that week</span></div>'
            f'<div><b>{_date(f["newest"])}</b><span>last measured, by the weekly run</span></div>'
            f'<div><b>{_date(f["study"]) if f["study"] else "—"}</b><span>the S&amp;P 500 track-record study, '
            'rerun monthly</span></div></div>')


RULES = [
    ("Excluded, never invented",
     "A series that fails to load is left out of the reading and named in the report. Nothing is filled in, "
     "carried forward or estimated in its place."),
    ("Freak weeks are caught",
     "If a force's weekly changes are dominated by a few extreme weeks (their spread is more than {spike}x what "
     "the typical week suggests), the force is excluded and named rather than shown distorted. Natural gas spot "
     "prices were replaced by futures in November 2026 after +904% weeks."),
    ("A week counts once it is complete",
     "The weekly run waits for the last series of the week (the Fed's trade-weighted dollar, released Mondays), "
     "so every reading uses the same weeks for every force."),
    ("Outages show the stored copy, dated",
     "If the database cannot be reached, the last stored readings are shown with a notice of the week they run "
     "through, or the page says it is unavailable. An empty page never stands in for missing data."),
    ("Market data, not economic statistics",
     "The forces are market prices and rates. Unlike GDP or payrolls they are not routinely revised after "
     "publication, so a reading does not quietly change with hindsight. The Fed's trade-weighted dollar can be "
     "revised when its trade weights are updated."),
]


def rules_html() -> str:
    from utils import exposure as ex
    cards = "".join(
        f'<section class="rv-card"><h3>{escape(t)}</h3><p class="dt-p">{escape(x.format(spike=f"{ex.SPIKE_RATIO:g}"))}</p></section>'
        for t, x in RULES)
    return f'<div class="rv-grid">{cards}</div>'


DT_CSS = """<style>
.dt-p{margin:0;font-size:var(--uar-t-sm,.82rem);color:var(--uar-ink-2,#b7c3d4);line-height:1.5;}
html[data-ua-theme="light"] .dt-p{color:#3d4a5f;}
.rp-table a{color:var(--ux-teal,#6ce5d2);}html[data-ua-theme="light"] .rp-table a{color:#0b6f64;}
</style>"""
