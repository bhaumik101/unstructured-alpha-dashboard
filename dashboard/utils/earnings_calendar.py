# utils/earnings_calendar.py
# Unstructured Alpha — each company's next earnings date, as published
#
# The catalyst research (utils/catalysts.py) knows every PAST earnings date from
# the company's own 8-K, and how much its stock has moved on those days. It has
# no future dates: SEC filings do not announce them, and the catalyst rules say
# a date is never inferred. This reads the next date from Yahoo Finance, which
# also says whether the company has confirmed it (isEarningsDateEstimate), so the
# week ahead can label every date "confirmed" or "Yahoo's estimate".
#
# RULES
#   * A date is shown only as the source published it, labelled confirmed or
#     estimated. Nothing is projected from past filing rhythm.
#   * A failed or empty fetch writes nothing. The company then has no date on
#     record and the page says so; it never shows a made-up one.
#   * A date in the past is not upcoming: upcoming() leaves it out.

from __future__ import annotations

import time
from datetime import date, datetime, timezone
from typing import Callable, Dict, Iterable, List, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select

from utils import db
from utils.db import earnings_confirmations, earnings_upcoming

SOURCE = "Yahoo Finance"
URL = "https://query2.finance.yahoo.com/v10/finance/quoteSummary/{symbol}"
NY = ZoneInfo("America/New_York")

Getter = Callable[[str], Optional[dict]]

# Stop a run after this many failures in a row. Measured 2026-12-15: three runs
# of 320 back to back, and the third failed all 320 -- Yahoo was throttling, and
# every further request only extended it. The unfetched stay stalest, so the
# next run starts with them.
MAX_FAILURES_IN_A_ROW = 12


def yahoo_get(symbol: str) -> Optional[dict]:
    """The quoteSummary calendarEvents JSON for one symbol, through yfinance's own
    session (it holds Yahoo's cookie and crumb). None on any failure."""
    try:
        from yfinance.data import YfData
        return YfData().get_raw_json(URL.format(symbol=symbol), params={"modules": "calendarEvents"})
    except Exception:
        return None


def _day(entry) -> Optional[str]:
    """A New York calendar date from one earningsDate entry ({raw: epoch, fmt: 'YYYY-MM-DD'})."""
    if not isinstance(entry, dict):
        return None
    raw = entry.get("raw")
    if isinstance(raw, (int, float)) and raw > 0:
        return datetime.fromtimestamp(raw, tz=timezone.utc).astimezone(NY).date().isoformat()
    fmt = entry.get("fmt")
    try:
        return date.fromisoformat(str(fmt)[:10]).isoformat() if fmt else None
    except ValueError:
        return None


def parse(payload: Optional[dict]) -> Optional[dict]:
    """{date, end_date, confirmed} from a quoteSummary response, or None.

    Yahoo gives one date when it is set and two (a window) when it is not;
    isEarningsDateEstimate says which. confirmed is None when the flag is absent."""
    try:
        result = ((payload or {}).get("quoteSummary") or {}).get("result") or []
        earnings = ((result[0] or {}).get("calendarEvents") or {}).get("earnings") or {}
    except (AttributeError, IndexError, TypeError):
        return None
    days = sorted(d for d in (_day(e) for e in earnings.get("earningsDate") or []) if d)
    if not days:
        return None
    flag = earnings.get("isEarningsDateEstimate")
    confirmed = None if flag is None else not bool(flag)
    return {"date": days[0], "end_date": days[-1] if days[-1] != days[0] else None, "confirmed": confirmed}


def refresh(tickers: Iterable[str], get: Getter = yahoo_get, pause: float = 0.4,
            now: Optional[datetime] = None, sleep: Callable[[float], None] = time.sleep) -> Dict[str, int]:
    """Fetch and store the next date for each ticker. Returns counts.

    A ticker with nothing published keeps no row (an old row is removed only when
    the source answered and had no date: the company has none scheduled)."""
    stamp = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    stats = {"asked": 0, "stored": 0, "none": 0, "failed": 0, "stopped": 0, "confirmed": 0}
    in_a_row = 0
    for i, t in enumerate(dict.fromkeys(str(x).upper().strip() for x in tickers if x)):
        if in_a_row >= MAX_FAILURES_IN_A_ROW:
            stats["stopped"] = 1
            break
        if i and pause:
            sleep(pause)
        stats["asked"] += 1
        payload = get(t)
        if payload is None:
            stats["failed"] += 1
            in_a_row += 1
            continue
        in_a_row = 0
        row = parse(payload)
        with db.engine.begin() as conn:
            old = conn.execute(select(earnings_upcoming).where(earnings_upcoming.c.ticker == t)).mappings().first()
            conn.execute(delete(earnings_upcoming).where(earnings_upcoming.c.ticker == t))
            if row:
                conn.execute(earnings_upcoming.insert().values(ticker=t, source=SOURCE, fetched_at=stamp, **row))
            if is_confirmation(old, row, stamp[:10]):
                done = conn.execute(select(earnings_confirmations.c.ticker).where(
                    earnings_confirmations.c.ticker == t, earnings_confirmations.c.date == row["date"])).first()
                if not done:
                    conn.execute(earnings_confirmations.insert().values(ticker=t, date=row["date"], detected_at=stamp))
                    stats["confirmed"] += 1
        stats["stored" if row else "none"] += 1
    return stats


def is_confirmation(old: Optional[dict], new: Optional[dict], today_iso: str) -> bool:
    """A known date turned confirmed, or a confirmed date moved, and it is still ahead.

    A company's first fetch (old is None) is never one: the job cannot tell a date the
    company confirmed today from one it confirmed weeks ago."""
    if not old or not new or new.get("confirmed") is not True or new["date"] < today_iso:
        return False
    return old.get("confirmed") is not True or old.get("date") != new["date"]


def stalest(tickers: Iterable[str], limit: int) -> List[str]:
    """The tickers to fetch next: never fetched first, then the oldest fetch."""
    want = list(dict.fromkeys(str(x).upper().strip() for x in tickers if x))
    try:
        with db.engine.begin() as conn:
            seen = dict(conn.execute(select(earnings_upcoming.c.ticker, earnings_upcoming.c.fetched_at)).all())
    except Exception:
        seen = {}
    return sorted(want, key=lambda t: seen.get(t, ""))[:limit]


def _all_rows() -> Dict[str, dict]:
    with db.engine.begin() as conn:
        rows = conn.execute(select(earnings_upcoming)).mappings().all()
    return {r["ticker"]: dict(r) for r in rows}


def all_rows(cached: bool = True) -> Dict[str, dict]:
    """Every stored row. Pages read it through the shared memo (utils/read_cache.py)."""
    try:
        if not cached:
            return _all_rows()
        from utils import read_cache
        return read_cache.remember(("earnings_upcoming",), _all_rows)
    except Exception:
        return {}


def upcoming(tickers: Iterable[str], today: date, rows: Optional[Dict[str, dict]] = None) -> Dict[str, dict]:
    """{ticker: row} for the given tickers whose stored date is today or later."""
    rows = all_rows() if rows is None else rows
    out = {}
    for t in tickers:
        r = rows.get(str(t).upper())
        if r and r["date"] >= today.isoformat():
            out[str(t).upper()] = r
    return out
