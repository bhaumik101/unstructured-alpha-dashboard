# utils/catalyst_ui.py
# Unstructured Alpha — HTML for the catalyst views (pages/74_Catalysts.py, the stock page's line)
#
# Pure functions of the rows utils/catalysts builds, so every wording rule is
# testable: a figure always comes with its 90% range, a provisional type is
# marked as such, a missing date says so, and nothing says which way.

from __future__ import annotations

from datetime import date
from html import escape
from typing import Dict, Iterable, List, Optional

from utils import catalysts as cat

STATUS_TAG = {"validated": "Ranked per stock", "provisional": "Provisional", "not_shown": "Market only"}
STATUS_HINT = {
    "validated": "Passed the fake-calendar test and held up on later years.",
    "provisional": "Passed, but tested on only one later window.",
    "not_shown": "Single-stock reactions could not be told from fake calendars; the market's own reaction is shown.",
}
SCALE_MAX = 3.0


def _bar(ratio: float, lo: float, hi: float, scale: float = SCALE_MAX) -> str:
    """A ratio on a 0-to-`scale` track with its range and a tick at 1x (an ordinary day)."""
    def pct(x):
        return max(0.0, min(100.0, x / scale * 100))
    return (f'<span class="ct-bar" aria-hidden="true"><i class="ct-range" style="left:{pct(lo):.1f}%;'
            f'width:{max(0.6, pct(hi) - pct(lo)):.1f}%"></i><i class="ct-one" style="left:{pct(1):.1f}%"></i>'
            f'<i class="ct-dot" style="left:{pct(ratio):.1f}%"></i></span>')


def _forces(rows: Iterable[dict]) -> str:
    names = {"rates": "interest rates", "inflation": "inflation expectations", "dollar": "the dollar",
             "oil": "oil", "credit": "credit spreads"}
    items = [names.get(r["force"], r["force"]) for r in rows]
    return ("Moves " + ", ".join(items) + " more than an ordinary day") if items else ""


def figure(ratio: float, lo: float, hi: float) -> str:
    return f"<span><b>{ratio:.2f}×</b> <small>range {lo:.2f}–{hi:.2f}×</small></span>"


def upcoming_html(rows: List[dict], today: date, days: int = 45) -> str:
    """The coming scheduled events, soonest first, with the S&P 500's own reaction."""
    end = date.fromordinal(today.toordinal() + days).isoformat()
    soon = [r for r in rows if r.get("next") and r["next"] <= end]
    if not soon:
        return ('<div class="ct-empty">No official dates in the next few weeks have been published yet. '
                'They appear here once the source publishes them.</div>')
    cards = []
    for r in soon:
        mkt = (f'S&amp;P 500: {figure(r["ratio"], r["lo"], r["hi"])}' if r["clear"] else
               'S&amp;P 500: <span class="ct-muted">not clearly more than an ordinary day</span>')
        cards.append(
            f'<div class="ct-up"><time>{escape(cat.nice_date(r["next"], today))}</time>'
            f'<b class="ct-up-k">{escape(r["label"])}</b><div class="ct-up-m">{mkt}</div>'
            f'<span class="ct-tag ct-{r["status"]}" title="{escape(STATUS_HINT.get(r["status"], ""))}">'
            f'{STATUS_TAG.get(r["status"], "")}</span></div>')
    return f'<div class="ct-ups">{"".join(cards)}</div>'


def _row_html(i: int, r: dict, today: date, peers: Optional[tuple] = None, scale: float = SCALE_MAX) -> str:
    prov = ' <span class="ct-tag ct-provisional">Provisional</span>' if r["status"] == "provisional" else ""
    f = _forces(r.get("forces") or [])
    when = cat.nice_date(r.get("next"), today)
    if r.get("last") and not r.get("next"):
        when += f' · last reported {cat.nice_date(r["last"])}'
    if peers and r["event"] == cat.EARNINGS:
        when += f' · larger than {peers[0]}% of the {peers[1]} stocks measured'
    return (f'<div class="ct-row"><span class="ct-n">{i}</span><div class="ct-main"><b class="ct-k">'
            f'{escape(r["label"])}</b>{prov}<div class="ct-sub">{escape(when)}'
            f'{(" · " + escape(f)) if f else ""}</div></div>'
            f'<div class="ct-fig">{figure(r["ratio"], r["lo"], r["hi"])}{_bar(r["ratio"], r["lo"], r["hi"], scale)}'
            f'<small>{r["n_events"]} past events</small></div></div>')


def stock_html(symbol: str, name: str, rows: List[dict], unmoved: List[str], *, pro: bool,
               measured_on: Optional[str], today: date, peers: Optional[tuple] = None) -> str:
    """A stock's ranked catalysts. Free: the soonest one, and how many more there are."""
    head = (f'<div class="ct-head"><div><b class="ct-sym">{escape(symbol)}</b>'
            f'<span class="ct-name">{escape(name)}</span></div>'
            f'<span class="ct-on">Measured {escape(measured_on or "")}, prices since 2015</span></div>')
    if not rows:
        if unmoved:
            body = (f'<div class="ct-empty">No scheduled event has moved {escape(symbol)} measurably beyond the market. '
                    f'Measured on: {", ".join(escape(cat.label(k)) for k in unmoved)}. The market-wide moves are in '
                    'the strip above.</div>')
        else:
            body = (f'<div class="ct-empty">{escape(symbol)} has no earnings of its own, and no scheduled economic '
                    'release passed the tests at the level of a single stock or fund. What it shares with the whole '
                    'market on those days is in the strip above.</div>')
        return f'<div class="ct-card">{head}{body}</div>'
    show = rows if pro else [cat.next_catalyst(rows) or rows[0]]
    scale = max(SCALE_MAX, 1.1 * max(r["hi"] for r in rows))     # one scale for the whole list
    items = "".join(_row_html(rows.index(r) + 1, r, today, peers, scale) for r in show)
    more = ""
    if not pro and len(rows) > 1:
        more = (f'<div class="ct-lock">{len(rows) - 1} more ranked catalyst{"s" if len(rows) > 2 else ""} '
                f'for {escape(symbol)}, each with its range and next date, in Investor Pro.</div>')
    tail = ""
    if pro and unmoved:
        tail = ('<div class="ct-foot">No measurable reaction beyond the market to: '
                + ", ".join(escape(cat.label(k)) for k in unmoved) + ".</div>")
    return f'<div class="ct-card">{head}<div class="ct-list">{items}</div>{more}{tail}</div>'


def stock_line_html(symbol: str, rows: List[dict], today: date) -> str:
    """One line for the stock page: its soonest ranked catalyst, free."""
    nxt = cat.next_catalyst(rows)
    if not rows:
        return ""
    lead = nxt or rows[0]
    when = cat.nice_date(lead.get("next"), today)
    if lead.get("last") and not lead.get("next"):
        when += f', last reported {cat.nice_date(lead["last"])}'
    return (f'<div class="ct-line"><span class="ct-line-k">{"Next catalyst" if lead.get("next") else "Catalyst"}</span> <b>{escape(lead["label"])}</b> '
            f'· {escape(when)} · moved {escape(symbol)} {lead["ratio"]:.2f}× an ordinary day beyond the market '
            f'(range {lead["lo"]:.2f}–{lead["hi"]:.2f}×) · <a href="/catalysts?t={escape(symbol)}" target="_self">'
            f'{"all " + str(len(rows)) + " ranked" if len(rows) > 1 else "how it compares"}</a></div>')


def sector_html(sector: str, rollup: List[dict], *, pro: bool) -> str:
    cards = []
    for r in rollup:
        share = f'{r["count"]} of {r["measured"]}'
        top = ""
        if r["top"]:
            names = r["top"] if pro else r["top"][:1]
            top = " · ".join(f'<a href="/catalysts?t={escape(x["ticker"])}" target="_self">{escape(x["ticker"])}</a> '
                             f'{x["ratio"]:.2f}×' for x in names)
            if not pro and len(r["top"]) > 1:
                top += ' <span class="ct-muted">· more in Pro</span>'
        med = f'median {r["median"]:.2f}×' if r["median"] else "none cleared the bar"
        prov = ' <span class="ct-tag ct-provisional">Provisional</span>' if r["status"] == "provisional" else ""
        chance = (f' · about {r["chance"]:g} expected by chance' if r.get("chance") is not None else "")
        cards.append(f'<div class="ct-sec"><div><b class="ct-k">{escape(r["label"])}</b>{prov}</div>'
                     f'<div class="ct-big">{share}</div><div class="ct-sub">stocks moved measurably · {med}{chance}</div>'
                     f'<div class="ct-top">{top}</div></div>')
    return (f'<div class="ct-card"><div class="ct-head"><div><b class="ct-sym">{escape(sector)}</b></div></div>'
            f'<div class="ct-secs">{"".join(cards)}</div></div>')


CAT_CSS = """<style>
.ct-ups{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:8px;margin:4px 0 12px;}
.ct-up,.ct-card,.ct-sec{border-radius:16px;border:1px solid rgba(148,180,210,.18);
  background:radial-gradient(120% 140% at 0% 0%,rgba(108,229,210,.07),transparent 60%),rgba(255,255,255,.025);
  -webkit-backdrop-filter:blur(14px);backdrop-filter:blur(14px);box-shadow:inset 0 1px 0 rgba(255,255,255,.06);}
.ct-up{padding:10px 12px;display:flex;flex-direction:column;gap:3px;}
.ct-up time{font-size:var(--uar-t-micro,.74rem);color:var(--ux-teal,#6ce5d2);font-weight:700;}
.ct-up-k,.ct-k{color:var(--uar-ink,#e8edf5);font-weight:650;font-size:var(--uar-t-sm,.82rem);}
.ct-up-m{font-size:var(--uar-t-micro,.74rem);color:var(--uar-ink-2,#b7c3d4);}
.ct-up-m b,.ct-fig b{color:var(--uar-ink,#e8edf5);font-variant-numeric:tabular-nums;}
.ct-up small,.ct-fig small,.ct-sub,.ct-muted,.ct-on,.ct-name{font-size:var(--uar-t-micro,.74rem);color:var(--uar-ink-3,#8394ab);}
.ct-tag{align-self:flex-start;display:inline-block;font-size:var(--uar-t-micro,.74rem);font-weight:700;padding:1px 8px;border-radius:999px;
  border:1px solid rgba(148,180,210,.3);color:var(--uar-ink-2,#b7c3d4);margin-top:2px;}
.ct-validated{border-color:rgba(53,201,139,.5);background:rgba(53,201,139,.12);color:var(--uar-ink,#e8edf5);}
.ct-provisional{border-color:rgba(216,182,106,.55);background:rgba(216,182,106,.12);}
.ct-card{padding:14px 16px;margin:6px 0 12px;}
.ct-head{display:flex;justify-content:space-between;align-items:baseline;gap:10px;flex-wrap:wrap;margin-bottom:6px;}
.ct-sym{font-size:var(--uar-t-val,1.02rem);color:var(--uar-ink,#e8edf5);margin-right:8px;}
.ct-list{display:flex;flex-direction:column;width:100%;}
.ct-row{display:grid;grid-template-columns:26px minmax(0,1fr) minmax(200px,300px);gap:14px;align-items:center;
  padding:9px 0;border-top:1px solid var(--uar-line,rgba(148,180,210,.14));}
.ct-n{font-weight:800;color:var(--ux-teal,#6ce5d2);font-variant-numeric:tabular-nums;}
.ct-fig{display:flex;flex-direction:column;gap:3px;align-items:flex-end;font-size:var(--uar-t-sm,.82rem);}
.ct-bar{position:relative;display:block;width:100%;height:8px;border-radius:999px;background:rgba(255,255,255,.06);}
.ct-range{position:absolute;top:0;bottom:0;border-radius:999px;background:linear-gradient(90deg,rgba(20,163,139,.45),rgba(53,201,139,.6));}
.ct-one{position:absolute;top:-3px;bottom:-3px;width:2px;margin-left:-1px;background:var(--uar-ink-3,#8394ab);}
.ct-dot{position:absolute;top:-2px;width:12px;height:12px;margin-left:-6px;border-radius:50%;background:#6ce5d2;
  box-shadow:0 0 0 2px rgba(11,20,36,.8);}
.ct-lock,.ct-empty{margin-top:8px;padding:10px 12px;border-radius:12px;border:1px dashed rgba(148,180,210,.3);
  font-size:var(--uar-t-sm,.82rem);color:var(--uar-ink-2,#b7c3d4);}
.ct-foot{margin-top:8px;font-size:var(--uar-t-micro,.74rem);color:var(--uar-ink-3,#8394ab);}
.ct-secs{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:8px;}
.ct-sec{padding:12px 14px;display:flex;flex-direction:column;gap:3px;}
.ct-big{font-size:var(--uar-t-price,1.5rem);font-weight:750;color:var(--uar-ink,#e8edf5);font-variant-numeric:tabular-nums;}
.ct-top{font-size:var(--uar-t-micro,.74rem);color:var(--uar-ink-2,#b7c3d4);}
.ct-top a,.ct-line a{color:var(--ux-teal,#6ce5d2);}
.ct-line{margin:6px 0 10px;padding:9px 12px;border-radius:12px;border:1px solid rgba(108,229,210,.25);
  background:rgba(108,229,210,.06);font-size:var(--uar-t-sm,.82rem);color:var(--uar-ink-2,#b7c3d4);}
.ct-line b{color:var(--uar-ink,#e8edf5);}
.ct-line-k{font-size:var(--uar-t-micro,.74rem);text-transform:uppercase;letter-spacing:.06em;color:var(--ux-teal,#6ce5d2);font-weight:700;}
html[data-ua-theme="light"] .ct-up,html[data-ua-theme="light"] .ct-card,html[data-ua-theme="light"] .ct-sec{background:#fff;border-color:rgba(15,23,42,.1);}
html[data-ua-theme="light"] .ct-up-k,html[data-ua-theme="light"] .ct-k,html[data-ua-theme="light"] .ct-sym,
html[data-ua-theme="light"] .ct-up-m b,html[data-ua-theme="light"] .ct-fig b,html[data-ua-theme="light"] .ct-big,
html[data-ua-theme="light"] .ct-line b,html[data-ua-theme="light"] .ct-validated{color:#13213a;}
html[data-ua-theme="light"] .ct-up-m,html[data-ua-theme="light"] .ct-lock,html[data-ua-theme="light"] .ct-empty,
html[data-ua-theme="light"] .ct-top,html[data-ua-theme="light"] .ct-line,html[data-ua-theme="light"] .ct-tag{color:#3d4a5f;}
html[data-ua-theme="light"] .ct-sub,html[data-ua-theme="light"] .ct-muted,html[data-ua-theme="light"] .ct-on,
html[data-ua-theme="light"] .ct-name,html[data-ua-theme="light"] .ct-foot,html[data-ua-theme="light"] .ct-fig small{color:#526176;}
html[data-ua-theme="light"] .ct-up time,html[data-ua-theme="light"] .ct-n,html[data-ua-theme="light"] .ct-line-k,
html[data-ua-theme="light"] .ct-top a,html[data-ua-theme="light"] .ct-line a{color:#0b6f64;}
html[data-ua-theme="light"] .ct-bar{background:rgba(15,23,42,.07);}html[data-ua-theme="light"] .ct-dot{background:#0b7d6d;box-shadow:0 0 0 2px #fff;}
@media (max-width:640px){.ct-row{grid-template-columns:22px 1fr;}.ct-fig{grid-column:2;align-items:flex-start;}}
</style>"""


# ── public site (seo/main.py): the next catalyst free, the ranked list in the app ──

PUBLIC_CSS = """<style>
.pcat{margin:14px 0;padding:12px 14px;border-radius:14px;border:1px solid rgba(108,229,210,.28);
  background:rgba(108,229,210,.06);font-size:var(--ua-text-sm,.92rem);line-height:1.5;}
.pcat b{font-weight:700;}.pcat small{opacity:.75;}
.pcat-k{display:block;font-size:var(--ua-text-2xs,.72rem);text-transform:uppercase;letter-spacing:.07em;font-weight:700;color:#0b8f7d;}
.pcat-ups{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:10px;margin:12px 0;}
.pcat-up{padding:12px 14px;border-radius:14px;border:1px solid rgba(148,180,210,.25);}
.pcat-up time{font-size:var(--ua-text-xs,.78rem);font-weight:700;color:#0b8f7d;}
.pcat-up b{display:block;margin:2px 0;}
.pcat-tag{display:inline-block;font-size:var(--ua-text-2xs,.72rem);font-weight:700;padding:1px 8px;border-radius:999px;border:1px solid rgba(148,180,210,.4);}
</style>"""


def public_line_html(symbol: str, rows: List[dict], today: date, app_href: str) -> str:
    """The public stock page's line: its soonest measured catalyst, and a link to the ranked list."""
    if not rows:
        return ""
    lead = cat.next_catalyst(rows) or rows[0]
    more = f" · {len(rows) - 1} more ranked in the app" if len(rows) > 1 else ""
    when = cat.nice_date(lead.get("next"), today)
    if lead.get("last") and not lead.get("next"):
        when += f", last reported {cat.nice_date(lead['last'])}"
    return (f'{PUBLIC_CSS}<div class="pcat"><span class="pcat-k">Scheduled catalyst</span>'
            f'<b>{escape(lead["label"])}</b> · {escape(when)}. On past '
            f'{escape(lead["label"].lower() if lead["event"] != "earnings" else "earnings")} days {escape(symbol)} has '
            f'moved {lead["ratio"]:.2f}× as much beyond the S&amp;P 500 as on an ordinary day '
            f'<small>(range {lead["lo"]:.2f}–{lead["hi"]:.2f}×, {lead["n_events"]} events since 2015)</small>. '
            f'How much, not which way.{more} <a href="{escape(app_href)}">See every catalyst</a>'
            + (f' · <a href="/earnings/{escape(symbol)}">Next earnings date</a>' if lead["event"] == "earnings" else "")
            + '</div>')


def public_hub_body(rows: List[dict], today: date, app_href: str, shown_labels: Iterable[str] = ()) -> str:
    """The public /catalysts page: coming events with the market's own reaction, and the method.
    shown_labels: the types ranked per stock (catalysts.shown_types), which may have no market row."""
    ups = []
    for r in rows:
        if not r.get("next"):
            continue
        mkt = (f'S&amp;P 500 {r["ratio"]:.2f}× an ordinary day <small>(range {r["lo"]:.2f}–{r["hi"]:.2f}×)</small>'
               if r["clear"] else '<small>S&amp;P 500: not clearly more than an ordinary day</small>')
        ups.append(f'<div class="pcat-up"><time>{escape(cat.nice_date(r["next"], today))}</time>'
                   f'<b>{escape(r["label"])}</b>{mkt}<br><span class="pcat-tag">{STATUS_TAG.get(r["status"], "")}</span></div>')
    shown = list(shown_labels) or [r["label"] for r in rows if r["status"] in cat.SHOWN]
    failed = [r for r in rows if r["status"] not in cat.SHOWN]
    return (
        f'{PUBLIC_CSS}<nav class="crumb" aria-label="Breadcrumb"><a href="/">Home</a> › Catalysts</nav>'
        '<h1>Scheduled catalysts, measured</h1>'
        '<p class="lead">Which scheduled events have actually moved individual stocks beyond the market, how much, '
        'and when each happens next. Every figure is measured on prices since 2015 against ordinary days, tested on '
        'fake calendars and checked on later years. How much, never which way.</p>'
        '<h2>Coming up</h2>'
        + (f'<div class="pcat-ups">{"".join(ups)}</div>' if ups else
           '<p>No official dates for the coming weeks have been published yet.</p>')
        + '<h2>What passed, and what did not</h2>'
        f'<p>Ranked for individual stocks: {escape(", ".join(shown) or "none yet")}. '
        f'Not distinguishable from fake calendars at the single-stock level, so shown only as the market\'s own '
        f'reaction: {escape(", ".join(r["label"] for r in failed) or "none")}. A company\'s own earnings days are '
        'kept out of every macro figure, so a company that reports in the same week each quarter does not lend '
        'its earnings moves to a release that shares the day.</p>'
        f'<p><a class="btn btn-primary" href="{escape(app_href)}">Search a stock, fund or sector</a> '
        '<a href="/earnings">Earnings in the next 30 days</a></p>'
        '<p class="caveat"><b>This describes the past, and it is not a forecast.</b> Nothing here says which way an '
        'event will turn out or how a stock will move, and nothing is a recommendation to buy, sell or hold.</p>')
