# utils/earnings_dates.py
# Unstructured Alpha — when each company reported its results, from SEC EDGAR
#
# Catalysts need earnings dates twice: earnings days must be left out of every
# macro event's estimate (a company that reports in the same week each quarter
# otherwise lends its earnings moves to whatever release shares the day), and
# earnings are a catalyst in their own right.
#
# SOURCE: the company's own Form 8-K, Item 2.02 ("Results of Operations and
# Financial Condition"), from EDGAR's submissions feed. EDGAR stamps each
# filing's acceptance time, so the trading day that first carries the news is
# known, not guessed:
#   * accepted before the 4pm New York close on a trading day -> that day;
#   * at or after the close, or on a non-trading day -> the next trading day.
# Some companies file the 8-K an hour or so after their press release, so the
# EXCLUSION window is the acceptance day and the next trading day; the
# reaction day itself is what the timestamp says.
#
# RULES
#   * Only Item 2.02 8-Ks (not amendments). A company with none in a period has
#     no dates there; nothing is inferred from a usual cadence.
#   * Funds file no 8-Ks: they simply have no earnings dates.

from __future__ import annotations

import gzip
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional
from zoneinfo import ZoneInfo

import pandas as pd

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS = "https://data.sec.gov/submissions/{name}"
USER_AGENT = "UnstructuredAlpha/1.0 research@unstructuredalpha.com"   # utils/sec_xbrl.py's
NY = ZoneInfo("America/New_York")
SNAPSHOT = Path(__file__).resolve().parent / "data" / "earnings_dates.json.gz"
START = "2014-10-01"

Getter = Callable[[str], str]


def http_get(url: str, *, timeout: float = 30.0, attempts: int = 4) -> str:
    """SEC asks for at most 10 requests a second and a declared client: both kept."""
    import requests
    err: Optional[Exception] = None
    for i in range(attempts):
        time.sleep(0.12)
        try:
            r = requests.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
            if r.status_code == 404:
                return ""
            if r.status_code < 500 and r.status_code != 429:
                r.raise_for_status()
                return r.text
            err = requests.HTTPError(f"{r.status_code} from {url[:80]}")
        except (requests.ConnectionError, requests.Timeout) as exc:
            err = exc
        time.sleep(2 * 2 ** i)
    raise err  # type: ignore[misc]


def cik_map(get: Getter = http_get) -> Dict[str, int]:
    """{ticker: CIK}, tickers in Yahoo form (BRK-B)."""
    data = json.loads(get(TICKERS_URL) or "{}")
    out: Dict[str, int] = {}
    for row in data.values():
        t = str(row["ticker"]).upper().replace(".", "-")
        out.setdefault(t, int(row["cik_str"]))
    return out


def _results(block: dict) -> List[dict]:
    out = []
    forms, items = block.get("form", []), block.get("items", [])
    for i, form in enumerate(forms):
        if form == "8-K" and "2.02" in str(items[i] if i < len(items) else "").split(","):
            out.append({"filed": block["filingDate"][i], "accepted": block["acceptanceDateTime"][i]})
    return out


def filings(cik: int, get: Getter = http_get, start: str = START, older: bool = True) -> List[dict]:
    """Item 2.02 8-Ks since `start`: {filed, accepted (UTC ISO)}, oldest first.

    older=False reads only EDGAR's recent block (a company's last ~1,000 filings,
    years for most): the weekly refresh, merged over the bundled history."""
    raw = get(SUBMISSIONS.format(name=f"CIK{cik:010d}.json"))
    if not raw:
        return []
    d = json.loads(raw)
    rows = _results(d.get("filings", {}).get("recent", {}))
    for f in (d.get("filings", {}).get("files", []) if older else []):
        if f.get("filingTo", "") >= start:
            older = get(SUBMISSIONS.format(name=f["name"]))
            if older:
                rows += _results(json.loads(older))
    rows = [r for r in rows if r["filed"] >= start]
    return sorted({r["accepted"]: r for r in rows}.values(), key=lambda r: r["accepted"])


def ny_time(accepted: str) -> datetime:
    """EDGAR's acceptanceDateTime is UTC ('2026-11-02T21:30:23.000Z'); New York time."""
    d = datetime.fromisoformat(accepted.replace("Z", "+00:00"))
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(NY)


def reaction_day(accepted: str, trading_days: pd.DatetimeIndex) -> Optional[pd.Timestamp]:
    """The first trading day whose close-to-close return carries the filing."""
    t = ny_time(accepted)
    day = pd.Timestamp(t.date())
    idx = trading_days.sort_values()
    pos = idx.searchsorted(day, side="left")
    if pos >= len(idx):
        return None
    if idx[pos] == day and (t.hour, t.minute) >= (16, 0):
        pos += 1
    return idx[pos] if pos < len(idx) else None


def days(rows: Iterable[dict], trading_days: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Reaction days for a company's filings."""
    out = {reaction_day(r["accepted"], trading_days) for r in rows}
    return pd.DatetimeIndex(sorted(d for d in out if d is not None))


def exclusion(rows: Iterable[dict], trading_days: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """The trading day carrying the acceptance date and the one after: left out of macro estimates."""
    idx = trading_days.sort_values()
    out = set()
    for r in rows:
        day = pd.Timestamp(ny_time(r["accepted"]).date())
        pos = idx.searchsorted(day, side="left")
        out.update(idx[pos:pos + 2])
    return pd.DatetimeIndex(sorted(out))


def load_snapshot(path: Path = SNAPSHOT) -> Dict[str, List[dict]]:
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return json.load(fh).get("filings", {})
    except Exception:
        return {}


def write_snapshot(by_ticker: Dict[str, List[dict]], path: Path = SNAPSHOT) -> None:
    slim = {t: [{"accepted": r["accepted"]} for r in rows] for t, rows in sorted(by_ticker.items()) if rows}
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump({"generated": datetime.now(timezone.utc).isoformat()[:19], "source": "SEC EDGAR 8-K Item 2.02",
                   "filings": slim}, fh, separators=(",", ":"))


def merge(*lists: Iterable[dict]) -> List[dict]:
    by = {}
    for rows in lists:
        for r in rows:
            by[r["accepted"]] = {"accepted": r["accepted"]}
    return [by[k] for k in sorted(by)]


MIN_COVERAGE = 0.8      # filings / quarters traded


def coverage_ok(rows: Iterable[dict], trading_days: pd.DatetimeIndex) -> bool:
    """Whether a company's Item 2.02 filings cover its trading history well enough to clean
    its macro figures: at least 80% of the quarters it traded, and at least two filings in
    every full calendar year. Foreign issuers (6-K), companies that announce results under
    another item, and companies whose SEC registrant changed (a new holding company) fail,
    and are left unranked rather than measured with their earnings days left in."""
    rows = list(rows)
    if not len(trading_days) or not rows:
        return False
    first, last = trading_days.min(), trading_days.max()
    quarters = max(1.0, (last - first).days / 91.3)
    if len(rows) < MIN_COVERAGE * quarters:
        return False
    per_year: Dict[int, int] = {}
    for r in rows:
        y = ny_time(r["accepted"]).year
        per_year[y] = per_year.get(y, 0) + 1
    full = range(first.year + (first.dayofyear > 7), last.year if last.dayofyear < 358 else last.year + 1)
    return all(per_year.get(y, 0) >= 2 for y in full)
