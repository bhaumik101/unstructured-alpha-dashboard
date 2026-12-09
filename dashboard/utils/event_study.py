# utils/event_study.py
# Unstructured Alpha — how much has something moved on an event's days?
#
# Step 2 of the catalyst system (docs/CATALYSTS.md). For a daily series (a
# stock's move beyond the market, or a force's daily change) and an event
# type's dates from utils/event_calendar, measure how large the moves were on
# event days against ordinary days, and how sure that is.
#
# METHOD
#   * Event day: the first trading day on or after the release. Every release
#     here lands before the 4pm close, so that day's return contains it.
#   * A stock's move beyond the market: its daily return less alpha + beta x
#     the S&P 500's, with alpha and beta fitted on ORDINARY days only, so the
#     events being measured cannot shape the adjustment.
#   * Reaction: mean |move| on event days / mean |move| on ordinary days, with
#     every move first capped at the 99th percentile of all days' |move|. The
#     cap keeps a rare earnings-sized day (earnings dates arrive in step 4) from
#     driving the figure; a mean rather than a median because rates and spreads
#     move in 0.01-point steps, where a median can only take a few values.
#   * Significance by placebo, not by a distribution assumption: the same
#     statistic on many random sets of ordinary days, the same size and the
#     same weekdays as the events (jobs reports are Fridays, EIA Wednesdays,
#     and volatility differs by weekday). p = share of placebo sets that reach
#     the observed ratio. One-sided: the question is whether events move it MORE.
#   * Range: a bootstrap over event days and ordinary days, 5th to 95th percentile.
#   * Days on which two major events coincide are left out of both, so one
#     event's effect is not credited to another.
#   * A company's own earnings days (utils/earnings_dates: the 8-K's acceptance
#     day and the next) are left out of every macro estimate for that stock.
#     Until 2026-12-07 they were not, and companies that report in the same week
#     every quarter lent their earnings moves to GDP, FOMC and jobs days.
#
# Pure functions of arrays; nothing here fetches.

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence

import numpy as np
import pandas as pd

N_PERM = 5000           # placebo draws: enough to resolve P_MAX (a p of 0.002 needs at most ~10 exceedances)
N_BOOT = 1000
MIN_EVENTS = 24          # fewer past occurrences than this and no figure is shown
CAP_PCT = 99             # |moves| capped at this percentile of all days before averaging
ALPHA = 0.05
# Monthly-or-rarer events: a day on which two coincide is dropped from both.
# The weekly ones (EIA crude, jobless claims) are handled on their own.
# Since 2026-12-07 the family includes the candidates added to the calendar.
MAJOR = ("cpi", "jobs", "pce", "gdp", "retail", "ppi", "fomc",
         "jolts", "durables", "housing", "indpro", "newhome", "fomc_minutes", "opex", "quad_witching")
# The original releases (step 2) only clash with each other: the candidates added
# later must not cut their samples (retail sales and housing starts share mid-month
# days, and dropping every shared day left retail with a third of its history). A
# candidate's day is dropped if it shares the day with ANY other release, so a
# candidate never borrows another event's move.
TIER1 = ("cpi", "jobs", "pce", "gdp", "retail", "ppi", "fomc")

# The rule a stock's reaction must pass to be shown as a catalyst, calibrated in
# docs/RESEARCH_CATALYSTS.md against fake calendars and a walk-forward test:
# Holm across the event types at 5%, AND placebo p <= P_MAX, AND the range's
# lower end above LO_MIN. On fake calendars 0.55% of pairs passed (worst 1.2%)
# against 3.5% on the real one; passing pairs held up in the next year 71% of
# the time (median 1.17x), against 48% for pairs that did not pass.
P_MAX = 0.002
LO_MIN = 1.05


# Which event types may be shown as single-stock catalysts, from the research:
# few false positives on fake calendars, and enough out-of-sample evidence.
STATUS_FALSE_MAX = 0.10      # fake-calendar passes / real passes
STATUS_HELD_MIN = 0.65       # passing pairs whose test-window reaction was above 1x
STATUS_PAIRS_MIN = 50
STATUS_WINDOWS_MIN = 3       # separate test windows; fewer and the type is only provisional


def event_status(false_share: Optional[float], held_up: Optional[float], pairs: int, windows: int) -> str:
    """'validated', 'provisional' or 'not_shown' for an event type."""
    if false_share is None or false_share > STATUS_FALSE_MAX or held_up is None or held_up < STATUS_HELD_MIN \
            or pairs < STATUS_PAIRS_MIN:
        return "not_shown"
    return "validated" if windows >= STATUS_WINDOWS_MIN else "provisional"


def is_catalyst(r: "Reaction", holm_passed: bool) -> bool:
    """Whether a measured reaction clears the calibrated bar."""
    return bool(holm_passed and r is not None and r.p <= P_MAX and r.lo > LO_MIN)


@dataclass
class Reaction:
    ratio: float          # mean capped |move| on event days / on ordinary days
    lo: float             # bootstrap 5th percentile of the ratio
    hi: float             # bootstrap 95th percentile
    p: float              # one-sided placebo p-value
    n_events: int
    n_ordinary: int

    def as_dict(self) -> dict:
        return {"ratio": round(self.ratio, 3), "lo": round(self.lo, 3), "hi": round(self.hi, 3),
                "p": round(self.p, 4), "n_events": self.n_events, "n_ordinary": self.n_ordinary}


def align(dates: Iterable[str], index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Each date moved to the first trading day in `index` on or after it; dates past the end dropped."""
    idx = index.sort_values()
    days = pd.DatetimeIndex(pd.to_datetime(list(dates)))
    pos = idx.searchsorted(days, side="left")
    keep = pos < len(idx)
    return pd.DatetimeIndex(sorted(set(idx[pos[keep]])))


def event_sets(calendar: Dict[str, List[dict]], index: pd.DatetimeIndex,
               start: Optional[pd.Timestamp] = None, end: Optional[pd.Timestamp] = None,
               exclude: Iterable = ()) -> Dict[str, pd.DatetimeIndex]:
    """Trading days per event type (released dates only), with coinciding major events removed.

    Returns the per-type sets and "__ordinary__": trading days with no event of
    any type, and none of `exclude` (a placebo run passes the real event days,
    so real reactions cannot sit in its baseline)."""
    sets: Dict[str, pd.DatetimeIndex] = {}
    for key, rows in calendar.items():
        d = align([r["date"] for r in rows if r.get("kind", "released") == "released"], index)
        if start is not None:
            d = d[d >= start]
        if end is not None:
            d = d[d <= end]
        sets[key] = d
    counts = pd.Series(0, index=index)
    tier1 = pd.Series(0, index=index)
    for key in MAJOR:
        if key in sets:
            counts.loc[sets[key]] += 1
            if key in TIER1:
                tier1.loc[sets[key]] += 1
    clash = set(counts.index[counts > 1])
    clash1 = set(tier1.index[tier1 > 1])
    out = {}
    for key, d in sets.items():
        if key in TIER1:
            out[key] = pd.DatetimeIndex([x for x in d if x not in clash1])
        elif key in MAJOR:
            out[key] = pd.DatetimeIndex([x for x in d if x not in clash])
        else:   # a weekly event: leave out its days that carry a major event
            out[key] = pd.DatetimeIndex([x for x in d if counts.get(x, 0) == 0])
    if isinstance(exclude, dict):           # {"all": days, "major": days}, from real_event_days()
        excl_all = set(pd.DatetimeIndex(list(exclude.get("all", ()))))
        excl_major = set(pd.DatetimeIndex(list(exclude.get("major", ()))))
    else:
        excl_all = excl_major = set(pd.DatetimeIndex(list(exclude)))
    any_event = (set().union(*[set(d) for d in sets.values()]) if sets else set()) | excl_all
    major_event = set().union(*[set(sets[k]) for k in MAJOR if k in sets]) | excl_major
    lo = start if start is not None else index.min()
    hi = end if end is not None else index.max()
    out["__ordinary__"] = pd.DatetimeIndex([x for x in index if x not in any_event and lo <= x <= hi])
    # For the major releases EIA days count as ordinary: every Wednesday is an EIA
    # day, and FOMC and many CPI days are Wednesdays, which could not otherwise be
    # matched by weekday. (For an energy stock this can only make a reaction harder to find.)
    out["__ordinary_major__"] = pd.DatetimeIndex([x for x in index if x not in major_event and lo <= x <= hi])
    return out


def baseline(sets: Dict[str, pd.DatetimeIndex], key: str) -> pd.DatetimeIndex:
    """The ordinary days an event type is compared with."""
    return sets["__ordinary_major__"] if key in MAJOR else sets["__ordinary__"]


def beyond_market(stock: pd.Series, market: pd.Series, ordinary: pd.DatetimeIndex) -> pd.Series:
    """Daily return beyond alpha + beta x market, the fit on ordinary days only."""
    frame = pd.concat({"y": stock, "m": market}, axis=1).dropna()
    fit = frame.loc[frame.index.intersection(ordinary)]
    if len(fit) < 60:
        return pd.Series(dtype=float)
    X = np.column_stack([np.ones(len(fit)), fit["m"].to_numpy()])
    a, b = np.linalg.lstsq(X, fit["y"].to_numpy(), rcond=None)[0]
    return frame["y"] - a - b * frame["m"]


def reaction(moves: pd.Series, events: pd.DatetimeIndex, ordinary: pd.DatetimeIndex,
             rng: np.random.Generator, n_perm: int = N_PERM, n_boot: int = N_BOOT,
             cap_pct: Optional[float] = CAP_PCT) -> Optional[Reaction]:
    """How much larger |moves| were on event days than on ordinary days, with a placebo p-value and a range.

    cap_pct None: no cap (earnings, whose days ARE the largest moves)."""
    s = moves.dropna().abs()
    if len(s) and cap_pct is not None:
        s = s.clip(upper=float(np.percentile(s.to_numpy(), cap_pct)))
    ev = s.reindex(events).dropna()
    od = s.reindex(ordinary).dropna()
    if len(ev) < MIN_EVENTS or len(od) < 2 * len(ev):
        return None
    base = float(np.mean(od.to_numpy()))
    if base <= 0:
        return None
    ratio = float(np.mean(ev.to_numpy())) / base

    # Placebo: ordinary days drawn with the events' weekday mix.
    od_vals = od.to_numpy()
    od_wd = od.index.weekday.to_numpy()
    need = pd.Series(ev.index.weekday).value_counts()
    draws = []
    for wd, k in need.items():
        pool = np.flatnonzero(od_wd == wd)
        if len(pool) < k:
            pool = np.arange(len(od_vals))              # too few of that weekday: fall back to all
        draws.append(rng.choice(pool, size=(n_perm, k), replace=True))
    picks = np.concatenate(draws, axis=1)
    placebo = np.mean(od_vals[picks], axis=1) / base
    p = float((1 + np.sum(placebo >= ratio)) / (1 + n_perm))

    # Range: resample both groups.
    ev_vals = ev.to_numpy()
    b_ev = np.mean(ev_vals[rng.integers(0, len(ev_vals), size=(n_boot, len(ev_vals)))], axis=1)
    b_od = np.mean(od_vals[rng.integers(0, len(od_vals), size=(n_boot, len(od_vals)))], axis=1)
    boots = b_ev / b_od
    return Reaction(ratio, float(np.percentile(boots, 5)), float(np.percentile(boots, 95)), p,
                    len(ev_vals), len(od_vals))


def raw_ratio(moves: pd.Series, events: pd.DatetimeIndex, ordinary: pd.DatetimeIndex,
              cap: Optional[float] = None) -> Optional[float]:
    """The reaction ratio alone, for a short window (a single test year) with too few events
    for its own placebo test. cap: the |move| cap from the training window, so a test year is
    scored the same way it was measured."""
    s = moves.dropna().abs()
    if cap is not None:
        s = s.clip(upper=cap)
    ev, od = s.reindex(events).dropna(), s.reindex(ordinary).dropna()
    if len(ev) < 4 or len(od) < 20 or float(od.mean()) <= 0:
        return None
    return float(ev.mean()) / float(od.mean())


def holm(pvals: Dict[str, float], alpha: float = ALPHA) -> Dict[str, bool]:
    """Holm's step-down: which hypotheses are rejected, family-wise error <= alpha."""
    order = sorted(pvals, key=pvals.get)
    out = {k: False for k in pvals}
    m = len(order)
    for i, k in enumerate(order):
        if pvals[k] <= alpha / (m - i):
            out[k] = True
        else:
            break
    return out


def placebo_calendar(calendar: Dict[str, List[dict]], index: pd.DatetimeIndex,
                     rng: np.random.Generator) -> Dict[str, List[dict]]:
    """A fake calendar for the null test: for each event type, the same number of
    dates in each year, on the same weekdays, drawn only from days with NO real
    event. Shared by every stock, so running the whole pipeline on it measures
    the real false-positive rate, cross-stock correlation included."""
    real = event_sets(calendar, index)
    out = {}
    for key in calendar:
        ordinary = baseline(real, key)
        pool = pd.DataFrame({"d": ordinary, "y": ordinary.year, "w": ordinary.weekday})
        days = real.get(key, pd.DatetimeIndex([]))
        picked = []
        for (y, w), n in pd.Series(1, index=pd.MultiIndex.from_arrays([days.year, days.weekday])).groupby(level=[0, 1]).sum().items():
            cand = pool[(pool.y == y) & (pool.w == w)]["d"].to_numpy()
            if len(cand) < n:
                # No ordinary day of that weekday (every Wednesday is an EIA day): same year,
                # any weekday. EIA's reaction therefore cannot be told from a Wednesday effect.
                cand = pool[(pool.y == y) & ~pool.d.isin(picked)]["d"].to_numpy()
            picked += list(rng.choice(cand, size=min(int(n), len(cand)), replace=False))
        out[key] = [{"date": pd.Timestamp(d).date().isoformat(), "kind": "released"} for d in sorted(picked)]
    return out


def real_event_days(calendar: Dict[str, List[dict]], index: pd.DatetimeIndex) -> dict:
    """The real event days a placebo run must keep out of its baselines:
    {"all": any event, "major": a major release}. Pass as event_sets(exclude=...)."""
    s = event_sets(calendar, index)
    return {"all": index.difference(s["__ordinary__"]), "major": index.difference(s["__ordinary_major__"])}


# ── sector-level claims (2026-12-09) ───────────────────────────────────────
# "On the bellwether's report day, this SECTOR's stocks move more" is one claim per sector,
# tested on dates shared by all its stocks. Fixed before running it (docs/RESEARCH_CATALYSTS.md):
#   figure  = median across the sector's stocks of each stock's ratio on the report days;
#   p       = share of SECTOR_FAKES fake calendars (same count per year and weekday, from
#             ordinary days, shared by the sector) whose median reaches the real one;
#   range   = 5th-95th percentile of the median, resampling the sector's stocks;
#   shown   = Holm across the sectors tested at ALPHA, p <= P_MAX, range low end > LO_MIN
#             (the per-stock thresholds), AND held up on later years: the rule passed in at
#             least SECTOR_WINDOWS_MIN training windows (10 years each) and the next year's
#             sector median stayed above 1x in at least STATUS_HELD_MIN of them.
SECTOR_FAKES = 1000
SECTOR_WINDOWS_MIN = 5


def sector_passes(p: float, lo: float, holm_passed: bool) -> bool:
    return bool(holm_passed and p <= P_MAX and lo > LO_MIN)


def sector_status(full_sample_passes: bool, windows_passed: int, held_up: Optional[float]) -> str:
    if not full_sample_passes or held_up is None or windows_passed < SECTOR_WINDOWS_MIN or held_up < STATUS_HELD_MIN:
        return "not_shown"
    return "validated"
