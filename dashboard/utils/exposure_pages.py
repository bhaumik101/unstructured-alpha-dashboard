# utils/exposure_pages.py
# Unstructured Alpha — crawlable exposure pages, one per measured stock
#
# WHY
# ---
# The pages search engines index for this site were /ticker/{SYMBOL}: the
# retired signal product's Confluence Score and bullish/bearish counts -- the
# "stock pick" framing the product now disclaims. These pages are the current
# product instead: how one company has moved with each economic force, with its
# 90% range and evidence label, straight from the stock library.
#
# Served by the SEO service (seo/main.py) as plain server-rendered HTML, because
# the Streamlit app renders over a websocket that crawlers index poorly.
#
# RULES
# -----
#   * Only a stock that has been measured gets a page. Nothing is estimated to
#     fill one in, and an unmeasured ticker is a 404, not a thin page.
#   * Every string from the database is escaped.
#   * No forecast and no advice: the copy describes how the stock has moved.
#   * Pure functions of their inputs, so the whole page is testable without a
#     server or a database.

from __future__ import annotations

import json
import math
import re
from html import escape
from typing import Dict, Iterable, List, Optional

from utils import exposure as ex
from utils.funds import is_fund

SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,14}$")
STANDS_UP = ("clear", "tentative")
_ORDER = [f.key for f in ex.FACTORS]

# Proven findings: a Clear reading of a force whose Clear readings, for single
# stocks, pointed the right way in at least 70% of the next year's big weeks over
# at least 150 big weeks in the walk-forward tests (docs/RESEARCH_2026-11.md §8-9:
# 70 stocks x 3 held-out years). force -> (% held up, big weeks tested).
# The dollar (62%), small vs large (67%), inflation (36%) and the rest fall short.
PROVEN = {"rates": (78, 473), "oil": (78, 736), "value": (80, 2736)}


def is_proven(key: str, e: Optional[dict]) -> bool:
    """A Clear reading (not Tentative) of a force on the proven list."""
    return bool(e) and key in PROVEN and e.get("evidence") == "clear" and e.get("impact") is not None
_FACTOR = {f.key: f for f in ex.FACTORS}
_EXTRA = {f.key: f for f in ex.EXTRA_FACTORS}


def fmt_pct(x: Optional[float]) -> str:
    """Same output as report_ui.fmt_pct, without importing Streamlit."""
    if x is None or not math.isfinite(x):
        return "—"
    digits = 1 if abs(x) >= 0.95 else 2
    if round(x, digits) == 0:
        return f"{0:.{digits}f}%"
    sign = "+" if x > 0 else "−"
    return f"{sign}{abs(x):.{digits}f}%"


def lead_factor(rec: dict) -> Optional[str]:
    """The force this stock is most exposed to, among readings that held up.

    None when nothing held up: a page must not say a stock is "exposed to" a
    force on a reading that could not be told apart from zero.
    """
    exps = (rec or {}).get("exposures") or {}
    strong = [k for k in _ORDER if k in exps and exps[k].get("evidence") in STANDS_UP]
    return max(strong, key=lambda k: abs(exps[k]["impact"])) if strong else None


def _date(iso: str) -> str:
    from datetime import date

    try:
        d = date.fromisoformat(str(iso)[:10])
    except ValueError:
        return escape(str(iso))
    return f"{d:%b} {d.day}, {d.year}"


def _join(items: List[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def summary_sentence(symbol: str, rec: dict) -> str:
    """One paragraph from the stored numbers, in the report's own wording."""
    exps: Dict[str, dict] = rec.get("exposures") or {}
    keys = [k for k in _ORDER if k in exps]
    ranked = sorted(keys, key=lambda k: -abs(exps[k]["impact"]))
    clear = [ex.lower_label(_FACTOR[k].label) for k in ranked if exps[k]["evidence"] == "clear"]
    tent = [ex.lower_label(_FACTOR[k].label) for k in ranked if exps[k]["evidence"] == "tentative"]
    none = [ex.lower_label(_FACTOR[k].label) for k in keys if exps[k]["evidence"] not in STANDS_UP]
    weeks = rec.get("n_obs") or rec.get("window_weeks")
    span = (f"Over the {weeks} weeks to {_date(rec['as_of'])}" if weeks
            else f"In the three years to {_date(rec['as_of'])}")
    parts = []
    if clear:
        parts.append(f"clearly sensitive to {_join(clear)}")
    if tent:
        parts.append(f"tentatively sensitive to {_join(tent)}")
    if parts:
        text = f"{span}, {symbol} has been {' and '.join(parts)}."
    else:
        text = (f"{span}, {symbol} shows no clear sensitivity to any of the economic forces "
                f"measured, beyond its movement with the stock market.")
    if none:
        text += f" No measurable link to {_join(none)}."
    # The plain beta only: market_beta is the joint fit's coefficient and is not
    # what this sentence says. A record without it simply leaves the sentence out.
    beta = rec.get("market_beta_total")
    if beta is not None and math.isfinite(beta):
        text += (f" It has typically moved {beta:.2f} times as much as the U.S. stock market, "
                 f"which is accounted for separately.")
    return text


_SH_CSS = """<style>
/* The page header: a full-width navy band, the landing page's look carried onto
   every public page. The band is drawn by ::before (full-bleed from inside the
   centred column); the breadcrumb above it joins the same band. */
.card.sh{position:relative;background:none;border:0;border-radius:0;box-shadow:none;overflow:visible;padding:4px 0 28px;margin:0 0 26px;color:#e6edf7}
.card.sh::before,main>.crumb::before{content:"";position:absolute;z-index:-1;left:calc(50% - 50vw);right:calc(50% - 50vw);
  background:var(--navy)}
/* The band's gradient starts at the strip's solid navy, so the two meet without a seam. */
.card.sh::before{top:-64px;bottom:0;background:
  linear-gradient(rgba(168,181,199,.055) 1px,transparent 1px) 0 0/48px 48px,
  linear-gradient(90deg,rgba(168,181,199,.055) 1px,transparent 1px) 0 0/48px 48px,
  radial-gradient(700px 320px at 88% 10%,rgba(108,229,210,.12),transparent 65%),
  radial-gradient(600px 300px at 10% 120%,rgba(143,184,255,.08),transparent 65%),
  var(--navy);border-bottom:1px solid #1c2738}
.sh-top{display:flex;flex-wrap:wrap;align-items:center;gap:12px 16px}
.sh-tk{display:inline-grid;place-items:center;min-width:58px;height:44px;padding:0 12px;border-radius:11px;
  background:rgba(108,229,210,.1);color:#bff4ec;font-family:ui-monospace,"SF Mono",Menlo,monospace;font-weight:700;letter-spacing:.04em;
  box-shadow:inset 0 0 0 1px rgba(108,229,210,.5),0 0 24px -6px rgba(108,229,210,.45)}
.sh h1{margin:0;flex:1 1 280px;color:#fff;font-size:var(--fs-hero);font-weight:800;letter-spacing:-.025em;line-height:1.15;text-wrap:balance}
.sh .btn-secondary{background:rgba(255,255,255,.07);border-color:rgba(255,255,255,.28);color:#fff}
.sh .btn-secondary:hover{background:rgba(255,255,255,.14)}
.sh .small{color:#aebcd0}
.card.sh a:not(.btn){color:#8eebdc;text-decoration-color:rgba(142,235,220,.5);text-underline-offset:3px}
.card.sh a:not(.btn):hover{color:#fff;text-decoration-color:#fff}
.sh-chips{margin:12px 0 0;padding:0;list-style:none;color:#b6c4d8;font-size:var(--fs-sm);line-height:1.9}
.sh-chips li{display:inline}
.sh-chips li+li::before{content:"";display:inline-block;width:4px;height:4px;border-radius:50%;background:#5f7798;margin:0 10px 2px;vertical-align:middle}
.sh-chips a{color:#8eebdc;text-decoration:none;font-weight:600}.sh-chips a:hover{text-decoration:underline}
.sh-tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));margin:22px 0 0;padding:0;list-style:none;
  border-top:1px solid rgba(255,255,255,.12)}
.sh-tiles li{padding:16px 18px 0;border-left:1px solid rgba(255,255,255,.12)}
.sh-tiles li:first-child{border-left:0;padding-left:0}
.sh-tiles .k{display:block;color:#93a7c2;text-transform:uppercase;letter-spacing:.07em;font-size:var(--fs-xs);font-weight:700}
.sh-tiles b{display:block;margin:4px 0 2px;color:#fff;font-size:var(--fs-stat);font-weight:800;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.sh-tiles .s{display:block;color:#c0ccdd}
.sh-lead{margin:14px 0 0;color:#cfdaea;max-width:68ch;font-size:var(--fs-lead)}
.sh-lead a{color:#8eebdc}
@media (max-width:620px){.sh-tiles{grid-template-columns:1fr 1fr}.sh-tiles li{padding:12px 12px 0}
  .sh-tiles li:nth-child(odd){border-left:0;padding-left:0}.sh-tiles li:nth-child(n+3){border-top:1px solid rgba(255,255,255,.12);margin-top:12px}}
</style>"""


def stock_header_html(symbol: str, rec: dict, who: str, sector: Optional[str],
                      peers: Optional[dict], save: str = "") -> str:
    """The page's header card: ticker badge, name, sector and data date, and
    four tiles -- the clearest link, how many readings held up, how much the
    stock moves with the market, and how the clearest link compares with the
    sector. Every figure comes from the stored record; a tile with nothing
    honest to say is left out."""
    from utils.sector_pages import slug as sector_slug
    exps = rec.get("exposures") or {}
    core = [k for k in _ORDER if k in exps]
    held = [k for k in core if exps[k].get("evidence") in STANDS_UP]
    extra = [k for k in _EXTRA if k in exps]
    extra_held = [k for k in extra if exps[k].get("evidence") in STANDS_UP]
    lead = lead_factor(rec)
    tiles = []
    if lead:
        e = exps[lead]
        tiles.append((f'Clearest link: {escape(_FACTOR[lead].label)}', fmt_pct(e["impact"]),
                      f'{escape(ex.EVIDENCE_LABELS.get(e["evidence"], ""))} · in weeks when '
                      f'{escape(_FACTOR[lead].shock_phrase)}'))
    elif core:
        tiles.append(('Clearest link', 'None held up',
                      'No reading on the core five could be told apart from zero'))
    if core:
        tiles.append(('Held up', f'{len(held)} of {len(core)}',
                      'core forces' + (f' · {len(extra_held)} of {len(extra)} more' if extra else '')))
    beta = rec.get("market_beta_total")
    if beta is not None and math.isfinite(beta):
        tiles.append(('With the market', f'{beta:.2f}×', 'the U.S. stock market&#39;s weekly move, typically'))
    if lead and peers and lead in (peers.get("medians") or {}):
        tiles.append((f'{escape(peers["sector"])} median', fmt_pct(peers["medians"][lead]),
                      f'on {escape(ex.lower_label(_FACTOR[lead].label))}, across {peers["peers"]} peers'))
    chips = []
    if sector:
        chips.append(f'<a href="/sectors/{sector_slug(sector)}">{escape(sector)}</a>')
    chips.append(f'Data through {_date(rec["as_of"])}')
    weeks = rec.get("n_obs") or rec.get("window_weeks")
    chips.append(f'{weeks} weeks of weekly returns' if weeks else 'Three years of weekly returns')
    chips.append('Market move removed first')
    return (_SH_CSS + '<header class="card sh">'
            f'<div class="sh-top"><span class="sh-tk" aria-hidden="true">{escape(symbol)}</span>'
            f'<h1>{who}: economic exposure</h1>{save}</div>'
            '<ul class="sh-chips">' + "".join(f'<li>{c}</li>' for c in chips) + '</ul>'
            + ('<ul class="sh-tiles">' + "".join(
                f'<li><span class="k">{k}</span><b>{v}</b><span class="s small">{d}</span></li>'
                for k, v, d in tiles) + '</ul>' if tiles else '')
            + '</header>')


def tool_header_html(title: str, chips: Iterable[str], lead: str = "") -> str:
    """The header card the tool pages share (map, scenario, heatmap, what
    changed): the title, a row of facts about the data, and the lead. chips
    and lead are HTML; callers escape what they put in."""
    chips = [c for c in chips if c]
    return (_SH_CSS + '<header class="card sh">'
            f'<div class="sh-top"><h1>{escape(title)}</h1></div>'
            + ('<ul class="sh-chips">' + "".join(f'<li>{c}</li>' for c in chips) + '</ul>' if chips else '')
            + (f'<p class="sh-lead">{lead}</p>' if lead else '')
            + '</header>')


def data_chips(n: int, what: str, as_of: str) -> List[str]:
    """The usual facts for a tool page: how many stocks, through when, and how."""
    return [f"{n:,} {what}", f"Data through {_date(as_of)}" if as_of else "",
            "Market move removed first", "Three years of weekly returns"]


def page_title(symbol: str, name: str) -> str:
    who = f"{name} ({symbol})" if name and name != symbol else symbol
    return f"{who}: exposure to interest rates, inflation, oil and the dollar"


# ── the page ────────────────────────────────────────────────────────────────

_CSS = """
:root{--on-bright:#13213a;--fs-xs:.76rem;--fs-sm:.86rem;--fs-body:1rem;--fs-lead:1.08rem;--fs-h2:1.32rem;--fs-stat:1.7rem;
  --fs-hero:clamp(1.65rem,1.15rem + 1.9vw,2.35rem);--shadow:0 1px 2px rgba(13,34,59,.05),0 10px 30px -18px rgba(13,34,59,.28);
  --bg:#f5f7fa;--surface:#fff;--subtle:#eef2f7;--ink:#152033;--ink2:#3d4a5f;--ink3:#526176;
  --line:#dce3ec;--accent:#0b6f64;--navy:#0b111a;--navy2:#101824;--bright:#d8b66a;--act:#6ce5d2;--act-ink:#04201c;
  --clear-bg:#dcf3ea;--clear-ink:#0b6a4e;--tent-bg:#fdefd6;--tent-ink:#8a4f00;--zero-bg:#eceff4;--zero-ink:#4a5568;}
@media (prefers-color-scheme:dark){:root{--shadow:0 1px 2px rgba(0,0,0,.3),0 12px 30px -18px rgba(0,0,0,.6);--bg:#080d14;--surface:#101824;--subtle:#162131;--ink:#f3f6fa;
  --ink2:#c3cddb;--ink3:#a8b5c7;--line:#263448;--accent:#6ce5d2;--navy:#0b111a;--navy2:#101824;
  --clear-bg:#11392e;--clear-ink:#7fdcb8;--tent-bg:#3a2a0d;--tent-ink:#f5c774;--zero-bg:#1f2a3c;--zero-ink:#b3bfd2;}}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--ink);font-family:Inter,"SF Pro Text","Segoe UI",system-ui,sans-serif;
  line-height:1.6;font-variant-numeric:tabular-nums;overflow-x:clip}
a{color:var(--accent)}
.skip{position:absolute;left:12px;top:-60px;background:var(--act);color:var(--act-ink);padding:8px 14px;border-radius:8px;font-weight:700}
.skip:focus{top:8px}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.bar{background:var(--navy);border-bottom:1px solid #1c2738}
.bar-in{max-width:1160px;margin:0 auto;padding:14px 16px;display:flex;align-items:center;justify-content:space-between;gap:12px}
.brand{color:#fff;font-weight:800;letter-spacing:-.01em;text-decoration:none}.brand span{color:var(--bright)}
.bar a.cta{background:var(--act);color:var(--act-ink);font-weight:700;text-decoration:none;padding:8px 14px;border-radius:10px;font-size:.88rem}
.bar-in{flex-wrap:wrap}
.site-nav{display:flex;flex-wrap:wrap;gap:4px 16px;align-items:center;flex:1 1 auto;justify-content:center}
.site-nav a{color:#d6e2f3;text-decoration:none;font-size:.88rem;font-weight:600;padding:6px 0;border-bottom:2px solid transparent}
.site-nav a:hover{color:#fff}.site-nav a[aria-current=page]{color:#fff;border-bottom-color:var(--act)}
.go{display:flex;gap:6px}.go input{width:118px;min-height:36px;border-radius:9px;border:1px solid #2c3b52;
  background:#101824;color:#fff;padding:0 10px;font:inherit;font-size:.88rem;text-transform:uppercase}
.go input::placeholder{color:#9fb3cc;text-transform:none}
.go button{min-height:36px;border-radius:9px;border:0;background:#1c2a3d;color:#fff;font:inherit;font-size:.88rem;
  font-weight:650;padding:0 10px;cursor:pointer}
@media (max-width:1120px){.bar a.cta{display:none}}
@media (max-width:940px){.bar-in{padding:10px 16px;row-gap:6px}
  .site-nav{order:3;flex-basis:100%;flex-wrap:nowrap;justify-content:flex-start;gap:16px;overflow-x:auto;
    scrollbar-width:none;margin:0 -16px;padding:0 16px}
  .site-nav::-webkit-scrollbar{display:none}.site-nav a{white-space:nowrap}
  .go input{width:96px}}
.pband{background:radial-gradient(700px 260px at 85% 0%,rgba(108,229,210,.12),transparent 65%),var(--navy);color:#eef3fa;margin-top:36px}
.pband-in{max-width:1160px;margin:0 auto;padding:28px 16px;display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);gap:18px 32px;align-items:center}
.pband h2{color:#fff;margin:0 0 6px}.pband p{color:rgba(238,243,250,.84);margin:0;max-width:560px}
.pband-cta{display:flex;flex-wrap:wrap;gap:10px;justify-content:flex-end}
.pband-go{background:var(--act);color:var(--act-ink)}.pband-go:hover{filter:brightness(1.06)}
.pband-ghost{border:1px solid rgba(255,255,255,.45);color:#fff}.pband-ghost:hover{background:rgba(255,255,255,.08)}
.pband a[hidden]{display:none}
@media (max-width:760px){.pband-in{grid-template-columns:1fr}.pband-cta{justify-content:flex-start}}
.site-foot{border-top:1px solid var(--line);background:var(--subtle)}
.site-foot-in{max-width:1160px;margin:0 auto;padding:22px 16px 30px;display:grid;
  grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:18px}
.site-foot h2{font-size:.82rem;margin:0 0 6px;text-transform:uppercase;letter-spacing:.05em;color:var(--ink3)}
.site-foot ul{list-style:none}.site-foot li{margin:3px 0}.site-foot a{color:var(--ink2);font-size:.92rem;text-decoration:none}
.site-foot a:hover{text-decoration:underline}.site-foot p{font-size:.82rem;color:var(--ink3)}
main{max-width:1160px;margin:0 auto;padding:30px 16px 56px}
main>p,main>ul:not([class]),main>ol:not([class]){max-width:75ch}
.crumb{font-size:var(--fs-sm);color:var(--ink3);margin-bottom:10px}.crumb a{color:var(--ink3)}
main>.crumb{position:relative;color:#8ea3bf;margin:0;padding:0 0 14px}main>.crumb a{color:#c4d2e6;text-decoration:underline;text-decoration-color:rgba(196,210,230,.45);text-underline-offset:3px}
main>.crumb a:hover{color:#fff;text-decoration-color:#fff}main>.crumb::before{top:-30px;bottom:0}
h1{font-size:1.7rem;line-height:1.25;letter-spacing:-.02em;margin-bottom:6px}
.meta{color:var(--ink3);font-size:.88rem;margin-bottom:16px}
.lead{font-size:var(--fs-lead);color:var(--ink2);max-width:70ch;margin-bottom:22px}
h2{font-size:var(--fs-h2);font-weight:750;letter-spacing:-.015em;margin:38px 0 12px;text-wrap:balance}
h3{font-size:.8rem;margin:14px 0 8px;letter-spacing:.05em;text-transform:uppercase;color:var(--ink3)}
.card{background:var(--surface);border:1px solid var(--line);border-radius:14px;overflow-x:auto;box-shadow:var(--shadow)}
@media (prefers-color-scheme:dark){.card:not(.sh),details.more{background:linear-gradient(180deg,rgba(255,255,255,.04),rgba(255,255,255,.008) 60%),var(--surface);border-color:rgba(148,180,210,.16);box-shadow:inset 0 1px 0 rgba(255,255,255,.05),var(--shadow)}}
table{width:100%;border-collapse:collapse;font-size:.92rem}
th{text-align:left;font-weight:650;color:var(--ink3);padding:10px 12px;border-bottom:1px solid var(--line);white-space:nowrap}
td{padding:10px 12px;border-bottom:1px solid var(--line);vertical-align:top;color:var(--ink2)}
tr:last-child td{border-bottom:0}
td b{color:var(--ink)}
.shock{display:block;font-size:var(--fs-sm);color:var(--ink3)}
.chip{display:inline-block;padding:2px 9px;border-radius:999px;font-size:.78rem;font-weight:650;white-space:nowrap}
.chip-clear{background:var(--clear-bg);color:var(--clear-ink)}.chip-tentative{background:var(--tent-bg);color:var(--tent-ink)}
.chip-zero{background:var(--zero-bg);color:var(--zero-ink)}
.v-weak{color:var(--ink3)}
.foot{font-size:var(--fs-sm);color:var(--ink3);padding:12px 14px;background:var(--subtle)}
.actions{display:flex;flex-wrap:wrap;gap:10px;margin:22px 0 6px}
.btn{display:inline-flex;align-items:center;min-height:44px;padding:0 18px;border-radius:11px;font-weight:700;text-decoration:none;
  transition:transform .12s ease,filter .12s ease,background .12s ease}
.btn:hover{transform:translateY(-1px)}
.btn-primary{background:var(--act);color:var(--act-ink);box-shadow:0 8px 22px -12px rgba(108,229,210,.7)}.btn-primary:hover{filter:brightness(1.05)}
@media (prefers-reduced-motion:reduce){.btn{transition:none}.btn:hover{transform:none}}
.btn-secondary{background:var(--surface);border:1px solid var(--line);color:var(--ink)}
details.more{margin:14px 0;border:1px solid var(--line);border-radius:14px;background:var(--surface)}details.more>summary{list-style:none;cursor:pointer;display:flex;align-items:center;gap:12px;padding:14px 18px;border-radius:14px}details.more>summary::-webkit-details-marker{display:none}details.more>summary:hover{background:var(--subtle)}details.more>summary h2{margin:0;font-size:var(--fs-lead);font-weight:700}details.more>summary .hint{color:var(--ink3);font-size:var(--fs-sm);margin-left:auto;text-align:right}details.more>summary::after{content:"";flex:none;width:9px;height:9px;border-right:2px solid var(--ink3);border-bottom:2px solid var(--ink3);transform:rotate(45deg);margin:-4px 2px 0 4px;transition:transform .18s}details.more[open]>summary::after{transform:rotate(-135deg);margin-top:4px}details.more[open]>summary{border-bottom:1px solid var(--line);border-radius:14px 14px 0 0}details.more>.in{padding:6px 18px 16px}details.more>.in>.card{box-shadow:none;margin:10px 0}details.more.quiet{border:0;background:none}details.more.quiet>summary{padding:8px 0;font-weight:650;color:var(--ink2)}details.more.quiet[open]>summary{border:0}details.more.quiet>.in{padding:0}@media (max-width:560px){details.more>summary{display:grid;grid-template-columns:1fr auto;gap:4px 12px}details.more>summary::after{grid-column:2;grid-row:1;align-self:center}details.more>summary .hint{grid-column:1/-1;grid-row:2;margin-left:0;text-align:left}}details.embed>summary{list-style:none;display:inline-flex;align-items:center;gap:10px;color:var(--ink2)}details.embed>summary::-webkit-details-marker{display:none}details.embed>summary::after{content:"";width:8px;height:8px;border-right:2px solid var(--ink3);border-bottom:2px solid var(--ink3);transform:rotate(45deg);margin-top:-4px;transition:transform .18s}details.embed[open]>summary::after{transform:rotate(-135deg);margin-top:4px}
details.embed{margin:24px 0 8px}details.embed summary{cursor:pointer;font-weight:650}
details.embed textarea{margin:8px 0;padding:8px;border:1px solid var(--line);border-radius:8px;background:var(--surface);color:var(--ink)}
.related{display:flex;flex-wrap:wrap;gap:8px;list-style:none}
.st-top{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px 16px;margin:10px 0 4px}
.st-top .btn{min-height:40px}
.jump{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 12px}.jump ul{display:flex;flex-wrap:wrap;gap:4px 14px;list-style:none;margin:0;padding:0}
.jump a{font-weight:600}
h2[id]{scroll-margin-top:12px}
.related a{display:inline-block;padding:7px 12px;border:1px solid var(--line);border-radius:10px;background:var(--surface);
  color:var(--ink);text-decoration:none;font-size:.92rem}
.caveat{border-top:1px solid var(--line);padding:14px 0 0;color:var(--ink3);margin:30px 0 10px;font-size:var(--fs-sm)}
.caveat b{color:var(--ink2)}.caveat::before{content:"i";display:inline-grid;place-items:center;width:16px;height:16px;margin-right:7px;
  border-radius:50%;border:1px solid var(--ink3);font-weight:700;font-size:var(--fs-xs);line-height:1;vertical-align:1px}
.me{display:inline-flex;align-items:center;gap:6px;min-height:36px;padding:0 12px 0 9px;border-radius:999px;text-decoration:none;
  background:rgba(255,194,75,.12);border:1px solid rgba(255,194,75,.45);color:#ffe2a3;font-size:var(--fs-sm);font-weight:700;white-space:nowrap}
.me:hover{background:rgba(255,194,75,.2)}.me[hidden]{display:none}.me svg{width:15px;height:15px;flex:none}
.me .lv{color:#d6e2f3;font-weight:600}
@media (max-width:1400px){.me .lv{display:none}}
.small{font-size:var(--fs-sm);color:var(--ink3)}
.grid{columns:3 220px;column-gap:16px}.grid li{list-style:none;break-inside:avoid;margin:0 0 6px}
.forces{columns:2 280px;column-gap:24px}.forces li{list-style:none;break-inside:avoid;margin:0 0 10px}
.forces a{font-weight:650}
th[scope=row]{font-weight:650;color:var(--ink);white-space:normal}
"""


def _chip(evidence: str) -> str:
    cls = {"clear": "chip-clear", "tentative": "chip-tentative"}.get(evidence, "chip-zero")
    return f'<span class="chip {cls}">{escape(ex.EVIDENCE_LABELS.get(evidence, evidence))}</span>'


# Analytics labels for the public pages: (the section's hub, one of its detail
# pages). The page-view beacon sends only these, and /api/track (seo/track_api.py)
# accepts only these -- a public write path stores no free text.
PAGE_LABELS: Dict[str, tuple] = {
    "exposure": ("Stocks", "Stock page"), "sectors": ("Sectors", "Sector page"),
    "forces": ("Forces", "Force page"), "map": ("Map", None), "scenario": ("Scenario", None),
    "heatmap": ("Heatmap", None), "compare": ("Compare", None), "mylist": ("My list", None),
    "explore": ("What if", None), "guess": ("Guess", None), "quiz": ("Quiz", None),
    "learn": ("Learn", None), "tools": ("Tools", None), "changes": ("What changed", None),
    "evidence": ("Track record", None), "etfs": ("ETFs", None), "xray": ("X-ray", None),
    "when": ("What moved when", "When page"),
    # Added 2026-12-18: /earnings (#448) and /catalysts sent no page view at all, so the
    # search traffic the earnings pages were built for could not be counted.
    "earnings": ("Earnings", "Earnings page"), "catalysts": ("Catalysts", None),
}
ALL_PAGE_LABELS = frozenset(x for pair in PAGE_LABELS.values() for x in pair if x)


def page_label(canonical: str) -> Optional[str]:
    """The analytics label for a public page, from its canonical URL; None for
    anything not listed (no beacon is sent for it)."""
    from urllib.parse import urlsplit
    parts = [p for p in urlsplit(canonical).path.split("/") if p]
    if not parts or parts[0] not in PAGE_LABELS:
        return None
    hub, detail = PAGE_LABELS[parts[0]]
    return detail if len(parts) > 1 and detail else hub


# One page view per page load, sent to www's same-origin /api/track relay (which
# adds the visitor's address and the ingest token; anything posted straight to
# the SEO origin is refused there, so only canonical www traffic is counted).
# No cookie, nothing stored in the browser, no third party -- the same beacon as
# the landing page's (unstructured-alpha-web/app/layout.tsx).
_TRACK_JS = ('(function(){try{if(window.__uaTrackInit)return;window.__uaTrackInit=1;'
             # Internal traffic (the owner's own browsers, our checks) is flagged, never counted:
             # ?ua_internal=1 marks this browser, ?ua_internal=0 unmarks it (utils/growth_metrics).
             'var I=false;try{var q=location.search;if(/[?&]ua_internal=1/.test(q))localStorage.setItem("ua-internal","1");'
             'if(/[?&]ua_internal=0/.test(q))localStorage.removeItem("ua-internal");I=localStorage.getItem("ua-internal")==="1";}catch(e){}'
             'window.__uaInternal=I;'
             'var b=JSON.stringify({event:"page_view",page:__LABEL__,internal:I||undefined});'
             'if(navigator.sendBeacon){navigator.sendBeacon("/api/track",new Blob([b],{type:"application/json"}));}'
             'else{fetch("/api/track",{method:"POST",body:b,keepalive:true,'
             'headers:{"Content-Type":"application/json"}}).catch(function(){});}'
             # tool_used: the first real use of a tool on this page (utils/progress
             # queues uses that happen before this script, at the end of <body>).
             'window.uaUsed=function(t){try{var u=JSON.stringify({event:"tool_used",page:__LABEL__,tool:t,internal:I||undefined});'
             'if(navigator.sendBeacon){navigator.sendBeacon("/api/track",new Blob([u],{type:"application/json"}));}'
             'else{fetch("/api/track",{method:"POST",body:u,keepalive:true,'
             'headers:{"Content-Type":"application/json"}}).catch(function(){});}}catch(e){}};'
             '(window.uaQ||[]).forEach(window.uaUsed);window.uaQ=[];'
             '}catch(e){}})()')


def _track_script(canonical: str) -> str:
    label = page_label(canonical)
    return (f'<script>window.__uaPage={json.dumps(label)};{_TRACK_JS.replace("__LABEL__", json.dumps(label))}</script>'
            if label else "")


# A site-wide notice above every page's content, set by the SEO service while it
# serves the stored copy of the library during a database outage (and cleared
# when the database is back). Plain HTML; empty means no notice.
SITE_NOTICE = {"html": ""}


def _notice() -> str:
    h = SITE_NOTICE.get("html") or ""
    return f'<p class="caveat" role="status">{h}</p>' if h else ""


# A returning learner sees their streak and level in the bar on every page,
# linking back to their path (utils/progress.py). Nothing shows for a visitor
# who has not played: an empty "0" badge would be noise, not a nudge.
_ME_JS = r"""
(function(){
  try {
    var a = document.getElementById('ua-me'); if (!a || !window.UAP) return;
    var s = UAP.summary(); if (!s.xp) return;
    var flame = '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="#ffc24b" d="M12 2c1 3.5 4.5 5.6 4.5 10a4.5 4.5 0 0 1-9 0c0-1.7.7-3 1.7-4.1.2 1.6 1 2.7 2.3 3.1C11 8.6 11 5 12 2z"/></svg>';
    a.innerHTML = flame + '<span>' + (s.streak ? s.streak + '-day streak' : 'Level ' + s.levelNo) + '</span>'
      + '<span class="lv">· ' + s.level + '</span>';
    a.setAttribute('aria-label', 'Your learning path: ' + s.level + ', ' + s.xp + ' XP' + (s.streak ? ', ' + s.streak + '-day streak' : ''));
    a.hidden = false;
  } catch (e) {}
})();
"""


def _since_head() -> str:
    """window.UAS (utils/since_visit) first in <body>: stock pages remember
    what they show, and My list reads it, from inside the page body."""
    from utils.since_visit import since_js
    return f"<script>{since_js()}</script>"


def _SINCE_CSS() -> str:
    from utils.since_visit import CARD_CSS
    return CARD_CSS


def _since_card() -> str:
    from utils.since_visit import CARD_JS
    return f"<script>{CARD_JS}</script>"


def _me_script() -> str:
    from utils.progress import progress_js
    return f"<script>{progress_js()}</script><script>{_ME_JS}</script>"


def _signup(canonical: str) -> str:
    """The weekly email's sign-up box, on the pages it fits (utils/public_weekly)."""
    try:
        from utils.public_weekly import signup_html
        return signup_html(page_label(canonical))
    except Exception:
        return ""



# A jump link or shared #anchor into a folded section opens it: details only
# auto-open on fragment navigation in some browsers, so do it everywhere.
_OPEN_JS = ("<script>(function(){function o(){var h=location.hash.slice(1);if(!h)return;"
            "var e=document.getElementById(h);while(e){if(e.tagName==='DETAILS')e.open=true;e=e.parentElement;}}"
            "o();addEventListener('hashchange',o);})();</script>")


def more_html(anchor: str, title: str, hint: str, inner: str, open_: bool = False,
              quiet: bool = False) -> str:
    """A folded section: the heading and a one-line hint stay visible, the
    detail opens on demand. The content is in the HTML either way, so search
    engines and find-in-page see all of it."""
    cls = "more quiet" if quiet else "more"
    head = f'<h2>{title}</h2>' if not quiet else title
    return (f'<details class="{cls}"{f" id={chr(34)}{anchor}{chr(34)}" if anchor else ""}{" open" if open_ else ""}>'
            f'<summary>{head}' + (f'<span class="hint">{hint}</span>' if hint else '')
            + f'</summary><div class="in">{inner}</div></details>')

def _shell(title: str, description: str, canonical: str, json_ld: dict, body: str,
           app_url: str, robots: str = "", og_image: str = "") -> str:
    """og_image: a 1200x630 preview for shares; the site's own image when empty."""
    ld = json.dumps(json_ld, separators=(",", ":")).replace("</", "<\\/")
    if not og_image:
        from urllib.parse import urlsplit
        u = urlsplit(canonical)
        og_image = f"{u.scheme}://{u.netloc}/og-image.png"
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{escape(title)}</title>'
        + (f'<meta name="robots" content="{escape(robots)}">' if robots else "") +
        f'<meta name="description" content="{escape(description)}">'
        f'<link rel="canonical" href="{escape(canonical)}">'
        f'<meta property="og:type" content="website"><meta property="og:title" content="{escape(title)}">'
        f'<meta property="og:description" content="{escape(description)}">'
        f'<meta property="og:url" content="{escape(canonical)}"><meta property="og:site_name" content="Unstructured Alpha">'
        f'<meta property="og:image" content="{escape(og_image)}">'
        '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">'
        '<meta name="twitter:card" content="summary_large_image">'
        '<link rel="preconnect" href="https://fonts.googleapis.com">'
        '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap">'
        f'<script type="application/ld+json">{ld}</script>'
        f'<style>{_CSS}{_SINCE_CSS()}</style></head><body>{_since_head()}'
        '<a class="skip" href="#main">Skip to content</a>'
        '<header class="bar"><div class="bar-in">'
        '<a class="brand" href="/">UNSTRUCTURED <span>ALPHA</span></a>'
        f'{_site_nav(canonical)}'
        '<a class="me" id="ua-me" href="/learn#path" hidden></a>'
        '<form class="go" action="/go" method="get" role="search">'
        '<label for="go-t" class="sr-only" style="position:absolute;left:-9999px">Find a stock</label>'
        '<input id="go-t" name="t" placeholder="Search  /" autocomplete="off" spellcheck="false" maxlength="15" data-ua-palette-input>'
        '<button type="submit">Go</button></form>'
        f'<a class="cta" href="{escape(app_link(app_url, "/", canonical))}">Measure a portfolio</a>'
        '</div></header>'
        f'<main id="main">{_notice()}{body}{_signup(canonical)}</main>{_product_band(app_url, canonical)}{_site_footer(app_url)}'
        f'{_me_script()}{_since_card()}{_track_script(canonical)}'
        '<script src="/palette.js" defer></script>'
        + (_OPEN_JS if 'class="more' in body else '') + '</body></html>')


# The public tools, in the order the header shows them. Every page carries the
# same header and footer so a visitor can reach any of them from anywhere.
NAV = (("/xray", "X-ray"), ("/exposure", "Stocks"), ("/sectors", "Sectors"), ("/forces", "Forces"),
       ("/map", "Map"), ("/explore", "What if?"), ("/compare", "Compare"))
MORE = (("/tools", "All free tools"), ("/when", "What moved when"), ("/etfs", "ETFs"), ("/mylist", "My list"), ("/scenario", "Build a scenario"), ("/heatmap", "Market heatmap"), ("/quiz", "Daily quiz"), ("/guess", "Whose fingerprint?"), ("/learn", "How to read these pages"),
        ("/changes", "What changed this week"), ("/evidence", "Track record"))


def _site_nav(canonical: str) -> str:
    from urllib.parse import urlsplit
    path = urlsplit(canonical).path or "/"

    def link(href: str, label: str) -> str:
        here = path == href or path.startswith(href + "/")
        return f'<a href="{href}"' + (' aria-current="page"' if here else "") + f'>{escape(label)}</a>'
    return '<nav class="site-nav" aria-label="Site">' + "".join(link(h, t) for h, t in NAV) + '</nav>'


def app_link(app_url: str, path: str, canonical: str, **params: str) -> str:
    """A link into the app that says which public page sent the visitor."""
    from urllib.parse import urlencode, urlsplit
    page = urlsplit(canonical).path.strip("/").split("/")[0] or "home"
    q = dict(params, utm_source="public_tools", utm_medium="owned", utm_content=page)
    return f"{app_url}{path}?{urlencode(q)}"


# Every public page ends on the product: the same measurement, for a whole
# portfolio. When the visitor has saved stocks to My list, the band offers to
# measure exactly those (the app opens a report from ?h=XOM,DAL).
_BAND_SCRIPT = r"""
(function(){
  var a = document.getElementById('pb-mine'); if (!a) return;
  var l = []; try { l = JSON.parse(localStorage.getItem('ua-list') || '[]'); } catch (e) {}
  l = (Array.isArray(l) ? l : []).filter(function(t){ return /^[A-Z0-9][A-Z0-9.\-]{0,14}$/.test(t); }).slice(0, 25);
  if (l.length < 2) return;
  var u = new URL(a.href); u.searchParams.set('h', l.join(',')); a.href = u.toString();
  a.textContent = 'Measure your ' + l.length + ' saved stocks as a portfolio'; a.hidden = false;
  document.getElementById('pb-own').hidden = true;
})();
"""


def _product_band(app_url: str, canonical: str) -> str:
    return (
        '<section class="pband" aria-labelledby="pband-h"><div class="pband-in">'
        '<div><h2 id="pband-h">Your portfolio, measured the same way</h2>'
        '<p>Every figure on these pages is one stock at a time. The app measures a whole portfolio: '
        'which forces it is exposed to, which holdings cause it, and how sure the reading is. '
        'Free, no account for the first report.</p></div>'
        '<div class="pband-cta">'
        f'<a class="btn pband-go" id="pb-mine" hidden href="{escape(app_link(app_url, "/", canonical))}">Measure your saved stocks</a>'
        f'<a class="btn pband-go" id="pb-own" href="{escape(app_link(app_url, "/", canonical))}">Measure your holdings</a>'
        f'<a class="btn pband-ghost" href="{escape(app_link(app_url, "/", canonical, sample="balanced"))}">See a sample report</a>'
        f'</div></div><script>{_BAND_SCRIPT}</script></section>')


def _site_footer(app_url: str) -> str:
    def ul(items) -> str:
        return "<ul>" + "".join(f'<li><a href="{h}">{escape(t)}</a></li>' for h, t in items) + "</ul>"
    return (
        '<footer class="site-foot"><div class="site-foot-in">'
        f'<div><h2>Explore</h2>{ul(NAV)}</div>'
        f'<div><h2>More</h2>{ul(MORE)}</div>'
        f'<div><h2>Your portfolio</h2>{ul(((escape(app_url) + "/", "Measure a portfolio"), (escape(app_url) + "/scenarios", "Stress-test it"), (escape(app_url) + "/methodology", "Methodology")))}</div>'
        '<div><h2>Unstructured Alpha</h2><p>How U.S. stocks have moved with interest rates, inflation, '
        'the dollar, oil and more, measured weekly. It describes the past and is not a forecast or '
        'investment advice.</p></div>'
        '</div></footer>')


_RC_CSS = """<style>
.rc{margin:4px 0 14px;padding:14px 16px}
.rc-row{display:grid;grid-template-columns:minmax(120px,190px) minmax(0,1fr) 64px;gap:14px;align-items:center;padding:7px 0}
.rc-row+.rc-row{border-top:1px solid var(--line)}
.rc-l{font-weight:600;color:var(--ink);font-size:.92rem}
.rc-t{position:relative;height:22px}
.rc-t::before{content:"";position:absolute;left:0;right:0;top:10px;height:2px;background:var(--subtle)}
.rc-z{position:absolute;top:0;bottom:0;width:2px;margin-left:-1px;background:var(--ink3)}
.rc-r{position:absolute;top:6px;height:10px;border-radius:5px}
.rc-r.u{background:rgba(47,111,189,.35)}.rc-r.d{background:rgba(181,101,29,.38)}
.rc-d{position:absolute;top:4px;width:14px;height:14px;margin-left:-7px;border-radius:50%;border:2px solid var(--surface)}
.rc-d.u{background:#2f6fbd}.rc-d.d{background:#b5651d}
.rc-p{position:absolute;top:-3px;width:0;height:0;margin-left:-5px;border-left:5px solid transparent;border-right:5px solid transparent;border-top:7px solid var(--ink)}
.rc-v{text-align:right;font-variant-numeric:tabular-nums;font-weight:700}
.rc-f .rc-v{font-weight:400;color:var(--ink3)}
.rc-ax{display:grid;grid-template-columns:minmax(120px,190px) minmax(0,1fr) 64px;gap:14px;font-size:.78rem;color:var(--ink3)}
.rc-ax span:nth-child(2){display:flex;justify-content:space-between}
.rc-key{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:.78rem;color:var(--ink3);margin-top:8px}
.rc-key i{display:inline-block;vertical-align:-2px;margin-right:5px}
@media (prefers-color-scheme:dark){.rc-d.u{background:#5a8fd4}.rc-d.d{background:#c9822f}
  .rc-r.u{background:rgba(90,143,212,.4)}.rc-r.d{background:rgba(201,130,47,.4)}}
.rc-f .rc-r{background:var(--line)}.rc-f .rc-d{background:var(--surface);border:2px solid var(--ink3)}
@media (max-width:640px){.rc-row,.rc-ax{grid-template-columns:96px minmax(0,1fr) 56px;gap:8px}.rc-l{font-size:.82rem}}
</style>"""


def range_chart_html(exps: dict, keys: List[str], peers: Optional[dict] = None) -> str:
    """The core readings at a glance, drawn to one scale: a dot for the typical
    move, a bar for its 90% range, the zero line, and the sector peers' median
    as a small triangle above the line. Held-up readings in colour; the rest hollow and grey.
    Decorative: the table under it carries the same figures."""
    keys = [k for k in keys if k in exps]
    if not keys:
        return ""
    med = (peers or {}).get("medians") or {}
    span = max([abs(exps[k]["low"]) for k in keys] + [abs(exps[k]["high"]) for k in keys]
               + [abs(med[k]) for k in keys if k in med] + [0.5])
    span *= 1.05

    def pos(v: float) -> str:
        return f"{50 + 50 * v / span:.2f}%"
    rows = []
    for k in keys:
        e = exps[k]
        strong = e["evidence"] in STANDS_UP
        side = "u" if e["impact"] >= 0 else "d"
        lo, hi = min(e["low"], e["high"]), max(e["low"], e["high"])
        peer = (f'<span class="rc-p" style="left:{pos(med[k])}"></span>' if k in med else "")
        rows.append(
            f'<div class="rc-row{"" if strong else " rc-f"}" title="{escape(_FACTOR[k].label)}: '
            f'{fmt_pct(e["impact"])}, 90% range {fmt_pct(e["low"])} to {fmt_pct(e["high"])}">'
            f'<span class="rc-l">{escape(_FACTOR[k].label)}</span>'
            f'<span class="rc-t"><span class="rc-z" style="left:50%"></span>'
            f'<span class="rc-r {side}" style="left:{pos(lo)};width:{50 * (hi - lo) / span:.2f}%"></span>'
            f'{peer}<span class="rc-d {side}" style="left:{pos(e["impact"])}"></span></span>'
            f'<span class="rc-v">{fmt_pct(e["impact"])}</span></div>')
    tick = fmt_pct(span)
    key = ('<span><i style="width:12px;height:12px;border-radius:50%;background:#2f6fbd"></i>'
           'Typical move (held up)</span>'
           '<span><i style="width:12px;height:12px;border-radius:50%;border:2px solid var(--ink3)"></i>'
           'Could not be told apart from zero</span>'
           '<span><i style="width:22px;height:8px;border-radius:4px;background:rgba(47,111,189,.35)"></i>'
           '90% range</span>'
           + (f'<span><i style="border-left:5px solid transparent;border-right:5px solid transparent;'
              f'border-top:7px solid var(--ink)"></i>{escape(peers["sector"])} median</span>' if med else ""))
    return (_RC_CSS
            + '<figure class="card rc"><div aria-hidden="true">' + "".join(rows)
            + f'<div class="rc-ax"><span></span><span><span>−{tick[1:]}</span><span>0</span>'
              f'<span>{tick}</span></span><span></span></div></div>'
            + f'<figcaption class="rc-key">{key}<span>Same figures in the table below.</span></figcaption></figure>')


def universe_map_html(symbol: str, rec: dict, stocks: Iterable[dict], sector: Optional[str] = None) -> str:
    """Where this stock sits among every stock on record, on its two largest
    core readings: one dot per stock, its sector's dots brighter, this one
    ringed and labelled. Server-drawn SVG from the stored readings; empty when
    there are too few to draw. Readings past the axis are drawn at its edge,
    and the caption says how many."""
    from utils.sector_pages import sector_by_ticker
    exps = rec.get("exposures") or {}
    keys = sorted((k for k in _ORDER if k in exps), key=lambda k: -abs(exps[k]["impact"]))[:2]
    if len(keys) < 2:
        return ""
    kx, ky = keys
    secs = sector_by_ticker()
    pts = []
    for st in stocks:
        e = st.get("exposures") or {}
        if kx in e and ky in e and st.get("ticker") != symbol:
            pts.append((st["ticker"], e[kx]["impact"], e[ky]["impact"], secs.get(st["ticker"]) == sector and sector))
    if len(pts) < 40:
        return ""

    def span(vals, own):
        # 97th percentile of the others, widened if needed so this stock is never clipped.
        v = sorted(abs(x) for x in vals)[int(len(vals) * 0.97)]
        return max(0.5, math.ceil(max(v, abs(own)) * 2) / 2)
    sx = span([p[1] for p in pts], exps[kx]["impact"])
    sy = span([p[2] for p in pts], exps[ky]["impact"])
    W, H, P = 720, 400, 40

    def X(v):
        return P + (max(-sx, min(sx, v)) + sx) / (2 * sx) * (W - 2 * P)

    def Y(v):
        return H - P - (max(-sy, min(sy, v)) + sy) / (2 * sy) * (H - 2 * P)
    clipped = sum(abs(p[1]) > sx or abs(p[2]) > sy for p in pts)
    dots = "".join(
        f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="{3.2 if peer else 2.4}" class="um-{"peer" if peer else "dot"}"/>'
        for _, x, y, peer in sorted(pts, key=lambda p: bool(p[3])))
    me_x, me_y = X(exps[kx]["impact"]), Y(exps[ky]["impact"])
    lx, ly = escape(ex.lower_label(_FACTOR[kx].label)), escape(ex.lower_label(_FACTOR[ky].label))
    anchor = "end" if me_x > W - 140 else "start"
    off = -14 if anchor == "end" else 14
    n_peer = sum(1 for p in pts if p[3])
    return (
        f'<h2 id="sits">Where {escape(symbol)} sits among {len(pts) + 1:,} stocks</h2>'
        '<figure class="card um">'
        f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{escape(symbol)} plotted with every stock on record by how it moved '
        f'with {lx} (across) and {ly} (up and down): {escape(symbol)} at {fmt_pct(exps[kx]["impact"])} and {fmt_pct(exps[ky]["impact"])}.">'
        f'<rect x="{P}" y="{P}" width="{W - 2 * P}" height="{H - 2 * P}" class="um-field"/>'
        + "".join(f'<line x1="{X(f * sx):.1f}" y1="{P}" x2="{X(f * sx):.1f}" y2="{H - P}" class="um-grid"/>'
                  f'<line x1="{P}" y1="{Y(f * sy):.1f}" x2="{W - P}" y2="{Y(f * sy):.1f}" class="um-grid"/>' for f in (-0.5, 0.5))
        + f'<line x1="{X(0):.1f}" y1="{P}" x2="{X(0):.1f}" y2="{H - P}" class="um-zero"/>'
        f'<line x1="{P}" y1="{Y(0):.1f}" x2="{W - P}" y2="{Y(0):.1f}" class="um-zero"/>'
        + dots
        + f'<circle cx="{me_x:.1f}" cy="{me_y:.1f}" r="15" class="um-halo"/>'
        f'<circle cx="{me_x:.1f}" cy="{me_y:.1f}" r="6" class="um-me"/>'
        f'<text x="{me_x + off:.1f}" y="{me_y - 10:.1f}" text-anchor="{anchor}" class="um-label">{escape(symbol)}</text>'
        f'<text x="{W - P}" y="{H - P + 24}" text-anchor="end" class="um-ax">{fmt_pct(sx)} with {lx} →</text>'
        f'<text x="{P}" y="{H - P + 24}" class="um-ax">← {fmt_pct(-sx)}</text>'
        f'<text x="{P}" y="{P - 12}" class="um-ax">↑ {fmt_pct(sy)} with {ly}</text>'
        '</svg>'
        '<figcaption class="foot">'
        + (f'Brighter dots: the {n_peer} other {escape(sector)} stocks. ' if n_peer else "")
        + f'Each dot is one stock&#39;s typical weekly move beyond the market on {escape(symbol)}&#39;s two largest readings. '
        + (f'{clipped} past the edge are drawn at it. ' if clipped else "")
        + 'The past, not a forecast. <a href="/map">Explore every stock on any two forces</a>.</figcaption></figure>')


_UM_CSS = """<style>
.um{padding:14px 14px 0;overflow:hidden}
.um svg{width:100%;height:auto;display:block}
.um-field{fill:var(--subtle);opacity:.45}
.um-grid{stroke:var(--line);stroke-width:1}.um-zero{stroke:var(--ink3);stroke-width:1;opacity:.5}
.um-dot{fill:var(--ink3);opacity:.32}.um-peer{fill:var(--accent);opacity:.7}
.um-me{fill:var(--accent);stroke:var(--surface);stroke-width:2}
.um-halo{fill:none;stroke:var(--accent);stroke-width:1.5;opacity:.55}
.um-label{fill:var(--ink);font:700 var(--fs-sm) ui-monospace,"SF Mono",Menlo,monospace}
.um-ax{fill:var(--ink3);font-size:var(--fs-xs);font-family:ui-monospace,"SF Mono",Menlo,monospace}
.um .foot{margin:12px -14px 0}
</style>"""


def stock_page_html(symbol: str, rec: dict, history: List[dict], related: List[dict],
                    base_url: str, app_url: str, held: Optional[dict] = None,
                    similar: Optional[List[dict]] = None,
                    peers: Optional[dict] = None, library_week: str = "",
                    universe: Optional[List[dict]] = None, catalyst: str = "") -> str:
    """The page for one measured stock. `rec` is its newest stored week.

    catalyst: utils.catalyst_ui.public_line_html, its soonest measured catalyst.

    library_week: the week the rest of the library is through; a reading well
    behind it gets a notice that it is no longer being updated.

    held: utils.track_record.persistence() of the published study, or None.
    """
    from utils import track_record as tr
    from utils.embed_page import embed_box_html
    from utils.explore_page import stock_whatif_html
    from utils.list_page import save_button_html
    from utils.since_visit import remember_script
    from utils.ticker_fallback import stale_notice_html

    held = held or {}
    name = rec.get("name") or ""
    who = f"{escape(name)} ({escape(symbol)})" if name and name != symbol else escape(symbol)
    exps = rec.get("exposures") or {}
    keys = sorted((k for k in _ORDER if k in exps), key=lambda k: -abs(exps[k]["impact"]))
    summary = summary_sentence(symbol, rec)
    title = page_title(symbol, name)
    canonical = f"{base_url}/exposure/{symbol}"

    rows = "".join(
        f'<tr><td><b><a href="/forces/{k}">{escape(_FACTOR[k].label)}</a></b>'
        f'<span class="shock">In weeks when {escape(_FACTOR[k].shock_phrase)}</span></td>'
        f'<td><b{"" if exps[k]["evidence"] in STANDS_UP else " class=v-weak"}>{fmt_pct(exps[k]["impact"])}</b>'
        + (f'<span class="shock"><a href="/sectors/{peers["slug"]}">{escape(peers["sector"])}</a> '
           f'median {fmt_pct(peers["medians"][k])}</span>' if peers and k in peers["medians"] else "")
        + '</td>'
        f'<td>{fmt_pct(exps[k]["low"])} to {fmt_pct(exps[k]["high"])}</td>'
        f'<td>{_chip(exps[k]["evidence"])}'
        + (f'<span class="shock">{escape(line)}</span>'
           if (line := tr.persistence_short(k, exps[k]["evidence"], held)) else "")
        + '</td></tr>'
        for k in keys)
    table = (
        # Focusable and labelled: on a phone the table scrolls sideways inside
        # its card, and a keyboard user has to be able to reach that scroll.
        '<div class="card" tabindex="0" role="region" aria-label="Exposure to each economic force">'
        '<table><thead><tr><th scope="col">Economic force</th>'
        '<th scope="col">Typical weekly move</th><th scope="col">90% range</th>'
        f'<th scope="col">Evidence</th></tr></thead><tbody>{rows}</tbody></table>'
        '<div class="foot">Each figure is the stock\'s typical same-week move when that force moved by '
        'the stated amount, after accounting for the stock market. It describes the past; it is not '
        'a forecast. <a href="/learn">How to read this</a>.'
        + (' How often each force&#39;s Clear and Tentative readings held their direction a year '
           'later comes from the <a href="/evidence">published track record</a>.' if held else "")
        + '</div></div>')

    extra_html = ""
    xkeys = [k for k in _EXTRA if k in exps]
    if xkeys:
        xrows = "".join(
            f'<tr><td><b><a href="/forces/{k}">{escape(_EXTRA[k].label)}</a></b>'
            f'<span class="shock">In weeks when {escape(_EXTRA[k].shock_phrase)}</span></td>'
            f'<td><b{"" if exps[k]["evidence"] in STANDS_UP else " class=v-weak"}>{fmt_pct(exps[k]["impact"])}</b>'
            + (f'<span class="shock">{escape(peers["sector"])} median {fmt_pct(peers["medians"][k])}</span>'
               if peers and k in peers["medians"] else "")
            + '</td>'
            f'<td>{fmt_pct(exps[k]["low"])} to {fmt_pct(exps[k]["high"])}</td>'
            f'<td>{_chip(exps[k]["evidence"])}</td></tr>'
            for k in xkeys)
        xheld = [_EXTRA[k].label for k in xkeys if exps[k]["evidence"] in STANDS_UP]
        xhint = (f'{len(xheld)} of {len(xkeys)} held up' + (': ' + escape(', '.join(xheld[:3])) + (' …' if len(xheld) > 3 else '')
                 if xheld else ''))
        extra_html = more_html("more", "More forces, beyond the core five", xhint, (
            '<div class="card" tabindex="0" role="region" aria-label="More forces, beyond the core five">'
            '<table><thead><tr><th scope="col">Force</th>'
            '<th scope="col">Typical weekly move</th><th scope="col">90% range</th>'
            f'<th scope="col">Evidence</th></tr></thead><tbody>{xrows}</tbody></table>'
            '<div class="foot">Each is measured with the stock market and the five forces above held '
            'fixed, so it shows only what they don\'t already explain. The evidence bar is stricter '
            f'than for the core five (Clear needs |t| ≥ {ex.EXTRA_CLEAR_T:.2f}, shared across every '
            'force tested). It describes the past; it is not a forecast.</div></div>'))

    hist_html = ""
    if len(history) >= 2:
        cols = [k for k in _ORDER if any(k in h["exposures"] for h in history)]
        head = "".join(f'<th scope="col">{escape(_FACTOR[k].label)}</th>' for k in cols)

        def cell(h, k):
            e = h["exposures"].get(k)
            if not e:
                return '<td title="Not measured that week">—</td>'
            strong = e["evidence"] in STANDS_UP
            return f'<td>{"<b>" if strong else "<span class=v-weak>"}{fmt_pct(e["impact"])}{"</b>" if strong else "</span>"}</td>'
        body_rows = "".join(
            f'<tr><th scope="row">{_date(h["as_of"])}</th>{"".join(cell(h, k) for k in cols)}</tr>'
            for h in history[:12])
        hist_html = more_html("history", f"{escape(symbol)} week by week",
                              f"The last {min(12, len(history))} weekly readings", (
            f'<div class="card" tabindex="0" role="region" aria-label="{escape(symbol)} week by week">'
            f'<table><thead><tr><th scope="col">Data through</th>{head}</tr></thead>'
            f'<tbody>{body_rows}</tbody></table>'
            '<div class="foot">Each row is the stock measured over the three years to that week. Bold '
            'figures held up; grey ones could not be told apart from zero. A dash means that force '
            'could not be measured that week, not that it was zero.</div></div>'))

    rel_html = ""
    lead = lead_factor(rec)
    if related and lead:
        # Up and down listed apart: under one heading, a stock that fell when oil
        # rose would read as one that rose with it.
        force = escape(ex.lower_label(_FACTOR[lead].label))
        for label, side in (("Moved up with", [r for r in related if r["impact"] > 0]),
                            ("Moved down with", [r for r in related if r["impact"] < 0])):
            if not side:
                continue
            items = "".join(
                f'<li><a href="/exposure/{escape(r["ticker"])}">{escape(r["ticker"])}'
                + (f' · {escape(r["name"])}' if r.get("name") else "") + '</a></li>'
                for r in side)
            rel_html += (f'<h3>{label} {force}</h3>'
                         f'<ul class="related" aria-label="Other stocks that {label.lower()} {force}">'
                         f'{items}</ul>')
        rel_html = more_html("related", f"Other stocks exposed to {force}",
                             f"{len(related)} stocks, up and down listed apart", rel_html)

    from utils.sector_pages import sector_by_ticker
    sector = sector_by_ticker().get(symbol)

    sim_html = ""
    if similar:
        items = "".join(
            f'<li><a href="/exposure/{escape(r["ticker"])}">{escape(r["ticker"])}'
            + (f' · {escape(r["name"])}' if r.get("name") else "") + '</a> '
            f'<a class="small" href="/compare?a={escape(symbol)}&amp;b={escape(r["ticker"])}" '
            f'aria-label="Compare {escape(symbol)} with {escape(r["ticker"])}">compare</a></li>'
            for r in similar)
        sim_html = more_html("similar", "Stocks with the most similar profile",
                             escape(", ".join(r["ticker"] for r in similar[:4])) + (" …" if len(similar) > 4 else ""), (
                    f'<ul class="related" aria-label="Stocks most like {escape(symbol)}">{items}</ul>'
                    '<p class="small">Closest across the five core forces, each scaled by how much '
                    'stocks on record differ on it. Alike in how they moved over three years, not in '
                    'business, size or value.</p>'))

    sits = universe_map_html(symbol, rec, universe or [], sector)

    # Jump links to the sections this stock's page actually has.
    whatif = stock_whatif_html(symbol, rec)
    sections = [("exposure", "Exposure", True), ("sits", "Among all stocks", bool(sits)), ("whatif", "What if?", bool(whatif)),
                ("more", "More forces", bool(extra_html)), ("history", "Week by week", bool(hist_html)),
                ("similar", "Similar stocks", bool(sim_html)), ("related", "Moved the same way", bool(rel_html)),
                ("embed", "Embed", True)]
    jump = ('<nav aria-label="On this page" class="jump"><span class="small">On this page:</span><ul>'
            + "".join(f'<li><a href="#{k}">{escape(t)}</a></li>' for k, t, on in sections if on)
            + '</ul></nav>')
    body = (
        f'<nav class="crumb" aria-label="Breadcrumb"><a href="/">Home</a> › '
        f'<a href="/exposure">Stock exposures</a> › {escape(symbol)}</nav>'
        f'{stock_header_html(symbol, rec, who, sector, peers, save_button_html(symbol))}{remember_script(symbol, rec)}'
        f'{stale_notice_html(rec.get("as_of") or "", library_week)}'
        f'<p class="lead">{escape(summary)}</p>{catalyst}'
        f'<div class="st-top">{jump}</div>'
        f'<h2 id="exposure">Exposure to each economic force</h2>{range_chart_html(exps, keys, peers)}'
        + more_html("numbers", "See the exact numbers",
                    "Each figure with its 90% range, evidence and sector median", table, quiet=True)
        + '<div class="actions">'
        f'<a class="btn btn-primary" href="{escape(app_link(app_url, "/stock", canonical, t=symbol))}">'
        f'Open the interactive report for {escape(symbol)}</a>'
        f'<a class="btn btn-secondary" href="{escape(app_link(app_url, "/", canonical))}">Measure a whole portfolio</a>'
        f'<a class="btn btn-secondary" href="/compare?a={escape(symbol)}">Compare {escape(symbol)} with another stock</a></div>'
        f'{_UM_CSS if sits else ""}{sits}{whatif}{extra_html}{hist_html}{rel_html}{sim_html}'
        f'{embed_box_html(symbol, base_url)}'
        '<p class="caveat"><b>This describes the past, and it is not a forecast.</b> It shows how the '
        'stock has moved alongside five economic forces. Relationships change, and nothing here is a '
        'recommendation to buy, sell or hold any security.</p>'
        + more_html("", "How this is measured", "", (
        f'<p class="small">Method: weekly returns over three years, regressed on weekly changes in the '
        f'10-year Treasury yield, 10-year inflation expectations, the trade-weighted dollar, oil and '
        f'corporate credit spreads, controlling for the S&amp;P 500. Newey-West standard errors; the 90% '
        f'range and evidence label show how precisely each figure is measured. Prices from Yahoo '
        f'Finance; economic series from FRED. <a href="{escape(app_url)}/methodology">Full methodology</a>.</p>'), quiet=True))

    json_ld = {
        "@context": "https://schema.org", "@type": "WebPage", "name": title,
        "description": summary, "url": canonical, "dateModified": str(rec["as_of"])[:10],
        "about": {"@type": "InvestmentFund" if is_fund(symbol) else "Corporation",
                  "name": name or symbol, "tickerSymbol": symbol},
        "isPartOf": {"@type": "WebSite", "name": "Unstructured Alpha", "url": base_url},
    }
    return _shell(title, summary[:300], canonical, json_ld, body, app_url,
                  og_image=f"{base_url}/og/{symbol}.png")


_HUB_SCRIPT = r"""
(function(){
  var t = document.getElementById('hub'), body = t.tBodies[0], q = document.getElementById('hub-q');
  var count = document.getElementById('hub-count'), rows = Array.prototype.slice.call(body.rows);
  // Optional filters (the hub page has them): sector, and "held up moving
  // up/down with a force". data-h carries one character per force: u or d
  // where the reading held up that way, n where it did not, - not measured.
  var sec = document.getElementById('hub-sec'), held = document.getElementById('hub-held');
  // "Proven findings only": rows with data-p="1" (a Clear reading on a force that
  // held up on unseen weeks; utils/exposure_pages.PROVEN), proven cells ringed.
  var prov = document.getElementById('hub-proven');
  function filter(){
    var s = q.value.trim().toUpperCase(), n = 0, sv = sec ? sec.value : '', hv = held ? held.value : '';
    var hi = hv ? +hv.split(':')[0] : -1, hd = hv ? hv.split(':')[1] : '';
    rows.forEach(function(r){ var hit = (!s || r.getAttribute('data-k').indexOf(s) >= 0)
        && (!sv || r.getAttribute('data-s') === sv)
        && (hi < 0 || (r.getAttribute('data-h') || '').charAt(hi) === hd)
        && (!prov || !prov.checked || r.getAttribute('data-p') === '1');
      r.hidden = !hit; if (hit) n++; });
    count.textContent = n + ' of ' + rows.length + ' stocks';
    if (prov) t.classList.toggle('hub-proven-on', prov.checked);
    if (sec || held){ var h = [sv && 's=' + sv, hv && 'h=' + hv, prov && prov.checked && 'p=1', s && 'q=' + encodeURIComponent(s)].filter(Boolean).join('&');
      try { history.replaceState(null, '', h ? '#' + h : location.pathname); } catch (e) {} }
  }
  if (sec || held){
    location.hash.slice(1).split('&').forEach(function(p){ var kv = p.split('='), v = decodeURIComponent(kv[1] || '');
      if (kv[0] === 's' && sec) sec.value = v; if (kv[0] === 'h' && held) held.value = v; if (kv[0] === 'q') q.value = v;
      if (kv[0] === 'p' && prov) prov.checked = v === '1'; });
    if (sec && sec.selectedIndex < 0) sec.value = ''; if (held && held.selectedIndex < 0) held.value = '';
    [sec, held, prov].forEach(function(el){ if (el) el.addEventListener('change', filter); });
  }
  // The overview cards above the table are presets for the held-up filter:
  // a second click on the active one clears it.
  var pre = document.querySelectorAll('[data-hv]');
  function mark(){ pre.forEach(function(a){ var on = held && held.value === a.getAttribute('data-hv');
    if (on) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current'); }); }
  pre.forEach(function(a){ a.addEventListener('click', function(e){
    if (!held) return; e.preventDefault();
    var v = a.getAttribute('data-hv'); held.value = held.value === v ? '' : v; filter(); mark(); }); });
  if (held) held.addEventListener('change', mark);
  t.querySelectorAll('thead button').forEach(function(b){
    b.addEventListener('click', function(){
      var col = +b.getAttribute('data-col'), th = b.parentNode;
      var dir = th.getAttribute('aria-sort') === 'descending' ? 1 : -1;
      t.querySelectorAll('thead th').forEach(function(h){ h.removeAttribute('aria-sort'); });
      th.setAttribute('aria-sort', dir < 0 ? 'descending' : 'ascending');
      function key(r){ var v = r.cells[col].getAttribute('data-v');
        return col === 0 ? r.cells[0].textContent : (v === null || v === '' ? null : +v); }
      rows.sort(function(a, z){
        var x = key(a), y = key(z);
        if (col === 0) return dir < 0 ? (x < y ? -1 : 1) : (x < y ? 1 : -1);
        if (x === null) return 1; if (y === null) return -1;   // unmeasured always last
        return dir * (x - y);
      });
      rows.forEach(function(r){ body.appendChild(r); });
    });
  });
  q.addEventListener('input', filter); filter(); if (pre.length) mark();
})();
"""

_HUB_CSS = """<style>
.hub-bar{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin:8px 0}
.hub-f{display:flex;align-items:center;gap:8px;min-width:0;max-width:100%}.hub-fq{flex:1 1 260px;max-width:420px}
.hub-f select{min-width:0;flex:1 1 auto}.hub-f label{white-space:nowrap}
.hub-bar select{min-height:44px;font:inherit;border:1px solid var(--line);border-radius:10px;padding:0 10px;
  background:var(--surface);color:var(--ink);max-width:100%}
.hub-bar input{min-height:44px;font:inherit;border:1px solid var(--line);border-radius:10px;padding:0 12px;
  background:var(--surface);color:var(--ink);flex:1 1 160px;min-width:0}
#hub th button{all:unset;cursor:pointer;font-weight:650}
#hub th button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
#hub th[aria-sort=descending] button::after{content:" ↓"}#hub th[aria-sort=ascending] button::after{content:" ↑"}
#hub td{font-variant-numeric:tabular-nums;white-space:nowrap}
#hub tbody th,#hub thead th:first-child{position:sticky;left:0;z-index:1;background:var(--surface)}
@media (max-width:640px){#hub tbody th span{max-width:110px}}
#hub td.h-up{background:rgba(47,111,189,.14)}#hub td.h-down{background:rgba(181,101,29,.16)}
.hub-pf{gap:6px}.hub-pf input{width:20px;height:20px;accent-color:#0b8a7a;flex:0 0 auto}
.hub-pf a{display:inline-grid;place-items:center;width:18px;height:18px;border-radius:50%;border:1px solid var(--line);
  font-size:var(--fs-xs);text-decoration:none;color:var(--ink3);margin-left:2px}
#hub.hub-proven-on td[data-pv]{box-shadow:inset 0 0 0 2px #14a38b}
#hub.hub-proven-on td:not([data-pv]) b{font-weight:400;color:var(--ink3)}
#hub tbody th span{display:block;font-weight:400;font-size:.82rem;color:var(--ink3);max-width:220px;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
</style>"""


def hub_grid_html(stocks: Iterable[dict], label: str = "Every stock on record against the five core forces",
                  filters: bool | str = False) -> str:
    """The sortable, filterable table of stocks against the core five; works
    in full without script, sorted by ticker. filters: True adds the sector and
    held-up filters (the hub page); "held" only the held-up filter (a sector
    page is one sector already)."""
    from utils.sector_pages import sector_by_ticker, sectors as all_sectors, slug as sector_slug
    stocks = sorted(stocks, key=lambda s: s["ticker"])
    secs = sector_by_ticker()

    def mark(e: Optional[dict]) -> str:
        if not e:
            return "-"
        if e.get("evidence") not in STANDS_UP:
            return "n"
        return "u" if e["impact"] > 0 else "d"

    def cell(e: Optional[dict], k: str = "") -> str:
        if not e:
            return '<td data-v="" title="Not measured">—</td>'
        strong = e.get("evidence") in STANDS_UP
        cls = (' class="h-up"' if e["impact"] > 0 else ' class="h-down"') if strong else ""
        if is_proven(k, e):
            cls += ' data-pv="1" title="Proven finding: Clear, on a force that held up on unseen weeks"'
        v = fmt_pct(e["impact"])
        return (f'<td data-v="{e["impact"]:.4f}"{cls}>'
                + (f"<b>{v}</b>" if strong else f'<span class="v-weak">{v}</span>') + '</td>')

    rows = "".join(
        f'<tr data-k="{escape((s["ticker"] + " " + (s.get("name") or "")).upper())}"'
        f' data-s="{sector_slug(secs[s["ticker"]]) if s["ticker"] in secs else ("etf" if is_fund(s["ticker"]) else "")}"'
        f' data-h="{"".join(mark((s.get("exposures") or {}).get(k)) for k in _ORDER)}"'
        # Only the proven forces this table shows (rates, oil): a row must never
        # pass the filter on a reading that is not on screen. /proven has the rest.
        f' data-p="{int(any(is_proven(k, (s.get("exposures") or {}).get(k)) for k in PROVEN if k in _ORDER))}">'
        f'<th scope="row"><a href="/exposure/{escape(s["ticker"])}">{escape(s["ticker"])}</a>'
        + (f'<span>{escape(s["name"])}</span>' if s.get("name") else "") + '</th>'
        + "".join(cell((s.get("exposures") or {}).get(k), k) for k in _ORDER) + '</tr>'
        for s in stocks)
    head = ('<th scope="col"><button type="button" data-col="0">Stock</button></th>'
            + "".join(f'<th scope="col"><button type="button" data-col="{i + 1}" '
                      f'title="In weeks when {escape(_FACTOR[k].shock_phrase)}">{escape(_FACTOR[k].label)}</button></th>'
                      for i, k in enumerate(_ORDER)))
    extra = ""
    if filters:
        held_opts = "".join(
            f'<option value="{i}:{d}">{w} {escape(ex.lower_label(_FACTOR[k].label))}</option>'
            for i, k in enumerate(_ORDER) for d, w in (("u", "Moved up with"), ("d", "Moved down with")))
        if filters != "held":
            sec_opts = "".join(f'<option value="{sector_slug(x)}">{escape(x)}</option>' for x in all_sectors())
            if any(is_fund(s["ticker"]) for s in stocks):
                sec_opts += '<option value="etf">ETFs</option>'
            extra = ('<span class="hub-f"><label for="hub-sec" class="small">Sector</label>'
                     f'<select id="hub-sec"><option value="">All sectors</option>{sec_opts}</select></span>')
        extra += ('<span class="hub-f hub-pf"><input type="checkbox" id="hub-proven">'
                  '<label for="hub-proven" class="small">Proven only (rates, oil) '
                  '<a href="/proven" title="What counts as proven">?</a></label></span>')
        extra += ('<span class="hub-f"><label for="hub-held" class="small">Held up</label>'
                  f'<select id="hub-held"><option value="">Any reading</option>{held_opts}</select></span>')
    return (
        _HUB_CSS
        + '<div class="hub-bar"><span class="hub-f hub-fq"><label for="hub-q" class="small">Find a stock</label>'
          '<input id="hub-q" type="search" autocomplete="off" spellcheck="false" placeholder="Ticker or name"></span>'
        + extra
        + '<span class="small" id="hub-count" aria-live="polite"></span></div>'
        + f'<div class="card" tabindex="0" role="region" aria-label="{escape(label)}">'
          f'<table id="hub"><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>'
          '<div class="foot">Each figure is the stock&#39;s typical move in a week when that force moved '
          'by its standard amount (hover a heading for it), after accounting for the stock market. '
          'Bold, shaded figures held up; grey ones could not be told apart from zero; a dash was not '
          'measured. Click a heading to sort. It describes the past; it is not a forecast. '
          '<a href="/learn">How to read this</a>.</div></div>'
        + f'<script>{_HUB_SCRIPT}</script>')


_OV_CSS = """<style>
.ov{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:14px 0 6px;padding:0;list-style:none}
.ov li{border:1px solid var(--line);border-radius:12px;background:var(--surface);padding:12px 14px;font-size:.88rem}
.ov h2{margin:0 0 2px;font-size:inherit;font-weight:700}.ov .small{margin:0 0 8px}
.ov-bar{display:flex;height:6px;border-radius:3px;overflow:hidden;background:var(--subtle);margin-bottom:8px}
.ov i{display:inline-block;height:100%}.ov .u{background:#2f6fbd}.ov .d{background:#b5651d}
.ov span i{width:8px;height:8px;border-radius:2px;margin-right:7px}
.ov a,.ov-z{display:flex;justify-content:space-between;gap:8px;padding:6px 8px;margin:0 -8px;border-radius:8px;
  color:var(--ink);text-decoration:none;min-height:24px;align-items:center}
.ov a:hover{background:var(--subtle)}.ov a[aria-current]{background:var(--subtle);box-shadow:inset 3px 0 0 var(--accent)}
.ov a b,.ov-z b{font-variant-numeric:tabular-nums}.ov .ov-z{color:var(--ink3)}
</style>"""


def hub_overview_html(stocks: Iterable[dict]) -> str:
    """One card per core force above the hub table: how many stocks moved up
    and down with it in a way that held up, out of those measured on it.
    Each count is a preset for the table's held-up filter. Only readings that
    held up are counted; the rest are reported as "no clear link"."""
    stocks = list(stocks)

    def preset(i: int, d: str, words: str, n: int) -> str:
        inner = f'<span><i class="{d}"></i>{words}</span><b>{n}</b>'
        # A count of zero is not a filter worth offering: it would empty the table.
        return f'<a href="#h={i}:{d}" data-hv="{i}:{d}">{inner}</a>' if n else f'<p class="ov-z">{inner}</p>'

    cards = []
    for i, k in enumerate(_ORDER):
        es = [(s.get("exposures") or {}).get(k) for s in stocks]
        es = [e for e in es if e]
        if not es:
            continue
        up = sum(1 for e in es if e.get("evidence") in STANDS_UP and e["impact"] > 0)
        down = sum(1 for e in es if e.get("evidence") in STANDS_UP and e["impact"] <= 0)
        n = len(es)
        cards.append(
            f'<li><h2>{escape(_FACTOR[k].label)}</h2>'
            f'<p class="small">No clear link: {n - up - down} of {n}</p>'
            f'<span class="ov-bar" aria-hidden="true"><i class="u" style="width:{100 * up / n:.1f}%"></i>'
            f'<i style="flex:1"></i><i class="d" style="width:{100 * down / n:.1f}%"></i></span>'
            + preset(i, "u", "Moved up", up) + preset(i, "d", "Moved down", down) + '</li>')
    return _OV_CSS + f'<ul class="ov" aria-label="Stocks with a link that held up, by force">{"".join(cards)}</ul>' if cards else ""


def hub_page_html(stocks: Iterable[dict], base_url: str, app_url: str) -> str:
    """Every measured stock against the core five, sortable and filterable.
    The crawl entry point for the pages above: every row links to its page,
    and the table works in full without script, sorted by ticker."""
    stocks = sorted(stocks, key=lambda s: s["ticker"])
    title = "Stock exposure to interest rates, inflation, oil, the dollar and credit"
    desc = (f"How {len(stocks)} U.S. stocks have moved with interest rates, inflation expectations, "
            "the dollar, oil and credit spreads, each with its 90% range and an evidence label.")
    table = hub_grid_html(stocks, filters=True)
    body = (
        '<nav class="crumb" aria-label="Breadcrumb"><a href="/">Home</a> › Stock exposures</nav>'
        + tool_header_html("Stock exposures", data_chips(len(stocks), "U.S. stocks on record",
                                                         data_week(s.get("as_of") for s in stocks)),
                           escape(desc))
        + ((hub_overview_html(stocks) + table) if stocks else '<p class="lead">No stock has been measured yet.</p>')
        + f'<div class="actions"><a class="btn btn-primary" href="{escape(app_link(app_url, "/stock", base_url + "/exposure"))}">'
          'Look up any stock</a><a class="btn btn-secondary" href="/proven">Proven findings</a>'
          '<a class="btn btn-secondary" href="/forces">Browse by economic '
          'force</a><a class="btn btn-secondary" href="/sectors">By sector</a>'
          '<a class="btn btn-secondary" href="/exposure.csv" download>Download all (CSV)</a>'
          '<a class="btn btn-secondary" href="/changes">What changed this week</a></div>')
    json_ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": title,
               "description": desc, "url": f"{base_url}/exposure"}
    return _shell(title, desc, f"{base_url}/exposure", json_ld, body, app_url)


def data_week(dates: Iterable[str]) -> str:
    """The data week a set of readings shares: the date the most of them are
    through, a tie going to the newer. Not simply the newest date -- a stock a
    visitor opens mid-week is a week ahead of the library, and one stock must
    not make a page of hundreds claim to be fresher than it is."""
    counts: Dict[str, int] = {}
    for d in dates:
        d = str(d or "")[:10]
        if d:
            counts[d] = counts.get(d, 0) + 1
    return max(counts, key=lambda d: (counts[d], d), default="")


def sitemap_urls(stocks: Iterable[dict], base_url: str) -> List[str]:
    """<url> entries: the hub, then one per measured stock with its real lastmod."""
    stocks = list(stocks)
    newest = max((str(s["as_of"])[:10] for s in stocks), default="")
    urls = [f"  <url><loc>{base_url}/exposure</loc>"
            + (f"<lastmod>{newest}</lastmod>" if newest else "")
            + "<changefreq>weekly</changefreq><priority>0.8</priority></url>",
            f"  <url><loc>{base_url}/proven</loc>"
            + (f"<lastmod>{newest}</lastmod>" if newest else "")
            + "<changefreq>weekly</changefreq><priority>0.8</priority></url>",
            f"  <url><loc>{base_url}/catalysts</loc>"
            + (f"<lastmod>{newest}</lastmod>" if newest else "")
            + "<changefreq>weekly</changefreq><priority>0.7</priority></url>"]
    for s in sorted(stocks, key=lambda s: s["ticker"]):
        if not SYMBOL_RE.match(s["ticker"]):
            continue
        urls.append(f"  <url><loc>{base_url}/exposure/{escape(s['ticker'])}</loc>"
                    f"<lastmod>{str(s['as_of'])[:10]}</lastmod>"
                    "<changefreq>weekly</changefreq><priority>0.8</priority></url>")
    return urls


_PROVEN_CSS = """<style>
.pv-intro{max-width:72ch}
.pv-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px;margin:14px 0}
.pv-card{border:1px solid var(--line);border-radius:14px;background:var(--surface);padding:14px 16px}
.pv-card h2{margin:0;font-size:var(--fs-body)}.pv-card .small{margin:2px 0 10px}
.pv-rec{display:flex;align-items:center;gap:10px;margin:0 0 10px}
.pv-rec b{font-size:var(--fs-stat);font-variant-numeric:tabular-nums}
.pv-rec .bar{flex:1;height:8px;border-radius:4px;background:var(--subtle);position:relative;overflow:hidden}
.pv-rec .bar i{position:absolute;left:0;top:0;bottom:0;background:#14a38b;border-radius:4px}
.pv-rec .bar s{position:absolute;left:50%;top:-2px;bottom:-2px;width:2px;background:var(--ink3)}
.pv-cols{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.pv-cols h3{margin:0 0 4px;font-size:var(--fs-xs);text-transform:uppercase;letter-spacing:.05em;color:var(--ink3)}
.pv-cols ol{margin:0;padding:0;list-style:none;font-size:var(--fs-sm)}
.pv-cols li{display:flex;justify-content:space-between;gap:6px;padding:3px 0;border-bottom:1px solid var(--line)}
.pv-cols li a{text-decoration:none;font-weight:600}.pv-cols li span{font-variant-numeric:tabular-nums}
.pv-up span{color:#2f6fbd}.pv-down span{color:#b5651d}
.pv-more{font-size:var(--fs-xs);margin-top:6px}
@media (max-width:520px){.pv-cols{grid-template-columns:1fr}}
</style>"""


def proven_page_html(stocks: Iterable[dict], base_url: str, app_url: str, top: int = 12) -> str:
    """The proven findings: per force on the PROVEN list, the stocks with a Clear
    reading in each direction, largest first. Built from stored readings only."""
    stocks = [s for s in stocks if s.get("exposures")]
    labels = {f.key: f for f in ex.FACTORS + ex.EXTRA_FACTORS}
    with_any = sum(1 for s in stocks if any(is_proven(k, s["exposures"].get(k)) for k in PROVEN))
    cards = []
    for k, (held, n_weeks) in PROVEN.items():
        f = labels.get(k)
        if not f:
            continue
        hits = [(s, s["exposures"][k]) for s in stocks if is_proven(k, s["exposures"].get(k))]
        up = sorted((h for h in hits if h[1]["impact"] > 0), key=lambda h: -h[1]["impact"])
        down = sorted((h for h in hits if h[1]["impact"] < 0), key=lambda h: h[1]["impact"])

        def col(rows, cls, title):
            items = "".join(f'<li><a href="/exposure/{escape(s["ticker"])}" title="{escape(s.get("name") or "")}">'
                            f'{escape(s["ticker"])}</a><span>{fmt_pct(e["impact"])}</span></li>' for s, e in rows[:top])
            more = f'<p class="pv-more small">and {len(rows) - top} more</p>' if len(rows) > top else ""
            return (f'<div class="{cls}"><h3>{title} · {len(rows)}</h3>'
                    + (f"<ol>{items}</ol>{more}" if rows else '<p class="small">None</p>') + '</div>')
        cards.append(
            f'<section class="pv-card"><h2>{escape(f.label)}</h2>'
            f'<p class="small">In weeks when {escape(f.shock_phrase)}</p>'
            f'<div class="pv-rec" title="{held}% of next-year big weeks over {n_weeks:,} tested">'
            f'<b>{held}%</b><span class="bar"><i style="width:{held}%"></i><s></s></span>'
            '<span class="small">held up on unseen weeks</span></div>'
            f'<div class="pv-cols">{col(up, "pv-up", "Rose with it")}{col(down, "pv-down", "Fell with it")}</div></section>')
    title = "Proven findings: stock exposures that held up on unseen weeks"
    lo, hi = min(v[0] for v in PROVEN.values()), max(v[0] for v in PROVEN.values())
    desc = (f"{with_any} of {len(stocks)} U.S. stocks have a Clear link to interest rates, oil or value vs growth, "
            f"the forces whose Clear readings held up {lo}-{hi}% of the time when tested on weeks they had never seen.")
    body = (
        '<nav class="crumb" aria-label="Breadcrumb"><a href="/">Home</a> › <a href="/exposure">Stock exposures</a> › '
        'Proven findings</nav>'
        + tool_header_html("Proven findings", data_chips(len(stocks), "U.S. stocks on record",
                                                         data_week(s.get("as_of") for s in stocks)), escape(desc))
        + _PROVEN_CSS
        + '<p class="lead pv-intro">A finding is <b>proven</b> here when it is a Clear reading of a force whose Clear '
          'readings, for single stocks, pointed the right way in at least 70% of the following year&#39;s biggest weeks, '
          'measured before that year began, over at least 150 big weeks. Three forces pass. The dollar (62%), small vs '
          'large companies (67%) and inflation expectations (36%) do not, so they are not listed here.</p>'
        + (f'<div class="pv-grid">{"".join(cards)}</div>' if cards else '<p class="lead">No stock has been measured yet.</p>')
        + '<p class="small">Each figure is the stock&#39;s typical move in such a week, after accounting for the stock '
          'market, over the last three years of weekly data. The test results are in the '
          f'<a href="{escape(app_link(app_url, "/evidence", base_url + "/proven"))}">walk-forward evidence</a>. '
          'It describes the past; it is not a forecast.</p>'
        + '<div class="actions"><a class="btn btn-primary" href="/exposure#p=1">Filter the full table to proven findings</a>'
          '<a class="btn btn-secondary" href="/exposure.csv" download>Download all (CSV)</a></div>')
    json_ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": title,
               "description": desc, "url": f"{base_url}/proven"}
    return _shell(title, desc, f"{base_url}/proven", json_ld, body, app_url, og_image=f"{base_url}/og/proven.png")
