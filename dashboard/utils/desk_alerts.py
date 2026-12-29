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


# Rules measured against the whole account. With a price missing they are neither broken nor met.
SHARE_RULES = ("size", "earnings", "crash")


def plan_for(user_id: int, today: date) -> dict:
    """The account's saved holdings against its saved rules, or {} if it has neither."""
    from utils import desk_data as dd
    from utils import desk_store as ds
    from utils.portfolio_workspace import get_default_holdings
    rules, cash = ds.load_rules(user_id)
    # A holding saved without a share count stays in the list: dropping it would shrink the account.
    rows = get_default_holdings(user_id)
    if rules is None or not any(r.get("shares") for r in rows):
        return {}
    frames = dd.bars([r["ticker"] for r in rows], today)
    if not frames:
        return {}
    pos = dd.price_positions([{k: r.get(k) for k in ("ticker", "shares", "cost_basis")} for r in rows], frames)
    nexts, moves, _ = dd.earnings_context([p["ticker"] for p in pos], frames, today)
    plan = ap.build_plan(pos, rules, today, cash=cash, ohlc=frames, earnings=nexts, moves=moves)
    plan["saved_on"] = max(str(r.get("updated_at") or "")[:10] for r in rows)
    plan["priced"] = set(frames)
    plan["paused"] = SHARE_RULES if plan["partial"] else ()
    _crash(plan, pos, rules, cash, user_id, today)
    return plan


def _crash(plan: dict, pos: list, rules: ap.Rules, cash: float, user_id: int, today: date) -> None:
    """Record today's crash number and, over the reader's limit, add the repair as one action."""
    from utils import crash_test as ct
    from utils import desk_store as ds
    if rules.max_crash_loss <= 0 or plan["partial"]:        # part of the account is unknown: no number, no trades
        return
    ps = ct.stage_positions(pos, ct.history([p["ticker"] for p in pos]).get("paths") or {})
    n = ct.crash_number(ps)
    if not n:
        return
    ds.record_crash(user_id, today, n["loss"], sum(p["value"] for p in ps) + cash, n["key"])
    key = rules.crash if rules.crash in ct.YEAR else n["key"]
    loss = ct.worst(ps, key)["loss"]
    plan["priced"].add("ALL")
    # 2% of room, so a limit set right at today's number doesn't email on every wobble.
    if loss <= rules.max_crash_loss * 1.02:
        return
    fix = ct.orders(ps, key, rules.max_crash_loss, rules.crash_mode)
    plan["actions"].insert(0, {
        "key": "crash:ALL", "kind": "crash", "ticker": "", "optional": False, "by": None, "note": "", "shares": 0, "dollars": fix["sold"],
        "title": f"Your {ct.YEAR[key]} crash loss is ${loss:,.0f}, over your ${rules.max_crash_loss:,.0f} limit",
        "why": f"That is what today's holdings would have lost in the {ct.YEAR[key]} crash. "
               f"It covers {ct.cover_pct(ct.coverage(ps, key))} of their value.",
        "sells": [f"{ap.fmt_shares(o['shares'])} {o['t']}" for o in fix["orders"]], "after": f"the same crash costs ${fix['loss']:,.0f}"})


def build_email(actions: List[dict], plan: dict, app_base: str) -> dict:
    from utils.exposure_email import H2_STYLE, NOTE_STYLE, TEXT_STYLE
    a = actions[0]
    subject = (a["title"] if len(actions) == 1 and a["kind"] == "crash" else
               f"{a['title']}: your rule says sell {ap.fmt_shares(a['shares'])}" if len(actions) == 1
               else f"{len(actions)} actions from your rules this morning")
    rows = []
    for a in actions:
        by = f" Do it by <b>{escape(ap._nice(date.fromisoformat(a['by'])))}</b>." if a["by"] else ""
        rows.append(f'<p style="margin:0 0 14px;{TEXT_STYLE}"><b>{escape(a["title"])}</b><br>{escape(a["why"])}<br>'
                    f'Sell <b>{escape(", ".join(a["sells"]) if a.get("sells") else ap.fmt_shares(a["shares"]) + " " + a["ticker"])}</b> '
                    f'(about ${a["dollars"]:,.0f}). '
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
            ds.rearm(uid, [k for k in seen - set(now) if k.split(":")[1] in p.get("priced", ())
                           and k.split(":")[0] not in p.get("paused", ())])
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
