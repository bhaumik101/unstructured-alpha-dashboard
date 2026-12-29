# utils/desk_keep.py
# Unstructured Alpha — a visitor's portfolio survives signing up
#
# Someone types holdings, sees a crash number, clicks "Unlock" and makes an account.
# Until 2026-12-29 that click loaded a new page, so the holdings were gone, and nothing
# was saved to the account: the paid morning email then had nothing to check. The desk
# and the upgrade page both call claim(), so the portfolio lands in the account the
# moment there is one.
#
# RULES
#   * An account that already holds a portfolio is never overwritten without a click.
#   * Saving replaces the whole portfolio, so it waits until every holding can be sized.

from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import List, Mapping, Optional

from utils import action_plan as ap


def with_limit(rules: ap.Rules, shown: Optional[Mapping]) -> ap.Rules:
    """The limit on the screen, if the reader hasn't set another. Without it the morning check has no line to watch."""
    if rules.max_crash_loss > 0 or not shown or not shown.get("limit"):
        return rules
    return replace(rules, max_crash_loss=float(shown["limit"]), crash=str(shown.get("crash") or ""),
                   crash_mode=str(shown.get("mode") or "fewest")).clean()


def save(uid: int, rows: List[dict], cash: float, rules: ap.Rules, today: date, account: Optional[float] = None) -> dict:
    """{"ok", "missing": tickers that couldn't be sized, "rows": what was saved}. Raises if the database does."""
    from utils import desk_data as dd
    from utils import desk_store as ds
    from utils.portfolio_workspace import replace_default_holdings
    priced = dd.price_positions(rows, dd.bars([r["ticker"] for r in rows], today), account)
    missing = [p["ticker"] for p in priced if not (p.get("price") and p.get("shares"))]
    total = sum(p["price"] * p["shares"] for p in priced if p["ticker"] not in missing)
    if missing or total <= 0:                    # leaving one out would delete it from the account
        return {"ok": False, "missing": missing, "rows": rows}
    replace_default_holdings(uid, [{"ticker": p["ticker"], "shares": p["shares"], "cost_basis": p.get("cost_basis"),
                                    "weight_pct": 100 * p["price"] * p["shares"] / total} for p in priced])
    ds.save_rules(uid, rules, cash)
    return {"ok": True, "missing": [], "rows": [{**r, "shares": p["shares"]} for r, p in zip(rows, priced)]}


def claim(S, uid: Optional[int], today: date, *, asked: bool = False) -> str:
    """Put this session's portfolio in the account. "" nothing to do, "saved", "ask" (the account holds
    another one, or the mix came from a link), "missing" (a holding couldn't be sized), or "failed"."""
    rows = S.get("desk_rows")
    if not uid or not rows or S.get("desk_saved") == uid:
        return ""
    from utils.portfolio_workspace import get_default_holdings
    state = (uid, S.get("desk_source"), bool(S.get("desk_wants_pro")), len(rows))
    if not asked and S.get("desk_ask") == state:         # already looked; don't ask the database on every rerun
        return "ask"
    try:
        if not asked:
            theirs = S.get("desk_source") == "typed" or S.get("desk_wants_pro")
            if get_default_holdings(uid) or not theirs:
                S["desk_ask"] = state
                return "ask"
        rules = S["desk_rules"] = with_limit(S.get("desk_rules") or ap.PRESETS["Balanced"], S.get("crash_state") or S.get("crash_init"))
        got = save(uid, rows, float(S.get("desk_cash") or 0), rules, today, S.get("desk_worth"))
    except Exception:
        return "failed"
    S["desk_unsaved"] = got["missing"]
    if not got["ok"]:
        return "missing"
    S["desk_rows"], S["desk_saved"], S["desk_source"] = got["rows"], uid, "broker" if S.get("desk_source") == "broker" else "saved"
    return "saved"


def open_desk(S, uid: Optional[int]) -> None:
    """The account's rules and holdings into the session, once per sign-in. The crash test and Taxes share them."""
    from utils import desk_store as ds
    if S.get("desk_loaded_for", "none") != uid:
        S["desk_loaded_for"] = uid
        saved_rules, saved_cash = ds.load_rules(uid) if uid else (None, 0.0)
        if saved_rules:
            S["desk_rules"], S["desk_rules_set"] = saved_rules, True
        if uid and "desk_rows" not in S:
            try:
                from utils.portfolio_workspace import get_default_holdings
                kept = get_default_holdings(uid)
            except Exception:
                kept = []
            if kept:
                S.update(desk_rows=[{k: r.get(k) for k in ("ticker", "shares", "cost_basis", "weight_pct")} | {"is_fund": None}
                                    for r in kept], desk_cash=saved_cash, desk_source="saved",
                         desk_saved=uid if all(r.get("shares") for r in kept) else None)
    S.setdefault("desk_rules", ap.PRESETS["Balanced"])
