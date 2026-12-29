# utils/desk_email.py
# Unstructured Alpha — how the Investor Pro morning email looks (who gets it: utils/desk_alerts.py)
#
# Mail clients drop stylesheets, CSS variables and most layout, so everything here is
# inline literals and tables. The design-token tests leave this file out by name.

from __future__ import annotations

from datetime import date
from html import escape
from typing import List

from utils import action_plan as ap

_FONT = "font-family:Inter,Helvetica,Arial,sans-serif;"
_INK, _DIM = "color:#10151d;", "color:#55606f;"


def _rows(trades) -> str:
    return "".join(
        f'<tr><td style="padding:11px 0;border-top:1px solid #e3e7ec;{_FONT}{_INK}font-size:17px;font-weight:700;">Sell {ap.fmt_shares(n)} {escape(t)}</td>'
        f'<td align="right" style="padding:11px 0;border-top:1px solid #e3e7ec;{_FONT}{_DIM}font-size:15px;">about ${d:,.0f}</td></tr>' for t, n, d in trades)


def _bar(loss: float, limit: float) -> str:
    """The loss as a bar, with the part over the limit in red. Tables, because mail clients drop most CSS."""
    inside = max(4, min(96, round(100 * limit / loss)))
    cell = "height:14px;line-height:14px;font-size:1px;"
    return ('<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:18px 0 6px;"><tr>'
            f'<td width="{inside}%" bgcolor="#ffd200" style="{cell}border-radius:7px 0 0 7px;">&nbsp;</td>'
            f'<td width="{100 - inside}%" bgcolor="#ff3d14" style="{cell}border-radius:0 7px 7px 0;">&nbsp;</td></tr></table>'
            f'<p style="margin:0 0 20px;{_FONT}{_DIM}font-size:14px;">Yellow is your ${limit:,.0f} limit. Red is the ${loss - limit:,.0f} over it.</p>')


def _crash_block(a: dict) -> str:
    was = a.get("was")
    moved = ""
    if was and a["loss"] - was["loss"] >= 1:
        moved = f' It was ${was["loss"]:,.0f} on {escape(ap._nice(date.fromisoformat(was["day"])))}.'
    return (f'<p style="margin:0;{_FONT}{_DIM}font-size:15px;">What the {a["year"]} crash would take from today\'s holdings</p>'
            f'<p style="margin:4px 0 0;{_FONT}{_INK}font-size:46px;line-height:1.05;font-weight:800;letter-spacing:-2px;">&minus;${a["loss"]:,.0f}</p>'
            + _bar(a["loss"], a["limit"])
            + f'<p style="margin:0 0 16px;{_FONT}{_INK}font-size:16px;line-height:1.55;">{escape(a["why"].split(". ", 1)[-1])}{moved}</p>'
            f'<p style="margin:0 0 6px;{_FONT}{_INK}font-size:17px;font-weight:700;">'
            f'{"This trade brings" if len(a["trades"]) == 1 else "These trades bring"} it back to ${a["fixed"]:,.0f}</p>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:0 0 26px;border-bottom:1px solid #e3e7ec;">{_rows(a["trades"])}</table>')


def _rule_block(a: dict, already: float = 0) -> str:
    by = f" Do it by <b>{escape(ap._nice(date.fromisoformat(a['by'])))}</b>." if a["by"] else ""
    return (f'<p style="margin:0 0 4px;{_FONT}{_INK}font-size:18px;font-weight:700;">{escape(a["title"])}</p>'
            f'<p style="margin:0 0 8px;{_FONT}{_DIM}font-size:15px;line-height:1.55;">{escape(a["why"])}{by}</p>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:0 0 4px;border-bottom:1px solid #e3e7ec;">'
            f'{_rows([(a["ticker"], a["shares"], a["dollars"])])}</table>'
            f'<p style="margin:0 0 26px;{_FONT}{_DIM}font-size:14px;">After: {escape(a["after"])}.{f" That is in total: the crash trades above already sell {ap.fmt_shares(already)} of them." if already else ""}</p>')


def _tax_block(a: dict) -> str:
    row = (lambda left, right: f'<tr><td style="padding:11px 0;border-top:1px solid #e3e7ec;{_FONT}{_INK}font-size:17px;font-weight:700;">{left}</td>'
           f'<td align="right" style="padding:11px 0;border-top:1px solid #e3e7ec;{_FONT}{_DIM}font-size:15px;">{right}</td></tr>')
    rows = ""
    if a["kind"] == "taxswap":
        rows = _rows([(a["ticker"], a["shares"], a["dollars"])]) + row(
            f"Buy {escape(a['standin'])}" if a["standin"] else "Buy a fund on a different index", "same day, same money") + row(
            "Go back on or after", escape(ap._nice(date.fromisoformat(a["back_on"]))))
        rows = f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:0 0 4px;border-bottom:1px solid #e3e7ec;">{rows}</table>'
        rows += (f'<p style="margin:0;{_FONT}{_DIM}font-size:14px;line-height:1.55;">Only if nobody in your household bought {escape(a["ticker"])} in the last 30 days, '
                 "in any account, reinvested dividends included. Most of the saving is tax put off, not cancelled.</p>")
    return (f'<p style="margin:0 0 4px;{_FONT}{_INK}font-size:18px;font-weight:700;">{escape(a["title"])}</p>'
            f'<p style="margin:0 0 8px;{_FONT}{_DIM}font-size:15px;line-height:1.55;">{escape(a["why"])}</p>{rows}<div style="height:26px;line-height:26px;">&nbsp;</div>')


def build_email(actions: List[dict], plan: dict, app_base: str) -> dict:
    tax = [a for a in actions if a["kind"].startswith("tax")]
    actions = [a for a in actions if not a["kind"].startswith("tax")]
    crash = next((a for a in actions if a["kind"] == "crash"), None)
    sold = {t: n for t, n, _d in crash["trades"]} if crash else {}
    # A size limit the crash trades already bring back inside is not a second thing to do.
    rest = [a for a in actions if a is not crash and not (a["kind"] == "size" and a["shares"] <= sold.get(a["ticker"], 0))]
    a = (actions or tax)[0]
    if crash:
        subject = crash["title"] + (f", and {len(rest) + len(tax)} more" if rest or tax else "")
    elif not actions:
        subject = a["title"] + (f", and {len(tax) - 1} more" if len(tax) > 1 else "")
    elif len(actions) == 1:
        subject = f"{a['title']}: your rule says sell {ap.fmt_shares(a['shares'])}"
    else:
        subject = f"{len(actions)} of your limits were passed this morning"
    saved = plan.get("saved_on") or ""
    try:
        saved = ap._nice(date.fromisoformat(saved))
    except ValueError:
        saved = "earlier"
    head = "" if crash or not actions else f'<h2 style="margin:0 0 20px;{_FONT}{_INK}font-size:24px;letter-spacing:-.5px;">Your holdings passed {"a limit" if len(rest) == 1 else f"{len(rest)} limits"} you set</h2>'
    also = f'<p style="margin:0 0 14px;{_FONT}{_DIM}font-size:15px;">Also past {"a limit" if len(rest) == 1 else "limits"} you set</p>' if crash and rest else ""
    link = f"{escape(app_base)}/{"desk" if actions else "taxes"}?utm_source=desk_alert&amp;utm_medium=email&amp;utm_campaign=actions"
    html = ('<div style="background:#f3f5f8;padding:24px 12px;"><div style="max-width:560px;margin:0 auto;background:#ffffff;border-radius:16px;overflow:hidden;">'
            f'<div style="background:#05070c;padding:16px 28px;{_FONT}color:#ffffff;font-size:14px;font-weight:800;">UNSTRUCTURED <span style="color:#ffd200;">ALPHA</span></div>'
            '<div style="padding:28px 28px 24px;">' + head + (_crash_block(crash) if crash else "") + also + "".join(_rule_block(x, sold.get(x["ticker"], 0)) for x in rest)
            + (f'<p style="margin:0 0 14px;{_FONT}{_DIM}font-size:15px;">And for your taxes</p>' if tax and actions else "") + "".join(_tax_block(x) for x in tax)
            + f'<a href="{link}" style="display:block;text-align:center;background:#ffd200;color:#000000;text-decoration:none;{_FONT}font-size:17px;font-weight:800;padding:15px 20px;border-radius:12px;">{"See it in the crash test" if actions else "See it on the Taxes page"}</a>'
            f'<p style="margin:20px 0 0;{_FONT}{_DIM}font-size:13px;line-height:1.6;">Worked out from {"the limits you set" if actions else "what you paid and your tax rates"}, on holdings saved {escape(saved)} and the '
            f"last close. {'Selling can mean tax. ' if actions else ''}This is not a forecast or personal advice{', or tax advice' if tax else ''}, and nothing is traded for you. "
            "You hear from us only when there is something new to do. Turn this email off under the crash test.</p></div></div></div>")
    return {"subject": subject, "html": html}
