# utils/admin_kpis.py
# Unstructured Alpha — the admin page's numbers, defined once and tested
#
# Until 2026-12-04 the admin page counted every stored page view as a person:
# headless browsers (device "bot"), the owner's own marked browsers, our own
# checks and burst automation all raised "unique visitors", while the cleaned
# weekly table in utils/growth_metrics.py left them out, so the two disagreed.
# Its revenue line counted trial and comped Pro accounts as paying and
# ignored the Advisor pilot. Everything here is a pure function of stored
# rows so each rule can be tested.
#
# RULES
#   * A visitor is excluded, with every one of their events, if they are a bot
#     (device_type "bot"), internal (growth_metrics.internal) or automated
#     (growth_metrics.automated). The exclusions are counted and shown.
#   * Revenue is an estimate and says so: the plan (monthly $20 or annual $16
#     a month) is not stored, so MRR is a range; the Advisor pilot is hand-sold
#     at a $149 list price.
#   * Admin accounts are not users of the product and are left out of user counts.

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional

PRO_MONTHLY, PRO_ANNUAL_PER_MONTH, ADVISOR_LIST = 20, 16, 149


def _props(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw) if raw else {}
    except Exception:
        return {}


def _ts(value) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        d = value
    else:
        try:
            d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            try:
                d = datetime.fromisoformat(str(value)[:19])
            except ValueError:
                return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def admin_user_ids(conn) -> set:
    """Ids of the admin accounts (utils/billing.ADMIN_EMAILS): their own visits are internal."""
    from sqlalchemy import func, select

    from utils.billing import ADMIN_EMAILS
    from utils.db import users
    emails = [e.lower() for e in ADMIN_EMAILS]
    return {r[0] for r in conn.execute(select(users.c.id).where(func.lower(users.c.email).in_(emails)))}


def excluded_visitors(rows: Iterable[dict], admin_ids: Iterable = ()) -> Dict[str, set]:
    """rows: dicts with visitor_id, created_at, properties, device_type (and
    event_name, default page_view; user_id). Returns {"bot", "internal",
    "automated"} sets of visitor ids. A visitor can be in more than one.
    A visitor seen signed in as an admin is internal."""
    from utils import growth_metrics as gm
    rows = list(rows)
    admin_ids = set(admin_ids)
    tuples = [(r.get("event_name") or "page_view", r.get("created_at"), r.get("visitor_id"),
               r.get("properties")) for r in rows]
    seen = {str(r["visitor_id"]) for r in rows if r.get("visitor_id")}
    bots = {str(r["visitor_id"]) for r in rows if r.get("visitor_id") and r.get("device_type") == "bot"}
    # internal() always includes the known test ids; count only those present here.
    admins = {str(r["visitor_id"]) for r in rows if r.get("visitor_id") and r.get("user_id") in admin_ids}
    return {"bot": bots, "internal": ({str(v) for v in gm.internal(tuples)} & seen) | admins,
            "automated": {str(v) for v in gm.automated(tuples)} & seen}


def people_only(rows: Iterable[dict], admin_ids: Iterable = ()) -> tuple:
    """(kept rows, exclusion summary). Rows with no visitor id are kept only if
    they are not from a bot, so anonymous counts are not silently inflated."""
    rows = list(rows)
    admin_ids = set(admin_ids)
    ex = excluded_visitors(rows, admin_ids)
    drop = ex["bot"] | ex["internal"] | ex["automated"]
    kept, dropped_views = [], 0
    for r in rows:
        v = r.get("visitor_id")
        if (v and str(v) in drop) or r.get("device_type") == "bot" or r.get("user_id") in admin_ids:
            dropped_views += 1
            continue
        kept.append(r)
    summary = {"views": dropped_views, "visitors": len(drop),
               **{k: len(v) for k, v in ex.items()}}
    return kept, summary


def traffic(rows: Iterable[dict], first_seen: Dict[str, str], now: datetime) -> dict:
    """Traffic KPIs from page-view rows (people only; pass rows through people_only first).

    first_seen: visitor id -> first page view ever, for new vs returning."""
    d1, d7, d30 = now - timedelta(days=1), now - timedelta(days=7), now - timedelta(days=30)
    out = {"pv_today": 0, "pv_7d": 0, "pv_30d": 0, "uniq_today": 0, "uniq_7d": 0, "uniq_30d": 0,
           "sessions_7d": 0, "new_7d": 0, "returning_7d": 0, "engaged_7d": 0, "signed_in_7d": 0,
           "daily_views": {}, "daily_visitors": {}, "pages": [], "devices": []}
    v1, v7, v30, sessions = set(), set(), set(), set()
    per7: Dict[str, int] = {}
    daily_sets: Dict[str, set] = {}
    pages: Dict[str, dict] = {}
    devices: Dict[str, dict] = {}
    for r in rows:
        t = _ts(r.get("created_at"))
        if t is None or t < d30:
            continue
        v = str(r["visitor_id"]) if r.get("visitor_id") else None
        out["pv_30d"] += 1
        if v:
            v30.add(v)
        if t >= d7:
            out["pv_7d"] += 1
            out["signed_in_7d"] += r.get("user_id") is not None
            if r.get("session_id"):
                sessions.add(str(r["session_id"]))
            if v:
                v7.add(v)
                per7[v] = per7.get(v, 0) + 1
        if t >= d1:
            out["pv_today"] += 1
            if v:
                v1.add(v)
        day = t.date().isoformat()
        out["daily_views"][day] = out["daily_views"].get(day, 0) + 1
        if v:
            daily_sets.setdefault(day, set()).add(v)
        page = str(_props(r.get("properties")).get("page") or "?")
        p = pages.setdefault(page, {"views": 0, "visitors": set()})
        p["views"] += 1
        if v:
            p["visitors"].add(v)
        dev = str(r.get("device_type") or "unknown").title()
        dd = devices.setdefault(dev, {"views": 0, "visitors": set()})
        dd["views"] += 1
        if v:
            dd["visitors"].add(v)
    out.update(uniq_today=len(v1), uniq_7d=len(v7), uniq_30d=len(v30), sessions_7d=len(sessions),
               engaged_7d=sum(n >= 2 for n in per7.values()))
    out["new_7d"] = sum(1 for v in v7 if (_ts(first_seen.get(v)) or now) >= d7)
    out["returning_7d"] = out["uniq_7d"] - out["new_7d"]
    out["daily_visitors"] = {d: len(s) for d, s in daily_sets.items()}
    out["pages"] = [{"page": k, "views": p["views"], "visitors": len(p["visitors"])}
                    for k, p in sorted(pages.items(), key=lambda kv: -kv[1]["views"])[:12]]
    out["devices"] = [{"device": k, "views": d["views"], "visitors": len(d["visitors"])}
                      for k, d in sorted(devices.items(), key=lambda kv: -kv[1]["views"])]
    return out


def accounts(user_rows: Iterable[dict], now: datetime, admin_emails: Iterable[str]) -> dict:
    """Account and revenue KPIs from users rows (email, subscription_tier,
    stripe_subscription_id, trial_end_at, email_verified, digest_opted_in,
    created_at, last_login_at)."""
    admins = {e.strip().lower() for e in admin_emails}
    out = {k: 0 for k in ("total", "verified", "paying_pro", "trial", "comped", "advisor", "free", "digest",
                          "new_1d", "new_7d", "new_30d", "active_7d", "active_30d", "admins")}
    daily: Dict[str, int] = {}
    for u in user_rows:
        if (u.get("email") or "").strip().lower() in admins:
            out["admins"] += 1
            continue
        out["total"] += 1
        out["verified"] += bool(u.get("email_verified"))
        out["digest"] += bool(u.get("digest_opted_in"))
        tier = (u.get("subscription_tier") or "free").lower()
        if tier == "advisor":
            out["advisor"] += 1
        elif tier == "pro":
            trial_end = _ts(u.get("trial_end_at"))
            if trial_end and trial_end > now:
                out["trial"] += 1
            elif u.get("stripe_subscription_id"):
                out["paying_pro"] += 1
            else:
                out["comped"] += 1
        else:
            out["free"] += 1
        created, login = _ts(u.get("created_at")), _ts(u.get("last_login_at"))
        for key, days in (("new_1d", 1), ("new_7d", 7), ("new_30d", 30)):
            out[key] += bool(created and created >= now - timedelta(days=days))
        for key, days in (("active_7d", 7), ("active_30d", 30)):
            out[key] += bool(login and login >= now - timedelta(days=days))
        if created and created >= now - timedelta(days=30):
            day = created.date().isoformat()
            daily[day] = daily.get(day, 0) + 1
    out["daily_signups"] = daily
    out["mrr_low"] = out["paying_pro"] * PRO_ANNUAL_PER_MONTH + out["advisor"] * ADVISOR_LIST
    out["mrr_high"] = out["paying_pro"] * PRO_MONTHLY + out["advisor"] * ADVISOR_LIST
    paid = out["paying_pro"] + out["advisor"]
    out["paid_share"] = paid / out["total"] if out["total"] else None
    return out


def nice_max(values: Iterable[float]) -> int:
    """A y-axis top for whole-number counts: four equal integer steps above the data."""
    import math
    top = max([0.0, *[float(v) for v in values]])
    return max(4, 4 * math.ceil(top * 1.1 / 4))


def money(low: int, high: int) -> str:
    return f"${low:,}" if low == high else f"${low:,}–${high:,}"
