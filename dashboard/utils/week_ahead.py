# utils/week_ahead.py
# Unstructured Alpha — the week ahead for one portfolio
#
# What is scheduled over the next days that has moved this portfolio's holdings
# or the forces it is exposed to, and by how much in the past:
#
#   * Earnings. A holding's next earnings date (utils/earnings_calendar.py,
#     labelled confirmed or estimated), with how much bigger its earnings days
#     have been than an ordinary day since 2015 (utils/catalysts.py, the 8-K
#     event study). Shown as a reaction only where it clears the calibrated rule.
#   * Economic releases. Official scheduled dates (utils/event_calendar.py) of
#     the release types where the research measured something: the S&P 500's
#     own move was larger on those days, or a force moved more (jobs days: the
#     10-year yield 1.45x). Each moved force is paired with this portfolio's
#     own measured reading for it, in dollars on the reader's amount.
#
# RULES (CLAUDE.md signal integrity; docs/CATALYSTS.md)
#   * How much, never which way. Nothing here says what will happen; every
#     figure is a past measurement, and the text says so.
#   * A date is shown as its source published it. No date: the holding is listed
#     as "no date on record yet", never given an estimated one.
#   * A reading that does not stand up (not clear or tentative) is not paired
#     with an event as if it mattered; the text says no clear link was measured.
#   * Release types the research could not tell from chance are left out.

from __future__ import annotations

from datetime import date, timedelta
from html import escape
from typing import Dict, Iterable, List, Optional

FREE_DAYS = 7
PRO_DAYS = 28
LOOKAHEAD_DAYS = 90
STANDS_UP = ("clear", "tentative")
SINCE = "2015"
EMAIL_AMOUNT = 10_000


def now_ny():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("America/New_York"))


def today_ny() -> date:
    """Today in New York, where every date here is set (the server runs on UTC)."""
    return now_ny().date()


def _force_meta() -> Dict[str, object]:
    from utils import exposure as ex
    return {f.key: f for f in ex.FACTORS}


def release_types(summary: dict) -> Dict[str, dict]:
    """Release types with a measured effect: the market's own reaction clears the
    bar, or at least one force moved measurably more on those days."""
    from utils import event_study as es
    out = {}
    for k, e in (summary.get("events") or {}).items():
        if k == "earnings":
            continue
        m = e.get("market") or {}
        clear = bool(m) and m.get("lo", 0) > 1 and m.get("p", 1) <= es.ALPHA
        forces = list(e.get("forces") or [])
        if clear or forces:
            out[k] = {"market": m if clear else None, "forces": forces}
    return out


def scheduled(calendar: Dict[str, List[dict]], key: str, start: date, end: date) -> List[str]:
    """Official scheduled dates of one release type in [start, end]."""
    lo, hi = start.isoformat(), end.isoformat()
    return sorted({r["date"] for r in calendar.get(key) or []
                   if r.get("kind") == "scheduled" and lo <= r["date"] <= hi})


def build(positions: Iterable[dict], readings: Dict[str, dict], today: date, days: int, *,
          summary: dict, calendar: Dict[str, List[dict]], reactions: Dict[str, Dict[str, dict]],
          earnings: Dict[str, dict], names: Optional[Dict[str, str]] = None,
          funds: Iterable[str] = ()) -> dict:
    """{"start", "end", "items": [...by date], "undated": [tickers with no date on record]}."""
    from utils import catalysts as cat
    end = today + timedelta(days=days - 1)
    look = today + timedelta(days=LOOKAHEAD_DAYS - 1)     # for "next after this window" only
    names = names or {}
    funds = {f.upper() for f in funds}
    weights = {str(p["ticker"]).upper(): float(p.get("weight_pct") or 0) for p in positions}
    items: List[dict] = []
    undated: List[str] = []

    for t, w in weights.items():
        if t in funds:
            continue
        row = earnings.get(t)
        if not row:
            undated.append(t)
            continue
        if not (today.isoformat() <= row["date"] <= look.isoformat()):
            continue
        r = (reactions.get(t) or {}).get(cat.EARNINGS)
        items.append({
            "date": row["date"], "kind": "earnings", "ticker": t, "name": names.get(t, ""),
            "weight": w, "end_date": row.get("end_date"), "confirmed": row.get("confirmed"),
            "measured": r is not None,
            "reaction": ({k: r[k] for k in ("ratio", "lo", "hi", "n_events")} if r and r.get("catalyst") else None),
        })

    meta = _force_meta()
    for k, info in release_types(summary).items():
        for d in scheduled(calendar, k, today, look):
            forces = []
            for f in info["forces"]:
                key = f.get("force")
                if key not in meta:
                    continue
                rd = readings.get(key) or {}
                stands = rd.get("evidence") in STANDS_UP
                forces.append({"key": key, "label": meta[key].label, "ratio": f.get("ratio"),
                               "phrase": meta[key].shock_phrase,
                               "impact": rd.get("impact") if stands else None,
                               "evidence": rd.get("evidence_label") if stands else None})
            items.append({"date": d, "kind": "release", "event": k, "label": cat.label(k),
                          "market": info["market"], "forces": forces})

    items.sort(key=lambda x: (x["date"], x["kind"] != "release", -x.get("weight", 0)))
    inside = [i for i in items if i["date"] <= end.isoformat()]
    later = [i for i in items if i["date"] > end.isoformat()]
    return {"start": today.isoformat(), "end": end.isoformat(), "items": inside, "undated": sorted(undated),
            "next": later[0] if later else None,
            # How many more a four-week view would list: what the free panel tells a
            # free user Investor Pro would add, counted, never named.
            "beyond": sum(1 for i in later if i["date"] <= (today + timedelta(days=PRO_DAYS - 1)).isoformat())}


def for_report(report: dict, today: date, days: int) -> dict:
    """build() with everything read from the stored sources. Never raises: a source
    that fails contributes nothing, and the result says what it has."""
    from utils import catalysts as cat
    from utils import earnings_calendar as ecal
    from utils import event_calendar as ec
    positions = report.get("positions") or []
    tickers = [str(p["ticker"]).upper() for p in positions]
    readings = (report.get("portfolio") or {}).get("readings") or {}

    def _try(fn, default):
        try:
            return fn()
        except Exception:
            return default

    from utils import read_cache
    # Each is a database read from a region ~70ms away; shared for a few minutes
    # (utils/read_cache.py), keyed so a different day or portfolio reads afresh.
    summary = _try(cat.load_summary, {})
    calendar = _try(lambda: read_cache.remember(("calendar", today.isoformat()), lambda: ec.calendar(today)), {})
    reactions = _try(lambda: read_cache.remember(("reactions", tuple(sorted(tickers))),
                                                 lambda: cat.load_reactions(tickers)[0]), {})
    earnings = _try(lambda: ecal.upcoming(tickers, today), {})
    uni = _try(cat.universe, {})
    names = {t: uni[t][0] for t in tickers if t in uni}
    funds = [t for t in tickers if t in uni and uni[t][1] == "Funds"]
    return build(positions, readings, today, days, summary=summary, calendar=calendar,
                 reactions=reactions, earnings=earnings, names=names, funds=funds)


# ── words ──────────────────────────────────────────────────────────────────

def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%a} {d:%b} {d.day}"


def _x(v: float) -> str:
    return f"{v:.2f}×"


def _date_note(item: dict) -> str:
    if item.get("end_date"):
        return f"expected between {_day(item['date'])} and {_day(item['end_date'])}, Yahoo's estimate"
    if item.get("confirmed") is True:
        return "date confirmed by the company"
    if item.get("confirmed") is False:
        return "Yahoo's estimate; the company has not confirmed it"
    return "date from Yahoo Finance"


def earnings_text(item: dict) -> str:
    who = item["ticker"] + (f" ({item['name']})" if item.get("name") else "")
    head = f"{who} reports earnings ({_date_note(item)}). {item['weight']:.0f}% of this portfolio."
    r = item.get("reaction")
    if r:
        # The study measures the stock's move BEYOND the market (its return less what the
        # S&P 500 explains that day), so that is what the sentence says.
        return (head + f" On its earnings days since {SINCE} its move beyond the S&P 500 was {_x(r['ratio'])} "
                f"an ordinary day's (range {_x(r['lo'])}–{_x(r['hi'])}, {r['n_events']} reports).")
    if item.get("measured"):
        return head + " Its move beyond the S&P 500 has not been measurably larger on its earnings days."
    return head + " Its earnings reactions are not measured yet."


DAYS = {"jobs": "jobs-report days", "cpi": "consumer-price (CPI) days", "fomc": "Fed rate-decision days",
        "fomc_minutes": "days the Fed's meeting minutes came out", "pce": "PCE inflation days",
        "gdp": "GDP days", "quad_witching": "quarterly options-expiration days"}
FORCE_NAMES = {"rates": "the 10-year Treasury yield", "inflation": "inflation expectations",
               "dollar": "the U.S. dollar", "oil": "oil", "credit": "credit spreads"}


def release_lead(item: dict) -> str:
    """One sentence: what moved more on this release's days, measured since 2015."""
    days = DAYS.get(item["event"], f"{item['label']} days")
    moved = [(FORCE_NAMES.get(f["key"], f["label"]), f["ratio"]) for f in item["forces"] if f.get("ratio")]
    clause = ""
    if moved:
        first = f"{moved[0][0]} moved {_x(moved[0][1])} as much as on an ordinary day"
        clause = _join([first] + [f"{n} {_x(r)}" for n, r in moved[1:]])
    m = item.get("market")
    if m and clause:
        tail = f"the S&P 500 moved {_x(m['ratio'])} as much as on an ordinary day; {clause}."
    elif m:
        tail = f"the S&P 500 moved {_x(m['ratio'])} as much as on an ordinary day."
    else:
        tail = f"{clause}, while the S&P 500 itself did not move measurably more."
    return f"On {days} since {SINCE}, {tail}"


def _join(parts: List[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def force_text(f: dict, usd: str) -> str:
    name = FORCE_NAMES.get(f["key"], f["label"])
    if f.get("impact") is None:
        return f"This portfolio showed no clear link to {name}."
    from utils.report_ui import fmt_pct
    return (f"This portfolio, in weeks when {f['phrase']}: typically {fmt_pct(f['impact'])}"
            + (f" ({usd})" if usd else "") + f" · {f['evidence']}.")


# ── the app panel ───────────────────────────────────────────────────────────

WEEK_AHEAD_CSS = """<style>
.uwa .uwa-day{margin:14px 0 6px;font-size:var(--uar-t-micro);font-weight:700;letter-spacing:.08em;
  text-transform:uppercase;color:var(--uar-ink-3);}
.uwa .uwa-item{display:flex;gap:12px;padding:10px 0;border-top:1px solid var(--uar-line);}
.uwa .uwa-day + .uwa-item{border-top:0;}
.uwa .uwa-tag{flex:0 0 auto;align-self:flex-start;padding:2px 9px;border-radius:999px;font-size:var(--uar-t-micro);
  font-weight:700;border:1px solid var(--uar-line);color:var(--uar-ink-2);white-space:nowrap;}
.uwa .uwa-tag.uwa-earn{border-color:rgba(255,210,0,.45);}
.uwa .uwa-body{min-width:0;line-height:1.5;}
.uwa .uwa-body p{margin:0 0 4px;}
.uwa .uwa-sub{color:var(--uar-ink-2);font-size:var(--uar-t-sm);}
.uwa .uwa-empty{color:var(--uar-ink-2);}
.uwa .uwa-upsell{margin:14px 0 0;padding:10px 14px;border-radius:12px;border:1px solid rgba(255,210,0,.35);
  background:rgba(255,210,0,.06);color:var(--uar-ink-2);}
.uwa .uwa-upsell a{font-weight:700;}
</style>"""


def html(result: dict, *, pro: bool) -> str:
    """The report's "week ahead" card. Dollar figures follow the page's amount box."""
    from utils import explain as xp
    items = result["items"]
    span = "next 7 days" if not pro else "next 4 weeks"
    rows, last = [], None
    for it in items:
        if it["date"] != last:
            rows.append(f'<div class="uwa-day">{escape(_day(it["date"]))}</div>')
            last = it["date"]
        if it["kind"] == "earnings":
            rows.append('<div class="uwa-item"><span class="uwa-tag uwa-earn">Earnings</span>'
                        f'<div class="uwa-body"><p>{escape(earnings_text(it))}</p></div></div>')
        else:
            subs = "".join(f'<p class="uwa-sub">{force_text(f, xp.usd_abs(f["impact"]) if f.get("impact") is not None else "")}</p>'
                           for f in it["forces"])
            rows.append(f'<div class="uwa-item"><span class="uwa-tag">{escape(it["label"])}</span>'
                        f'<div class="uwa-body"><p>{escape(release_lead(it))}</p>{subs}</div></div>')
    if not rows:
        rows.append(f'<p class="uwa-empty">Nothing scheduled in the {span} has measurably moved these holdings '
                    'or the forces they are exposed to.</p>')
    nxt = result.get("next")
    if nxt:
        what = f"{nxt['ticker']} earnings" if nxt["kind"] == "earnings" else nxt["label"]
        rows.append(f'<p class="uar-sub" style="margin-top:10px">Next after this window: {escape(what)}, '
                    f'{escape(_day(nxt["date"]))}.</p>')
    undated = result.get("undated") or []
    foot = ("No earnings date on record yet for " + ", ".join(undated[:12])
            + (f" and {len(undated) - 12} more" if len(undated) > 12 else "") + ". " if undated else "")
    foot += ("Every figure is a past measurement: how much, never which way. It is not a forecast. "
             "Earnings dates from Yahoo Finance; release dates from the Federal Reserve, BLS and FRED.")
    upsell = ""
    if not pro:
        n = int(result.get("beyond") or 0)
        lead = (f"{n} more scheduled {'event' if n == 1 else 'events'} in the next four weeks "
                f"{'has' if n == 1 else 'have'} moved these holdings or their forces before. " if n else "")
        upsell = (f'<p class="uwa-upsell">{escape(lead)}Investor Pro shows four weeks ahead and adds them to '
                  'your Sunday email. <a href="/upgrade-to-pro?utm_source=app&amp;utm_medium=week_ahead'
                  '&amp;utm_campaign=pro_trial" target="_self">Try it free for 7 days</a>.</p>')
    return ('<div class="uar uwa"><div class="uar-card"><div class="uar-body">'
            f'<div class="uar-sub">The {span} · {escape(_day(result["start"]))} to {escape(_day(result["end"]))}</div>'
            + "".join(rows) + upsell
            + f'<p class="uar-sub" style="margin-top:12px">{escape(foot)}</p></div></div></div>')


# ── the Sunday email ────────────────────────────────────────────────────────

def email_html(result: dict, amount: int = EMAIL_AMOUNT) -> str:
    """The week-ahead section of the weekly email, dollars on a stated amount."""
    from utils.exposure_email import H2_STYLE, NOTE_STYLE, TEXT_STYLE

    def usd(pct: float) -> str:
        return f"about ${abs(pct) / 100 * amount:,.0f} on ${amount:,}"
    rows = []
    for it in result["items"]:
        if it["kind"] == "earnings":
            text = escape(earnings_text(it))
        else:
            text = escape(release_lead(it)) + "".join(
                "<br>" + escape(force_text(f, usd(f["impact"]) if f.get("impact") is not None else ""))
                for f in it["forces"])
        rows.append(f'<p style="margin:0 0 12px;{TEXT_STYLE}"><b>{escape(_day(it["date"]))}</b> · {text}</p>')
    if not rows:
        rows.append(f'<p style="margin:0;{TEXT_STYLE}">Nothing scheduled in the next four weeks has measurably '
                    "moved these holdings or the forces they are exposed to.</p>")
    return (f'<h2 style="{H2_STYLE}">The weeks ahead</h2>' + "".join(rows)
            + f'<p style="margin:0;{NOTE_STYLE}">Past measurements: how much, never which way. '
            "It is not a forecast.</p>")


def email_teaser_html(result: dict, app_base: str) -> str:
    """For a free subscriber: how many scheduled events in the next 7 days touch the
    portfolio, with a link. The full list is Investor Pro's."""
    n = len(result["items"])
    if not n:
        return ""
    what = "event" if n == 1 else "events"
    from utils.exposure_email import TEXT_STYLE
    return (f'<p style="margin:14px 0 0;{TEXT_STYLE}">{n} scheduled {what} in the next 7 days '
            "have moved these holdings or the forces they are exposed to. "
            f'<a href="{escape(app_base)}/?utm_source=weekly_email&amp;utm_medium=email&amp;utm_campaign=week_ahead">'
            "See them on your report</a>. Investor Pro lists four weeks ahead here every Sunday: "
            f'<a href="{escape(app_base)}/upgrade-to-pro?utm_source=weekly_email&amp;utm_medium=email'
            '&amp;utm_campaign=pro_trial">try it free for 7 days</a>.</p>')


# ── the market's week, for the landing page ─────────────────────────────────

def market_week(tickers: Iterable[str], today: date, days: int = FREE_DAYS, top: int = 6, *,
                summary: Optional[dict] = None, calendar: Optional[Dict[str, List[dict]]] = None,
                reactions: Optional[Dict[str, Dict[str, dict]]] = None,
                earnings: Optional[Dict[str, dict]] = None, names: Optional[Dict[str, str]] = None) -> dict:
    """The coming days across the stock library: confirmed earnings dates of stocks
    whose earnings days measurably moved them (largest reaction first), and the
    measured release types. The landing's live example of the week ahead.

    Only dates the company confirmed: a landing headline is no place for an estimate."""
    from utils import catalysts as cat
    from utils import earnings_calendar as ecal
    from utils import event_calendar as ec
    end = today + timedelta(days=days - 1)
    tickers = [str(t).upper() for t in tickers]
    summary = cat.load_summary() if summary is None else summary
    calendar = ec.calendar(today) if calendar is None else calendar
    earnings = ecal.upcoming(tickers, today, ecal.all_rows(cached=False)) if earnings is None else earnings
    soon = {t: r for t, r in earnings.items() if r["date"] <= end.isoformat() and r.get("confirmed") is True}
    reactions = cat.load_reactions(list(soon))[0] if reactions is None else reactions
    names = names or {}
    rows = []
    for t, r in soon.items():
        e = (reactions.get(t) or {}).get(cat.EARNINGS)
        if e and e.get("catalyst"):
            rows.append({"ticker": t, "name": names.get(t, ""), "date": r["date"], "ratio": e["ratio"],
                         "lo": e["lo"], "hi": e["hi"]})
    rows.sort(key=lambda x: -x["ratio"])
    releases = []
    for k, info in release_types(summary).items():
        for d in scheduled(calendar, k, today, end):
            item = {"date": d, "kind": "release", "event": k, "label": cat.label(k), "market": info["market"],
                    "forces": [{"key": f.get("force"), "label": f.get("force"), "ratio": f.get("ratio")}
                               for f in info["forces"] if f.get("force") in FORCE_NAMES]}
            releases.append({"date": d, "label": cat.label(k), "lead": release_lead(item)})
    releases.sort(key=lambda x: x["date"])
    return {"start": today.isoformat(), "end": end.isoformat(), "reporting": len(rows),
            "earnings": rows[:top], "releases": releases}
