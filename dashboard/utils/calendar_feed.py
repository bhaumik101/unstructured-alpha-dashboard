# utils/calendar_feed.py
# Unstructured Alpha — Investor Pro: a calendar feed of what is coming for your holdings
#
# A private iCalendar (.ics) URL that Google Calendar, Apple Calendar or Outlook
# subscribes to once and refreshes on its own. It lists, for the next 90 days:
#   * each holding's earnings date across every saved portfolio, labelled
#     confirmed or Yahoo's estimate (an estimate window is one multi-day event),
#     with how much its move beyond the S&P 500 has been on earnings days;
#   * the official dates of the economic releases the research measured an
#     effect for (utils/week_ahead.release_types), with what moved more on them.
#
# RULES
#   * Investor Pro only. A lapsed account's feed stays a valid calendar with no
#     events, so the subscription does not error -- it simply empties.
#   * The token is the only key: 32 random bytes, unique, resettable. Never logged.
#   * How much, never which way. Every description says it is not a forecast.

from __future__ import annotations

import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional, Tuple

from sqlalchemy import delete, select

from utils import db

DAYS = 90
PRODID = "-//Unstructured Alpha//Week ahead//EN"
NOT_A_FORECAST = "Past measurements: how much, never which way. It is not a forecast."


# ── the token ───────────────────────────────────────────────────────────────

def _new_token() -> str:
    return secrets.token_urlsafe(32)


def get_or_create_token(user_id: int) -> str:
    t = db.calendar_feeds
    with db.engine.begin() as conn:
        row = conn.execute(select(t.c.token).where(t.c.user_id == int(user_id))).first()
        if row:
            return row[0]
        token = _new_token()
        conn.execute(t.insert().values(user_id=int(user_id), token=token,
                                       created_at=datetime.now(timezone.utc).isoformat(timespec="seconds")))
        return token


def reset_token(user_id: int) -> str:
    """A new URL; the old one stops working at once."""
    with db.engine.begin() as conn:
        conn.execute(delete(db.calendar_feeds).where(db.calendar_feeds.c.user_id == int(user_id)))
    return get_or_create_token(user_id)


def owner(token: str) -> Optional[Tuple[int, bool]]:
    """(user_id, is Investor Pro) for a token, or None for an unknown one."""
    if not token or len(token) > 64:
        return None
    t, u = db.calendar_feeds, db.users
    with db.engine.begin() as conn:
        row = conn.execute(select(u.c.id, u.c.subscription_tier).join(t, t.c.user_id == u.c.id)
                           .where(t.c.token == token)).first()
    return (int(row[0]), str(row[1]) == "pro") if row else None


def holdings(user_id: int) -> Dict[str, List[Tuple[str, float]]]:
    """{ticker: [(portfolio name, weight %)]} across every saved portfolio."""
    p, h = db.portfolios, db.portfolio_holdings
    out: Dict[str, List[Tuple[str, float]]] = {}
    with db.engine.begin() as conn:
        for name, ticker, weight in conn.execute(
                select(p.c.name, h.c.ticker, h.c.weight_pct).join(h, h.c.portfolio_id == p.c.id)
                .where(p.c.user_id == int(user_id))).all():
            out.setdefault(str(ticker).upper(), []).append((name, float(weight or 0)))
    return out


# ── the events ──────────────────────────────────────────────────────────────

def events(held: Dict[str, List[Tuple[str, float]]], today: date, *, earnings: Dict[str, dict],
           reactions: Dict[str, Dict[str, dict]], summary: dict, calendar: Dict[str, List[dict]],
           names: Optional[Dict[str, str]] = None, days: int = DAYS) -> List[dict]:
    """[{uid, start, end (exclusive), summary, description}], all-day, soonest first."""
    from utils import catalysts as cat
    from utils import week_ahead as wa
    names = names or {}
    end = (today + timedelta(days=days - 1)).isoformat()
    out = []
    for t, places in held.items():
        r = earnings.get(t)
        if not r or not (today.isoformat() <= r["date"] <= end):
            continue
        window_end = r.get("end_date") or r["date"]
        confirmed = r.get("confirmed") is True and not r.get("end_date")
        e = (reactions.get(t) or {}).get(cat.EARNINGS)
        if e and e.get("catalyst"):
            size = (f"On its earnings days since 2015, its move beyond the S&P 500 was {e['ratio']:.2f}x an "
                    f"ordinary day's (range {e['lo']:.2f}-{e['hi']:.2f}x, {e['n_events']} reports).")
        elif e:
            size = "Its move beyond the S&P 500 has not been measurably larger on its earnings days."
        else:
            size = "Its earnings-day moves are not measured yet."
        where = "; ".join(f"{w:.0f}% of {n}" for n, w in places)
        who = f"{t} ({names[t]})" if names.get(t) else t
        status = ("Date confirmed by the company." if confirmed else
                  "Yahoo Finance's estimate; the company has not confirmed it.")
        out.append({"uid": f"earnings-{t}-{r['date']}@unstructuredalpha.com", "start": r["date"],
                    "end": (date.fromisoformat(window_end) + timedelta(days=1)).isoformat(),
                    "summary": f"{t} earnings" + ("" if confirmed else " (estimated)"),
                    "description": f"{who} reports earnings. {status} {where}. {size} {NOT_A_FORECAST}"})
    for k, info in wa.release_types(summary).items():
        for d in wa.scheduled(calendar, k, today, date.fromisoformat(end)):
            item = {"date": d, "kind": "release", "event": k, "label": cat.label(k), "market": info["market"],
                    "forces": [{"key": f.get("force"), "label": f.get("force"), "ratio": f.get("ratio")}
                               for f in info["forces"] if f.get("force") in wa.FORCE_NAMES]}
            out.append({"uid": f"release-{k}-{d}@unstructuredalpha.com", "start": d,
                        "end": (date.fromisoformat(d) + timedelta(days=1)).isoformat(),
                        "summary": cat.label(k),
                        "description": f"{wa.release_lead(item)} {NOT_A_FORECAST}"})
    out.sort(key=lambda x: (x["start"], x["summary"]))
    return out


# ── iCalendar (RFC 5545) ────────────────────────────────────────────────────

def _escape(text: str) -> str:
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n"))


def _fold(line: str) -> List[str]:
    """Lines longer than 75 octets continue on the next line after one space."""
    out, cur = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > (75 if not out else 74):
            out.append(cur.decode("utf-8"))
            cur = b""
        cur += b
    out.append(cur.decode("utf-8"))
    return [out[0]] + [" " + x for x in out[1:]]


def ics(evts: Iterable[dict], app_url: str, now: Optional[datetime] = None) -> str:
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             "X-WR-CALNAME:Unstructured Alpha: your holdings",
             "X-WR-CALDESC:" + _escape("Earnings dates of your holdings and the economic releases that have moved "
                                       "them. " + NOT_A_FORECAST),
             "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "X-PUBLISHED-TTL:PT12H"]
    for e in evts:
        lines += ["BEGIN:VEVENT", f"UID:{e['uid']}", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{e['start'].replace('-', '')}",
                  f"DTEND;VALUE=DATE:{e['end'].replace('-', '')}",
                  "SUMMARY:" + _escape(e["summary"]), "DESCRIPTION:" + _escape(e["description"]),
                  f"URL:{app_url}/", "TRANSP:TRANSPARENT", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "".join(f + "\r\n" for line in lines for f in _fold(line))


def feed_for(token: str, today: date, app_url: str, *, earnings: Dict[str, dict],
             reactions: Dict[str, Dict[str, dict]], summary: dict, calendar: Dict[str, List[dict]],
             names: Optional[Dict[str, str]] = None) -> Optional[str]:
    """The feed body for a token; None for an unknown token. Not Pro: a calendar with no events."""
    who = owner(token)
    if who is None:
        return None
    uid, pro = who
    if not pro:
        return ics([], app_url)
    return ics(events(holdings(uid), today, earnings=earnings, reactions=reactions, summary=summary,
                      calendar=calendar, names=names), app_url)
