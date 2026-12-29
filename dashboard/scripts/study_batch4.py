"""Research batch 4. Pass marks written before the run (2026-12-29). No forecast of returns anywhere here.

H14a a stand-in: sell a loser, hold its closest match for the 31-day wash-sale window. The match is picked on the
     past year only (highest correlation, same sector first, any stock or sector fund).
     PASS: ends the next 21 sessions closer to the original than the sector fund does in >= 75% of half-years,
     and a median gap of 4% or less.
H14b all year against December: $10,000 in each of 10 stocks bought at the year's first close. All-year sells any
     holding 10%+ under its cost (checked weekly, at most once per 31 days per slot) into its stand-in; December looks once.
     PASS: all-year realises >= 1.5x December's losses on average and more in >= 80% of years, and the account's
     value ends within 1% of buy-and-hold on average.
H16  the crash test's own trade: move 10% to cash out of the holding that lost most per dollar in the worst crash
     already over by then (2018, 2020, 2022, 2025), nothing from the future. PASS: cuts next-half-year drawdown
     more than "sell the biggest" in >= 75% of half-years.
H15  swap instead of cash: the same 10% from the biggest risk adder into the one broad fund that lowers forecast
     swings most. PASS: cuts drawdown in >= 90% of half-years, gives up less return than cash in >= 60%.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts import study_batch2 as b2  # noqa: E402
from scripts import study_batch3 as b3  # noqa: E402
from scripts import study_ripple as s1  # noqa: E402
from utils.sector_pages import sector_by_ticker  # noqa: E402

ETF = {"Information Technology": "XLK", "Financials": "XLF", "Energy": "XLE", "Health Care": "XLV", "Consumer Discretionary": "XLY", "Consumer Staples": "XLP",
       "Industrials": "XLI", "Communication Services": "XLC", "Utilities": "XLU", "Real Estate": "XLRE", "Materials": "XLB"}
SWAPS = ["SPY", "IWM", "XLU", "XLP", "XLV", "SCHD", "BND", "TLT", "GLD", "VXUS", "SHY"]
CRASH = (("2018-09-20", "2018-12-24"), ("2020-02-19", "2020-03-23"), ("2022-01-03", "2022-10-12"), ("2025-02-19", "2025-04-08"))
s1.FUNDS = list(dict.fromkeys(s1.FUNDS + SWAPS[1:]))


def matches(R, sec_of, cand, k):
    """Closest match by the past year's correlation: same sector if one reaches .6, else anything."""
    past = R[k - 252:k][:, cand]
    ok = np.isfinite(past).all(0)
    P = np.where(ok, past, 0); P = P - P.mean(0); sd = P.std(0); sd[sd == 0] = np.inf
    C = (P / sd).T @ (P / sd) / len(P)
    np.fill_diagonal(C, -1); C[:, ~ok] = -1
    same = sec_of[cand][:, None] == sec_of[cand][None, :]
    Cs = np.where(same, C, -1)
    best = np.where(Cs.max(1) >= .6, Cs.argmax(1), C.argmax(1))
    return {cand[i]: (cand[best[i]], float(C[i, best[i]])) for i in range(len(cand)) if ok[i]}


def h14(px, sec):
    cols = list(px); R = px.pct_change(fill_method=None).to_numpy(); P = px.to_numpy(); ix = px.index
    of = {c: sec.get(c, "") for c in cols}
    for s, e in ETF.items():
        if e in of:
            of[e] = s
    S = np.array([of[c] for c in cols]); pos = {c: i for i, c in enumerate(cols)}
    cand = np.array([i for i, c in enumerate(cols) if of[c]])
    stocks = [i for i in cand if cols[i] not in ETF.values()]
    a = {}
    for k in range(253, len(px) - 22, 126):
        M = matches(R, S, cand, k); g1, g2, cc = [], [], []
        for i in stocks:
            e = pos.get(ETF[S[i]])
            if i not in M or e is None:
                continue
            f = P[k + 21, [i, M[i][0], e]] / P[k, [i, M[i][0], e]]
            if np.isfinite(f).all():
                g1.append(abs(f[1] - f[0])); g2.append(abs(f[2] - f[0])); cc.append(M[i][1])
        a[str(ix[k])[:10]] = {"match_gap": round(float(np.median(g1)) * 100, 2), "sector_fund_gap": round(float(np.median(g2)) * 100, 2), "n": len(g1),
                              "good_match_gap": round(float(np.median(np.array(g1)[np.array(cc) >= .7])) * 100, 2), "share_good": round(float((np.array(cc) >= .7).mean()), 2),
                              "good_vs_fund": round(float(np.median(np.array(g2)[np.array(cc) >= .7])) * 100, 2)}
    v = list(a.values())
    b2.say("H14a", {"halves": len(v), "wins": sum(x["match_gap"] < x["sector_fund_gap"] for x in v), "good_wins": sum(x["good_match_gap"] < x["good_vs_fund"] for x in v),
                    "median": {n: round(float(np.median([x[n] for x in v])), 2) for n in v[0]}, "by": a})
    g = np.random.default_rng(14); yrs = ix.year.to_numpy(); out = {}
    for y in range(2016, 2027):
        d = np.where(yrs == y)[0]; k0, kE = d[0], d[-1]
        if k0 < 260:
            continue
        mcache = {}
        live = [i for i in stocks if np.isfinite(P[k0 - 252:kE + 1, i]).all()]
        dec = next((k for k in d if (ix[k].month, ix[k].day) >= (12, 15)), kE)
        acc = []
        for _ in range(200):
            port = g.choice(live, 10, replace=False)
            hold, cost, last, val = port.copy(), np.full(10, 1e4), np.full(10, -99), np.full(10, 1e4)
            loss = 0.0; trades = 0; prev = k0
            for k in list(range(k0 + 5, kE, 5)) + [kE]:
                val = val * P[k, hold] / P[prev, hold]; prev = k
                if k == kE:
                    break
                for n in np.where((val <= .9 * cost) & (k - last >= 22))[0]:
                    m = mcache.setdefault(k // 21, matches(R, S, cand, k)).get(hold[n])
                    j = m[0] if m else pos["SPY"]
                    if not np.isfinite(P[k:kE + 1, j]).all():
                        j = pos["SPY"]
                    loss += cost[n] - val[n]; cost[n] = val[n]; hold[n] = j; last[n] = k; trades += 1
            bh = 1e4 * P[kE, port] / P[k0, port]; at = 1e4 * P[dec, port] / P[k0, port]
            once = (1e4 - at)[at <= 9e3].sum()
            acc.append((loss, once, val.sum() / bh.sum() - 1, trades, bh.sum() / 1e5 - 1))
        a = np.array(acc)
        out[y] = {"all_year": round(a[:, 0].mean()), "december": round(a[:, 1].mean()), "value_vs_hold_pct": round(a[:, 2].mean() * 100, 2), "value_sd_pct": round(a[:, 2].std() * 100, 2),
                  "swaps": round(a[:, 3].mean(), 1), "hold_return_pct": round(a[:, 4].mean() * 100, 1), "share_with_any": round(float((a[:, 0] > 0).mean()), 2), "share_december": round(float((a[:, 1] > 0).mean()), 2)}
    v = list(out.values())
    b2.say("H14b", {"years": len(v), "more": sum(x["all_year"] > x["december"] for x in v), "mean_all_year": round(np.mean([x["all_year"] for x in v])),
                    "mean_december": round(np.mean([x["december"] for x in v])), "mean_value_vs_hold_pct": round(float(np.mean([x["value_vs_hold_pct"] for x in v])), 2), "by_year": out})


def h15_16(px, sec):
    cols = [c for c in px if sec.get(c)] + ["SPY"] + [c for c in SWAPS[1:] if c in px]
    r = px[cols].pct_change(fill_method=None); R = r.to_numpy(); P = px[cols].to_numpy(); S = np.array([sec.get(c, "fund") for c in cols])
    n0 = cols.index("SPY"); fund = np.arange(n0, len(cols)); g = np.random.default_rng(15); out = {}; ix = px.index
    drops = []
    for a, b in CRASH:
        i, j = ix.searchsorted(pd.Timestamp(a)), ix.searchsorted(pd.Timestamp(b))
        drops.append((j, 1 - P[j] / P[i]))
    for k in range(253, len(px) - 126, 126):
        past, fut = R[k - 252:k], R[k:k + 126]
        fin = np.isfinite(past).all(0) & np.isfinite(fut).all(0)
        ok = np.where(fin)[0]; ok = ok[ok < n0]
        known = [d for j, d in drops if j < k]
        if len(ok) < 200:
            continue
        acc = {n: [] for n in ("risk", "biggest", "volatile", "crash", "swap", "swap_spy")}; ret = {n: [] for n in acc}; to = {}
        for j, w in b3.draws(g, ok, S, n0, 500):
            can = np.where((w >= .10) & (j != n0))[0]
            if len(can) < 2:
                continue
            Pj = past[:, j]; C = b3.cov(Pj); mc = C @ w; G = np.cumprod(1 + fut[:, j], 0)
            def dd(x, extra=None):                       # noqa: E306
                a = np.concatenate([[1.0], G @ x + (0.10 * (np.cumprod(1 + fut[:, extra]) if extra is not None else 1))]) if x.sum() < .999 else np.concatenate([[1.0], G @ x])
                return (a / np.maximum.accumulate(a) - 1).min(), a[-1] - 1
            d0, r0 = dd(w); top = can[np.argmax(mc[can])]
            pick = {"risk": top, "biggest": can[np.argmax(w[can])], "volatile": can[np.argmax(Pj.std(0)[can])]}
            if known:
                D = np.array([d[j] for d in known]); tot = np.nan_to_num(D) @ w
                h = D[np.argmax(tot)]; h = np.where(np.isfinite(h), h, -9)
                pick["crash"] = can[np.argmax(h[can])]
            for n, i in pick.items():
                x = w.copy(); x[i] -= .10; q = dd(x); acc[n].append(q[0] - d0); ret[n].append(q[1] - r0)
            x = w.copy(); x[top] -= .10; base = Pj @ x
            fs = [f for f in fund if fin[f]]; f = fs[int(np.argmin([(base + .10 * past[:, q]).std() for q in fs]))]
            for n, q in (("swap", f), ("swap_spy", n0)):
                z = dd(x, q); acc[n].append(z[0] - d0); ret[n].append(z[1] - r0)
            to[cols[f]] = to.get(cols[f], 0) + 1
        out[str(ix[k])[:10]] = {**{n: round(float(np.mean(v)) * 100, 3) for n, v in acc.items() if v}, **{"ret_" + n: round(float(np.mean(v)) * 100, 3) for n, v in ret.items() if v}, "into": to}
    v = list(out.values()); c = [x for x in v if "crash" in x]
    mean = lambda n, L: round(float(np.mean([x[n] for x in L])), 3)   # noqa: E731
    b2.say("H16", {"halves": len(c), "beats_biggest": sum(x["crash"] > x["biggest"] for x in c), "beats_volatile": sum(x["crash"] > x["volatile"] for x in c), "beats_risk": sum(x["crash"] > x["risk"] for x in c),
                   "mean": {n: mean(n, c) for n in ("crash", "risk", "biggest", "volatile", "ret_crash", "ret_risk", "ret_biggest")}})
    b2.say("H15", {"halves": len(v), "swap_cuts": sum(x["swap"] > 0 for x in v), "spy_cuts": sum(x["swap_spy"] > 0 for x in v), "swap_less_return_lost": sum(x["ret_swap"] > x["ret_risk"] for x in v),
                   "spy_less_return_lost": sum(x["ret_swap_spy"] > x["ret_risk"] for x in v), "mean": {n: mean(n, v) for n in ("swap", "swap_spy", "risk", "ret_swap", "ret_swap_spy", "ret_risk")}, "by": out})


def main():
    b2.OUT.clear()
    stocks = list(dict.fromkeys(t for t, _ in s1.load_constituents() + s1.load_midcaps()))
    px = s1.prices(["SPY"] + stocks + s1.FUNDS); sec = sector_by_ticker()
    print("prices", px.shape, flush=True)
    for fn in (h14, h15_16):
        try:
            fn(px, sec)
        except Exception:
            import traceback
            traceback.print_exc()


if __name__ == "__main__":
    main()
