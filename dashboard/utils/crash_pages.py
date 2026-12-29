# utils/crash_pages.py
# Unstructured Alpha — "How far did NVDA fall in 2008?" — one public page per stock and per crash
#
# People search this in plain words. Each page answers it in its first sentence, from
# the same prices and days as the crash test (utils/crash_history.py), then offers the
# one thing a page can't do: the reader's own account through the same crash.
#
# RULES
#   * A stock with no figure for a crash says so. Never filled in, never a stand-in.
#   * The lists hold companies in today's index. The ones that failed in a crash aren't
#     here to be counted, and every list says that beside its numbers.
#   * Past tense. What held up last time is not a forecast, and nothing says "buy".
#   * Every string from the database is escaped. Pure functions: tested without a server.

from __future__ import annotations

from html import escape
from typing import Dict, Iterable, List, Mapping, Optional

from utils.crash_history import CRASHES, MARKET, median
from utils.exposure_pages import _date, _shell, app_link, more_html, tool_header_html

YEARS = {y: k for k, y, *_ in CRASHES}
INFO = {k: {"year": y, "name": n, "start": a, "end": b} for k, y, n, a, b in CRASHES}
MIN_LIST = 50            # a list of fewer stocks is not "the market": noindex, not in the sitemap
SHOW, TOP = 10, 25
_WHAT = {"y08": "2008 financial crisis", "y18": "2018 rate scare", "y20": "2020 Covid crash", "y22": "2022 inflation bear market",
         "y25": "2025 tariff crash"}

_CSS = """<style>
.cr-one{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:14px;margin:14px 0}
.cr-c{padding:18px;display:flex;flex-direction:column;gap:4px}.cr-c h2{margin:0;font-size:var(--fs-lead)}
.cr-n{font-size:var(--fs-hero);line-height:1.1;font-weight:800;letter-spacing:-.04em;color:var(--ink)}.cr-n.dn{color:#c8371a}.cr-n.up{color:#0b6a4e}
.cr-c p{color:var(--ink2);font-size:var(--fs-sm)}.cr-c svg{width:100%;height:auto;margin:8px 0 2px;display:block}
.cr-c .gone{color:var(--ink3);font-size:var(--fs-body);font-weight:650;margin:8px 0}
.cr-key{display:flex;flex-wrap:wrap;gap:4px 18px;font-size:var(--fs-sm);color:var(--ink3);margin:0 0 4px}
.cr-key i{display:inline-block;width:18px;height:3px;border-radius:2px;vertical-align:middle;margin-right:6px;background:#e0482a}.cr-key i.m{background:var(--ink3)}
.cr-amt{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:18px 0 4px;font-size:var(--fs-lead);font-weight:650}
.cr-amt input{width:8.5em;min-height:44px;border-radius:10px;border:1px solid var(--ink3);background:var(--surface);color:var(--ink);padding:0 12px;font:inherit}
.cr-find{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0}.cr-find input{flex:1 1 220px;max-width:340px;min-height:48px;border-radius:11px;border:1px solid var(--ink3);background:var(--surface);color:var(--ink);padding:0 14px;font:inherit}
.cr-find button{border:0;cursor:pointer;font:inherit;font-weight:700}
.cr-split{display:flex;height:34px;border-radius:9px;overflow:hidden;margin:8px 0;font-size:var(--fs-sm);font-weight:700}
.cr-split span{display:grid;place-items:center;min-width:34px;color:#fff}.cr-split .w{background:#b8361b}.cr-split .b{background:#a8601a}.cr-split .u{background:#0b6a4e}
.cr-years{display:flex;flex-wrap:wrap;gap:8px;list-style:none;margin:20px 0}.cr-years a{display:block;padding:9px 14px;border:1px solid var(--line);border-radius:10px;background:var(--surface);color:var(--ink);text-decoration:none;font-weight:650}.cr-years a[aria-current]{background:var(--act);color:var(--act-ink);border-color:var(--act)}
@media (prefers-color-scheme:dark){.cr-n.dn{color:#ff8a6b}.cr-n.up{color:#7fdcb8}}
</style>"""


def _whole(v: float) -> int:
    """Whole percent. A stock that lost 99.7% and came back never shows as a 100% loss."""
    n = round((v - 1) * 100)
    return -99 if n <= -100 and v > 0 else n


def pct(v: float) -> str:
    """The change in $1 now worth v: '−55%', '+7%', '0%'."""
    n = _whole(v)
    return f"−{abs(n)}%" if n < 0 else f"+{n}%" if n > 0 else "0%"


def moved(v: float) -> str:
    n = _whole(v)
    return f"fell {abs(n)}%" if n < 0 else f"rose {n}%" if n > 0 else "ended where it began"


def _span(a: str, b: str) -> str:
    from datetime import date
    m = round((date.fromisoformat(b) - date.fromisoformat(a)).days / 30.44)
    return "under a month" if m < 1 else "1 month" if m == 1 else f"{m} months" if m < 24 else f"{m / 12:.1f} years".replace(".0 ", " ")


def _who(symbol: str, name: str) -> str:
    return f"{name} ({symbol})" if name and name != symbol else symbol


def _back(symbol: str, key: str, c: Mapping, through: str) -> str:
    if c["low"] >= 1:
        return "It never closed below where it started."
    if c["back"]:
        return f"Back to even on {_date(c['back'])}, {_span(INFO[key]['start'], c['back'])} after the crash began."
    return f"Still not back to even on {_date(through)}."


def spark(c: Mapping, m: Optional[Mapping], label: str) -> str:
    """The stock and the S&P 500, both from $1, on one scale."""
    W, H, P = 300, 96, 4
    lines = [c["path"]] + ([m["path"]] if m else [])
    vals = [v for p in lines for _, v in p] + [1.0]
    lo, hi = min(vals), max(vals)
    n = max(p[-1][0] for p in lines) or 1

    def pts(p) -> str:
        return " ".join(f"{P + (W - 2 * P) * i / n:.1f},{P + (H - 2 * P) * (hi - v) / ((hi - lo) or 1):.1f}" for i, v in p)
    y1 = P + (H - 2 * P) * (hi - 1) / ((hi - lo) or 1)
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{escape(label)}">'
            f'<line x1="0" x2="{W}" y1="{y1:.1f}" y2="{y1:.1f}" stroke="currentColor" stroke-opacity=".25" stroke-dasharray="3 4"/>'
            + (f'<polyline points="{pts(m["path"])}" fill="none" stroke="currentColor" stroke-opacity=".5" stroke-width="1.6"/>' if m else "")
            + f'<polyline points="{pts(c["path"])}" fill="none" stroke="#e0482a" stroke-width="2.6" stroke-linejoin="round"/></svg>')


def lead_crash(crashes: Mapping[str, Mapping]) -> Optional[str]:
    """The crash the page opens on: the one that cost this stock most."""
    return min(crashes, key=lambda k: (crashes[k]["end"], k)) if crashes else None


def stock_answer(symbol: str, name: str, rec: Mapping, market: Mapping) -> str:
    """The question, answered in a sentence or two."""
    cs, k = rec["crashes"], lead_crash(rec["crashes"])
    c, i = cs[k], INFO[k]
    who = _who(symbol, name)
    m = market.get(k)
    s = (f"{who} {moved(c['end'])} in the {_WHAT[k]}, from {_date(i['start'])} to {_date(i['end'])}"
         + (f", while the S&P 500 {moved(m['end'])}." if m else "."))
    if round(c["low"], 2) < round(c["end"], 2):
        s += f" At its worst, on {_date(c['low_day'])}, it was down {-_whole(c['low'])}%."
    others = [f"{pct(cs[x]['end'])} in {INFO[x]['year']}" for x in INFO if x in cs and x != k]
    if others:
        s += f" In the other crashes since 2007: {', '.join(others)}."
    return s


_AMT_JS = """<script>(function(){var a=document.getElementById('cr-in');if(!a)return;function f(){var n=Math.max(0,Math.min(1e9,parseFloat(a.value.replace(/[^0-9.]/g,''))||0));
document.querySelectorAll('[data-v]').forEach(function(e){e.textContent='$'+Math.round(n*parseFloat(e.dataset.v)).toLocaleString('en-US')});
document.querySelectorAll('[data-a]').forEach(function(e){e.textContent='$'+Math.round(n).toLocaleString('en-US')})}a.addEventListener('input',f);f()})();</script>"""


def _crumb(*parts: str) -> str:
    return '<nav class="crumb" aria-label="Breadcrumb"><a href="/">Home</a> › ' + " › ".join(parts) + '</nav>'


def _years(here: str = "") -> str:
    return ('<ul class="cr-years" aria-label="Each crash">' + "".join(
        f'<li><a href="/crash/{i["year"]}"{" aria-current=page" if k == here else ""}>{i["year"]}: {escape(i["name"])}</a></li>'
        for k, i in INFO.items()) + '</ul>')


_METHOD = ('<p class="small">Daily closing prices from Yahoo Finance, with dividends reinvested. Each crash runs from the S&amp;P 500&#39;s '
           'closing peak to its closing low, and the S&amp;P 500 here is the SPY fund. A stock that wasn&#39;t trading when a crash began has '
           'no figure for it.</p>')
_PAST = ('<p class="caveat"><b>This describes the past, and it is not a forecast.</b> The next crash won&#39;t match any of these. Nothing '
         'here is a recommendation to buy, sell or hold any security.</p>')


def stock_crash_html(symbol: str, name: str, rec: Mapping, market: Mapping, base_url: str, app_url: str,
                     related: Iterable[tuple] = (), has_exposure: bool = True) -> str:
    """`rec` from crash_history.every(); `market` the S&P 500's crashes; related: (ticker, name, value) in the same sector."""
    cs, through = rec["crashes"], rec["through"]
    canonical = f"{base_url}/crash/{symbol}"
    who = _who(symbol, name)
    k0 = lead_crash(cs)
    title = f"How far {who} fell in {INFO[k0]['year']} and four other crashes" if len(cs) == 5 else f"How far {who} fell in past crashes"
    answer = stock_answer(symbol, name, rec, market)
    cards = []
    for k, i in INFO.items():
        c, m = cs.get(k), market.get(k)
        head = f'<h2><a href="/crash/{i["year"]}">{i["year"]}: {escape(i["name"])}</a></h2>'
        if not c:
            cards.append(f'<li class="card cr-c">{head}<p class="gone">No prices for {escape(symbol)} from when this crash began</p>'
                         + (f'<p>The S&amp;P 500 {moved(m["end"])}.</p>' if m else "") + '</li>')
            continue
        worst = (f' Lowest: {pct(c["low"])} on {_date(c["low_day"])}.' if round(c["low"], 2) < round(c["end"], 2) else "")
        cards.append(
            f'<li class="card cr-c">{head}<span class="cr-n {"dn" if c["end"] < 1 else "up"}">{pct(c["end"])}</span>'
            + spark(c, m, f"{symbol} {moved(c['end'])}" + (f"; the S&P 500 {moved(m['end'])}" if m else ""))
            + f'<p><b data-a>$10,000</b> became <b data-v="{c["end"]}">${10_000 * c["end"]:,.0f}</b>.'
            + (f' In the S&amp;P 500, <span data-v="{m["end"]}">${10_000 * m["end"]:,.0f}</span>.' if m else "") + f'{worst}</p>'
            f'<p>{_back(symbol, k, c, through)}</p></li>')
    rel = [r for r in related if r[0] != symbol]
    rel_html = (f'<h2>The same crash, other stocks in its sector</h2><ul class="related">' + "".join(
        f'<li><a href="/crash/{escape(t)}">{escape(t)} {pct(v)}<span class="small"> {escape(n)}</span></a></li>' for t, n, v in rel)
        + f'</ul><p class="small">{INFO[k0]["year"]}, S&amp;P 500 peak to low.</p>') if rel else ""
    chips = [f"{len(cs)} of 5 crashes", f"Prices through {_date(through)}", "Dividends included"]
    body = (_CSS + _crumb('<a href="/crash">Crashes</a>', escape(symbol))
            + tool_header_html(f"How far {who} fell in five crashes" if len(cs) == 5 else title, chips, escape(answer))
            + '<div class="cr-amt"><label for="cr-in">If you had held $</label>'
              '<input id="cr-in" inputmode="numeric" value="10,000" autocomplete="off"></div>'
            + f'<p class="cr-key"><span><i></i>{escape(symbol)}</span><span><i class="m"></i>S&amp;P 500</span></p>'
            + f'<ul class="cr-one" style="list-style:none">{"".join(cards)}</ul>'
            + '<div class="actions">'
              f'<a class="btn btn-primary" href="{escape(app_link(app_url, "/desk", canonical))}">Crash your whole portfolio</a>'
            + (f'<a class="btn btn-secondary" href="/exposure/{escape(symbol)}">What moves {escape(symbol)}</a>' if has_exposure else "")
            + f'</div><p class="small">Free, no account. See what your own mix would have lost, and the trade that keeps it inside your limit.</p>{rel_html}'
            + f'<h2>Every stock, crash by crash</h2>{_years()}{_PAST}' + more_html("", "How this is measured", "", _METHOD, quiet=True) + _AMT_JS)
    ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": answer, "url": canonical,
          "dateModified": through, "about": {"@type": "Thing", "name": name or symbol},
          "isPartOf": {"@type": "WebSite", "name": "Unstructured Alpha", "url": base_url}}
    return _shell(title, answer[:300], canonical, ld, body, app_url, og_image=f"{base_url}/og/crash-{symbol}.png")


def rows_for(key: str, every: Mapping[str, Mapping], names: Mapping[str, str], sectors: Mapping[str, str],
             skip: Iterable[str] = ()) -> List[dict]:
    """Every company with a figure for this crash, best first."""
    skip = set(skip) | {MARKET}
    out = [{"t": t, "name": names.get(t, ""), "sector": sectors.get(t, ""), **r["crashes"][key]}
           for t, r in every.items() if key in r["crashes"] and t not in skip]
    return sorted(out, key=lambda r: (-r["end"], r["t"]))


def _table(rows: List[dict], label: str) -> str:
    tr = "".join(
        f'<tr><td><b><a href="/crash/{escape(r["t"])}">{escape(r["t"])}</a></b><span class="shock">{escape(r["name"])}</span></td>'
        f'<td><b>{pct(r["end"])}</b></td><td>{pct(r["low"]) if r["low"] < 1 else "never down"}</td>'
        f'<td>{_date(r["back"]) if r["back"] else "Never below" if r["low"] >= 1 else "Not yet"}</td></tr>' for r in rows)
    return (f'<div class="card" tabindex="0" role="region" aria-label="{escape(label)}"><table><thead><tr><th scope="col">Stock</th>'
            f'<th scope="col">Peak to low</th><th scope="col">Lowest point</th><th scope="col">Back to even</th></tr></thead><tbody>{tr}</tbody></table></div>')


def crash_year_html(year: str, every: Mapping[str, Mapping], names: Mapping[str, str], sectors: Mapping[str, str],
                    base_url: str, app_url: str, funds: Iterable[str] = ()) -> str:
    key = YEARS[year]
    i, canonical = INFO[key], f"{base_url}/crash/{year}"
    m = ((every.get(MARKET) or {}).get("crashes") or {}).get(key)
    rows = rows_for(key, every, names, sectors, funds)
    n = len(rows)
    title = f"Stocks that held up in the {_WHAT[key]}, and the ones that fell most"
    when = f"{_date(i['start'])} to {_date(i['end'])}"
    if not n or not m:
        body = _CSS + _crumb('<a href="/crash">Crashes</a>', year) + tool_header_html(title, [when]) + '<p class="lead">These figures are being measured. Please come back tomorrow.</p>' + _years(key)
        return _shell(title, f"How stocks moved in the {_WHAT[key]}.", canonical, {"@context": "https://schema.org", "@type": "WebPage", "name": title},
                      body, app_url, robots="noindex, follow")
    up = [r for r in rows if r["end"] >= 1]
    less = [r for r in rows if m["end"] <= r["end"] < 1]
    more = [r for r in rows if r["end"] < m["end"]]
    med = median(r["end"] for r in rows)
    lead = (f"The S&P 500 {moved(m['end'])} from {when}. Of {n:,} companies in today's S&P 500 and MidCap 400 that were trading then, {len(up):,} "
            f"rose, {len(less):,} fell less than the index and {len(more):,} fell further. The typical one {moved(med)}.")
    split = ('<div class="cr-split" role="img" aria-label="' + escape(f"{len(up)} rose, {len(less)} fell less than the S&P 500, {len(more)} fell further") + '">'
             + "".join(f'<span class="{c}" style="flex-grow:{len(x)}">{len(x):,}</span>' for c, x in (("u", up), ("b", less), ("w", more)) if x)
             + '</div><p class="cr-key"><span>Green: rose</span><span>Amber: fell less than the S&amp;P 500</span><span>Red: fell further</span></p>')

    def block(anchor: str, head: str, rs: List[dict]) -> str:
        rest = rs[SHOW:TOP]
        return (f'<h2 id="{anchor}">{head}</h2>{_table(rs[:SHOW], head)}'
                + (more_html("", f"The next {len(rest)}", "", _table(rest, f"{head}, continued"), quiet=True) if rest else ""))
    by: Dict[str, List[float]] = {}
    for r in rows:
        if r["sector"]:
            by.setdefault(r["sector"], []).append(r["end"])
    sec = sorted(((s, median(v), len(v)) for s, v in by.items() if len(v) >= 5), key=lambda x: -x[1])
    sec_html = ('<h2 id="sectors">Sector by sector, S&amp;P 500 companies</h2><div class="card"><table><thead><tr><th scope="col">Sector</th><th scope="col">Typical stock</th>'
                '<th scope="col">Companies</th></tr></thead><tbody>'
                + "".join(f'<tr><td><b>{escape(s)}</b></td><td>{pct(v)}</td><td>{c}</td></tr>' for s, v, c in sec) + '</tbody></table></div>') if sec else ""
    back = [r for r in rows if r["low"] < 1]
    not_back = sum(1 for r in back if not r["back"])
    body = (_CSS + _crumb('<a href="/crash">Crashes</a>', year)
            + tool_header_html(title, [when, f"{n:,} companies", f"S&amp;P 500 {pct(m['end'])}"], escape(lead)) + split
            + '<p class="small"><b>Who is missing:</b> companies that failed or were bought since aren&#39;t in today&#39;s indexes, so these '
              'lists look kinder than the crash was.</p>'
            + '<div class="actions">'
              f'<a class="btn btn-primary" href="{escape(app_link(app_url, "/desk", canonical))}">Put your portfolio through {year}</a></div>'
            + block("held", f"Held up best in {year}", rows[:TOP]) + block("fell", f"Fell most in {year}", rows[::-1][:TOP]) + sec_html
            + f'<p>Of the {len(back):,} that closed below where they started, {len(back) - not_back:,} have got back to even since and {not_back:,} have not.</p>'
            + f'<h2>The other crashes</h2>{_years(key)}{_PAST}' + more_html("", "How this is measured", "", _METHOD, quiet=True))
    ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": title, "description": lead, "url": canonical,
          "dateModified": max(r["through"] for r in every.values())}
    return _shell(title, lead[:300], canonical, ld, body, app_url, robots="" if n >= MIN_LIST else "noindex, follow",
                  og_image=f"{base_url}/og/crash-{year}.png")


def crash_hub_html(every: Mapping[str, Mapping], names: Mapping[str, str], base_url: str, app_url: str, funds: Iterable[str] = ()) -> str:
    canonical, title = f"{base_url}/crash", "How far did a stock fall in 2008, 2020 or 2022? Look any of them up"
    market = (every.get(MARKET) or {}).get("crashes") or {}
    n = sum(1 for t in every if t != MARKET)
    desc = (f"{n:,} U.S. stocks and funds through five real crashes: how far each fell, how it compared with the S&P 500, "
            "and when it got back." if n else "U.S. stocks through five real crashes.")
    cards = "".join(
        f'<li class="card cr-c"><h2><a href="/crash/{i["year"]}">{i["year"]}: {escape(i["name"])}</a></h2>'
        + (f'<span class="cr-n dn">{pct(market[k]["end"])}</span>{spark(market[k], None, "S&P 500 " + moved(market[k]["end"]))}<p>S&amp;P 500, {_date(i["start"])} to {_date(i["end"])}.</p>'
           if k in market else "") + f'<p><a href="/crash/{i["year"]}">What held up and what fell most</a></p></li>' for k, i in INFO.items())
    every_link = "".join(f'<li><a href="/crash/{escape(t)}">{escape(t)}</a> <span class="small">{escape(names.get(t, ""))}</span></li>'
                         for t in sorted(every) if t != MARKET)
    body = (_CSS + _crumb("Crashes") + tool_header_html("How far did it fall?", [f"{n:,} stocks and funds", "Five crashes since 2007", "Dividends included"] if n else [], escape(desc))
            + '<form class="cr-find" role="search" onsubmit="var t=this.t.value.trim().toUpperCase().replace(\'.\',\'-\');if(t)location.href=\'/crash/\'+encodeURIComponent(t);return false">'
              '<label for="cr-t" style="position:absolute;left:-9999px">Ticker</label><input id="cr-t" name="t" placeholder="Ticker, for example NVDA" maxlength="12" autocomplete="off" spellcheck="false">'
              '<button class="btn btn-primary" type="submit">Show me</button></form>'
            + f'<ul class="cr-one" style="list-style:none">{cards}</ul>'
            + f'<div class="actions"><a class="btn btn-primary" href="{escape(app_link(app_url, "/desk", canonical))}">Crash your whole portfolio</a></div>'
            + (more_html("all", "Every stock and fund", f"{n:,}, A to Z", f'<ul class="grid">{every_link}</ul>') if n else "") + _PAST
            + more_html("", "How this is measured", "", _METHOD, quiet=True))
    return _shell(title, desc, canonical, {"@context": "https://schema.org", "@type": "CollectionPage", "name": title, "description": desc, "url": canonical},
                  body, app_url, robots="" if n >= MIN_LIST else "noindex, follow")


def missing_html(symbol: str, base_url: str, app_url: str) -> str:
    title = f"{symbol}: no crash history here yet"
    body = (_CSS + _crumb('<a href="/crash">Crashes</a>', escape(symbol)) + tool_header_html(title, [], "These pages cover the S&amp;P 500, the S&amp;P MidCap 400 and "
            "widely held funds. The crash test in the app takes almost any U.S.-listed stock or fund.")
            + f'<div class="actions"><a class="btn btn-primary" href="{escape(app_link(app_url, "/desk", f"{base_url}/crash/{symbol}"))}">Open the crash test</a>'
              '<a class="btn btn-secondary" href="/crash">Look up another</a></div>')
    return _shell(title, title, f"{base_url}/crash/{symbol}", {"@context": "https://schema.org", "@type": "WebPage", "name": title}, body, app_url,
                  robots="noindex, follow")


def exposure_line_html(symbol: str, rec: Optional[Mapping], market: Mapping) -> str:
    """The line on a stock's exposure page that leads here."""
    if not rec or not rec.get("crashes"):
        return ""
    cs = rec["crashes"]
    bits = " ".join(f'<li><a href="/crash/{escape(symbol)}"><b>{pct(cs[k]["end"])}</b> in {i["year"]}</a></li>' for k, i in INFO.items() if k in cs)
    return f'<h2 id="crashes">In past crashes</h2><ul class="related">{bits}</ul>'


def sitemap_urls(every: Mapping[str, Mapping], base_url: str, funds: Iterable[str] = ()) -> List[str]:
    if sum(1 for t in every if t != MARKET) < MIN_LIST:
        return []
    def u(path: str, mod: str, pr: str) -> str:
        return f"  <url><loc>{base_url}{path}</loc><lastmod>{mod}</lastmod><changefreq>monthly</changefreq><priority>{pr}</priority></url>"
    newest = max(r["through"] for r in every.values())
    skip = set(funds) | {MARKET}
    out = [u("/crash", newest, "0.9")]
    out += [u(f"/crash/{y}", newest, "0.9") for y, k in YEARS.items() if sum(1 for t, r in every.items() if k in r["crashes"] and t not in skip) >= MIN_LIST]
    return out + [u(f"/crash/{t}", r["through"], "0.7") for t, r in sorted(every.items()) if t != MARKET]
