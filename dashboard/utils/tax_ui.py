# utils/tax_ui.py
# Unstructured Alpha — the Taxes page's HTML. Every figure comes from utils/tax_swaps.py.

from __future__ import annotations

from datetime import date
from html import escape
from typing import List, Mapping, Sequence

from utils import action_plan as ap
from utils import tax_swaps as tx
from utils.desk_ui import usd

TAX_CSS = """<style>
.stApp .udk .udk-h1{text-wrap:balance;}[data-testid="stElementContainer"]:has(>[data-testid="stHeading"]){margin-bottom:12px;}
.utx-hero{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:18px;margin:6px 0 16px;}
.utx-big{padding:26px 28px;border:1px solid var(--line);border-radius:20px;background:var(--card);box-shadow:inset 0 1px 0 rgba(255,255,255,.34),0 40px 80px -48px #000;}
.utx-big p{color:var(--ink2);font-size:var(--f3);line-height:1.5;}.utx-n{font-size:clamp(3.1rem,7.4vw,6rem);line-height:.95;font-weight:850;font-stretch:125%;letter-spacing:-.05em;margin:6px 0 10px;}
.utx-n.sub{font-size:clamp(2rem,4vw,3.1rem);color:var(--ok);}
.utx-clock{display:inline-block;margin-top:14px;padding:8px 14px;border-radius:999px;background:var(--accent);color:#fff;font-size:var(--f2);font-weight:700;}
html:not([data-ua-theme="light"]) .utx-clock{color:#05070c;}
.utx-flow{display:flex;align-items:stretch;gap:10px;flex-wrap:wrap;margin:10px 0 8px;}.utx-step{flex:1 1 150px;padding:12px 14px;border-radius:14px;background:var(--soft);}
.utx-step small{display:block;color:var(--ink3);font-size:var(--f1);}.utx-step b{font-size:var(--f4);font-weight:750;}
.utx-years{display:grid;grid-template-columns:repeat(11,minmax(0,1fr));gap:10px;align-items:end;height:210px;padding:18px 18px 0;}
.utx-yr{height:100%;display:flex;flex-direction:column;justify-content:flex-end;gap:6px;text-align:center;font-size:var(--f1);color:var(--ink3);}
.utx-pair{flex:1;display:flex;align-items:flex-end;justify-content:center;gap:3px;}.utx-pair i{width:42%;border-radius:5px 5px 0 0;min-height:2px;background:#8293a5;}.utx-pair i.a{background:#ffd200;}
html[data-ua-theme="light"] .utx-pair i.a{background:#d9a900;}
.utx-key{display:flex;flex-wrap:wrap;gap:4px 18px;padding:12px 18px 16px;font-size:var(--f2);color:var(--ink2);}.utx-key i{display:inline-block;width:11px;height:11px;border-radius:4px;background:#8293a5;margin-right:7px;vertical-align:-1px;}.utx-key i.a{background:#ffd200;}
.utx-prog{height:8px;border-radius:999px;background:var(--soft);overflow:hidden;margin:10px 0 6px;}.utx-prog i{display:block;height:100%;background:var(--accent);}
[class*="st-key-tax_card_"]{border-radius:20px!important;padding:18px 20px!important;background:rgba(255,255,255,.72);}
html:not([data-ua-theme="light"]) [class*="st-key-tax_card_"]{background:linear-gradient(160deg,rgba(255,255,255,.14),rgba(255,255,255,.045) 45%,rgba(255,255,255,.085));border-color:rgba(255,255,255,.12)!important;}
@media(max-width:820px){.utx-hero{grid-template-columns:1fr;}.utx-years{gap:4px;padding:14px 10px 0;}}
</style>"""


def nice(iso: str) -> str:
    d = date.fromisoformat(iso)
    return ap._nice(d) + (f", {d.year}" if d.year != date.today().year else "")


def hero_html(found: Sequence[Mapping], worth: float, taken: float, rules: ap.Rules, today: date) -> str:
    total = sum(o["loss"] for o in found)
    left = tx.sessions_left(today)
    clock = (f'<span class="utx-clock">{"Today is the last day" if left == 1 else f"{left} trading days left"} to use losses on {today.year} taxes</span>'
             if today.month == 12 else "")
    if found:
        n = len(found)
        a = (f'<p>Losses you could use today</p><div class="utx-n">{usd(total)}</div>'
             f'<p>In {n} {"holding" if n == 1 else "holdings"} at least 10% under what you paid.</p>{clock}')
    else:
        a = ('<p>Losses you could use today</p><div class="utx-n">$0</div>'
             f'<p>Nothing is 10% and {usd(tx.MIN_LOSS)} under what you paid. That can change on any bad week.</p>{clock}')
    over = max(0.0, taken + total - rules.tax_gains - tx.ORDINARY_CAP)
    carry = f' About {usd(min(over, total))} would carry to later years.' if over >= 1 and found else ""
    b = (f'<p>Worth about</p><div class="utx-n sub">{usd(worth)}</div><p>less federal tax for {today.year}, at your rates.{carry}</p>'
         + (f'<p style="margin-top:12px">Taken so far this year: <b>{usd(taken)}</b>.</p>' if taken else ""))
    return f'<div class="udk"><div class="utx-hero"><div class="utx-big">{a}</div><div class="utx-big">{b}</div></div></div>'


def swap_html(o: Mapping, worth: float, fund_price: float = 0.0) -> str:
    use = f"worth about {usd(worth)} this year" if worth >= 1 else "carries to later years"
    buy = (f'<div class="utx-step"><small>2. Buy the same day</small><b>{escape(o["standin"])}</b>'
           f'<small>{"about " + ap.fmt_shares(max(1, round(o["value"] / fund_price))) + " shares, " if fund_price else ""}{usd(o["value"])}</small></div>' if o["standin"] else
           '<div class="utx-step"><small>2. Buy the same day</small><b>A different index</b><small>Your pick: which funds count as the same has no bright line</small></div>')
    return (f'<div class="udk"><div class="udk-act-top"><span class="udk-title">{escape(o["ticker"])}{" · " + escape(o["name"]) if o["name"] and o["name"] != o["ticker"] else ""}</span>'
            f'<span class="udk-by">Down <b>{o["down_pct"]:.0f}%</b> from what you paid</span></div>'
            f'<div class="udk-order">{usd(o["loss"])} loss <small>{use}</small></div>'
            f'<div class="utx-flow"><div class="utx-step"><small>1. Sell</small><b>{ap.fmt_shares(o["shares"])} {escape(o["ticker"])}</b><small>about {usd(o["value"])}</small></div>{buy}'
            f'<div class="utx-step"><small>3. Go back on or after</small><b>{escape(nice(o["back_on"]))}</b><small>buying {escape(o["ticker"])} sooner cancels the loss</small></div></div></div>')


def away_html(s: Mapping, today: date) -> str:
    sold, back = date.fromisoformat(s["sold_on"]), date.fromisoformat(s["back_on"])
    left = (back - today).days
    pct = max(3, min(100, round(100 * (today - sold).days / max(1, (back - sold).days))))
    say = f'{left} {"day" if left == 1 else "days"} until you can go back' if left > 0 else "You can go back now"
    return (f'<div class="udk"><div class="udk-act-top"><span class="udk-title">{escape(s["ticker"])}, held as {escape(s["standin"])}</span>'
            f'<span class="udk-by">{usd(s["loss"])} loss taken {escape(nice(s["sold_on"]))}</span></div>'
            f'<div class="udk-order">{say}</div><div class="utx-prog"><i style="width:{pct}%"></i></div>'
            f'<div class="udk-why">{"Until then, don" + chr(39) + "t buy " + escape(s["ticker"]) + " in any account, including an IRA, a spouse" + chr(39) + "s or a dividend plan. Clear date: " + escape(nice(s["back_on"])) + "." if left > 0 else "Sell " + ap.fmt_shares(s["standin_shares"]) + " " + escape(s["standin"]) + " and buy " + escape(s["ticker"]) + ", or stay in the fund."}</div></div>')


def study_html() -> str:
    s = tx.study()
    n, h = s["new"], s["held_3y"]
    top = max(a for a, _ in s["by_year"].values())
    bars = "".join(f'<div class="utx-yr" title="{y}: {usd(a)} all year, {usd(d)} in December"><div class="utx-pair"><i class="a" style="height:{100 * a / top:.0f}%"></i>'
                   f'<i style="height:{100 * d / top:.0f}%"></i></div>{y[2:] if len(y) == 4 else y}</div>' for y, (a, d) in s["by_year"].items())
    rows = "; ".join(f"{y}: {usd(a)} against {usd(d)}" for y, (a, d) in s["by_year"].items())
    return (f'<div class="udk"><div class="udk-sheet"><h3>All year caught {n["all_year"] / n["december"]:.1f} times what December did</h3>'
            f'<div class="utx-years" role="img" aria-label="Net losses per $100,000, all year against December. {escape(rows)}">{bars}</div>'
            f'<div class="utx-key"><span><i class="a"></i>Checked every week: {usd(n["all_year"])} a year</span><span><i></i>Checked once, in December: {usd(n["december"])}</span></div>'
            f'<div class="udk-foot"><span>Net losses per $100,000, in {s["portfolios_per_year"]} made-up 10-stock accounts a year at real prices, 2016 to 2026. Ahead in {n["ahead"]} of {n["years"]} years. '
            f'The accounts ended {abs(n["value_vs_hold_pct"]):.1f}% behind simply holding on average; one in ten ended {abs(n["worst_tenth_pct"]):.1f}% or more behind, one in ten {n["best_tenth_pct"]:.1f}% or more ahead. '
            f'Bought three years earlier, there was less to take: {usd(h["all_year"])} against {usd(h["december"])}. '
            "Today's S&amp;P 500 members only, so companies that failed are missing. The past, not a promise.</span></div></div></div>")


FINE = ('<div class="udk"><div class="udk-fine">'
        "<b>Before you sell.</b> If you or your spouse bought the same stock in any account in the last 30 days, or buy it in the next 30, the loss is disallowed. That includes an IRA and "
        "reinvested dividends, so pause those. Most of the saving is a delay: the shares you buy back have a lower cost, so a later sale owes more tax. Losses first cancel gains, then up to "
        "$3,000 a year of other income ($1,500 if married filing separately), and the rest carries forward. This uses your average cost; your broker may show individual lots with bigger losses. "
        "State tax and the 3.8% investment income tax are not counted. Only a taxable account qualifies. Sources: IRS Topic 409 and Publication 550. This is arithmetic, not tax advice; "
        "check with a tax professional.</div></div>")


def locked_html(rest: List[Mapping]) -> str:
    n, d = len(rest), sum(o["loss"] for o in rest)
    return (f'<div class="udk"><div class="udk-lock"><p><b>{n} more {"swap" if n == 1 else "swaps"}, {usd(d)} of losses</b></p>'
            "<p>Pro shows every one, watches all year, emails you when a new loss is worth taking, and tells you the day you can buy back.</p></div></div>")
