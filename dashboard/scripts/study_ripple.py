"""Research: whose earnings move OTHER stocks? (docs/RIPPLE.md)

    python scripts/study_ripple.py            # prices from Yahoo, dates from utils/data/earnings_dates.json.gz

Rules fixed before the first run:
  * a stock's move is its return beyond its own market beta (trailing 252 days, known the day before);
    its size is judged against the same stock's days 2 to 10 sessions either side, so a busy season or
    a volatile year can't pass for a reaction;
  * the stock's own earnings day, and the sessions either side, never count;
  * a link needs 16+ reports, z >= Z in the training years, and a move 1.25x+ its nearby days;
  * when two reporters share days, the stronger keeps them, and the other must pass on what is left;
  * walk-forward: chosen on six years, checked on the next two, three times;
  * null: the same search on each reporter's dates moved 5 to 14 sessions, and the same check.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cron.measure_library import load_constituents, load_midcaps  # noqa: E402
from utils import earnings_dates as ed  # noqa: E402
from utils.sector_pages import sector_by_ticker  # noqa: E402

START, MIN_N, MIN_RATIO, ZS = "2014-06-01", 16, 1.25, (3.0, 4.0, 5.0)
FUNDS = ["QQQ", "XLK", "SOXX", "SMH", "XLF", "XLE", "XLV", "XLY", "XLP", "XLI", "XLC", "XLU", "XLRE", "XLB", "IWM", "VUG", "VTV", "SCHD",
         "KRE", "ITB", "XBI", "IGV", "ARKK", "VGT", "MTUM", "JETS", "XRT", "IYT"]
OUT = ROOT / "ripple_result.json"


def prices(tickers):
    import yfinance as yf
    got = {}
    for i in range(0, len(tickers), 50):
        b = tickers[i:i + 50]
        for attempt in range(4):
            try:
                df = yf.download(b, start=START, auto_adjust=True, progress=False, group_by="column", threads=8, timeout=60)["Close"]
                if isinstance(df, pd.Series):
                    df = df.to_frame(b[0])
                ok = [c for c in df.columns if df[c].notna().sum() > 300]
                if len(ok) >= 0.5 * len(b):
                    got.update({c: df[c] for c in ok})
                    break
            except Exception as exc:
                print("retry", type(exc).__name__, flush=True)
            time.sleep(20 * (attempt + 1))
        time.sleep(1.0)
    out = pd.DataFrame(got)
    out.index = pd.DatetimeIndex(out.index).tz_localize(None).normalize()
    return out.sort_index()


def abnormal(px):
    r = px.pct_change(fill_method=None)
    m = r["SPY"]
    r = r.where(r.abs() < 0.9)
    cov = r.rolling(252, min_periods=120).cov(m)
    beta = cov.div(m.rolling(252, min_periods=120).var(), axis=0).shift(1)
    return (r.sub(beta.mul(m, axis=0))).drop(columns=["SPY"])


def nearby(M):
    """Mean of each column 2 to 10 sessions either side, own-earnings days already blank."""
    v, ok = np.nan_to_num(M), np.isfinite(M).astype(float)
    n = len(M)
    s, c = np.zeros_like(v), np.zeros_like(v)
    for k in range(2, 11):
        s[k:] += v[:n - k]; c[k:] += ok[:n - k]
        s[:n - k] += v[k:]; c[:n - k] += ok[k:]
    return np.where(c >= 8, s / np.maximum(c, 1), np.nan)


def scores(E, X, B):
    """E reporters x days (0/1), X = |move|/nearby - 1: n, mean, z for every reporter x stock."""
    ok = np.isfinite(X).astype(np.float32)
    v = np.nan_to_num(X).astype(np.float32)
    n = E @ ok
    mean = (E @ v) / np.maximum(n, 1)
    var = (E @ (v * v)) / np.maximum(n, 1) - mean ** 2
    # The spread is the stock's own over ALL days: fifteen lucky quiet reports can't shrink it.
    sd = np.nanstd(X, axis=0)
    z = mean / (np.maximum(sd, np.sqrt(np.maximum(var, 0))) / np.sqrt(np.maximum(n, 1)))
    return n, mean, z


def choose(E, X, z0, names_r, names_t):
    n, mean, z = scores(E, X, None)
    hit = (n >= MIN_N) & (z >= z0) & (1 + mean >= MIN_RATIO)
    pos = {t: j for j, t in enumerate(names_t)}
    for i, r in enumerate(names_r):
        if r in pos:
            hit[i, pos[r]] = False
    links = []
    for j in np.where(hit.any(0))[0]:
        used = np.zeros(E.shape[1], bool)
        for i in sorted(np.where(hit[:, j])[0], key=lambda i: -z[i, j]):
            e = (E[i] > 0) & ~used
            x = X[e, j]; x = x[np.isfinite(x)]
            if len(x) < 12:
                continue
            sd = np.nanstd(X[:, j])
            zz = x.mean() / (max(sd, x.std()) / np.sqrt(len(x)))
            if zz < 3 or 1 + x.mean() < MIN_RATIO:
                continue
            links.append((i, j, float(1 + mean[i, j]), float(z[i, j]), int(n[i, j])))
            used |= E[i] > 0
    return links


def check(links, E, X, A, tr, te, col):
    rows = []
    for i, j, ratio, z, n in links:
        e = (E[i] > 0) & te
        x = X[e, j]; x = x[np.isfinite(x)]
        if len(x) < 5:
            continue
        ar_tr, at_tr = A[(E[i] > 0) & tr, col[i]] if col[i] >= 0 else np.array([]), A[(E[i] > 0) & tr, j]
        agree = cr = None
        if col[i] >= 0:
            g = np.isfinite(ar_tr) & np.isfinite(at_tr)
            if g.sum() >= 12:
                cr = float(np.corrcoef(ar_tr[g], at_tr[g])[0, 1])
                a, b = A[e, col[i]], A[e, j]
                k = np.isfinite(a) & np.isfinite(b)
                if abs(cr) >= 0.3 and k.sum() >= 5:
                    agree = (int((np.sign(a[k]) * np.sign(cr) == np.sign(b[k])).sum()), int(k.sum()))
        rows.append({"i": i, "j": j, "train": ratio, "z": z, "test": float(1 + x.mean()), "nt": len(x), "corr": cr, "agree": agree})
    return rows


def summary(rows):
    if not rows:
        return {"links": 0}
    t = np.array([r["test"] for r in rows])
    ag = [r["agree"] for r in rows if r["agree"]]
    return {"links": len(rows), "median_test": round(float(np.median(t)), 3), "above_1": round(float((t > 1).mean()), 3),
            "above_1.15": round(float((t > 1.15).mean()), 3), "mean_test": round(float(t.mean()), 3),
            "direction": [sum(a for a, _ in ag), sum(b for _, b in ag)], "directional_links": len(ag)}


def main():
    filed = ed.load_snapshot()
    filed = filed.get("filings", filed)
    stocks = list(dict.fromkeys(t for t, _ in load_constituents() + load_midcaps()))
    px = prices(["SPY"] + stocks + FUNDS)
    print("prices", px.shape, px.index[0], px.index[-1], flush=True)
    A_df = abnormal(px)
    days, T = A_df.index, list(A_df.columns)
    R = [t for t in filed if t in T and len(filed[t]) >= 20]
    dset = {t: ed.days(filed[t], days) for t in R}
    A = A_df.to_numpy(float)
    M = np.abs(A)
    cap = np.nanpercentile(M, 99, axis=0)
    M = np.minimum(M, cap)
    where = {d: k for k, d in enumerate(days)}
    for j, t in enumerate(T):                       # its own report, and the sessions either side
        for d in ed.days(filed.get(t, []), days):
            k = where[d]
            M[max(0, k - 1):k + 2, j] = np.nan
    X = M / nearby(M) - 1
    X = np.minimum(X, np.nanpercentile(X, 99.5, axis=0))
    col = [T.index(r) for r in R]

    def grid(shift_rng=None):
        E = np.zeros((len(R), len(days)), np.float32)
        for i, r in enumerate(R):
            s = 0 if shift_rng is None else int(shift_rng.choice([-1, 1]) * shift_rng.integers(5, 15))
            for d in dset[r]:
                k = where[d] + s
                if 0 <= k < len(days):
                    E[i, k] = 1
        return E
    yrs = days.year.to_numpy()
    real, fakes = grid(), [grid(np.random.default_rng(s)) for s in (1, 2, 3)]
    sec = sector_by_ticker()
    out = {"stocks": len(T), "reporters": len(R), "through": str(days[-1])[:10], "walk": {}}
    keep = []
    for z0 in ZS:
        pooled = {"real": [], "fake": []}
        for y in (2021, 2023, 2025):
            tr, te = (yrs >= y - 6) & (yrs < y), (yrs >= y) & (yrs < y + 2)
            Xt = X[tr]
            for name, E in [("real", real)] + [("fake", f) for f in fakes]:
                rows = check(choose(E[:, tr], Xt, z0, R, T), E, X, A, tr, te, col)
                for r in rows:
                    r["y"] = y
                pooled[name] += rows
        rr = pooled["real"]
        same = [r for r in rr if sec.get(R[r["i"]]) and sec.get(R[r["i"]]) == sec.get(T[r["j"]])]
        cross = [r for r in rr if sec.get(R[r["i"]]) and sec.get(T[r["j"]]) and sec.get(R[r["i"]]) != sec.get(T[r["j"]])]
        fund = [r for r in rr if T[r["j"]] in FUNDS]
        out["walk"][str(z0)] = {"real": summary(rr), "fake_x3": summary(pooled["fake"]), "same_sector": summary(same), "cross_sector": summary(cross),
                                "funds": summary(fund), "by_window": {y: summary([r for r in rr if r["y"] == y]) for y in (2021, 2023, 2025)}}
        print(z0, json.dumps(out["walk"][str(z0)]), flush=True)
    recent = yrs >= 2020
    now = {}
    for z0 in ZS:
        L = choose(real[:, recent], X[recent], z0, R, T)
        now[str(z0)] = len(L)
        if z0 == 4.0:
            for i, j, ratio, z, n in L:
                e = (real[i] > 0) & recent
                a, b = A[e, col[i]], A[e, j]
                g = np.isfinite(a) & np.isfinite(b) & np.isfinite(X[e, j])
                keep.append([R[i], T[j], round(ratio, 2), round(z, 1), n, round(float(np.median(np.abs(b[g])) * 100), 2),
                             round(float(np.corrcoef(a[g], b[g])[0, 1]), 2), round(float(np.nanmax(np.abs(b[g])) * 100), 1)])
    out["now"] = now
    out["now_fake"] = {str(z0): [len(choose(f[:, recent], X[recent], z0, R, T)) for f in fakes] for z0 in ZS}
    out["links"] = sorted(keep, key=lambda r: -r[3])
    OUT.write_text(json.dumps(out))
    print(json.dumps({k: v for k, v in out.items() if k != "links"}, indent=1), flush=True)


if __name__ == "__main__":
    main()
