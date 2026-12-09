"""Research: sector-level bellwether catalysts, under the rule fixed in utils/event_study (2026-12-09).

    source /tmp/catalysts05/env.sh && python scripts/study_sectors.py

For each GICS sector and its bellwether (scripts/study_peers.BELLWETHER): the median
across the sector's stocks of each stock's ratio (|move beyond the S&P 500| on the
bellwether's report days over ordinary days; the stock's own earnings window and the
original seven releases' days left out; moves capped at the 99th percentile). A stock
counts if it has at least SECTOR_MIN_DAYS report days in the window: the claim is about
the sector, so per-stock noise averages out across its stocks.

p from SECTOR_FAKES fake calendars per sector (same count per year and weekday, from
ordinary days, shared by the sector's stocks); range from resampling the stocks; Holm
across the sectors. Then the same on rolling 10-year windows, each checked on the next
year (2015-2025). Writes $CATALYST_OUT/sectors.json. Research only.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import study_catalysts as sc  # noqa: E402
from study_peers import BELLWETHER  # noqa: E402
from utils import catalysts as cat  # noqa: E402
from utils import earnings_dates as ed  # noqa: E402
from utils import event_study as es  # noqa: E402

SECTOR_MIN_DAYS = 12
TRAIN = 10


def _fake_days(days: pd.DatetimeIndex, pool: pd.DatetimeIndex, rng, n: int) -> list:
    groups = pd.Series(1, index=pd.MultiIndex.from_arrays([days.year, days.weekday])).groupby(level=[0, 1]).sum()
    cands = {(y, w): pool[(pool.year == y) & (pool.weekday == w)] for (y, w) in groups.index}
    out = []
    for _ in range(n):
        picked = []
        for (y, w), k in groups.items():
            c = cands[(y, w)]
            if len(c):
                picked.append(rng.choice(c.asi8, size=min(int(k), len(c)), replace=False))
        out.append(pd.DatetimeIndex(np.sort(np.concatenate(picked))) if picked else pd.DatetimeIndex([]))
    return out


def _sector_window(stocks: dict, events: pd.DatetimeIndex, pool: pd.DatetimeIndex, lo_d, hi_d, rng,
                   n_fakes: int, caps=None):
    """Real median, fake medians, bootstrap range and per-stock caps for one sector in [lo_d, hi_d]."""
    ev = events[(events >= lo_d) & (events <= hi_d)]
    pl = pool[(pool >= lo_d) & (pool <= hi_d)]
    names, A, O, E, caps_out = [], [], [], [], {}
    for t, (moves, ordinary) in stocks.items():
        m = moves.loc[lo_d:hi_d].abs()
        if m.notna().sum() < 250:
            continue
        cap = caps[t] if caps and t in caps else float(np.nanpercentile(m.to_numpy(), es.CAP_PCT))
        m = m.clip(upper=cap)
        o = m.index.isin(ordinary) & m.notna().to_numpy()
        e = m.index.isin(ev) & m.notna().to_numpy()
        if e.sum() < SECTOR_MIN_DAYS or o.sum() < 2 * e.sum():
            continue
        names.append(t)
        A.append(m.to_numpy())
        O.append(o)
        E.append(e)
        caps_out[t] = cap
    if len(names) < 5:
        return None
    A = np.nan_to_num(np.vstack(A))
    O, E = np.vstack(O), np.vstack(E)
    idx = stocks[names[0]][0].loc[lo_d:hi_d].index
    s_all, n_all = (A * O).sum(1), O.sum(1)
    real = ((A * E).sum(1) / E.sum(1)) / (s_all / n_all)
    fakes = []
    for fd in _fake_days(ev, pl, rng, n_fakes):
        F = O & idx.isin(fd)[None, :]
        nf = F.sum(1)
        ok = nf >= max(3, SECTOR_MIN_DAYS // 2)
        if ok.sum() < 5:
            continue
        sf = (A * F).sum(1)
        r = (sf[ok] / nf[ok]) / ((s_all[ok] - sf[ok]) / (n_all[ok] - nf[ok]))
        fakes.append(float(np.median(r)))
    boots = [float(np.median(real[rng.integers(0, len(real), len(real))])) for _ in range(1000)]
    med = float(np.median(real))
    p = (1 + sum(f >= med for f in fakes)) / (1 + len(fakes))
    return {"median": med, "p": p, "lo": float(np.percentile(boots, 5)), "hi": float(np.percentile(boots, 95)),
            "stocks": len(names), "days": int(len(ev)), "fakes": len(fakes), "caps": caps_out,
            "per_stock": dict(zip(names, np.round(real, 3).tolist()))}


def _test_median(stocks, events, caps, lo_d, hi_d):
    rs = []
    for t, cap in caps.items():
        moves, ordinary = stocks[t]
        r = es.raw_ratio(moves.loc[lo_d:hi_d], events[(events >= lo_d) & (events <= hi_d)],
                         ordinary[(ordinary >= lo_d) & (ordinary <= hi_d)], cap)
        if r is not None:
            rs.append(r)
    return float(np.median(rs)) if len(rs) >= 5 else None


def run() -> dict:
    cal = sc._cal()
    rets = sc._returns([])
    idx = rets["SPY"].dropna().index
    earn = sc._earnings()
    uni = cat.universe()
    t1 = es.event_sets({k: v for k, v in cal.items() if k in es.TIER1}, idx)
    tier1 = pd.DatetimeIndex(sorted(set().union(*[set(t1[k]) for k in es.TIER1 if k in t1])))
    base = es.event_sets(cal, idx)["__ordinary_major__"]
    rng = np.random.default_rng(29)

    def prepare(sector, bdays, fit_lo=None, fit_hi=None):
        out = {}
        for t in [x for x in sc._universe() if x in rets and uni.get(x, ("", ""))[1] == sector and x != BELLWETHER[sector]]:
            inp = sc._inputs(t, rets, earn)
            if inp is None:
                continue
            stock, w = inp
            excl = w[1] if w else pd.DatetimeIndex([])
            ordinary = base.difference(excl).difference(bdays)
            fit = ordinary if fit_lo is None else ordinary[(ordinary >= fit_lo) & (ordinary <= fit_hi)]
            moves = es.beyond_market(stock, rets["SPY"], fit)
            if moves.empty:
                continue
            moves.loc[moves.index.intersection(excl)] = np.nan
            out[t] = (moves.reindex(idx), ordinary)
        return out

    full, windows = {}, {}
    bdays_all = {}
    for sector, b in BELLWETHER.items():
        f = earn.get(b)
        bd = ed.days(f, idx).difference(tier1) if f else pd.DatetimeIndex([])
        bdays_all[sector] = bd
        if len(bd) < es.MIN_EVENTS:
            full[sector] = None
            continue
        stocks = prepare(sector, bd)
        pool = base.difference(bd)
        res = _sector_window(stocks, bd, pool, idx.min(), idx.max(), rng, es.SECTOR_FAKES)
        full[sector] = res
        print(sector, b, {k: (round(v, 4) if isinstance(v, float) else v) for k, v in (res or {}).items()
                          if k not in ("caps", "per_stock")}, flush=True)
        # Rolling windows: market fit and caps from the training years only.
        rows = []
        for y in range(2015, 2026):
            tr0, tr1 = pd.Timestamp(f"{y - TRAIN}-01-01"), pd.Timestamp(f"{y - 1}-12-31")
            st = prepare(sector, bd, tr0, tr1)
            tr = _sector_window(st, bd, pool, tr0, tr1, rng, es.SECTOR_FAKES)
            if tr is None:
                continue
            test = _test_median(st, bd, tr["caps"], pd.Timestamp(f"{y}-01-01"), pd.Timestamp(f"{y}-12-31"))
            rows.append({"year": y, "median": round(tr["median"], 3), "p": tr["p"], "lo": round(tr["lo"], 3),
                         "test": round(test, 3) if test is not None else None})
        windows[sector] = rows

    tested = {s: r for s, r in full.items() if r}
    holm_full = es.holm({s: r["p"] for s, r in tested.items()})
    out = {"rule": {"fakes": es.SECTOR_FAKES, "p_max": es.P_MAX, "lo_min": es.LO_MIN, "holm_alpha": es.ALPHA,
                    "windows_min": es.SECTOR_WINDOWS_MIN, "held_min": es.STATUS_HELD_MIN,
                    "min_days_per_stock": SECTOR_MIN_DAYS, "train_years": TRAIN},
           "sectors": {}}
    for s, r in full.items():
        if not r:
            out["sectors"][s] = {"bellwether": BELLWETHER[s], "status": "not_shown", "reason": "too few report days"}
            continue
        passes = es.sector_passes(r["p"], r["lo"], holm_full[s])
        # Holm across sectors inside each window too.
        win = windows.get(s, [])
        passed_windows = []
        for w in win:
            same_year = {ss: next((x for x in windows.get(ss, []) if x["year"] == w["year"]), None) for ss in tested}
            h = es.holm({ss: x["p"] for ss, x in same_year.items() if x})
            if es.sector_passes(w["p"], w["lo"], h.get(s, False)) and w["test"] is not None:
                passed_windows.append(w)
        held = (sum(w["test"] > 1 for w in passed_windows) / len(passed_windows)) if passed_windows else None
        out["sectors"][s] = {
            "bellwether": BELLWETHER[s], "median": round(r["median"], 3), "lo": round(r["lo"], 3), "hi": round(r["hi"], 3),
            "p": round(r["p"], 4), "holm": bool(holm_full[s]), "stocks": r["stocks"], "days": r["days"],
            "full_sample_passes": passes, "windows": win, "windows_passed": len(passed_windows),
            "held_up": round(held, 3) if held is not None else None,
            "test_median_all_windows": round(float(np.median([w["test"] for w in win if w["test"] is not None])), 3)
            if any(w["test"] is not None for w in win) else None,
            "status": es.sector_status(passes, len(passed_windows), held),
            "top": sorted(r["per_stock"].items(), key=lambda kv: -kv[1])[:12]}
    (sc.OUT / "sectors.json").write_text(json.dumps(out, indent=1))
    for s, v in out["sectors"].items():
        print(s, {k: v.get(k) for k in ("bellwether", "median", "lo", "p", "holm", "full_sample_passes",
                                         "windows_passed", "held_up", "test_median_all_windows", "status")}, flush=True)
    return out


if __name__ == "__main__":
    run()
