"""Research batch 5: the tax rule as it would ship, on the same years as batch 4 plus stricter accounting. 2026-12-29.

Rule: checked weekly, a holding 10%+ under its cost (and worth at least $300 of loss) is sold into its sector's fund; 31+
days later it goes back to the original stock, gain or loss counted. Losses are NET of every gain the swaps realise.
Trading costs 0.05% a side. December-only is the same rule looked at once, on the first session from December 15.
PASS: net losses >= 1.5x December's on average, more in >= 9 of 11 years, and account value within 1% of buy-and-hold on
average. Also reported: portfolios already held for years (cost basis from three years earlier), and the dollars at tax time.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts import study_batch2 as b2  # noqa: E402
from scripts import study_ripple as s1  # noqa: E402
from scripts.study_batch4 import ETF  # noqa: E402
from utils.sector_pages import sector_by_ticker  # noqa: E402

COST = .0005


def run(px, sec, held_years, cut):
    cols = list(px); P = px.to_numpy(); ix = px.index; yrs = ix.year.to_numpy(); pos = {c: i for i, c in enumerate(cols)}
    fund = {pos[c]: (pos[ETF[sec[c]]] if ETF.get(sec.get(c)) in pos else pos["SPY"]) for c in cols if sec.get(c)}
    g = np.random.default_rng(21); out = {}
    for y in range(2016 + max(0, held_years - 1), 2027):
        d = np.where(yrs == y)[0]; k0, kE = d[0], d[-1]; kb = k0 - 252 * held_years
        if kb < 0:
            continue
        live = [i for i in fund if np.isfinite(P[kb:kE + 1, i]).all()]
        dec = next((k for k in d if (ix[k].month, ix[k].day) >= (12, 15)), kE); rows = []
        for _ in range(300):
            port = g.choice(live, 10, replace=False); sh = 1e4 / P[kb, port]
            res = []
            for weekly in (True, False):
                hold, n, cost, since, away = port.copy(), sh.copy(), np.full(10, 1e4), np.full(10, -99), np.zeros(10, bool)
                net = gross = 0.0; swaps = 0
                for k in (range(k0 + 1, kE + 1, 5) if weekly else [dec]):
                    for q in range(10):
                        o = port[q]; f = fund[o]
                        fp = P[k, f] if np.isfinite(P[k0:kE + 1, f]).all() else None
                        v = n[q] * P[k, hold[q]]
                        if away[q]:
                            if k - since[q] >= 22:                                  # home again
                                net += cost[q] - v; v *= 1 - 2 * COST; hold[q], n[q], cost[q], away[q], since[q] = o, v / P[k, o], v, False, k
                        elif v <= (1 - cut) * cost[q] and cost[q] - v >= 300 and fp and k - since[q] >= 22:
                            net += cost[q] - v; gross += cost[q] - v; swaps += 1; v *= 1 - 2 * COST
                            hold[q], n[q], cost[q], away[q], since[q] = f, v / fp, v, True, k
                res += [net, gross, swaps, float((n * P[kE, hold]).sum())]
            bh = float((sh * P[kE, port]).sum()); start = float((sh * P[k0, port]).sum())
            rows.append((res[0], res[1], res[2], res[3] / bh - 1, res[4], res[7] / bh - 1, bh / start - 1, start))
        a = np.array(rows); s = a[:, 7] / 1e5
        out[y] = {"net_per_100k": round((a[:, 0] / s).mean()), "december_per_100k": round((a[:, 4] / s).mean()), "swaps": round(a[:, 2].mean(), 1),
                  "value_vs_hold_pct": round(a[:, 3].mean() * 100, 2), "value_sd_pct": round(a[:, 3].std() * 100, 2), "worst_tenth_pct": round(float(np.percentile(a[:, 3], 10)) * 100, 2),
                  "best_tenth_pct": round(float(np.percentile(a[:, 3], 90)) * 100, 2), "over_3000": round(float((a[:, 0] >= 3000).mean()), 2), "any": round(float((a[:, 0] > 0).mean()), 2),
                  "dec_over_3000": round(float((a[:, 4] >= 3000).mean()), 2), "median_net": round(float(np.median(a[:, 0]))), "hold_return_pct": round(a[:, 6].mean() * 100, 1)}
    v = list(out.values()); m = lambda n: round(float(np.mean([x[n] for x in v])), 2)      # noqa: E731
    return {"years": len(v), "more": sum(x["net_per_100k"] > x["december_per_100k"] for x in v), **{n: m(n) for n in v[0]}, "by_year": out}


def main():
    b2.OUT.clear()
    stocks = list(dict.fromkeys(t for t, _ in s1.load_constituents() + s1.load_midcaps()))
    px = s1.prices(["SPY"] + stocks + s1.FUNDS); sec = sector_by_ticker()
    print("prices", px.shape, flush=True)
    b2.say("new_10", run(px, sec, 0, .10)); b2.say("new_15", run(px, sec, 0, .15)); b2.say("held_1y_10", run(px, sec, 1, .10)); b2.say("held_3y_10", run(px, sec, 3, .10))


if __name__ == "__main__":
    main()
