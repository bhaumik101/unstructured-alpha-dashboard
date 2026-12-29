"""Research batch 2. Pass marks written before the run (2026-12-29); nothing here runs in the app.

H2  read-through: a reporter's result moves another stock THE SAME WAY (or reliably opposite) and more than its
    nearby days. Chosen on six years (Fisher z >= 4.5, |corr| >= .6, size >= 1.15x), checked on the next two.
    PASS: direction right >= 70% and size above nearby days for >= 75% of links in every window, and at least
    3x as many links as on fake dates.
H5  early reporters foretell late ones: peers' reactions predict the stock's own report-day move.
    PASS: top minus bottom fifth has the same sign and hit >= 55% in all three windows.
H6  odds of a big fall: chance a stock closes 20%+ lower within a quarter (30%+ within a year).
    PASS: AUC >= .68 in every test year, riskiest tenth falls >= 4x as often as the safest, and better Brier than
    the sector rate and the overall rate in at least 6 of 8 years.
H8  fallen stocks: 30% off its high -- does anything say whether it beats the market over the next year?
    PASS: AUC >= .57 in every test year.
H10 how many bets: a covariance forecast ranks real 10-stock portfolios by next-half-year risk better than
    counting sectors or averaging each stock's own volatility. PASS: rank correlation higher in >= 10 of 14 halves.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts import study_ripple as s1  # noqa: E402
from utils import earnings_dates as ed  # noqa: E402
from utils.sector_pages import sector_by_ticker  # noqa: E402

OUT = {}
WIN = (2021, 2023, 2025)


def say(k, v):
    OUT[k] = v
    (ROOT / "batch4_result.json").write_text(json.dumps(OUT))
    if k != "H2_links":
        print(k, json.dumps(v), flush=True)


def corr_grid(E_idx, A, i_col):
    """Correlation of every stock with reporter i on its report days: n, r."""
    a = A[E_idx, i_col][:, None]
    B = A[E_idx]
    ok = np.isfinite(a) & np.isfinite(B)
    n = ok.sum(0)
    a0, b0 = np.where(ok, a, 0), np.where(ok, B, 0)
    ma, mb = a0.sum(0) / np.maximum(n, 1), b0.sum(0) / np.maximum(n, 1)
    da, db = np.where(ok, a - ma, 0), np.where(ok, B - mb, 0)
    den = np.sqrt((da ** 2).sum(0) * (db ** 2).sum(0))
    return n, np.where(den > 0, (da * db).sum(0) / np.maximum(den, 1e-12), 0)


def h2(A, X, days, yrs, R, T, dset, sec):
    own = np.zeros_like(A, bool)
    where = {d: k for k, d in enumerate(days)}
    # winsorised so one freak day can't make a correlation
    lim = np.nanpercentile(np.abs(A), 99.5, axis=0)
    W = np.clip(A, -lim, lim)
    Tm = W.copy()
    Tm[~np.isfinite(X)] = np.nan                           # the stock's own report days are blank in X
    col = {t: j for j, t in enumerate(T)}

    def idx(r, shift):
        k = np.array([where[d] for d in dset[r]], int) + shift
        return k[(k >= 0) & (k < len(days))]

    def pick(lo, hi, shifts):
        out = []
        for r in R:
            k = idx(r, shifts.get(r, 0)); k = k[(yrs[k] >= lo) & (yrs[k] < hi)]
            if len(k) < 16:
                continue
            B = Tm.copy() if False else Tm
            a = W[k, col[r]]
            G = B[k]
            ok = np.isfinite(a)[:, None] & np.isfinite(G)
            n = ok.sum(0)
            aa, gg = np.where(ok, a[:, None], 0), np.where(ok, G, 0)
            da = np.where(ok, a[:, None] - aa.sum(0) / np.maximum(n, 1), 0)
            db = np.where(ok, G - gg.sum(0) / np.maximum(n, 1), 0)
            den = np.sqrt((da ** 2).sum(0) * (db ** 2).sum(0))
            c = np.where(den > 0, (da * db).sum(0) / np.maximum(den, 1e-12), 0)
            size = 1 + np.nanmean(np.where(ok, X[k], np.nan), axis=0)
            z = np.arctanh(np.clip(c, -.999, .999)) * np.sqrt(np.maximum(n - 3, 1))
            for j in np.where((n >= 16) & (np.abs(c) >= .6) & (np.abs(z) >= 4.5) & (size >= 1.15))[0]:
                if T[j] != r:
                    out.append((r, j, float(c[j]), float(size[j]), float(z[j])))
        return out

    def check(L, y, shifts):
        rows = []
        for r, j, c, size, z in L:
            k = idx(r, shifts.get(r, 0)); k = k[(yrs[k] >= y) & (yrs[k] < y + 2)]
            a, b, x = W[k, col[r]], Tm[k, j], X[k, j]
            g = np.isfinite(a) & np.isfinite(b) & np.isfinite(x)
            if g.sum() >= 4:
                rows.append((r, j, c, 1 + x[g].mean(), int((np.sign(a[g]) * np.sign(c) == np.sign(b[g])).sum()), int(g.sum())))
        return rows

    def summ(rows):
        if not rows:
            return {"links": 0}
        return {"links": len(rows), "stocks": len({r[1] for r in rows}), "reporters": len({r[0] for r in rows}),
                "bigger": round(float(np.mean([r[3] > 1 for r in rows])), 3), "median_size": round(float(np.median([r[3] for r in rows])), 2),
                "direction": round(sum(r[4] for r in rows) / sum(r[5] for r in rows), 3), "opposite_links": sum(r[2] < 0 for r in rows)}
    with np.errstate(all="ignore"):
        for y in WIN:
            real = check(pick(y - 6, y, {}), y, {})
            fk = []
            for sd in (1, 2, 3):
                g = np.random.default_rng(sd)
                sh = {r: int(g.choice([-1, 1]) * g.integers(5, 15)) for r in R}
                fk.append(summ(check(pick(y - 6, y, sh), y, sh)))
            say(f"H2_{y}", {"real": summ(real), "same_sector": summ([r for r in real if sec.get(r[0]) and sec.get(r[0]) == sec.get(T[r[1]])]), "fake": fk})
        now = pick(2019, 2027, {})
    links = []
    for r, j, c, size, z in now:
        k = idx(r, 0); k = k[yrs[k] >= 2019]
        a, b = A[k, col[r]], np.where(np.isfinite(X[k, j]), A[k, j], np.nan)
        g = np.isfinite(a) & np.isfinite(b)
        links.append([r, T[j], round(c, 2), round(size, 2), round(float(np.median(np.abs(b[g]))) * 100, 2), round(float(np.max(np.abs(b[g]))) * 100, 1), int(g.sum())])
    say("H2_links", sorted(links, key=lambda l: -abs(l[2])))
    from collections import Counter
    say("H2_now", {"links": len(links), "stocks_with_one": len({l[1] for l in links}), "top_reporters": Counter(l[0] for l in links).most_common(40),
                   "examples": sorted(links, key=lambda l: -abs(l[2]))[:40]})


def h5(A, days, yrs, T, dset):
    C = pd.DataFrame(A)
    col = {t: j for j, t in enumerate(T)}
    where = {d: k for k, d in enumerate(days)}
    rep = {t: sorted(where[d] for d in dset[t]) for t in dset}
    names = list(rep)
    J = [col[t] for t in names]
    rows = []
    for q in range(260, len(days), 63):
        c = C.iloc[q - 252:q, J].corr(min_periods=150).to_numpy()
        np.fill_diagonal(c, -1)
        top = np.argsort(-np.nan_to_num(c, nan=-1), axis=1)[:, :8]
        for i, t in enumerate(names):
            for k in rep[t]:
                if q <= k < q + 63 and np.isfinite(A[k, J[i]]):
                    sig = [A[p, J[m]] for m in top[i] for p in rep[names[m]] if k - 25 <= p <= k - 2 and np.isfinite(A[p, J[m]])]
                    if len(sig) >= 2:
                        rows.append((yrs[k], float(np.mean(sig)), A[k, J[i]]))
    d = pd.DataFrame(rows, columns=["y", "s", "m"])
    res = {}
    for y in (2016, 2018, 2020) + WIN:
        g = d[(d.y >= y) & (d.y < y + 2)]
        if len(g) < 200:
            continue
        lo, hi = g.s.quantile(.2), g.s.quantile(.8)
        res[y] = {"n": len(g), "ic": round(float(g.s.corr(g.m, method="spearman")), 3), "top_minus_bottom_pct": round(float(g.m[g.s >= hi].mean() - g.m[g.s <= lo].mean()) * 100, 2),
                  "hit": round(float((np.sign(g.s) == np.sign(g.m)).mean()), 3)}
    say("H5", res)


def auc(y, p):
    r = pd.Series(p).rank().to_numpy()
    n1 = y.sum(); n0 = len(y) - n1
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / max(n1 * n0, 1))


def features(px):
    r = px.pct_change(fill_method=None)
    m = r["SPY"]
    v63, v252 = r.rolling(63, min_periods=50).std(), r.rolling(252, min_periods=150).std()
    hi = px.rolling(252, min_periods=150).max()
    beta = r.rolling(252, min_periods=150).cov(m).div(m.rolling(252, min_periods=150).var(), axis=0)
    mv = pd.DataFrame({c: m.rolling(21).std() for c in px})
    return {"v63": np.log(v63), "v252": np.log(v252), "dd": px / hi - 1, "mom": px / px.shift(126) - 1, "beta": beta, "mv": np.log(mv)}


def logit(Xt, yt):
    from sklearn.linear_model import LogisticRegression
    return LogisticRegression(C=1.0, max_iter=500).fit(Xt, yt)


def panel(F, Y, rows, cols):
    D = {k: v.iloc[rows][cols].to_numpy().ravel() for k, v in F.items()}
    D["y"] = Y.iloc[rows][cols].to_numpy().ravel()
    D["row"] = np.repeat(rows, len(cols)); D["t"] = np.tile(np.arange(len(cols)), len(rows))
    return pd.DataFrame(D).replace([np.inf, -np.inf], np.nan).dropna()


def h6_h8(px, sec):
    from sklearn.ensemble import HistGradientBoostingClassifier
    F = features(px)
    cols = [c for c in px if c not in s1.FUNDS + ["SPY"]]
    secs = np.array([sec.get(c, "other") for c in cols])
    f = ["v63", "v252", "dd", "mom", "beta", "mv"]
    rows = np.arange(260, len(px), 5)
    yrs = px.index.year.to_numpy()
    for name, h, cut in (("quarter20", 63, .8), ("year30", 252, .7)):
        low = px[::-1].rolling(h, min_periods=h).min()[::-1].shift(-1)
        Y = (low / px <= cut).astype(float).where(low.notna() & px.notna())
        D = panel(F, Y, rows, cols)
        res = {}
        for y in range(2019, 2027):
            start = int(np.argmax(yrs == y))
            tr, te = D[D.row < start - h], D[(D.row >= start) & (yrs[D.row.to_numpy(int)] == y)]
            if len(te) < 5000 or te.y.sum() < 50:
                continue
            mu, sd = tr[f].mean(), tr[f].std()
            m = logit(((tr[f] - mu) / sd).to_numpy(), tr.y)
            p = m.predict_proba(((te[f] - mu) / sd).to_numpy())[:, 1]
            gb = HistGradientBoostingClassifier(max_depth=4, max_iter=150, learning_rate=.05, min_samples_leaf=500).fit(tr[f], tr.y).predict_proba(te[f])[:, 1]
            base = tr.y.mean()
            sr = tr.groupby(secs[tr.t.to_numpy(int)]).y.mean()
            sp = pd.Series(secs[te.t.to_numpy(int)]).map(sr).fillna(base).to_numpy()
            yy = te.y.to_numpy()
            q = pd.qcut(p, 10, labels=False, duplicates="drop")
            res[y] = {"n": len(te), "rate": round(float(yy.mean()), 3), "auc": round(auc(yy, p), 3), "auc_gb": round(auc(yy, gb), 3), "auc_beta": round(auc(yy, te.beta.to_numpy()), 3),
                      "auc_sector": round(auc(yy, sp), 3), "brier": round(float(np.mean((p - yy) ** 2)), 4), "brier_gb": round(float(np.mean((gb - yy) ** 2)), 4),
                      "brier_base": round(float(np.mean((base - yy) ** 2)), 4), "brier_sector": round(float(np.mean((sp - yy) ** 2)), 4),
                      "said": [round(float(p[q == i].mean()), 3) for i in range(int(q.max()) + 1)], "came": [round(float(yy[q == i].mean()), 3) for i in range(int(q.max()) + 1)]}
        say("H6_" + name, res)
        mu, sd = D[f].mean(), D[f].std()
        m = logit(((D[f] - mu) / sd).to_numpy(), D.y)
        say("H6_model_" + name, {"f": f, "mu": mu.round(5).tolist(), "sd": sd.round(5).tolist(), "coef": m.coef_[0].round(4).tolist(), "b": round(float(m.intercept_[0]), 4)})
        if name == "quarter20":
            last = {k: v.iloc[-1][cols] for k, v in F.items()}
            P = 1 / (1 + np.exp(-(m.intercept_[0] + (((pd.DataFrame(last)[f] - mu) / sd) @ m.coef_[0]))))
            P = P.dropna().sort_values()
            say("H6_today", {"lowest": P.head(12).round(3).to_dict(), "highest": P.tail(12).round(3).to_dict(), "known": {t: round(float(P[t]), 3) for t in ("AAPL", "MSFT", "NVDA", "TSLA", "KO", "JPM", "XOM", "PLTR", "AMZN", "META") if t in P}})
    # H8
    rel = (px.shift(-252) / px).div(px["SPY"].shift(-252) / px["SPY"], axis=0) - 1
    fell = (F["dd"] <= -.30) & (F["dd"].shift(5) > -.30)
    Y = (rel > 0).astype(float).where(rel.notna() & fell)
    D = panel(F, Y, np.arange(260, len(px)), cols)
    Rv = rel[cols].to_numpy()
    res = {}
    for y in range(2018, 2026):
        start = int(np.argmax(yrs == y))
        tr, te = D[D.row < start - 252], D[yrs[D.row.to_numpy(int)] == y]
        if len(tr) < 300 or len(te) < 100:
            continue
        mu, sd = tr[f].mean(), tr[f].std()
        p = logit(((tr[f] - mu) / sd).to_numpy(), tr.y).predict_proba(((te[f] - mu) / sd).to_numpy())[:, 1]
        res[y] = {"n": len(te), "beat_market": round(float(te.y.mean()), 3), "auc": round(auc(te.y.to_numpy(), p), 3),
                  "median_vs_market": round(float(np.nanmedian(Rv[te.row.to_numpy(int), te.t.to_numpy(int)])), 3)}
    say("H8", res)


def h10(px, sec):
    r = px.pct_change(fill_method=None)
    cols = [c for c in px if sec.get(c)]
    S = np.array([sec[c] for c in cols])
    R = r[cols].to_numpy(); m = r["SPY"].to_numpy()
    g = np.random.default_rng(5)
    res, wins = {}, 0
    from scipy.stats import spearmanr
    for k in range(756, len(px) - 126, 126):
        past, fut = R[k - 252:k], R[k:k + 126]
        ok = np.where(np.isfinite(past).all(0) & np.isfinite(fut).all(0))[0]
        if len(ok) < 200:
            continue
        rows = []
        for _ in range(500):
            ns = g.integers(1, 8)
            pool = ok[np.isin(S[ok], g.choice(np.unique(S[ok]), ns, replace=False))]
            if len(pool) < 10:
                continue
            j = g.choice(pool, 10, replace=False); w = g.dirichlet(np.ones(10) * 2)
            C = np.cov(past[:, j].T); d = np.sqrt(np.diag(C)); rho = C / np.outer(d, d)
            C = (.7 * rho + .3 * rho[np.triu_indices(10, 1)].mean() + .3 * (1 - rho[np.triu_indices(10, 1)].mean()) * np.eye(10)) * np.outer(d, d)
            f = fut[:, j] @ w
            cum = np.cumprod(1 + f)
            rows.append((w @ d, len(set(S[j])), (w ** 2).sum(), np.sqrt(w @ C @ w), f.std(), (cum / np.maximum.accumulate(cum) - 1).min()))
        a = np.array(rows)
        sc = lambda x, t: round(float(spearmanr(a[:, x], a[:, t])[0]), 3)   # noqa: E731
        res[str(px.index[k])[:10]] = {"cov_vol": sc(3, 4), "avgvol_vol": sc(0, 4), "sectors_vol": sc(1, 4), "cov_dd": sc(3, 5), "avgvol_dd": sc(0, 5), "sectors_dd": sc(1, 5),
                                      "diversification_vs_avg": round(float(np.mean(a[:, 4] / a[:, 0])), 3)}
        wins += sc(3, 4) > sc(0, 4)
    say("H10", {"halves": len(res), "wins": int(wins), "by_half": res})


def main():
    filed = ed.load_snapshot(); filed = filed.get("filings", filed)
    stocks = list(dict.fromkeys(t for t, _ in s1.load_constituents() + s1.load_midcaps()))
    px = s1.prices(["SPY"] + stocks + s1.FUNDS)
    print("prices", px.shape, flush=True)
    A_df = s1.abnormal(px); days, T = A_df.index, list(A_df.columns)
    R = [t for t in filed if t in T and len(filed[t]) >= 20]
    dset = {t: ed.days(filed[t], days) for t in R}
    A = A_df.to_numpy(float); M = np.minimum(np.abs(A), np.nanpercentile(np.abs(A), 99, axis=0))
    where = {d: k for k, d in enumerate(days)}
    for j, t in enumerate(T):
        for d in ed.days(filed.get(t, []), days):
            k = where[d]; M[max(0, k - 1):k + 2, j] = np.nan
    X = M / s1.nearby(M) - 1; X = np.minimum(X, np.nanpercentile(X, 99.5, axis=0))
    yrs, sec = days.year.to_numpy(), sector_by_ticker()
    for fn, a in ((h2, (A, X, days, yrs, R, T, dset, sec)), (h5, (A, days, yrs, T, dset)), (h10, (px, sec)), (h6_h8, (px, sec))):
        try:
            fn(*a)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            print(fn.__name__, "FAILED", exc, flush=True)


if __name__ == "__main__":
    main()
