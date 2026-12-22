# utils/earnings_pages.py
# Unstructured Alpha — public earnings pages: /earnings and /earnings/{TICKER}
#
# Two questions people search for every quarter, answered from our own data:
#   "When is NKE's next earnings date?"  -> Yahoo Finance's published date
#       (utils/earnings_calendar.py), labelled confirmed by the company or Yahoo's
#       estimate; with the last report from the company's own 8-K on EDGAR.
#   "How much does NKE move on earnings?" -> the event study (utils/catalysts.py):
#       the stock's move beyond the S&P 500 on its earnings days against ordinary
#       days since 2015, with its range, and how it ranks among every stock measured.
#
# RULES
#   * How much, never which way. Nothing here says what the stock will do.
#   * A date is shown as published; no date is "not published yet", never inferred.
#   * A reaction that does not clear the calibrated rule is said to be not
#     measurably larger, never shown as a figure that counts.

from __future__ import annotations

from datetime import date, timedelta
from html import escape
from typing import Dict, Iterable, List, Optional

HUB_DAYS = 30
CSS = """<style>
.ern{max-width:760px}
.ern-box{border:1px solid var(--line,#d9e0ea);border-radius:14px;padding:16px 18px;margin:16px 0}
.ern-k{letter-spacing:.06em;text-transform:uppercase;opacity:.7;font-weight:700}
.ern-v{margin:4px 0 6px}
.ern-day{margin:18px 0 4px;font-weight:700}
.ern-row{display:flex;gap:12px;justify-content:space-between;padding:7px 0;border-top:1px solid var(--line,#d9e0ea)}
.ern-row small{opacity:.75}
</style>"""


def _day(iso: str, year: bool = True) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%a} {d:%b} {d.day}, {d.year}" if year else f"{d:%a} {d:%b} {d.day}"


def date_text(row: Optional[dict]) -> str:
    if not row:
        return "Not published yet"
    if row.get("end_date"):
        return f"Between {_day(row['date'], False)} and {_day(row['end_date'])}"
    return _day(row["date"])


def date_note(row: Optional[dict]) -> str:
    if not row:
        return "The company has not announced its next date, and no estimate is on record."
    if row.get("end_date") or row.get("confirmed") is False:
        return "Yahoo Finance's estimate; the company has not confirmed it yet."
    if row.get("confirmed") is True:
        return "Confirmed by the company (Yahoo Finance)."
    return "From Yahoo Finance."


def move_text(symbol: str, r: Optional[dict], peers: Optional[tuple]) -> str:
    if not r:
        return f"{symbol}'s earnings-day moves have not been measured yet."
    if not r.get("catalyst"):
        return (f"On its earnings days since 2015, {symbol}'s move beyond the S&P 500 was not measurably "
                f"larger than on an ordinary day ({r['n_events']} reports).")
    s = (f"On its earnings days since 2015, {symbol}'s move beyond the S&P 500 was {r['ratio']:.2f}× an "
         f"ordinary day's (range {r['lo']:.2f}–{r['hi']:.2f}×, {r['n_events']} reports).")
    if peers:
        s += f" That is larger than {peers[0]}% of the {peers[1]:,} stocks measured."
    return s


def stock_page_html(symbol: str, name: str, sector: str, upcoming: Optional[dict], reaction: Optional[dict],
                    last: Optional[str], peers: Optional[tuple], base_url: str, app_url: str,
                    signup: str = "") -> str:
    from utils.exposure_pages import _shell, app_link
    who = f"{name} ({symbol})" if name else symbol
    canonical = f"{base_url}/earnings/{symbol}"
    nxt, move = date_text(upcoming), move_text(symbol, reaction, peers)
    title = f"{who} next earnings date, and how much it moves on earnings"
    desc = (f"{who} next earnings date: {nxt}. {move} How much, never which way.")[:300]
    app = app_link(app_url, "/", canonical, h=f"{symbol}:100")
    body = (CSS + '<main class="ern">'
            f'<h1>{escape(who)} earnings</h1>'
            '<div class="ern-box"><small class="ern-k">Next earnings date</small>'
            f'<h2 class="ern-v">{escape(nxt)}</h2><div>{escape(date_note(upcoming))}'
            + (f' Last reported {escape(_day(last))} (its 8-K on SEC EDGAR).' if last else "") + '</div></div>'
            '<div class="ern-box"><small class="ern-k">How much it moves on earnings</small>'
            + (f'<h2 class="ern-v">{reaction["ratio"]:.2f}× an ordinary day</h2>'
               if reaction and reaction.get("catalyst") else "")
            + f'<div>{escape(move)}</div><p><small>The move beyond the S&amp;P 500 is the stock\'s return less what '
            'the market explains that day. How much, never which way: it is not a forecast.</small></p></div>'
            + signup
            + f'<p><a href="{escape(app)}">See what is coming for your whole portfolio</a>: every holding\'s earnings '
            'date and the economic releases that have moved it, measured the same way. Free for the next 7 days.</p>'
            f'<p><a href="/exposure/{escape(symbol)}">What {escape(symbol)} moves with</a> · '
            '<a href="/earnings">Earnings in the next 30 days</a>'
            + (f' · Sector: {escape(sector)}' if sector and sector != "Funds" else "") + '</p></main>')
    faq = [("When is " + who + "'s next earnings date?", f"{nxt}. {date_note(upcoming)}"),
           (f"How much does {symbol} stock move on earnings?", move + " It is not a forecast.")]
    ld = {"@context": "https://schema.org", "@type": "FAQPage", "url": canonical,
          "mainEntity": [{"@type": "Question", "name": q,
                          "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}
    return _shell(title, desc, canonical, ld, body, app_url)


def hub_rows(rows: Dict[str, dict], reactions: Dict[str, Dict[str, dict]], names: Dict[str, str],
             today: date, days: int = HUB_DAYS) -> List[dict]:
    """Measured stocks with a published date in the window, by date then largest reaction."""
    end = (today + timedelta(days=days - 1)).isoformat()
    out = []
    for t, r in rows.items():
        e = (reactions.get(t) or {}).get("earnings")
        if e is None or not (today.isoformat() <= r["date"] <= end):
            continue
        out.append({"ticker": t, "name": names.get(t, ""), "row": r, "reaction": e})
    out.sort(key=lambda x: (x["row"]["date"], -(x["reaction"]["ratio"] if x["reaction"].get("catalyst") else 0)))
    return out


def hub_page_html(items: List[dict], today: date, base_url: str, app_url: str, days: int = HUB_DAYS) -> str:
    from utils.exposure_pages import _shell, app_link
    canonical = f"{base_url}/earnings"
    title = "Earnings calendar: the next 30 days, and how much each stock moves on earnings"
    desc = ("Upcoming earnings dates for U.S. stocks, each labelled confirmed or estimated, with how much each "
            "stock's move beyond the S&P 500 has been on its earnings days since 2015. Not a forecast.")
    parts, last = [], None
    for it in items:
        d = it["row"]["date"]
        if d != last:
            parts.append(f'<div class="ern-day">{escape(_day(d, False))}</div>')
            last = d
        r, e = it["row"], it["reaction"]
        status = "confirmed" if r.get("confirmed") is True and not r.get("end_date") else "estimate"
        size = f'{e["ratio"]:.2f}×' if e.get("catalyst") else "not measurably larger"
        parts.append(f'<div class="ern-row"><span><a href="/earnings/{escape(it["ticker"])}"><b>{escape(it["ticker"])}</b></a> '
                     f'{escape(it["name"])} <small>· {status}</small></span><span>{escape(size)}</span></div>')
    if not parts:
        parts.append("<p>No measured stock has a published earnings date in the next 30 days.</p>")
    body = (CSS + '<main class="ern"><h1>Earnings in the next 30 days</h1>'
            f'<p>{_day(today.isoformat())} to {_day((today + timedelta(days=days - 1)).isoformat())}. '
            'The figure is how much bigger each stock\'s move beyond the S&amp;P 500 has been on its earnings days '
            'than on an ordinary day, since 2015. How much, never which way: it is not a forecast. Dates from Yahoo '
            'Finance; "estimate" means the company has not confirmed it.</p>'
            + "".join(parts)
            + f'<p><a href="{escape(app_link(app_url, "/", canonical))}">See the week ahead for your portfolio</a>, '
            'free for the next 7 days.</p></main>')
    ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc, "url": canonical}
    return _shell(title, desc, canonical, ld, body, app_url)


def sitemap_urls(tickers: Iterable[str], base_url: str, today: date) -> List[str]:
    out = [f"  <url><loc>{base_url}/earnings</loc><lastmod>{today.isoformat()}</lastmod>"
           "<changefreq>daily</changefreq><priority>0.8</priority></url>"]
    out += [f"  <url><loc>{base_url}/earnings/{t}</loc><changefreq>weekly</changefreq><priority>0.6</priority></url>"
            for t in sorted(tickers)]
    return out
