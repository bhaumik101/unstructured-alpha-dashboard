# utils/desk_data.py
# Unstructured Alpha — what the Action Desk needs from outside, fetched once
#
# One batched Yahoo request for daily bars, the stored earnings calendar, and
# each company's own past earnings days from its SEC 8-K filings. A source that
# fails leaves its piece out; utils/action_plan.py names what it could not check.

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional, Tuple

import pandas as pd
import streamlit as st

YEARS = 3                       # eight quarterly reports with room to spare
_FUND_WORDS = re.compile(r"\b(ETF|ETN|FUND|INDEX|TRUST SERIES|ISHARES|VANGUARD|SPDR|PROSHARES|INVESCO QQQ)\b", re.I)
SAMPLE_VALUE = 50_000
# (ticker, share of the account, what the sample "paid" relative to the last close)
SAMPLE: Tuple[Tuple[str, float, float], ...] = (
    ("NVDA", 0.31, 0.62), ("SPY", 0.22, 0.80), ("VTI", 0.12, 0.84), ("AAPL", 0.13, 0.78),
    ("NKE", 0.09, 1.24), ("JPM", 0.08, 0.71),
)


# The Taxes page's sample: two winners and three losers.
TAX_SAMPLE: Tuple[Tuple[str, float, float], ...] = (
    ("MSFT", 0.30, 0.80), ("NVDA", 0.24, 0.62), ("NKE", 0.17, 1.24), ("TGT", 0.15, 1.19), ("PFE", 0.14, 1.16),
)


@st.cache_data(ttl=1800, show_spinner=False, max_entries=25)
def _bars_cached(tickers: tuple, day: str) -> Dict[str, pd.DataFrame]:
    import yfinance as yf

    from utils.fetchers import _YF_TIMEOUT, _tz_strip
    end = date.fromisoformat(day) + timedelta(days=1)
    df = yf.download(list(tickers), start=str(end - timedelta(days=365 * YEARS + 10)), end=str(end), auto_adjust=True,
                     progress=False, group_by="ticker", threads=True, timeout=_YF_TIMEOUT * 2)
    out = {}
    for t in tickers:
        try:
            f = df[t] if isinstance(df.columns, pd.MultiIndex) else df
            f = f[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Open", "High", "Low", "Close"])
            if len(f):
                f = f.copy()
                f.index = _tz_strip(f["Close"]).index
                out[t] = f
        except Exception:
            continue
    if not out:
        raise RuntimeError("no prices")      # never cache an outage as an answer
    return out


def bars(tickers: Iterable[str], today: date) -> Dict[str, pd.DataFrame]:
    """{ticker: daily OHLCV}, only for what was found. Never raises."""
    want = tuple(sorted({str(t).upper() for t in tickers if t}))
    if not want:
        return {}
    try:
        return _bars_cached(want, today.isoformat())
    except Exception:
        return {}


def is_fund(ticker: str, name: str = "") -> bool:
    from utils import holding_names as hn
    from utils.funds import MARKET_TRACKERS, is_fund as listed
    t = str(ticker).upper()
    if t in MARKET_TRACKERS or listed(t):
        return True
    known = hn.full_name(t)                 # also fills hn.KINDS
    kind = hn.KINDS.get(t)
    if kind:
        return kind != "Stock"
    try:
        if t in hn._fund_names():
            return True
    except Exception:
        pass
    return bool(_FUND_WORDS.search(f"{name} {known}"))


def price_positions(rows: Iterable[dict], frames: Dict[str, pd.DataFrame],
                    account: Optional[float] = None) -> List[dict]:
    """Rows with a price, a name and a fund flag. A row given only as a weight
    becomes shares of `account` dollars; without that it stays unpriced. A weight whose
    price is missing still has a known size, `known_value`, so totals stay right."""
    from utils import holding_names as hn
    out = []
    for r in rows:
        t = str(r["ticker"]).upper()
        f = frames.get(t)
        price = float(f["Close"].iloc[-1]) if f is not None and len(f) else r.get("price")
        shares = r.get("shares")
        if not shares and price and account and r.get("weight_pct"):
            shares = round(float(r["weight_pct"]) / 100 * account / price, 3)
        known = float(r["weight_pct"]) / 100 * account if not shares and not price and account and r.get("weight_pct") else None
        try:
            name = r.get("name") or hn.full_name(t)
        except Exception:
            name = ""
        fund = r["is_fund"] if r.get("is_fund") is not None else is_fund(t, name)
        out.append({**r, "ticker": t, "shares": shares, "price": price, "name": name, "is_fund": bool(fund), "known_value": known})
    return out


def hand_over(holdings: Iterable[dict]) -> None:
    """Put another page's percentages on the crash test. The reader sets the account size there."""
    st.session_state.update(
        desk_rows=[{"ticker": h["ticker"], "weight_pct": h["weight_pct"], "shares": None, "cost_basis": None, "is_fund": None}
                   for h in holdings], desk_cash=0.0, desk_source="link")
    for k in ("crash_state", "crash_init", "desk_ticket"):
        st.session_state.pop(k, None)


def sample_positions(frames: Dict[str, pd.DataFrame], sample: Tuple = SAMPLE) -> List[dict]:
    """A made-up $50,000 account at real prices. The page labels it a sample."""
    out = []
    for t, w, paid in sample:
        f = frames.get(t)
        if f is None or not len(f):
            continue
        px = float(f["Close"].iloc[-1])
        out.append({"ticker": t, "shares": float(max(1, round(SAMPLE_VALUE * w / px))), "price": px,
                    "cost_basis": round(px * paid, 2), "is_fund": None})
    return price_positions(out, frames)


def earnings_context(tickers: Iterable[str], frames: Dict[str, pd.DataFrame], today: date) -> tuple:
    """(next report per ticker, past earnings-day moves per ticker, reaction days per ticker)."""
    from utils import action_plan as ap
    from utils import catalysts as cat
    from utils import earnings_calendar as ecal
    from utils import earnings_dates as ed
    want = [t for t in tickers]
    try:
        nexts = ecal.upcoming(want, today) or {}
    except Exception:
        nexts = {}
    try:
        filings = cat._earnings_history()
    except Exception:
        filings = {}
    moves, days = {}, {}
    for t in want:
        f, rows = frames.get(t), filings.get(t)
        if f is None or not rows:
            continue
        try:
            first = f.index[0]
            idx = [d for d in ed.days(rows, f.index) if d > first]
            # Filings older than the bars all map to the first bar; keep only real ones.
            idx = [d for d in idx if any(abs((pd.Timestamp(ed.ny_time(r["accepted"]).date()) - d).days) <= 5 for r in rows)]
            days[t] = idx
            m = ap.earnings_moves(f["Close"], idx)
            if m:
                moves[t] = m
        except Exception:
            continue
    return nexts, moves, days


_LINE = re.compile(r"^\$?([A-Za-z][A-Za-z0-9.\-]{0,9})[\s,:]+([\d,]*\.?\d+)(?:\s*(?:shares?|sh))?(?:[\s,]*(?:@|at)?\s*\$?([\d,]*\.?\d+))?\s*$", re.I)


def parse_positions_text(text: str) -> tuple:
    """("NVDA 40 @ 182.10" per line) -> (rows, lines not understood). Cost is optional."""
    rows: Dict[str, dict] = {}
    bad = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        m = _LINE.match(line)
        shares = float(m.group(2).replace(",", "")) if m else 0
        if not m or shares <= 0:
            bad.append(line)
            continue
        cost = float(m.group(3).replace(",", "")) if m.group(3) else None
        t = m.group(1).upper().replace(".", "-")
        if t in rows:                         # a second lot adds to the first; its cost is the average of both
            a = rows[t]
            both = a["cost_basis"] and cost
            cost = round((a["cost_basis"] * a["shares"] + cost * shares) / (a["shares"] + shares), 4) if both else None
            shares = round(a["shares"] + shares, 6)
        rows[t] = {"ticker": t, "shares": shares, "cost_basis": cost, "is_fund": None}
    return list(rows.values()), bad


def positions_text(rows: Iterable[dict]) -> str:
    from utils.action_plan import fmt_shares
    return "\n".join(f"{r['ticker']} {fmt_shares(float(r['shares'])).replace(',', '')}"
                     + (f" @ {float(r['cost_basis']):.2f}" if r.get("cost_basis") else "")
                     for r in rows if r.get("shares"))
