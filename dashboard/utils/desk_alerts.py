# utils/desk_alerts.py
# Unstructured Alpha — Investor Pro: the morning email, when a rule needs a decision
#
# One email a trading day at most, only when an action appears that was not
# there before. No action, no email. The same action is never sent twice while
# it stands; once it resolves, the rule breaking again is news again.

from __future__ import annotations

from datetime import date
from typing import Callable, Dict, List

from utils import action_plan as ap
from utils.desk_email import build_email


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
    _tax(plan, pos, rules, user_id, today)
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
    before = ds.last_crash(user_id, today)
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
        "year": ct.YEAR[key], "loss": loss, "limit": rules.max_crash_loss, "fixed": fix["loss"],
        # Only against the same crash: another one's number is a different question.
        "was": {"loss": before["loss"], "day": before["day"]} if before and before.get("crash") == key and key == n["key"] else None,
        "sells": [f"{ap.fmt_shares(o['shares'])} {o['t']}" for o in fix["orders"]],
        "trades": [(o["t"], o["shares"], o["dollars"]) for o in fix["orders"]], "after": f"the same crash costs ${fix['loss']:,.0f}"})


def _tax(plan: dict, pos: list, rules: ap.Rules, user_id: int, today: date) -> None:
    """New losses worth taking, and stocks that can be bought back (utils/tax_swaps.py)."""
    from utils import desk_store as ds
    from utils import tax_swaps as tx
    from utils.sector_pages import sector_by_ticker
    if not rules.taxable:
        return
    swaps = ds.swaps(user_id)
    base = {"optional": False, "note": "", "after": "", "shares": 0, "dollars": 0}
    for s in tx.due(swaps, today):
        plan["actions"].append({**base, "key": f"taxback:{s['ticker']}:{s['id']}", "kind": "taxback", "ticker": s["ticker"], "by": None,
                                "title": f"You can buy {s['ticker']} back now", "standin": s["standin"],
                                "why": f"The wait on the ${s['loss']:,.0f} loss you took is over. Sell {s['standin']} and go back, or stay where you are."})
    found, taken = tx.find(pos, sector_by_ticker(), today, swaps), max(0.0, tx.year_total(swaps, today.year))
    for o in found:
        w = tx.worth(o["loss"], taken, rules)
        plan["actions"].append({**base, "key": f"taxswap:{o['ticker']}", "kind": "taxswap", "ticker": o["ticker"], "by": None, "shares": o["shares"], "dollars": o["value"],
                                "title": f"{o['ticker']} has a ${o['loss']:,.0f} loss you can use", "standin": o["standin"], "back_on": o["back_on"],
                                "why": f"It is {o['down_pct']:.0f}% under what you paid. "
                                       + (f"Taken now, it cuts this year's federal tax by about ${w:,.0f} at your rates." if w >= 1 else "Taken now, it carries forward to later years' taxes.")})
    # A stock hovering at the line would email every week. It is news again only once it has come most of the way back.
    near = {p["ticker"] for p in pos if p.get("price") and p.get("cost_basis") and p["price"] < (1 - tx.UNDER_COST / 2) * p["cost_basis"]}
    plan["hold"] = {f"taxswap:{t}" for t in near}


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
                           and k.split(":")[0] not in p.get("paused", ()) and k not in p.get("hold", ())])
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
