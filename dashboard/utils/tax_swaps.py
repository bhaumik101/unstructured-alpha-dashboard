# utils/tax_swaps.py
# Unstructured Alpha — losses you can use, what to hold meanwhile, and when to go back
#
# A holding well under what was paid for it can be sold for the tax loss, the money
# kept in the same sector's fund for the wash-sale window, and the stock bought back
# after. Checked all year this captured about twice what one look in December did, in
# 11 of 11 years (utils/data/tax_study.json; docs/RESEARCH_2026-12.md has the rules set
# before the run and what failed).
#
# RULES
#   * Arithmetic on what was paid and today's price. No forecast of anything.
#   * A fund already sold at a loss, or held at one, is never the stand-in: buying it
#     would undo that other loss.
#   * "Worth" is this year's federal tax only, on the reader's own rates. Most of it is a
#     delay: the shares bought back have a lower cost, so a later sale owes more.
#   * A fund holding gets no stand-in from us. Which two funds are "substantially
#     identical" has no bright line, so the reader picks.

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Iterable, List, Mapping, Optional, Sequence

from utils import action_plan as ap

UNDER_COST = 0.10        # the tested rule
MIN_LOSS = 300.0
WINDOW = 30              # days either side of the sale in which buying it back disallows the loss
ORDINARY_CAP = 3000.0    # net losses usable against other income in a year; $1,500 married filing separately
BROAD = "VTI"
SECTOR_FUND = {"Information Technology": "XLK", "Financials": "XLF", "Energy": "XLE", "Health Care": "XLV", "Consumer Discretionary": "XLY",
               "Consumer Staples": "XLP", "Industrials": "XLI", "Communication Services": "XLC", "Utilities": "XLU", "Real Estate": "XLRE",
               "Materials": "XLB"}
ORDINARY_RATES = (10, 12, 22, 24, 32, 35, 37)
GAIN_RATES = (0, 15, 20)


@lru_cache(maxsize=1)
def study() -> dict:
    return json.loads((Path(__file__).resolve().parent / "data" / "tax_study.json").read_text(encoding="utf-8"))


def back_on(sold: date) -> date:
    """The first trading day outside the window."""
    d = sold + timedelta(days=WINDOW + 1)
    while not ap.is_trading_day(d):
        d += timedelta(days=1)
    return d


def _close_hour(d: date) -> int:
    """1pm the day after Thanksgiving, and on trading days July 3 and December 24."""
    short = (d.month, d.day) in ((7, 3), (12, 24)) or (d.month == 11 and d.weekday() == 4 and 23 <= d.day <= 29)
    return 13 if short else 16


def sale_day(now: datetime) -> date:
    """The day an order placed now would trade. After the close that is the next session, and
    counting from today instead would put the go-back date a day early, inside the window."""
    d = now.date()
    if now.hour >= _close_hour(d):
        d += timedelta(days=1)
    while not ap.is_trading_day(d):
        d += timedelta(days=1)
    return d


def last_session(now: datetime) -> date:
    """The latest day a sale already made could have happened."""
    d = now.date() if (now.hour, now.minute) >= (9, 30) else now.date() - timedelta(days=1)
    while not ap.is_trading_day(d):
        d -= timedelta(days=1)
    return d


def sessions_left(today: date) -> int:
    """Trading days left to sell in this tax year, `today` included."""
    end, d, n = ap.last_trading_day_of_year(today), today, 0
    while d <= end:
        n += ap.is_trading_day(d)
        d += timedelta(days=1)
    return n


def stand_in(sector: str, avoid: Iterable[str] = ()) -> Optional[str]:
    avoid = set(avoid)
    return next((f for f in (SECTOR_FUND.get(sector or ""), BROAD, "SPY") if f and f not in avoid), None)


def saved(losses: float, gains: float, ordinary: float, gain_rate: float) -> float:
    """This year's federal tax on `gains` and other income, less with these losses than without."""
    losses, gains = max(0.0, losses), max(0.0, gains)
    on_gains = min(losses, gains)
    return on_gains * gain_rate / 100 + min(losses - on_gains, ORDINARY_CAP) * ordinary / 100


def worth(new: float, taken: float, rules: ap.Rules) -> float:
    """What `new` losses add this year, after the ones already taken."""
    f = lambda x: saved(x, rules.tax_gains, rules.tax_rate, rules.gain_rate)     # noqa: E731
    return f(taken + new) - f(taken)


def find(positions: Iterable[Mapping], sectors: Mapping[str, str], today: date, swaps: Sequence[Mapping] = ()) -> List[dict]:
    """Every holding the rule would swap today, largest loss first."""
    pos = [p for p in positions if p.get("price") and p.get("shares") and p.get("cost_basis")]
    recent = (today - timedelta(days=WINDOW)).isoformat()
    # Bought back inside the window: selling it again would be the wash sale itself.
    just_back = {s["ticker"] for s in swaps if s["status"] == "back" and str(s["closed_on"] or "") >= recent}
    away = {s["standin"] for s in swaps if s["status"] == "away"}
    under = {p["ticker"] for p in pos if p["price"] < p["cost_basis"]}
    avoid = (under | {s["standin"] for s in swaps if s["status"] == "back" and str(s["closed_on"] or "") >= recent and (s["back_result"] or 0) < 0}
             | {s["ticker"] for s in swaps if s["status"] == "away"})
    out = []
    for p in pos:
        loss = (p["cost_basis"] - p["price"]) * p["shares"]
        if loss < MIN_LOSS or p["price"] > (1 - UNDER_COST) * p["cost_basis"] or p["ticker"] in just_back | away:
            continue
        fund = None if p.get("is_fund") else stand_in(sectors.get(p["ticker"], ""), avoid | {p["ticker"]})
        out.append({"ticker": p["ticker"], "name": str(p.get("name") or ""), "shares": p["shares"], "price": p["price"], "cost_basis": p["cost_basis"],
                    "value": p["price"] * p["shares"], "loss": loss, "down_pct": 100 * (1 - p["price"] / p["cost_basis"]), "standin": fund,
                    "is_fund": bool(p.get("is_fund")), "back_on": back_on(today).isoformat()})
    return sorted(out, key=lambda x: -x["loss"])


def year_total(swaps: Iterable[Mapping], year: int) -> float:
    """Net losses from this year's swaps: each sale, and what coming back gained or lost."""
    y = str(year)
    return sum((s["loss"] if str(s["sold_on"])[:4] == y else 0) - ((s["back_result"] or 0) if str(s["closed_on"] or "")[:4] == y else 0) for s in swaps)


def due(swaps: Iterable[Mapping], today: date) -> List[dict]:
    return [dict(s) for s in swaps if s["status"] == "away" and s["back_on"] <= today.isoformat()]


# ── the holdings list after a swap ──────────────────────────────────────────

def _add(rows: List[dict], ticker: str, shares: float, price: float) -> List[dict]:
    out, hit = [], False
    for r in rows:
        if r["ticker"] == ticker and r.get("shares"):
            n = r["shares"] + shares
            c = (r["cost_basis"] * r["shares"] + price * shares) / n if r.get("cost_basis") else None
            r, hit = {**r, "shares": round(n, 6), "cost_basis": round(c, 4) if c else None, "weight_pct": None}, True
        out.append(r)
    return out if hit else out + [{"ticker": ticker, "shares": round(shares, 6), "cost_basis": round(price, 4), "is_fund": None}]


def _take(rows: List[dict], ticker: str, shares: float) -> List[dict]:
    out = []
    for r in rows:
        if r["ticker"] == ticker and r.get("shares"):
            left = r["shares"] - shares
            if left <= 1e-6:
                continue
            r = {**r, "shares": round(left, 6), "weight_pct": None}
        out.append(r)
    return out


def rows_after_swap(rows: Sequence[Mapping], o: Mapping, fund_price: float) -> List[dict]:
    return _add(_take([dict(r) for r in rows], o["ticker"], o["shares"]), o["standin"], o["value"] / fund_price, fund_price)


def rows_after_return(rows: Sequence[Mapping], s: Mapping, fund_price: float, price: float) -> List[dict]:
    held = next((r["shares"] for r in rows if r["ticker"] == s["standin"] and r.get("shares")), 0)
    n = min(held, s["standin_shares"])
    return _add(_take([dict(r) for r in rows], s["standin"], n), s["ticker"], n * fund_price / price, price) if n > 0 else [dict(r) for r in rows]
