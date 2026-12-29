"""Research batch 3. Pass marks written before the run (2026-12-29).

H6, H8  as in batch 2 (they stopped on a divide-by-zero, before any result was seen).
H12 odds for a whole account: chance a real portfolio falls 10% / 20% from today's value within a quarter.
    PASS: AUC >= .68 in every test year, beats "average volatility" AUC in >= 6 of 8, and Brier beats the past rate in >= 6 of 8.
H13 the best single trade: move 10% of the account to cash. Selling the holding that adds most risk (its share of the
    account's forecast swings, per dollar) against selling the biggest, the most volatile, or a random one.
    PASS: cuts next-half-year drawdown more than "sell the biggest" in >= 75% of half-years, and more than "sell the most
    volatile" in >= 60%.
Portfolios: 5 to 15 real stocks drawn from 1 to 7 sectors at random weights; half hold 0-50% in SPY as well.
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
from scripts import study_ripple as s1  # noqa: E402
from utils.sector_pages import sector_by_ticker  # noqa: E402


def cov(past):
    C = np.cov(past.T); d = np.sqrt(np.diag(C)); n = len(d)
    rho = C / np.outer(d, d); m = rho[np.triu_indices(n, 1)].mean()
    return (.7 * rho + .3 * (m + (1 - m) * np.eye(n))) * np.outer(d, d)


def draws(g, ok, S, spy, n):
    u = np.unique(S[ok]); out = []
    while len(out) < n:
        pool = ok[np.isin(S[ok], g.choice(u, g.integers(1, 8), replace=False))]
        k = int(g.integers(5, 16))
        if len(pool) < k:
            continue
        j = g.choice(pool, k, replace=False); w = g.dirichlet(np.ones(k) * 2)
        if g.random() < .5:
            f = g.random() * .5; j = np.append(j, spy); w = np.append(w * (1 - f), f)
        out.append((j, w))
    return out


def setup(px, sec):
    cols = [c for c in px if sec.get(c)] + ["SPY"]
    r = px[cols].pct_change(fill_method=None)
    return r.to_numpy(), np.array([sec.get(c, "SPY") for c in cols]), len(cols) - 1


def h12(px, sec):
    R, S, spy = setup(px, sec)
    m = R[:, spy]; g = np.random.default_rng(11); yrs = px.index.year.to_numpy(); rows = []
    for k in range(253, len(px) - 63, 21):
        past, fut = R[k - 252:k], R[k:k + 63]
        ok = np.where(np.isfinite(past).all(0) & np.isfinite(fut).all(0))[0]; ok = ok[ok != spy]
        if len(ok) < 200:
            continue
        mv = np.log(m[k - 21:k].std())
        for j, w in draws(g, ok, S, spy, 250):
            P = past[:, j]; d = P.std(0)
            v = np.sqrt(w @ cov(P) @ w); v3 = (P[-63:] @ w).std()
            path = np.cumprod(1 + P @ w); fl = np.cumprod(1 + fut[:, j], 0) @ w
            rows.append((k, yrs[k], np.log(v), np.log(v3), path[-1] / path.max() - 1, mv, float(w @ d), fl.min() <= .9, fl.min() <= .8))
    D = pd.DataFrame(rows, columns=["k", "y", "v", "v3", "dd", "mv", "avg", "h10", "h20"]); f = ["v", "v3", "dd", "mv"]
    for t in ("h10", "h20"):
        res = {}
        for y in range(2019, 2027):
            te = D[D.y == y]; tr = D[D.k < te.k.min() - 63]
            if te[t].sum() < 20 or tr[t].sum() < 20:
                res[y] = {"n": len(te), "falls": int(te[t].sum())}
                continue
            mu, sd = tr[f].mean(), tr[f].std()
            p = b2.logit(((tr[f] - mu) / sd).to_numpy(), tr[t].astype(int)).predict_proba(((te[f] - mu) / sd).to_numpy())[:, 1]
            yy = te[t].to_numpy().astype(float); q = pd.qcut(p, 5, labels=False, duplicates="drop"); base = tr[t].mean()
            res[y] = {"n": len(te), "rate": round(yy.mean(), 3), "auc": round(b2.auc(yy, p), 3), "auc_avgvol": round(b2.auc(yy, te.avg.to_numpy()), 3),
                      "brier": round(float(((p - yy) ** 2).mean()), 4), "brier_base": round(float(((base - yy) ** 2).mean()), 4),
                      "said": [round(float(p[q == i].mean()), 3) for i in range(int(q.max()) + 1)], "came": [round(float(yy[q == i].mean()), 3) for i in range(int(q.max()) + 1)]}
        b2.say("H12_" + t, res)


def h13(px, sec):
    R, S, spy = setup(px, sec); g = np.random.default_rng(12); out = {}
    for k in range(253, len(px) - 126, 126):
        past, fut = R[k - 252:k], R[k:k + 126]
        ok = np.where(np.isfinite(past).all(0) & np.isfinite(fut).all(0))[0]; ok = ok[ok != spy]
        if len(ok) < 200:
            continue
        acc = {n: [] for n in ("risk", "biggest", "volatile", "random")}; ret = {n: [] for n in acc}; same = 0; N = 0
        for j, w in draws(g, ok, S, spy, 600):
            own = np.arange(len(w)); can = own[(w >= .10) & (j != spy)]
            if len(can) < 2:
                continue
            P = past[:, j]; C = cov(P); mc = C @ w / np.sqrt(w @ C @ w)
            G = np.cumprod(1 + fut[:, j], 0)
            def dd(x):                       # noqa: E306
                a = np.concatenate([[1.0], G @ x + (1 - x.sum())]); return (a / np.maximum.accumulate(a) - 1).min(), a[-1] - 1
            d0, r0 = dd(w)
            pick = {"risk": can[np.argmax(mc[can])], "biggest": can[np.argmax(w[can])], "volatile": can[np.argmax(P.std(0)[can])], "random": g.choice(can)}
            same += pick["risk"] == pick["volatile"]; N += 1
            for n, i in pick.items():
                x = w.copy(); x[i] -= .10; d, rr = dd(x)
                acc[n].append(d - d0); ret[n].append(rr - r0)
        out[str(px.index[k])[:10]] = {**{n: round(float(np.mean(v)) * 100, 3) for n, v in acc.items()}, **{"ret_" + n: round(float(np.mean(v)) * 100, 3) for n, v in ret.items()},
                                      "same_as_volatile": round(same / N, 2), "n": N}
    v = list(out.values())
    b2.say("H13", {"halves": len(v), "beats_biggest": sum(x["risk"] > x["biggest"] for x in v), "beats_volatile": sum(x["risk"] > x["volatile"] for x in v),
                   "beats_random": sum(x["risk"] > x["random"] for x in v), "mean": {n: round(float(np.mean([x[n] for x in v])), 3) for n in v[0]}, "by_half": out})


def main():
    b2.OUT.clear()
    stocks = list(dict.fromkeys(t for t, _ in s1.load_constituents() + s1.load_midcaps()))
    px = s1.prices(["SPY"] + stocks + s1.FUNDS); sec = sector_by_ticker()
    print("prices", px.shape, flush=True)
    for fn in (h13, h12, b2.h6_h8):
        try:
            fn(px, sec)
        except Exception:
            import traceback
            traceback.print_exc()


if __name__ == "__main__":
    main()
