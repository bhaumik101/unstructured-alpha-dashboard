# utils/desk_ui.py
# Unstructured Alpha — the Action Desk's HTML. All numbers come from utils/action_plan.py.

from __future__ import annotations

from datetime import date
from html import escape
from typing import List, Optional

from utils import action_plan as ap

TAG = {"size": "Too big", "earnings": "Earnings", "exit": "Exit line", "twin": "Duplicate", "tax": "Tax loss"}

DESK_CSS = """<style>
.udk{--ok:#0b7d6d;--warn:#b4472d;--ink:#152033;--ink2:#3d4a5f;--ink3:#526176;--line:#dce3ec;--card:#fff;--soft:#eef2f7;--accent:#0b6f64;
  --f1:.75rem;--f2:.82rem;--f3:.94rem;--f4:1.12rem;--f5:1.55rem;font-family:Inter,system-ui,sans-serif;font-variant-numeric:tabular-nums;color:var(--ink);}
.stApp .udk :is(div,p,span,b,small,li,h3,td,th){font-family:inherit!important;}
html:not([data-ua-theme="light"]) .udk{--ok:#6ce5d2;--warn:#f0957d;--ink:#f3f6fa;--ink2:#c3cddb;--ink3:#a8b5c7;--line:#263448;--card:#101824;--soft:#162131;--accent:#6ce5d2;}
.udk p{margin:0;max-width:none!important;}
.udk-kpis{margin:0 0 10px;display:grid;grid-template-columns:repeat(4,1fr);border:1px solid var(--line);border-radius:14px;background:var(--card);overflow:hidden;}
.udk-kpi{padding:14px 18px;border-left:1px solid var(--line);}.udk-kpi:first-child{border-left:0;}
.udk-kpi span{display:block;font-size:var(--f2);color:var(--ink3);}.udk-kpi b{display:block;font-size:var(--f5);font-weight:700;letter-spacing:-.02em;line-height:1.25;}
.udk-kpi.is-hot b{color:var(--warn);}
.udk-note{padding:10px 14px;border-radius:12px;background:var(--soft);font-size:var(--f2);color:var(--ink2);margin:4px 0 14px;}
.udk-act{padding:2px 2px 14px;}
[class*="st-key-desk_act_"]{background:#fff;border:1px solid #dce3ec!important;border-radius:14px!important;padding:18px 20px!important;box-shadow:0 10px 30px -24px rgba(13,34,59,.45);}
html:not([data-ua-theme="light"]) [class*="st-key-desk_act_"]{background:#101824;border-color:#263448!important;}
.udk-act-top{display:flex;gap:10px;align-items:center;margin-bottom:6px;flex-wrap:wrap;}
.udk-tag{font-size:var(--f1);font-weight:700;padding:3px 10px;border-radius:999px;background:var(--soft);color:var(--ink2);}
.udk-tag.t-size,.udk-tag.t-exit,.udk-tag.t-earnings{background:color-mix(in srgb,var(--warn) 13%,transparent);color:var(--warn);}
.udk-by{font-size:var(--f2);color:var(--ink3);margin-left:auto;}.udk-by b{color:var(--ink);}
.udk-order{font-size:var(--f5);font-weight:720;letter-spacing:-.02em;line-height:1.2;margin:0 0 4px;}
.udk-order small{font-size:var(--f3);font-weight:500;color:var(--ink3);letter-spacing:0;}
.udk-title{font-size:var(--f3);font-weight:650;color:var(--ink);}
.udk-why{font-size:var(--f3);color:var(--ink2);line-height:1.55;}
.udk-after{display:flex;gap:8px;font-size:var(--f2);margin-top:10px;color:var(--ink2);flex-wrap:wrap;}
.udk-after{gap:4px 18px;}.udk-after b{color:var(--ink);font-weight:650;}.udk-after b.ok{color:var(--ok);}
.udk-also{font-size:var(--f2);color:var(--ink2);line-height:1.5;margin-top:10px;padding:9px 12px;border-radius:10px;background:var(--soft);}.udk-also b{color:var(--ink);}
.udk-fine{font-size:var(--f2);color:var(--ink3);line-height:1.5;margin-top:8px;}
.udk-sheet{margin:0 0 12px;border:1px solid var(--line);border-radius:14px;background:var(--card);overflow:hidden;}
.udk-sheet h3{margin:0;padding:14px 18px;font-size:var(--f4);font-weight:680;border-bottom:1px solid var(--line);}
.udk-row{display:grid;grid-template-columns:1fr auto;gap:2px 12px;padding:11px 18px;border-bottom:1px solid var(--line);}
.udk-row b{font-weight:680;}.udk-row span{font-size:var(--f2);color:var(--ink3);}.udk-row .r{text-align:right;}
.udk-foot{padding:12px 18px;font-size:var(--f2);color:var(--ink2);display:flex;justify-content:space-between;gap:12px;}
.udk-ok{list-style:none;margin:0!important;padding:0!important;font-size:var(--f2);color:var(--ink2);}
.udk-ok li{padding:5px 0 5px 24px!important;position:relative;margin:0!important;}
.udk-ok li:before{content:"";position:absolute;left:4px;top:.72em;width:9px;height:5px;border-left:2px solid var(--ok);border-bottom:2px solid var(--ok);transform:rotate(-45deg);}
.udk-ok li.no:before{border:0;width:8px;height:2px;top:1em;background:var(--ink3);transform:none;}
.udk-lock{margin-bottom:12px;border:1px dashed var(--line);border-radius:14px;padding:18px;background:var(--soft);}
.udk-lock p{font-size:var(--f3);color:var(--ink2);line-height:1.55;}.udk-lock b{color:var(--ink);}
.udk-scroll{margin-bottom:14px;overflow-x:auto;border:1px solid var(--line);border-radius:14px;background:var(--card);}
.udk-tab{width:100%;border-collapse:collapse;font-size:var(--f2);}
.udk-tab th{text-align:right;padding:10px 14px;color:var(--ink3);font-weight:600;border-bottom:1px solid var(--line);white-space:nowrap;}
.udk-tab td{text-align:right;padding:11px 14px;border-bottom:1px solid var(--line);white-space:nowrap;}
.udk-tab th:first-child,.udk-tab td:first-child{text-align:left;}.udk-tab tr:last-child td{border-bottom:0;}
.udk-tab td small{display:block;color:var(--ink3);max-width:190px;overflow:hidden;text-overflow:ellipsis;}
.udk-tab .up{color:var(--ok);}.udk-tab .dn{color:var(--warn);}
.udk-size{margin-bottom:12px;border:1px solid var(--line);border-radius:14px;background:var(--card);padding:18px;}
.udk-size p{font-size:var(--f3);color:var(--ink2);line-height:1.6;}
@media(max-width:760px){.udk-kpis{margin:0 0 10px;grid-template-columns:1fr 1fr;}.udk-kpi:nth-child(3){border-left:0;}.udk-kpi:nth-child(n+3){border-top:1px solid var(--line);}
  .udk-kpi b{font-size:var(--f4);}.udk-by{margin-left:0;width:100%;}}
</style>"""


def usd(v: float) -> str:
    return f"{'−' if v < 0 else ''}${abs(v):,.0f}"


def kpis_html(plan: dict, today: date) -> str:
    todo = plan["orders"]
    by = min((a["by"] for a in plan["actions"] if a["by"]), default=None)
    if by:
        n = (date.fromisoformat(by) - today).days
        when = "Today" if n <= 0 else "Tomorrow" if n == 1 else ap._nice(date.fromisoformat(by))
    else:
        when = "None"
    cells = [("Account value", usd(plan["total"]), ""), ("Orders your rules ask for", str(len(todo)), "is-hot" if todo else ""),
             ("To sell", usd(sum(o["dollars"] for o in plan["orders"])), ""), ("Next deadline", when, "")]
    return ('<div class="udk"><div class="udk-kpis">'
            + "".join(f'<div class="udk-kpi {c}"><span>{escape(l)}</span><b>{escape(v)}</b></div>' for l, v, c in cells)
            + "</div></div>")


def action_html(a: dict) -> str:
    by = f'<span class="udk-by">Do by <b>{escape(ap._nice(date.fromisoformat(a["by"])))}</b></span>' if a["by"] else ""
    tax = ""
    if a["realised"] is not None and a["kind"] != "tax":
        tax = f'<span>{"Gain" if a["realised"] >= 0 else "Loss"} realised: <b>{escape(usd(abs(a["realised"])))}</b></span>'
    also = "".join(f'<div class="udk-also"><b>{escape(x["title"])}.</b> {escape(x["why"])}</div>' for x in a.get("also", ()))
    notes = list(dict.fromkeys(x["note"] for x in [a, *a.get("also", ())] if x["note"]))
    note = "".join(f'<div class="udk-fine">{escape(n)}</div>' for n in notes)
    return (f'<div class="udk udk-act"><div class="udk-act-top"><span class="udk-tag t-{a["kind"]}">{TAG[a["kind"]]}</span>'
            f'<span class="udk-title">{escape(a["title"])}</span>{by}</div>'
            f'<div class="udk-order">Sell {ap.fmt_shares(a["shares"])} {escape(a["ticker"])} '
            f'<small>of {ap.fmt_shares(a["held"])}, about {usd(a["dollars"])}</small></div>'
            f'<div class="udk-why">{escape(a["why"])}</div>{also}'
            f'<div class="udk-after"><span>After: <b class="ok">{escape(a["after"])}</b></span>{tax}</div>{note}</div>')


def sheet_html(orders: List[dict], cash: float) -> str:
    if not orders:
        return ('<div class="udk"><div class="udk-sheet"><h3>Order sheet</h3>'
                '<div class="udk-foot">Nothing to sell. Every rule you set is met.</div></div></div>')
    rows = "".join(f'<div class="udk-row"><b>Sell {ap.fmt_shares(o["shares"])} {escape(o["ticker"])}</b>'
                   f'<b class="r">{usd(o["dollars"])}</b><span>{escape("; ".join(o["rules"]))}</span>'
                   f'<span class="r">last ${o["price"]:,.2f}</span></div>' for o in orders)
    got = sum(o["dollars"] for o in orders)
    return (f'<div class="udk"><div class="udk-sheet"><h3>Order sheet</h3>{rows}'
            f'<div class="udk-foot"><span>Cash after</span><b>{usd(cash + got)}</b></div></div></div>')


def checks_html(plan: dict) -> str:
    li = "".join(f"<li>{escape(c)}</li>" for c in plan["clear"])
    li += "".join(f'<li class="no">{escape(s["ticker"])}: {escape(s["why"])}</li>' for s in plan["skipped"])
    return f'<div class="udk"><ul class="udk-ok">{li}</ul></div>' if li else ""


def locked_html(actions: List[dict]) -> str:
    n = len(actions)
    kinds = sorted({TAG[a["kind"]].lower() for a in actions})
    d = sum(a["dollars"] for a in actions)
    return (f'<div class="udk"><div class="udk-lock"><p><b>{n} more {"action" if n == 1 else "actions"} on this account</b> '
            f'({escape(", ".join(kinds))}), about {usd(d)} of stock.</p>'
            '<p>Investor Pro shows every action, emails you the morning one appears, and syncs your broker.</p></div></div>')


def table_html(positions: List[dict]) -> str:
    rows = []
    lines = any(p["exit_line"] for p in positions)          # the column only exists with the rule on
    for p in positions:
        g = (p["price"] / p["cost_basis"] - 1) * 100 if p["cost_basis"] else None
        gain = f'<td class="{"up" if g >= 0 else "dn"}">{g:+.1f}%</td>' if g is not None else "<td>—</td>"
        e = p.get("earnings")
        rep = ap._nice(date.fromisoformat(e["date"])) + ("" if e.get("confirmed") else " (est.)") if e else "—"
        rows.append(f'<tr><td><b>{escape(p["ticker"])}</b><small>{escape(p["name"])}</small></td><td>{ap.fmt_shares(p["shares"])}</td>'
                    f'<td>${p["price"]:,.2f}</td><td>{usd(p["value"])}</td><td>{p["weight"]:.1f}%</td>{gain}'
                    + (f'<td>{"$" + format(p["exit_line"], ",.2f") if p["exit_line"] else "—"}</td>' if lines else "")
                    + f'<td>{escape(rep)}</td></tr>')
    return ('<div class="udk"><div class="udk-scroll"><table class="udk-tab"><thead><tr><th>Holding</th><th>Shares</th><th>Last close</th>'
            '<th>Value</th><th>Weight</th><th>Gain</th>' + ("<th>Exit line</th>" if lines else "")
            + '<th>Next report</th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table></div></div>")


def size_html(ticker: str, s: dict, warn: Optional[str] = None) -> str:
    if not s["ok"]:
        return f'<div class="udk"><div class="udk-size"><p>{escape(s["why"])}</p></div></div>'
    if s["shares"] <= 0:
        return (f'<div class="udk"><div class="udk-size"><div class="udk-order">No room for {escape(ticker)}</div>'
                f'<p>{escape(s["reason"])} leaves nothing to buy.</p></div></div>')
    t = " · ".join(f"{k}R ${p:,.2f}" for k, p in s["targets"])
    w = f'<div class="udk-fine">{escape(warn)}</div>' if warn else ""
    return (f'<div class="udk"><div class="udk-size"><div class="udk-order">At most {s["shares"]:,} {escape(ticker)} '
            f'<small>costs {usd(s["cost"])}</small></div><p>If the stop is hit you lose about <b>{usd(s["loss_at_stop"])}</b>. '
            f'The position would be {s["weight"]:.1f}% of your account.</p>'
            f'<div class="udk-fine">The limit that decided it: {escape(s["reason"])}. Prices that pay back 1, 2 and 3 times the risk: {t}. '
            f'A stop can fill below its price when a stock gaps.</div>{w}</div></div>')
