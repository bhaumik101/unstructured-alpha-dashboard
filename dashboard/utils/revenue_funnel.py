# utils/revenue_funnel.py
# Unstructured Alpha — the weekly revenue funnel, emailed to the owner
#
# Every step between a search visitor and a paying Investor Pro account, week by
# week, from analytics_events (the same rows utils/growth_metrics.py reads), plus
# the current count of Pro accounts. Sent on Sundays with the weekly emails
# (cron/send_exposure_weekly.py), so whether a change moved revenue is read off a
# table rather than guessed.
#
# RULES (as growth_metrics)
#   * Internal and automated traffic is left out (growth_metrics.internal/automated).
#   * Distinct visitors for anything called visitors; counts of events otherwise.
#   * The week in progress is marked; nothing is called a trend.
#   * Revenue is not estimated beyond list price: Stripe has the exact figure.

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from html import escape
from typing import Dict, Iterable, List, Optional, Tuple

# (key, label, what is counted)
STEPS: Tuple[Tuple[str, str], ...] = (
    ("site_visitors", "Site visitors"),
    ("earnings_visitors", "Earnings-page visitors"),
    ("week_ahead_clicks", "Landing: week-ahead clicks"),
    ("week_ahead_shown", "Reports showing the week ahead"),
    ("signups", "Accounts created"),
    ("upgrade_signup_shown", "Upgrade page, signed out"),
    ("checkout_started", "Checkouts started"),
    ("checkout_completed", "Checkouts completed"),
    ("pro_engaged", "Pro: alert or calendar turned on"),
)
EARNINGS_PAGES = ("Earnings", "Earnings page")
PRO_ENGAGED = ("earnings_alert_opt_in", "calendar_feed_shown")
WEEKS = 6


def _props(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw or "{}") or {}
    except (TypeError, ValueError):
        return {}


def weekly(events: Iterable[Tuple], today: date, weeks: int = WEEKS) -> List[dict]:
    """events: (event_name, created_at, visitor_id, properties). Oldest week first."""
    from utils import growth_metrics as gm
    this_week = today - timedelta(days=today.weekday())
    starts = [this_week - timedelta(weeks=i) for i in range(weeks - 1, -1, -1)]
    events = list(events)
    skip = gm.internal(events) | gm.automated(events)
    sets = {w: {"site": set(), "earn": set()} for w in starts}
    counts = {w: {k: 0 for k, _ in STEPS} for w in starts}
    for name, ts, visitor, raw in events:
        if visitor and visitor in skip:
            continue
        w = gm.week_of(ts)
        if w not in counts:
            continue
        p = _props(raw)
        if name == "page_view" and p.get("site") == "marketing" and visitor:
            sets[w]["site"].add(visitor)
            if p.get("page") in EARNINGS_PAGES:
                sets[w]["earn"].add(visitor)
        elif name == "app_opened" and p.get("action") == "week_ahead":
            counts[w]["week_ahead_clicks"] += 1
        elif name in ("week_ahead_shown", "signup_completed", "upgrade_signup_shown",
                      "checkout_started", "checkout_completed"):
            key = "signups" if name == "signup_completed" else name
            counts[w][key] += 1
        elif name in PRO_ENGAGED:
            counts[w]["pro_engaged"] += 1
    rows = []
    for w in starts:
        r = dict(counts[w], week=w, partial=w == this_week)
        r["site_visitors"], r["earnings_visitors"] = len(sets[w]["site"]), len(sets[w]["earn"])
        rows.append(r)
    return rows


def email_html(rows: List[dict], pro_accounts: int, list_price: int, app_base: str) -> dict:
    """{subject, html}: the steps down, the weeks across."""
    from utils.exposure_email import H2_STYLE, NOTE_STYLE, TEXT_STYLE
    # The newest week, even in progress: it is sent on Sunday afternoon, hours before
    # that week ends, and the last complete week is by then eight days old (the first
    # send, 2026-12-20, reported the week of Dec 7). Labelled "so far" when partial.
    last = rows[-1]
    head = "".join(f'<th style="padding:4px 8px;text-align:right;">{r["week"]:%b %d}{"*" if r["partial"] else ""}</th>'
                   for r in rows)
    body = "".join(
        f'<tr><td style="padding:4px 8px 4px 0;">{escape(label)}</td>'
        + "".join(f'<td style="padding:4px 8px;text-align:right;">{r[key]:,}</td>' for r in rows) + "</tr>"
        for key, label in STEPS)
    subject = (f"Funnel, week of {last['week']:%b %d}{' so far' if last['partial'] else ''}: "
               f"{last['site_visitors']} visitors, "
               f"{last['checkout_completed']} checkouts, {pro_accounts} Pro")
    html = (f'<div style="max-width:760px;margin:0 auto;padding:24px;font-family:Inter,Helvetica,Arial,sans-serif;">'
            f'<h2 style="{H2_STYLE}">The revenue funnel, week by week</h2>'
            f'<p style="margin:0 0 12px;{TEXT_STYLE}"><b>{pro_accounts}</b> Investor Pro accounts now '
            f'(at most ${pro_accounts * list_price:,} a month at the ${list_price} list price; annual plans and '
            'coupons make it less, and Stripe has the exact figure).</p>'
            f'<table role="presentation" style="border-collapse:collapse;{TEXT_STYLE}">'
            f'<tr><th></th>{head}</tr>{body}</table>'
            f'<p style="margin:12px 0 0;{NOTE_STYLE}">Weeks start Monday; * is the week in progress. Your own '
            'browsers (marked with ?ua_internal=1) and automated traffic are left out. Visitors are distinct; '
            'the other rows count events. '
            f'<a href="{escape(app_base)}/admin">Admin page</a></p></div>')
    return {"subject": subject, "html": html}


def pro_accounts(admins: Iterable[str]) -> int:
    """Investor Pro accounts, the owner's own excluded."""
    from sqlalchemy import func, select
    from utils import db
    admins = [a.lower() for a in admins]
    with db.engine.begin() as conn:
        return int(conn.execute(select(func.count()).select_from(db.users).where(
            db.users.c.subscription_tier == "pro", func.lower(db.users.c.email).notin_(admins))).scalar() or 0)


def recent_events(weeks: int = WEEKS, now: Optional[datetime] = None) -> List[Tuple]:
    from sqlalchemy import text
    from utils import db
    since = (now or datetime.now(timezone.utc)) - timedelta(weeks=weeks + 1)
    with db.engine.begin() as conn:
        return [tuple(r) for r in conn.execute(text(
            "SELECT event_name, created_at, visitor_id, properties FROM analytics_events "
            "WHERE created_at >= :since"), {"since": since.isoformat()}).all()]
