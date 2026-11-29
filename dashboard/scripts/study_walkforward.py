"""Walk-forward test of the five core forces, and the summary the Track Record page reads.

    python scripts/study_walkforward.py              # run the core study -> /tmp/walkforward_core.json
    python scripts/study_walkforward.py --summarize  # core + /tmp/extras_oos.json -> utils/data/walkforward_summary.json

Design (docs/RESEARCH_2026-11.md §6-9): for 35 funds and 70 stocks, each alone,
and three held-out years (52 weeks ending 2024-11, 2025-11, 2026-11), fit the
engine's model on the 156 weeks before the year (and on 260 weeks, for the
five-year confirmation), label each core force with Holm's step-down as the
report does, then in the held-out year's big weeks for that force (|move| >
1 sd of the fit window) count how often the move beyond the market and the
other forces went the way the fitted slope said. A coin flip scores 50%.
Research only: nothing here runs in the app; the app reads the summary file.
"""

from __future__ import annotations

import json
import logging
import sys
import warnings
from collections import defaultdict
from datetime import date
from pathlib import Path

warnings.filterwarnings("ignore")
logging.disable(logging.WARNING)
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FUNDS = ("SPY QQQ IWM VXUS EEM EFA TLT IEF BND HYG LQD TIP GLD SLV XLE XLF XLU XLK XLV XLP XLY XLI XLB XLRE "
         "ITB KBE GDX USO UNG VNQ IWN IWF DBC EWJ FXI").split()
STOCKS = ("AAPL MSFT NVDA AMZN GOOGL META JPM BAC WFC C GS XOM CVX COP OXY SLB EOG HAL DVN EQT NEE DUK SO D AEP "
          "PG KO PEP WMT COST HD LOW DHI LEN NVR PHM CAT DE BA GE HON UNH JNJ PFE MRK ABBV LLY T VZ AMT PLD O "
          "SPG NEM FCX DOW LIN F GM TSLA INTC AMD KMI WMB MPC PSX VLO SCHW MET PRU").split()
CORE_OUT = Path("/tmp/walkforward_core.json")
EXTRAS_IN = Path("/tmp/extras_oos.json")
SUMMARY = ROOT / "utils" / "data" / "walkforward_summary.json"


def run() -> int:
    import numpy as np
    import pandas as pd

    from utils import exposure as ex
    from utils.fetchers import _get_fred_key, fetch_fred, fetch_prices_batch

    end = pd.Timestamp("2026-11-20")
    s, e = "2016-06-01", str(end.date())

    def fred(sid):
        key = _get_fred_key()
        x = fetch_fred(sid, s, e, api_key=key) if key else None
        return x if x is not None and len(x) else ex.fetch_fred_public(sid, s, e)

    names = FUNDS + STOCKS
    px = dict(fetch_prices_batch(tuple(sorted(set(names) | {ex.MARKET_TICKER})), s, e) or {})
    mkt = ex.to_weekly_returns(ex._clean(px.get(ex.MARKET_TICKER)))
    chg = {f.key: ex.to_changes(fred(f.series_id), f.transform) for f in ex.FACTORS}
    keys = [f.key for f in ex.FACTORS]
    rows = []
    for t in names:
        y = ex.to_weekly_returns(ex._clean(px.get(t)))
        if y.empty:
            print("no data", t, file=sys.stderr)
            continue
        frame = pd.concat({"__y__": y, "__mkt__": mkt, **chg}, axis=1).dropna()
        for k_fold in range(3):
            fold_end = end - pd.Timedelta(weeks=52 * k_fold)
            f_all = frame[frame.index <= fold_end]
            test = f_all.iloc[-52:]
            fits = {}
            for W in (156, 260):
                fit_f = f_all.iloc[-52 - W:-52]
                if len(fit_f) < W - 4:
                    continue
                fits[W] = (fit_f, ex._fit_on_frame(fit_f, "__y__", ex.FACTORS, min(W, ex.MIN_WEEKS), holm=True))
            if 156 not in fits or not fits[156][1].get("available"):
                continue
            fit_f, fit = fits[156]
            R = fit["readings"]
            ks = [k for k in keys if k in R]
            X = np.column_stack([np.ones(len(fit_f)), fit_f[["__mkt__"] + ks].to_numpy()])
            b = np.linalg.lstsq(X, fit_f["__y__"].to_numpy(), rcond=None)[0]
            Xt = test[["__mkt__"] + ks].to_numpy()
            long_r = fits.get(260, (None, {}))[1].get("readings", {}) if 260 in fits else {}
            for j, k in enumerate(ks):
                others = [i for i in range(len(ks)) if i != j]
                beyond = test["__y__"].to_numpy() - b[0] - b[1] * Xt[:, 0] - Xt[:, 1:][:, others] @ b[2:][others]
                fj = Xt[:, 1 + j]
                big = np.abs(fj) > fit_f[k].std()
                hits = int(np.sum(np.sign(beyond[big]) == np.sign(b[2 + j] * fj[big])))
                lr = long_r.get(k) or {}
                confirmed = (R[k]["evidence"] == "clear" and lr.get("evidence") == "clear"
                             and np.sign(lr.get("impact", 0)) == np.sign(R[k]["impact"]))
                rows.append({"t": t, "kind": "fund" if t in FUNDS else "stock", "k": k,
                             "year_end": str(fold_end.date()), "ev": R[k]["evidence"], "confirmed": bool(confirmed),
                             "big": int(big.sum()), "hits": hits})
    CORE_OUT.write_text(json.dumps(rows))
    print("rows", len(rows), "->", CORE_OUT, file=sys.stderr)
    return 0


def _rate(rows) -> dict:
    h, b = sum(r["hits"] for r in rows), sum(r["big"] for r in rows)
    return {"hits": h, "big": b, "readings": len(rows), "pct": round(100 * h / b) if b else None}


def summarize() -> int:
    core = json.loads(CORE_OUT.read_text())
    extras = json.loads(EXTRAS_IN.read_text()) if EXTRAS_IN.exists() else []
    core = [r for r in core if r["big"] > 0]
    out = {"generated": str(date.today()), "test_years": sorted({r["year_end"] for r in core}),
           "names": {"funds": len({r["t"] for r in core if r["kind"] == "fund"}),
                     "stocks": len({r["t"] for r in core if r["kind"] == "stock"})},
           "readings": len(core), "by_year": [], "tiers": {}, "by_force": {}}
    for year in out["test_years"]:
        yr = [r for r in core if r["year_end"] == year]
        out["by_year"].append({"year_end": year, **{
            kind: {ev: _rate([r for r in yr if r["kind"] == kind and r["ev"] == ev])
                   for ev in ("clear", "tentative", "indistinct")} for kind in ("fund", "stock")}})
    for kind in ("fund", "stock"):
        kr = [r for r in core if r["kind"] == kind]
        out["tiers"][kind] = {
            "confirmed": _rate([r for r in kr if r["confirmed"]]),
            "clear": _rate([r for r in kr if r["ev"] == "clear"]),
            "unconfirmed": _rate([r for r in kr if r["ev"] == "clear" and not r["confirmed"]]),
            "tentative": _rate([r for r in kr if r["ev"] == "tentative"]),
            "indistinct": _rate([r for r in kr if r["ev"] == "indistinct"])}
    by = defaultdict(dict)
    for k in sorted({r["k"] for r in core}):
        for kind in ("fund", "stock"):
            by[k][kind] = _rate([r for r in core if r["k"] == k and r["kind"] == kind and r["ev"] == "clear"])
    for k in sorted({r["k"] for r in extras}):
        for kind in ("fund", "stock"):
            by[k][kind] = _rate([r for r in extras if r["k"] == k and r["kind"] == kind and r["ev"] == "clear"
                                 and r["big"] > 0])
        by[k]["extra"] = True
    out["by_force"] = by
    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY.write_text(json.dumps(out, indent=1, sort_keys=True))
    print("wrote", SUMMARY, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(summarize() if "--summarize" in sys.argv else run())
