"""Research: how much have forces and stocks moved on scheduled event days? (catalysts step 2)

    python scripts/study_catalysts.py forces          # sanity check: events vs the forces they should move
    python scripts/study_catalysts.py stocks [N]      # stock reactions, N stocks (default: all measured)
    python scripts/study_catalysts.py null [N]        # the same on shifted fake calendars: false-positive rate
    python scripts/study_catalysts.py walkforward [N] # measured on 4 years, checked on the 5th

Method in utils/event_study.py; dates from utils/event_calendar.py. Writes JSON
under /tmp/catalysts/. Research only: nothing here runs in the app.
"""

from __future__ import annotations

import json
import logging
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
logging.disable(logging.WARNING)
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from utils import event_calendar as ec  # noqa: E402
from utils import event_study as es  # noqa: E402

OUT = Path("/tmp/catalysts")
OUT.mkdir(exist_ok=True)
START, END = "2015-01-01", "2026-12-05"


def _cal():
    return {k: v for k, v in ec.load_snapshot().items()}


def forces() -> dict:
    from utils import exposure as ex
    cal = _cal()
    rng = np.random.default_rng(7)
    out = {}
    for f in ex.FACTORS:
        s = ex.fetch_fred_public(f.series_id, START, END)
        s = pd.to_numeric(s, errors="coerce").dropna()
        s.index = pd.DatetimeIndex(s.index)
        ch = s.diff() if f.transform == "diff" else s.pct_change()
        ch = ch.dropna()
        sets = es.event_sets(cal, ch.index)
        row = {}
        for key in cal:
            r = es.reaction(ch, sets[key], sets["__ordinary__"], rng)
            row[key] = r.as_dict() if r else None
        out[f.key] = row
        print(f"{f.key:10} " + "  ".join(f"{k}:{(v['ratio'] if v else float('nan')):.2f}{'*' if v and v['p'] < 0.01 else ' '}"
                                         for k, v in row.items()), flush=True)
    (OUT / "forces.json").write_text(json.dumps(out, indent=1))
    return out


def _universe(n=None):
    from cron.measure_library import load_constituents, load_midcaps
    from utils.funds import load_funds
    names = list(dict.fromkeys(t for t, _ in load_constituents() + load_midcaps() + load_funds()))
    return names[:n] if n else names


def _returns(tickers):
    """Daily returns, cached under /tmp/catalysts/prices.pkl."""
    from utils.fetchers import fetch_prices_batch
    cache = OUT / "prices.pkl"
    have = pd.read_pickle(cache) if cache.exists() else pd.DataFrame()
    need = [t for t in tickers + ["SPY"] if t not in have.columns]
    for i in range(0, len(need), 60):
        got = fetch_prices_batch(tuple(need[i:i + 60]), START, END) or {}
        cols = {t: pd.Series(s).astype(float) for t, s in got.items() if s is not None and len(s)}
        if cols:
            have = pd.concat([have, pd.DataFrame(cols)], axis=1)
            have.to_pickle(cache)
        print(f"prices {min(i + 60, len(need))}/{len(need)}", flush=True)
    have.index = pd.DatetimeIndex(have.index).tz_localize(None) if have.index.tz is not None else pd.DatetimeIndex(have.index)
    return have.sort_index().pct_change(fill_method=None)


def measure(rets, cal, tickers, start=None, end=None, seed=11, n_perm=es.N_PERM, n_boot=es.N_BOOT, exclude=()):
    """Per ticker and event type: the reaction, and whether it survives Holm across the event types."""
    rng = np.random.default_rng(seed)
    idx = rets["SPY"].dropna().index
    sets = es.event_sets(cal, idx, start, end, exclude=exclude)
    keys = [k for k in cal]
    out = {}
    for t in tickers:
        if t not in rets or t == "SPY":
            continue
        moves = es.beyond_market(rets[t], rets["SPY"], sets["__ordinary__"])
        if moves.empty:
            continue
        rows = {k: es.reaction(moves, sets[k], es.baseline(sets, k), rng, n_perm, n_boot) for k in keys}
        rows = {k: r for k, r in rows.items() if r}
        if not rows:
            continue
        passed = es.holm({k: r.p for k, r in rows.items()})
        out[t] = {k: {**r.as_dict(), "holm": bool(passed[k])} for k, r in rows.items()}
    return out


def stocks(n=None) -> dict:
    cal, tickers = _cal(), _universe(n)
    rets = _returns(tickers)
    res = measure(rets, cal, tickers)
    (OUT / "stocks.json").write_text(json.dumps(res))
    _summary("real calendar", res)
    return res


def _summary(label, res):
    from collections import Counter
    pairs = [(t, k, r) for t, rs in res.items() for k, r in rs.items()]
    hits = Counter(k for t, k, r in pairs if r["holm"] and r["ratio"] > 1)
    tested = Counter(k for t, k, r in pairs)
    print(f"[{label}] {len(res)} tickers, {len(pairs)} pairs; Holm-significant amplified reactions: "
          f"{sum(hits.values())} ({sum(hits.values()) / max(1, len(pairs)):.1%})", flush=True)
    for k in sorted(tested):
        meds = sorted(r["ratio"] for t, kk, r in pairs if kk == k)
        print(f"   {k:10} {hits[k]:4}/{tested[k]:4} significant  median ratio {meds[len(meds) // 2]:.2f}", flush=True)


def null(n=200, fakes=10) -> dict:
    """The pipeline on shifted fake calendars: how often it finds a 'reaction' to dates that mean nothing."""
    cal = _cal()
    rng = np.random.default_rng(23)
    tickers = list(rng.choice(_universe(), size=min(n, len(_universe())), replace=False))
    rets = _returns(tickers)
    real = measure(rets, cal, tickers, n_perm=1000, n_boot=50)
    _summary("real calendar, same tickers", real)
    rates, fake_pairs = [], []
    idx = rets["SPY"].dropna().index
    real_days = es.real_event_days(cal, idx)
    for i in range(fakes):
        fake = measure(rets, es.placebo_calendar(cal, idx, rng), tickers, seed=100 + i, n_perm=1000, n_boot=50,
                       exclude=real_days)
        pairs = [r for rs in fake.values() for r in rs.values()]
        rate = sum(r["holm"] and r["ratio"] > 1 for r in pairs) / max(1, len(pairs))
        rates.append(rate)
        fake_pairs.append([{"t": t, "k": k, **r} for t, rs in fake.items() for k, r in rs.items()])
        print(f"[fake calendar {i + 1}] Holm-significant amplified: {rate:.2%} of {len(pairs)} pairs", flush=True)
    real_pairs = [r for rs in real.values() for r in rs.values()]
    out = {"tickers": len(tickers), "real_rate": sum(r["holm"] and r["ratio"] > 1 for r in real_pairs) / max(1, len(real_pairs)),
           "fake_rates": rates, "fake_mean": float(np.mean(rates))}
    (OUT / "null.json").write_text(json.dumps(out, indent=1))
    (OUT / "null_pairs.json").write_text(json.dumps({"real": [{"t": t, "k": k, **r} for t, rs in real.items()
                                                              for k, r in rs.items()], "fakes": fake_pairs}))
    print(json.dumps(out), flush=True)
    return out


def walkforward(n=None, years=range(2021, 2026), train_years=4, keys=None, tag="", test_years=1) -> dict:
    """Measured on the `train_years` before each test year, checked on the test year itself.
    keys: event types to keep (GDP, quarterly, needs train_years=6 to reach 24 releases)."""
    cal, tickers = _cal(), _universe(n)
    if keys:
        cal = {k: v for k, v in cal.items() if k in keys or k in es.MAJOR}   # all majors still define clashes
    rets = _returns(tickers)
    idx = rets["SPY"].dropna().index
    folds, pairs = [], []
    for y in years:
        tr0, tr1 = pd.Timestamp(f"{y - train_years}-01-01"), pd.Timestamp(f"{y - 1}-12-31")
        te0, te1 = pd.Timestamp(f"{y}-01-01"), pd.Timestamp(f"{y + test_years - 1}-12-31")
        train = measure(rets, cal, tickers, tr0, tr1, seed=y, n_perm=1000, n_boot=50)
        tr_sets, te_sets = es.event_sets(cal, idx, tr0, tr1), es.event_sets(cal, idx, te0, te1)
        for t, rs in train.items():
            moves = es.beyond_market(rets[t], rets["SPY"], tr_sets["__ordinary__"])   # fit on training days only
            cap = float(np.percentile(moves.loc[tr0:tr1].dropna().abs(), es.CAP_PCT))
            for k, r in rs.items():
                if keys and k not in keys:
                    continue
                test = es.raw_ratio(moves.loc[te0:te1], te_sets[k], es.baseline(te_sets, k), cap)
                if test is not None:
                    pairs.append({"year": y, "t": t, "k": k, "train": r["ratio"], "sig": r["holm"] and r["ratio"] > 1,
                                  "p": r["p"], "lo": r["lo"], "holm": r["holm"], "test": test})
        print(f"fold {y}: {sum(1 for p in pairs if p['year'] == y)} pairs", flush=True)

    def share(rows):
        return {"pairs": len(rows), "test_above_1": round(sum(p["test"] > 1 for p in rows) / max(1, len(rows)), 3),
                "median_test": round(float(np.median([p["test"] for p in rows])), 3) if rows else None}
    from scipy.stats import spearmanr
    out = {"significant_in_training": share([p for p in pairs if p["sig"]]),
           "not_significant": share([p for p in pairs if not p["sig"]]),
           "spearman_train_test": round(float(spearmanr([p["train"] for p in pairs], [p["test"] for p in pairs])[0]), 3),
           "by_event": {k: {"sig": share([p for p in pairs if p["k"] == k and p["sig"]]),
                            "not": share([p for p in pairs if p["k"] == k and not p["sig"]])}
                        for k in sorted({p["k"] for p in pairs})},
           "by_year": {y: share([p for p in pairs if p["year"] == y and p["sig"]]) for y in years}}
    (OUT / f"walkforward{tag}.json").write_text(json.dumps(out, indent=1))
    (OUT / f"walkforward{tag}_pairs.json").write_text(json.dumps(pairs))
    print(json.dumps(out, indent=1), flush=True)
    return out


def market() -> dict:
    """The S&P 500's own reaction to each event type: the move every stock shares."""
    cal = _cal()
    rets = _returns([])
    rng = np.random.default_rng(31)
    spy = rets["SPY"].dropna()
    sets = es.event_sets(cal, spy.index)
    out = {}
    for k in cal:
        r = es.reaction(spy, sets[k], es.baseline(sets, k), rng, n_perm=5000)
        out[k] = r.as_dict() if r else None
        print(f"S&P 500 on {k:10} days: {out[k]}", flush=True)
    (OUT / "market.json").write_text(json.dumps(out, indent=1))
    return out


def summarize() -> dict:
    """utils/data/catalyst_summary.json from the result files: the rule, each event type's
    validation status, and the S&P 500's own reaction. The app reads this; it never reruns the study."""
    import datetime as _dt
    null = json.loads((OUT / "null_pairs.json").read_text())
    wf = json.loads((OUT / "walkforward_pairs.json").read_text())
    gdp = json.loads((OUT / "walkforward_gdp_pairs.json").read_text())
    mkt = json.loads((OUT / "market.json").read_text())
    cal = json.loads((OUT / "calibration.json").read_text())
    rule = lambda r: r["holm"] and r["p"] <= es.P_MAX and r["lo"] > es.LO_MIN  # noqa: E731

    def held(rows):
        t = [p["test"] for p in rows]
        return {"pairs": len(t), "windows": len({p["year"] for p in rows}),
                "held_up": round(sum(x > 1 for x in t) / len(t), 3) if t else None,
                "median_test": round(float(np.median(t)), 3) if t else None}
    events = {}
    for k in sorted({r["k"] for r in null["real"]}):
        real = [r for r in null["real"] if r["k"] == k]
        fakes = [sum(rule(r) for r in f if r["k"] == k) / max(1, sum(r["k"] == k for r in f)) for f in null["fakes"]]
        real_rate = sum(rule(r) for r in real) / max(1, len(real))
        oos = held([p for p in (gdp if k == "gdp" else wf) if p["k"] == k and rule(p)])
        false_share = float(np.mean(fakes)) / real_rate if real_rate else None
        status = es.event_status(false_share, oos["held_up"], oos["pairs"], oos["windows"])
        events[k] = {"status": status, "real_rate": round(real_rate, 4), "fake_rate": round(float(np.mean(fakes)), 4),
                     "false_share": round(false_share, 2) if false_share is not None else None,
                     "out_of_sample": oos, "market": mkt.get(k)}
    out = {"generated": str(_dt.date.today()), "rule": {"holm_alpha": es.ALPHA, "p_max": es.P_MAX, "lo_min": es.LO_MIN,
                                                        "min_events": es.MIN_EVENTS},
           "calibration": cal["holm_p<=.002_lo>1.05"], "holm_only": cal["holm_5pct"], "events": events}
    path = ROOT / "utils" / "data" / "catalyst_summary.json"
    path.write_text(json.dumps(out, indent=1, sort_keys=True))
    print(json.dumps(events, indent=1), flush=True)
    return out


def calibrate() -> dict:
    """For candidate rules: the false-positive rate on fake calendars, the share of real pairs
    passing, the implied false share, and how often passing pairs held up in the next year."""
    null = json.loads((OUT / "null_pairs.json").read_text())
    wf = json.loads((OUT / "walkforward_pairs.json").read_text())
    rules = {
        "holm_5pct": lambda r: r["holm"] and r["ratio"] > 1,
        "holm_p<=.01": lambda r: r["holm"] and r["p"] <= 0.01 and r["ratio"] > 1,
        "holm_p<=.002": lambda r: r["holm"] and r["p"] <= 0.002 and r["ratio"] > 1,
        "holm_lo>1.05": lambda r: r["holm"] and r["lo"] > 1.05,
        "holm_p<=.002_lo>1.05": lambda r: r["holm"] and r["p"] <= 0.002 and r["lo"] > 1.05,
        "holm_p<=.002_ratio>=1.2": lambda r: r["holm"] and r["p"] <= 0.002 and r["ratio"] >= 1.2,
    }
    out = {}
    for name, rule in rules.items():
        fake = [sum(rule(r) for r in f) / max(1, len(f)) for f in null["fakes"]]
        real = sum(rule(r) for r in null["real"]) / max(1, len(null["real"]))
        held = [p for p in wf if rule({**p, "ratio": p["train"]})]
        out[name] = {"fake_mean": round(float(np.mean(fake)), 4), "fake_max": round(float(np.max(fake)), 4),
                     "real": round(real, 4),
                     "implied_false_share": round(float(np.mean(fake)) / real, 3) if real else None,
                     "oos_pairs": len(held),
                     "oos_test_above_1": round(sum(p["test"] > 1 for p in held) / max(1, len(held)), 3),
                     "oos_median_test": round(float(np.median([p["test"] for p in held])), 3) if held else None}
        print(name, out[name], flush=True)
    (OUT / "calibration.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    stage = sys.argv[1] if len(sys.argv) > 1 else "forces"
    arg = int(sys.argv[2]) if len(sys.argv) > 2 else None
    {"forces": lambda: forces(), "stocks": lambda: stocks(arg), "null": lambda: null(arg or 200),
     "walkforward": lambda: walkforward(arg), "calibrate": lambda: calibrate(), "market": lambda: market(), "summarize": lambda: summarize(),
     "walkforward_gdp": lambda: walkforward(arg, years=(2023, 2025), train_years=8, keys=("gdp",), tag="_gdp",
                                            test_years=2)}[stage]()
