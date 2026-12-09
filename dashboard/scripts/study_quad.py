"""Research: quad witching -- is the reaction real, and what drives it? (catalysts, 2026-12-09)

    CATALYST_START=2005-01-01 CATALYST_OUT=/tmp/catalysts05 CATALYST_CAL=... CATALYST_EARN=... \
        python scripts/study_quad.py

On each stock's move beyond the S&P 500, earnings windows excluded (as in
scripts/study_catalysts.py), it compares:

  * quarterly expiration days (third Friday of Mar/Jun/Sep/Dec: options AND futures
    expire AND S&P rebalances its indexes at that close),
  * monthly expiration days (options only, no rebalance),
  * the trading day before and the Monday after a quarterly expiration (a reversal check),

each against ordinary days on the same weekday, under two rules for shared days
(the candidate rule: drop any day shared with a release; and dropping only days
shared with the original seven), by group (S&P 500, MidCap 400, funds) and by
period. Writes /tmp/catalysts05/quad.json. Research only.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import study_catalysts as sc  # noqa: E402
from utils import catalysts as cat  # noqa: E402
from utils import event_study as es  # noqa: E402


def _shift(days: pd.DatetimeIndex, idx: pd.DatetimeIndex, k: int) -> pd.DatetimeIndex:
    pos = idx.searchsorted(days) + k
    pos = pos[(pos >= 0) & (pos < len(idx))]
    return pd.DatetimeIndex(idx[pos])


def run(n_perm: int = 1000) -> dict:
    cal = sc._cal()
    rets = sc._returns([])
    tickers = [t for t in sc._universe() if t in rets]
    idx = rets["SPY"].dropna().index
    earn = sc._earnings()
    sp500 = {t for t, _ in __import__("cron.measure_library", fromlist=["x"]).load_constituents()}
    uni = cat.universe()
    group = {t: ("Funds" if uni.get(t, ("", ""))[1] == "Funds" else "S&P 500" if t in sp500 else "MidCap 400")
             for t in tickers}

    quad_all = es.align([r["date"] for r in cal["quad_witching"] if r.get("kind", "released") == "released"], idx)
    rules = {}
    # Rule A, as published: quad_witching is a candidate, so a day shared with ANY release is dropped.
    setsA = es.event_sets(cal, idx)
    # Rule B: drop only days shared with the original seven releases.
    t1 = es.event_sets({k: v for k, v in cal.items() if k in es.TIER1}, idx)
    tier1_days = pd.DatetimeIndex(sorted(set().union(*[set(t1[k]) for k in es.TIER1 if k in t1])))
    quadB = quad_all.difference(tier1_days)
    rules["A"] = {"quad": setsA["quad_witching"], "opex": setsA["opex"]}
    rules["B"] = {"quad": quadB, "opex": setsA["opex"]}
    print({k: {kk: len(v) for kk, v in r.items()} for k, r in rules.items()}, "of", len(quad_all), flush=True)
    prev, nxt = _shift(quad_all, idx, -1), _shift(quad_all, idx, 1)
    # Month-ends: MSCI rebalances at the close of the last trading day of Feb, May, Aug and Nov;
    # the other eight month-ends are the control. Releases (original seven) left out of both.
    ends = pd.Series(idx, index=idx).groupby([idx.year, idx.month]).max()
    ends = pd.DatetimeIndex(ends.values)
    msci = ends[ends.month.isin([2, 5, 8, 11])].difference(tier1_days)
    other_ends = ends[~ends.month.isin([2, 5, 8, 11])].difference(tier1_days).difference(quad_all)
    base = setsA["__ordinary_major__"]

    rng = np.random.default_rng(5)
    rows = []
    for t in tickers:
        inp = sc._inputs(t, rets, earn)
        if inp is None:
            continue
        stock, w = inp
        excl = w[1] if w else pd.DatetimeIndex([])
        moves = es.beyond_market(stock, rets["SPY"], base.difference(excl))
        if moves.empty:
            continue
        moves.loc[moves.index.intersection(excl)] = np.nan
        ordn = base.difference(excl)
        out = {"t": t, "g": group[t]}
        for name, days in (("quadA", rules["A"]["quad"]), ("quadB", rules["B"]["quad"]), ("opex", rules["A"]["opex"]),
                           ("prev", prev.difference(tier1_days)), ("next", nxt.difference(tier1_days)),
                           ("msci_end", msci), ("other_end", other_ends)):
            r = es.reaction(moves, days, ordn.difference(days), rng, n_perm, 200)
            if r:
                out[name] = r.as_dict()
        # By period, on rule B: the ratio alone (too few days per period for a test).
        for lo, hi in (("2005", "2011"), ("2012", "2018"), ("2019", "2026")):
            d = quadB[(quadB >= lo) & (quadB <= f"{hi}-12-31")]
            o = ordn[(ordn >= lo) & (ordn <= f"{hi}-12-31")]
            out[f"q{lo}"] = es.raw_ratio(moves, d, o)
        rows.append(out)

    def summ(sel, key):
        rs = [r[key] for r in sel if key in r]
        if not rs:
            return None
        passed = [r for r in rs if r["p"] <= es.P_MAX and r["lo"] > es.LO_MIN]
        return {"stocks": len(rs), "median_ratio": round(median(r["ratio"] for r in rs), 3),
                "share_above_1": round(sum(r["ratio"] > 1 for r in rs) / len(rs), 3),
                "pass_rule_no_holm": round(len(passed) / len(rs), 3), "median_events": int(median(r["n_events"] for r in rs))}

    res = {"days": {"quad_all": len(quad_all), "ruleA": len(rules["A"]["quad"]), "ruleB": len(quadB),
                    "opex": len(rules["A"]["opex"]), "msci_end": len(msci), "other_end": len(other_ends)}, "groups": {}}
    for g in ("all", "S&P 500", "MidCap 400", "Funds"):
        sel = rows if g == "all" else [r for r in rows if r["g"] == g]
        res["groups"][g] = {k: summ(sel, k) for k in ("quadA", "quadB", "opex", "prev", "next", "msci_end", "other_end")}
        res["groups"][g]["by_period"] = {p: (round(median(x for x in (r.get(f"q{p}") for r in sel) if x), 3)
                                             if any(r.get(f"q{p}") for r in sel) else None)
                                         for p in ("2005", "2012", "2019")}
    (sc.OUT / "quad_rows.json").write_text(json.dumps(rows))
    (sc.OUT / "quad.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1), flush=True)
    return res


if __name__ == "__main__":
    run()
