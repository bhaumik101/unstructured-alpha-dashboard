# utils/desk_store.py
# Unstructured Alpha — what the Action Desk remembers for an account
#
# Rules, what was done or skipped, and the Pro morning-email opt-in. Every read
# answers with a default when the database is unreachable, so the desk itself
# keeps working; every write says whether it worked.

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Iterable, Optional, Set, Tuple

from sqlalchemy import and_, delete, select

from utils import db
from utils.action_plan import Rules, rules_from_dict, rules_to_dict

SKIP_DAYS = 7
DONE_DAYS = 3          # long enough for a fill and a sync; if it is still over the line, say so again


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_rules(user_id: int) -> Tuple[Optional[Rules], float]:
    """(rules, cash). None when this account has never set any."""
    t = db.trading_rules
    try:
        with db.engine.connect() as conn:
            row = conn.execute(select(t.c.rules_json, t.c.cash).where(t.c.user_id == int(user_id))).first()
        return (rules_from_dict(json.loads(row[0])), float(row[1] or 0)) if row else (None, 0.0)
    except Exception:
        return None, 0.0


def save_rules(user_id: int, rules: Rules, cash: float) -> bool:
    v = {"rules_json": json.dumps(rules_to_dict(rules)), "cash": max(0.0, float(cash or 0)), "updated_at": _now()}
    try:
        with db.engine.begin() as conn:
            conn.execute(db.upsert_stmt(db.trading_rules, ["user_id"]).values(user_id=int(user_id), **v)
                         .on_conflict_do_update(index_elements=["user_id"], set_=v))
        return True
    except Exception:
        return False


def record_crash(user_id: int, day: date, loss: float, total: float, crash: str) -> None:
    v = {"loss": round(float(loss), 2), "total": round(float(total), 2), "crash": crash}
    try:
        with db.engine.begin() as conn:
            conn.execute(db.upsert_stmt(db.crash_numbers, ["user_id", "day"])
                         .values(user_id=int(user_id), day=day.isoformat(), **v)
                         .on_conflict_do_update(index_elements=["user_id", "day"], set_=v))
    except Exception:
        pass


def last_crash(user_id: int, before: date) -> Optional[dict]:
    """The most recent crash number from an earlier day."""
    t = db.crash_numbers
    try:
        with db.engine.connect() as conn:
            r = conn.execute(select(t.c.day, t.c.loss, t.c.total, t.c.crash).where(
                t.c.user_id == int(user_id), t.c.day < before.isoformat()).order_by(t.c.day.desc()).limit(1)).first()
        return dict(r._mapping) if r else None
    except Exception:
        return None


def hidden_keys(user_id: int, today: date) -> Set[str]:
    t = db.desk_action_states
    try:
        with db.engine.connect() as conn:
            return {r[0] for r in conn.execute(select(t.c.action_key).where(
                t.c.user_id == int(user_id), t.c.until >= today.isoformat()))}
    except Exception:
        return set()


def mark(user_id: int, key: str, state: str, today: date) -> bool:
    days = DONE_DAYS if state == "done" else SKIP_DAYS
    v = {"state": state, "until": (today + timedelta(days=days - 1)).isoformat(), "updated_at": _now()}
    try:
        with db.engine.begin() as conn:
            conn.execute(db.upsert_stmt(db.desk_action_states, ["user_id", "action_key"])
                         .values(user_id=int(user_id), action_key=key[:64], **v)
                         .on_conflict_do_update(index_elements=["user_id", "action_key"], set_=v))
        return True
    except Exception:
        return False


def get_alerts(user_id: int) -> bool:
    t = db.desk_alert_optin
    try:
        with db.engine.connect() as conn:
            return conn.execute(select(t.c.user_id).where(t.c.user_id == int(user_id))).first() is not None
    except Exception:
        return False


def set_alerts(user_id: int, on: bool) -> bool:
    t = db.desk_alert_optin
    try:
        with db.engine.begin() as conn:
            conn.execute(delete(t).where(t.c.user_id == int(user_id)))
            if on:
                conn.execute(t.insert().values(user_id=int(user_id), created_at=_now()))
        return True
    except Exception:
        return False


def alert_people() -> list:
    """Opted-in, verified Investor Pro accounts."""
    u, o = db.users, db.desk_alert_optin
    with db.engine.connect() as conn:
        return [(int(r[0]), r[1]) for r in conn.execute(select(u.c.id, u.c.email).join(o, o.c.user_id == u.c.id).where(
            u.c.email_verified.is_(True), u.c.subscription_tier.in_(("pro", "advisor"))))]


def sent_keys(user_id: int) -> Set[str]:
    t = db.desk_alerts_sent
    with db.engine.connect() as conn:
        return {r[0] for r in conn.execute(select(t.c.action_key).where(t.c.user_id == int(user_id)))}


def record_sent(user_id: int, keys: Iterable[str]) -> None:
    with db.engine.begin() as conn:
        for k in keys:
            conn.execute(db.desk_alerts_sent.insert().values(user_id=int(user_id), action_key=k[:64], sent_at=_now()))


def rearm(user_id: int, keys: Iterable[str]) -> None:
    """Forget actions that resolved, so the same rule breaking again is news again."""
    keys = list(keys)
    if not keys:
        return
    t = db.desk_alerts_sent
    with db.engine.begin() as conn:
        conn.execute(delete(t).where(and_(t.c.user_id == int(user_id), t.c.action_key.in_(keys))))


# ── tax swaps (utils/tax_swaps.py) ──────────────────────────────────────────

def swaps(user_id: int) -> list:
    t = db.tax_swaps
    try:
        with db.engine.connect() as conn:
            return [dict(r._mapping) for r in conn.execute(select(t).where(t.c.user_id == int(user_id)).order_by(t.c.sold_on.desc(), t.c.id.desc()))]
    except Exception:
        return []


def add_swap(user_id: int, o: dict, fund_price: float, today: date) -> bool:
    try:
        with db.engine.begin() as conn:
            conn.execute(db.tax_swaps.insert().values(
                user_id=int(user_id), ticker=o["ticker"], shares=float(o["shares"]), sold_on=today.isoformat(), price=float(o["price"]), loss=round(float(o["loss"]), 2),
                standin=o["standin"], standin_shares=float(o["value"]) / fund_price, standin_price=float(fund_price), back_on=o["back_on"], status="away"))
        return True
    except Exception:
        return False


def close_swap(user_id: int, swap_id: int, status: str, today: date, result: Optional[float] = None) -> bool:
    """status "back" (sold the fund, bought the stock) or "kept" (staying in the fund)."""
    t = db.tax_swaps
    try:
        with db.engine.begin() as conn:
            return conn.execute(t.update().where(and_(t.c.id == int(swap_id), t.c.user_id == int(user_id), t.c.status == "away")).values(
                status=status, closed_on=today.isoformat(), back_result=result)).rowcount == 1
    except Exception:
        return False


def drop_swap(user_id: int, swap_id: int) -> bool:
    """Entered by mistake."""
    t = db.tax_swaps
    try:
        with db.engine.begin() as conn:
            return conn.execute(delete(t).where(and_(t.c.id == int(swap_id), t.c.user_id == int(user_id)))).rowcount == 1
    except Exception:
        return False
