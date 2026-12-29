# utils/desk_alerts.py
# Unstructured Alpha — Investor Pro: the morning email, when a rule needs a decision
#
# One email a trading day at most, only when an action appears that was not
# there before. No action, no email. The same action is never sent twice while
# it stands; once it resolves, the rule breaking again is news again.

from __future__ import annotations

from datetime import date
from html import escape
from typing import Callable, Dict, List

from utils import action_plan as ap


def plan_for(user_id: int, today: date) -> dict:
    """The account's saved holdings against its saved rules, or {} if it has neither."""
    from utils import desk_data as dd
    from utils import desk_store as ds
    from utils.portfolio_workspace import get_default_holdings
    rules, cash = ds.load_rules(user_id)
    rows = [r for r in get_default_holdings(user_id) if r.get("shares")]
    if rules is None or not rows:
        return {}
    frames = dd.bars([r["ticker"] for r in rows], today)
    if not frames:
        return {}
    pos = dd.price_positions([{k: r.get(k) for k in ("ticker", "shares", "cost_basis")} for r in rows], frames)
    nexts, moves, _ = dd.earnings_context([p["ticker"] for p in pos], frames, today)
    plan = ap.build_plan(pos, rules, today, cash=cash, ohlc=frames, earnings=nexts, moves=moves)
    plan["saved_on"] = max(str(r.get("updated_at") or "")[:10] for r in rows)
    plan["priced"] = set(frames)
    return plan


def build_email(actions: List[dict], plan: dict, app_base: str) -> dict:
    from utils.exposure_email import H2_STYLE, NOTE_STYLE, TEXT_STYLE
    a = actions[0]
    subject = (f"{a['title']}: your rule says sell {ap.fmt_shares(a['shares'])}" if len(actions) == 1
               else f"{len(actions)} actions from your rules this morning")
    rows = []
    for a in actions:
        by = f" Do it by <b>{escape(ap._nice(date.fromisoformat(a['by'])))}</b>." if a["by"] else ""
        rows.append(f'<p style="margin:0 0 14px;{TEXT_STYLE}"><b>{escape(a["title"])}</b><br>{escape(a["why"])}<br>'
                    f'Sell <b>{ap.fmt_shares(a["shares"])} {escape(a["ticker"])}</b> (about ${a["dollars"]:,.0f}). '
                    f'After: {escape(a["after"])}.{by}</p>')
    html = ('<div style="max-width:600px;margin:0 auto;padding:24px;font-family:Inter,Helvetica,Arial,sans-serif;">'
            f'<h2 style="{H2_STYLE}">Your rules need a decision</h2>' + "".join(rows)
            + f'<p style="margin:16px 0 0;{TEXT_STYLE}"><a href="{escape(app_base)}/desk?utm_source=desk_alert'
            '&amp;utm_medium=email&amp;utm_campaign=actions">Open your desk</a></p>'
            f'<p style="margin:16px 0 0;{NOTE_STYLE}">Worked out from the limits you set, on holdings saved '
            f'{escape(plan.get("saved_on") or "earlier")} and the last close. It is not a forecast or personal advice, and '
            "nothing is traded for you. Turn this email off on the desk.</p></div>")
    return {"subject": subject, "html": html}


def run(send: Callable[[str, dict, str], bool], today: date, app_base: str,
        plan: Callable[[int, date], dict] = plan_for) -> Dict[str, int]:
    from utils import desk_store as ds
    stats = {"people": 0, "sent": 0, "failed": 0, "nothing": 0}
    if not ap.is_trading_day(today):
        return stats
    for uid, email in ds.alert_people():
        stats["people"] += 1
        try:
            p = plan(uid, today)
            if not p:
                stats["nothing"] += 1
                continue
            now = {a["key"]: a for a in p["actions"] if not a["optional"]}
            seen = ds.sent_keys(uid)
            # Only a ticker priced today can be said to have resolved.
            ds.rearm(uid, [k for k in seen - set(now) if k.split(":")[1] in p.get("priced", ())])
            hidden = ds.hidden_keys(uid, today)
            new = [a for k, a in now.items() if k not in seen and k not in hidden]
            if not new:
                stats["nothing"] += 1
                continue
            if send(email, build_email(new, p, app_base), f"desk-{uid}-{today.isoformat()}"):
                ds.record_sent(uid, [a["key"] for a in new])
                stats["sent"] += 1
            else:
                stats["failed"] += 1
        except Exception as exc:
            print(f"[desk-alerts] one account skipped: {type(exc).__name__}", flush=True)
            stats["failed"] += 1
    return stats
