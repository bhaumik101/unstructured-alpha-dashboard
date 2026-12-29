# utils/crash_test.py
# Unstructured Alpha — the crash test: today's holdings through five real crashes
#
# What the account would have lost, in dollars, on the worst day of each crash, and
# the sales that would have kept the loss inside a limit the reader sets. "Crash
# number" is the largest of the five: one figure to watch, the way a credit score is.
#
# The arithmetic mirrors components/crash/crash-engine.js, which the page and the
# landing run in the browser; tests/test_crash.py runs both on the same accounts.
# This copy exists for what happens without a browser: the Pro morning email.
#
# RULES
#   * Real prices only, dividends included. A holding that wasn't trading when a crash
#     began is left out of that crash and named. No proxy, no "similar stock".
#   * A crash has to cover at least half the account to be its crash number.
#   * It says what happened to these holdings then. It does not say what the next
#     crash will do, and every page that shows it says so.

from __future__ import annotations

import math
from datetime import date
from typing import Dict, Iterable, List, Mapping, Optional

import pandas as pd
import streamlit as st

# S&P 500 closing peak to closing trough. Keep in step with crash-engine.js.
CRASHES = (
    ("y08", "2008", "Financial crisis", "2007-10-09", "2009-03-09"),
    ("y18", "2018", "Rate scare", "2018-09-20", "2018-12-24"),
    ("y20", "2020", "Covid", "2020-02-19", "2020-03-23"),
    ("y22", "2022", "Inflation", "2022-01-03", "2022-10-12"),
    ("y25", "2025", "Tariffs", "2025-02-19", "2025-04-08"),
)
YEAR = {k: y for k, y, *_ in CRASHES}
MARKET = "SPY"
MIN_COVER = 0.5
MAX_GAP = 5           # trading days a holding may be missing inside a crash (halts) before it doesn't count


# ── prices ──────────────────────────────────────────────────────────────────

@st.cache_data(ttl=86400, show_spinner=False, max_entries=25)
def _closes_cached(tickers: tuple) -> pd.DataFrame:
    """Adjusted closes from the first crash on. History doesn't change, so a day's cache is plenty."""
    import yfinance as yf

    from utils.fetchers import _YF_TIMEOUT
    df = yf.download(list(tickers), start=CRASHES[0][3], end="2025-04-09", auto_adjust=True, progress=False,
                     group_by="column", threads=True, timeout=_YF_TIMEOUT * 3)["Close"]
    if isinstance(df, pd.Series):
        df = df.to_frame(tickers[0])
    df.index = pd.DatetimeIndex(df.index).tz_localize(None).normalize()
    if MARKET not in df or df[MARKET].dropna().empty:
        raise RuntimeError("no market prices")           # never cache an outage
    return df


def paths_from(closes: pd.DataFrame) -> Dict[str, Dict[str, List[float]]]:
    """{ticker: {crash: [value of $1, day by day]}} on the market's own trading days."""
    out: Dict[str, Dict[str, List[float]]] = {t: {} for t in closes.columns}
    for key, _y, _n, start, end in CRASHES:
        days = closes[MARKET].loc[start:end].dropna().index
        if len(days) < 2 or str(days[0])[:10] != start:
            continue
        w = closes.reindex(days)
        for t in closes.columns:
            s = w[t]
            if not (s.iloc[0] == s.iloc[0] and s.iloc[0] > 0) or int(s.isna().sum()) > MAX_GAP:
                continue
            out[t][key] = [round(float(x), 4) for x in (s.ffill() / s.iloc[0])]
    return out


def history(tickers: Iterable[str]) -> dict:
    """{"paths", "market", "dates"}; empty when prices can't be read. Never raises."""
    want = tuple(sorted({str(t).upper() for t in tickers if t} | {MARKET}))
    try:
        closes = _closes_cached(want)
        paths = paths_from(closes)
        dates = {k: [str(d)[:10] for d in closes[MARKET].loc[a:b].dropna().index] for k, _y, _n, a, b in CRASHES}
        return {"paths": paths, "market": paths.get(MARKET, {}), "dates": dates}
    except Exception:
        return {}


# ── the arithmetic (mirror of crash-engine.js) ──────────────────────────────

def _covered(ps: Iterable[Mapping], key: str) -> List[Mapping]:
    return [p for p in ps if p["value"] > 0 and len((p.get("r") or {}).get(key) or ()) > 1]


def loss_path(ps: Iterable[Mapping], key: str) -> List[float]:
    cov = _covered(ps, key)
    n = min((len(p["r"][key]) for p in cov), default=0)
    return [sum(p["value"] * (1 - p["r"][key][i]) for p in cov) for i in range(n)]


def worst(ps: Iterable[Mapping], key: str) -> dict:
    path = loss_path(ps, key)
    day = max(range(len(path)), key=lambda i: (path[i], -i)) if path else 0
    return {"loss": max(0.0, path[day]) if path else 0.0, "day": day}


def coverage(ps: Iterable[Mapping], key: str) -> float:
    """The share of the holdings' value that has prices for this crash, 0 to 1. Cash isn't a holding."""
    ps = list(ps)
    total = sum(p["value"] for p in ps)
    return sum(p["value"] for p in _covered(ps, key)) / total if total else 0.0


def cover_pct(x: float) -> str:
    """Never rounds a gap away: 99.7% covered is 99%, not 100%."""
    return "100%" if x >= 0.99999 else "under 1%" if 0 < x < 0.01 else f"{math.floor(100 * x + 1e-9)}%"


def crash_number(ps: List[Mapping]) -> Optional[dict]:
    total = sum(p["value"] for p in ps)
    best = None
    for key, *_ in CRASHES:
        cov = coverage(ps, key)
        if not total or cov < MIN_COVER:
            continue
        loss = worst(ps, key)["loss"]
        if best is None or loss > best["loss"]:
            best = {"key": key, "loss": loss, "coverage": cov}
    return best


def repair(ps: Iterable[Mapping], key: str, limit: float, mode: str = "fewest") -> Dict[str, float]:
    left = [dict(p) for p in ps]
    cap = max(0.0, limit)
    sells: Dict[str, float] = {}
    if mode == "even":
        w = worst(left, key)["loss"]
        cut = 1 - cap / w if w > cap else 0.0
        return {p["t"]: p["value"] * cut for p in _covered(left, key)} if cut > 0 else {}
    for _ in range(400):
        w = worst(left, key)
        if w["loss"] <= cap + 0.005:
            break
        falls = [(1 - p["r"][key][w["day"]], p) for p in _covered(left, key)]
        falls = [f for f in falls if f[0] > 0]
        if not falls:
            break
        fell, p = max(falls, key=lambda f: f[0])
        d = min(p["value"], (w["loss"] - cap) / fell)
        p["value"] = 0.0 if p["value"] - d < 0.005 else p["value"] - d
        sells[p["t"]] = sells.get(p["t"], 0.0) + d
    return sells


def orders(ps: List[Mapping], key: str, limit: float, mode: str = "fewest") -> dict:
    """The sales, largest first, and the account after them. Rounding up to whole shares can sell a
    holding that was cushioning a different day, so it goes round again until every day is inside."""
    from utils.action_plan import shares_to_shed
    after = [dict(p) for p in ps]
    sold: Dict[str, float] = {}
    n: Dict[str, float] = {}
    for _ in range(12):
        if worst(after, key)["loss"] <= max(0.0, limit) + 0.01:
            break
        sells = repair(after, key, limit, mode)
        for p in after:
            d = sells.get(p["t"], 0.0)
            if d < 0.005:
                continue
            shares = shares_to_shed(p["held"], p["price"], d)
            gone = shares >= p["held"]
            dollars = p["value"] if gone else min(p["value"], shares * p["price"])
            sold[p["t"]] = sold.get(p["t"], 0.0) + dollars
            n[p["t"]] = n.get(p["t"], 0.0) + shares
            p["value"] = 0.0 if gone else p["value"] - dollars
            p["held"] = p["held"] - shares
    out = [{"t": p["t"], "shares": min(p["held"], round(n[p["t"]], 3)), "held": p["held"], "price": p["price"], "dollars": sold[p["t"]]}
           for p in ps if sold.get(p["t"], 0) > 0]
    out.sort(key=lambda o: -o["dollars"])
    return {"orders": out, "after": after, "sold": sum(o["dollars"] for o in out), "loss": worst(after, key)["loss"]}



def stage_positions(positions: Iterable[Mapping], paths: Mapping[str, dict]) -> List[dict]:
    """Holdings in the shape both engines take, largest first. One with a known size but no
    price keeps its place in the total and is in no crash, so it lowers the coverage."""
    positions = list(positions)
    rows = [{"t": p["ticker"], "value": round(p["shares"] * p["price"], 2), "held": p["shares"], "price": round(p["price"], 4),
             "r": paths.get(p["ticker"]) or {}} for p in positions
            if p.get("shares") and p.get("price") and math.isfinite(p["shares"] * p["price"])]
    rows += [{"t": p["ticker"], "value": round(p["known_value"], 2), "held": 0, "price": 0, "r": {}} for p in positions
             if not p.get("price") and p.get("known_value")]
    return sorted(rows, key=lambda r: -r["value"])
