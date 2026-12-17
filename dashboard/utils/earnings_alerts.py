# utils/earnings_alerts.py
# Unstructured Alpha — Investor Pro: email when a holding's earnings date is confirmed
#
# The daily fetch (utils/earnings_calendar.refresh) records a confirmation when a
# company's date turns from Yahoo's estimate to confirmed, or a confirmed date
# moves. This emails each opted-in Investor Pro account whose saved portfolios
# hold that company, once per company and date, with how much bigger its earnings
# days have been than an ordinary day (only where that clears the catalyst rule).
#
# RULES
#   * Opt-in only (earnings_alert_optin), Investor Pro only, verified email only.
#   * One email per person per run, listing every new confirmation for them; never
#     the same company and date twice (earnings_alerts_sent).
#   * How much, never which way. It is not a forecast.

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from html import escape
from typing import Callable, Dict, List, Optional

from sqlalchemy import and_, delete, select

from utils import db

RECENT_DAYS = 3        # a confirmation older than this is not news any more


def get_opt_in(user_id: int) -> bool:
    try:
        with db.engine.begin() as conn:
            return conn.execute(select(db.earnings_alert_optin.c.user_id)
                                .where(db.earnings_alert_optin.c.user_id == int(user_id))).first() is not None
    except Exception:
        return False


def set_opt_in(user_id: int, on: bool) -> bool:
    try:
        with db.engine.begin() as conn:
            conn.execute(delete(db.earnings_alert_optin).where(db.earnings_alert_optin.c.user_id == int(user_id)))
            if on:
                conn.execute(db.earnings_alert_optin.insert().values(
                    user_id=int(user_id), created_at=datetime.now(timezone.utc).isoformat(timespec="seconds")))
        return True
    except Exception:
        return False


def pending(today: date) -> Dict[str, str]:
    """{ticker: date} confirmed in the last RECENT_DAYS days, for dates today or later."""
    since = (datetime.now(timezone.utc) - timedelta(days=RECENT_DAYS)).isoformat(timespec="seconds")
    t = db.earnings_confirmations
    with db.engine.begin() as conn:
        rows = conn.execute(select(t.c.ticker, t.c.date).where(
            t.c.detected_at >= since, t.c.date >= today.isoformat())).all()
    return {r[0]: r[1] for r in rows}


def recipients() -> List[dict]:
    """Opted-in, verified Investor Pro accounts, each with {ticker: [(portfolio, weight)]}."""
    u, o, p, h = db.users, db.earnings_alert_optin, db.portfolios, db.portfolio_holdings
    with db.engine.begin() as conn:
        people = conn.execute(select(u.c.id, u.c.email).join(o, o.c.user_id == u.c.id).where(
            u.c.email_verified.is_(True), u.c.subscription_tier == "pro")).all()
        out = []
        for uid, email in people:
            held: Dict[str, List[tuple]] = {}
            for name, ticker, weight in conn.execute(
                    select(p.c.name, h.c.ticker, h.c.weight_pct).join(h, h.c.portfolio_id == p.c.id)
                    .where(p.c.user_id == uid)).all():
                held.setdefault(str(ticker).upper(), []).append((name, float(weight or 0)))
            out.append({"id": int(uid), "email": email, "held": held})
    return out


def already_sent(user_id: int) -> set:
    t = db.earnings_alerts_sent
    with db.engine.begin() as conn:
        return {(r[0], r[1]) for r in conn.execute(select(t.c.ticker, t.c.date).where(t.c.user_id == user_id)).all()}


def mark_sent(user_id: int, items: List[dict]) -> None:
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with db.engine.begin() as conn:
        for it in items:
            conn.execute(db.earnings_alerts_sent.insert().values(
                user_id=user_id, ticker=it["ticker"], date=it["date"], sent_at=stamp))


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%a} {d:%b} {d.day}"


def build_email(items: List[dict], app_base: str) -> dict:
    """{subject, html}. items: {ticker, name, date, held: [(portfolio, weight)], reaction | None}."""
    from utils.exposure_email import H2_STYLE, NOTE_STYLE, TEXT_STYLE
    first = items[0]
    subject = (f"Earnings date confirmed: {first['ticker']} {_day(first['date'])}" if len(items) == 1 else
               f"{len(items)} earnings dates confirmed in your portfolios")
    rows = []
    for it in items:
        where = "; ".join(f"{w:.0f}% of {escape(n)}" for n, w in it["held"])
        r = it.get("reaction")
        size = (f" On its earnings days since 2015 its move beyond the S&P 500 was {r['ratio']:.2f}× an ordinary "
                f"day's (range {r['lo']:.2f}×–{r['hi']:.2f}×)." if r else
                " Its move beyond the S&P 500 has not been measurably larger on its earnings days.")
        who = escape(it["ticker"]) + (f" ({escape(it['name'])})" if it.get("name") else "")
        rows.append(f'<p style="margin:0 0 12px;{TEXT_STYLE}"><b>{who}</b> confirmed its earnings date: '
                    f'<b>{escape(_day(it["date"]))}</b>. {where}.{escape(size)}</p>')
    html = (f'<div style="max-width:600px;margin:0 auto;padding:24px;font-family:Inter,Helvetica,Arial,sans-serif;">'
            f'<h2 style="{H2_STYLE}">Earnings dates confirmed</h2>' + "".join(rows)
            + f'<p style="margin:16px 0 0;{TEXT_STYLE}"><a href="{escape(app_base)}/?utm_source=earnings_alert'
            '&amp;utm_medium=email&amp;utm_campaign=earnings_confirmed">See the weeks ahead for your portfolio</a></p>'
            f'<p style="margin:16px 0 0;{NOTE_STYLE}">How much, never which way: past measurements, not a forecast. '
            "Dates from Yahoo Finance, confirmed by the company. You receive this because you turned on earnings-date "
            "alerts on Investor Pro; turn them off on the exposure report.</p></div>")
    return {"subject": subject, "html": html}


def run(send: Callable[[str, dict, str], bool], today: date, app_base: str) -> Dict[str, int]:
    """Email every opted-in Pro account its new confirmations. send(email, body, key) -> ok."""
    from utils import catalysts as cat
    stats = {"people": 0, "sent": 0, "failed": 0, "nothing": 0}
    new = pending(today)
    if not new:
        return stats
    reactions = cat.load_reactions(list(new))[0]
    try:
        names = {t: v[0] for t, v in cat.universe().items()}
    except Exception:
        names = {}
    for person in recipients():
        stats["people"] += 1
        done = already_sent(person["id"])
        items = []
        for t, d in sorted(new.items(), key=lambda x: x[1]):
            if t in person["held"] and (t, d) not in done:
                e = (reactions.get(t) or {}).get(cat.EARNINGS)
                items.append({"ticker": t, "name": names.get(t, ""), "date": d, "held": person["held"][t],
                              "reaction": e if e and e.get("catalyst") else None})
        if not items:
            stats["nothing"] += 1
            continue
        key = "earnings-confirmed-{}-{}".format(person["id"], "-".join(f"{i['ticker']}{i['date']}" for i in items))
        if send(person["email"], build_email(items, app_base), key):
            mark_sent(person["id"], items)
            stats["sent"] += 1
        else:
            stats["failed"] += 1
    return stats
