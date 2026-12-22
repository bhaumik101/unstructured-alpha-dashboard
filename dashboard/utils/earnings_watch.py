# utils/earnings_watch.py
# Unstructured Alpha — free: "email me when NKE confirms its earnings date"
#
# The sign-up on each public earnings page (utils/earnings_pages.py). Search
# visitors become subscribers, and every email points to the week ahead for a
# whole portfolio (free 7 days, Investor Pro four weeks).
#
# FLOW
#   watch()        from POST /api/watch (seo/subscribe_api.py): a pending row and a
#                  confirmation email, sent by the SEO service (needs its Resend key).
#   confirm()      the button on /watch/confirm. A watch only ever emails once confirmed.
#   notify()       daily, in the lifecycle job (which has the key): for each confirmation
#                  utils/earnings_calendar recorded, one email per confirmed watch of that
#                  company, never twice for the same date.
#   stop()         the button on /watch/stop, linked from every email (and List-Unsubscribe).
#
# RULES (as utils/subscribers.py)
#   * The visitor gets the same answer whatever happened, so the list cannot be probed.
#   * Buttons, not links, confirm and stop: mail scanners open links.
#   * A cooldown per address and company, and a daily cap on confirmation emails.
#   * How much, never which way. It is not a forecast.

from __future__ import annotations

import secrets
from datetime import date, datetime, timedelta, timezone
from html import escape
from typing import Callable, Dict, List, Optional

from sqlalchemy import func, insert, select, update

from utils import db
from utils.subscribers import COOLDOWN, DAILY_CAP, normalise

RECENT_DAYS = 3


def _now() -> datetime:
    return datetime.now(timezone.utc)


def watch(email: str, ticker: str, send: Optional[Callable[[str, str], bool]] = None,
          now: Optional[datetime] = None) -> str:
    """"sent", "already", "cooldown", "capped", "invalid" or "failed" (logs and tests only)."""
    e, t = normalise(email), str(ticker or "").upper().strip()
    if not e or not t or len(t) > 16:
        return "invalid"
    now = now or _now()
    w = db.earnings_watches
    with db.engine.begin() as conn:
        row = conn.execute(select(w).where(w.c.email == e, w.c.ticker == t)).mappings().first()
        if row and row["status"] == "confirmed":
            return "already"
        if row and row["status"] == "pending" and row["confirm_sent_at"]:
            if now - datetime.fromisoformat(row["confirm_sent_at"]) < COOLDOWN:
                return "cooldown"
        day = (now - timedelta(days=1)).isoformat()
        if (conn.execute(select(func.count()).select_from(w).where(w.c.confirm_sent_at >= day)).scalar() or 0) \
                >= DAILY_CAP:
            return "capped"
        token = secrets.token_urlsafe(24)
        values = {"status": "pending", "token": token, "confirm_sent_at": now.isoformat(), "confirmed_at": None}
        if row:
            conn.execute(update(w).where(w.c.id == row["id"]).values(**values))
        else:
            conn.execute(insert(w).values(email=e, ticker=t, created_at=now.isoformat(), **values))
    if send is None:
        return "sent"
    try:
        return "sent" if send(e, token) else "failed"
    except Exception:
        return "failed"


def _by_token(token: str) -> Optional[dict]:
    if not token or len(token) > 64:
        return None
    w = db.earnings_watches
    with db.engine.begin() as conn:
        row = conn.execute(select(w).where(w.c.token == token)).mappings().first()
    return dict(row) if row else None


def confirm(token: str, now: Optional[datetime] = None) -> Optional[str]:
    """The ticker now watched, or None for a token that does not work."""
    row = _by_token(token)
    if not row or row["status"] == "stopped":
        return None
    if row["status"] != "confirmed":
        with db.engine.begin() as conn:
            conn.execute(update(db.earnings_watches).where(db.earnings_watches.c.id == row["id"]).values(
                status="confirmed", confirmed_at=(now or _now()).isoformat()))
    return row["ticker"]


def stop(token: str) -> Optional[str]:
    """The ticker no longer watched, or None for a token that does not work."""
    row = _by_token(token)
    if not row:
        return None
    with db.engine.begin() as conn:
        conn.execute(update(db.earnings_watches).where(db.earnings_watches.c.id == row["id"]).values(status="stopped"))
    return row["ticker"]


# ── emails ──────────────────────────────────────────────────────────────────

def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%a} {d:%b} {d.day}, {d.year}"


def confirm_email(base_url: str, ticker: str, token: str) -> dict:
    from utils.public_weekly import _frame
    link = f"{base_url}/watch/confirm?t={token}"
    body = (f'<h2 style="margin:0 0 8px">Confirm: {escape(ticker)} earnings date</h2>'
            f'<p>One click and we email you when {escape(ticker)} confirms its next earnings date, with how much its '
            'move beyond the S&amp;P 500 has been on earnings days.</p>'
            f'<p><a href="{escape(link)}" style="display:inline-block;background:#0b7d6d;color:#fff;'
            'padding:10px 18px;border-radius:8px;text-decoration:none;font-weight:700">Yes, email me</a></p>'
            '<p><small>If you did not ask for this, ignore this email and nothing will be sent.</small></p>')
    return {"subject": f"Confirm: email me when {ticker} confirms its earnings date",
            "html": _frame(body, base_url, "You asked for this on Unstructured Alpha.")}


def send_confirmation(base_url: str, email: str, ticker: str, token: str, post: Optional[Callable] = None) -> bool:
    from utils.public_weekly import _post
    return _post(email, confirm_email(base_url, ticker, token), "earnings_watch_confirm", f"watch-confirm-{token}", post)


def notice_email(base_url: str, app_url: str, ticker: str, name: str, day: str, reaction: Optional[dict],
                 token: str) -> dict:
    from utils.public_weekly import _frame
    stop_link = f"{base_url}/watch/stop?t={token}"
    # Says where the visitor came from, as every app link must (tests/test_product_band.py).
    week_link = f"{app_url}/?utm_source=earnings_watch&utm_medium=email&utm_campaign=week_ahead"
    who = f"{name} ({ticker})" if name else ticker
    if reaction and reaction.get("catalyst"):
        size = (f"On its earnings days since 2015, {ticker}'s move beyond the S&amp;P 500 was "
                f"{reaction['ratio']:.2f}× an ordinary day's (range {reaction['lo']:.2f}–{reaction['hi']:.2f}×).")
    else:
        size = f"{ticker}'s move beyond the S&amp;P 500 has not been measurably larger on its earnings days."
    body = (f'<h2 style="margin:0 0 8px">{escape(who)} reports earnings on {escape(_day(day))}</h2>'
            f'<p>The date is now confirmed by the company. {size} How much, never which way.</p>'
            f'<p><a href="{escape(base_url)}/earnings/{escape(ticker)}">{escape(ticker)}&#39;s earnings page</a> · '
            f'<a href="{escape(week_link)}">'
            'See what is coming for your whole portfolio</a> (free for the next 7 days).</p>')
    return {"subject": f"{ticker} confirmed its earnings date: {_day(day)}", "unsubscribe": stop_link,
            "html": _frame(body, base_url, f"You asked to hear when {escape(ticker)} confirms its earnings date.",
                           stop_link)}


def notify(send: Callable[[str, dict, str], bool], today: date, base_url: str, app_url: str) -> Dict[str, int]:
    """Email each confirmed watch whose company's date was confirmed in the last few days."""
    from utils import catalysts as cat
    stats = {"sent": 0, "failed": 0}
    since = (_now() - timedelta(days=RECENT_DAYS)).isoformat()
    c, w = db.earnings_confirmations, db.earnings_watches
    with db.engine.begin() as conn:
        new = {r[0]: r[1] for r in conn.execute(select(c.c.ticker, c.c.date).where(
            c.c.detected_at >= since, c.c.date >= today.isoformat())).all()}
        if not new:
            return stats
        rows = [dict(r) for r in conn.execute(select(w).where(
            w.c.status == "confirmed", w.c.ticker.in_(list(new)))).mappings().all()]
    rows = [r for r in rows if r["notified_date"] != new[r["ticker"]]]
    if not rows:
        return stats
    reactions = cat.load_reactions(sorted({r["ticker"] for r in rows}))[0]
    try:
        names = {t: v[0] for t, v in cat.universe().items()}
    except Exception:
        names = {}
    for r in rows:
        t, d = r["ticker"], new[r["ticker"]]
        mail = notice_email(base_url, app_url, t, names.get(t, ""), d, (reactions.get(t) or {}).get(cat.EARNINGS),
                            r["token"])
        if send(r["email"], mail, f"watch-{r['id']}-{d}"):
            with db.engine.begin() as conn:
                conn.execute(update(w).where(w.c.id == r["id"]).values(notified_date=d))
            stats["sent"] += 1
        else:
            stats["failed"] += 1
    return stats


# ── the form on the earnings page ───────────────────────────────────────────

_JS = r"""
(function(){
  var f = document.getElementById('ew-form'); if (!f) return;
  var say = document.getElementById('ew-say');
  f.addEventListener('submit', function(e){
    e.preventDefault();
    var email = document.getElementById('ew-email').value.trim();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) { say.textContent = 'That does not look like an email address.'; return; }
    f.querySelector('button').disabled = true;
    fetch('/api/watch', {method: 'POST', headers: {'Content-Type': 'application/json'},
                         body: JSON.stringify({email: email, ticker: f.getAttribute('data-ticker')})})
      .then(function(r){ say.textContent = r.ok ? 'Check your inbox: one click in that email confirms it.'
                                              : 'Sign-up is not available right now. Please try again later.'; })
      .catch(function(){ say.textContent = 'Sign-up is not available right now. Please try again later.'; })
      .then(function(){ f.querySelector('button').disabled = false; });
  });
})();
"""


def form_html(ticker: str, already_confirmed: bool) -> str:
    """Empty unless this service can send the confirmation (public_weekly.enabled)."""
    from utils.public_weekly import enabled
    if not enabled():
        return ""
    what = ("when it confirms its next earnings date after this one" if already_confirmed
            else "when it confirms its next earnings date")
    t = escape(ticker)
    return ('<div class="ern-box" id="ew"><small class="ern-k">Get the date by email</small>'
            f'<p>Email me {what}, with how much {t} has moved on earnings before. Free, no account, one-click stop.</p>'
            f'<form id="ew-form" data-ticker="{t}" novalidate>'
            '<label for="ew-email" style="position:absolute;left:-9999px">Email address</label>'
            '<input id="ew-email" type="email" autocomplete="email" placeholder="you@example.com" maxlength="254" required> '
            f'<button type="submit" class="btn btn-primary">Email me about {t}</button></form>'
            '<p class="small" id="ew-say" aria-live="polite"></p></div>'
            f'<script>{_JS}</script>')
