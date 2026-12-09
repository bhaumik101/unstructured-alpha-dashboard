"""Research: does a sector bellwether's earnings report move the rest of its sector? (catalysts, 2026-12-09)

    CATALYST_START=2005-01-01 CATALYST_OUT=/tmp/catalysts05 CATALYST_CAL=... CATALYST_EARN=... \
        python scripts/study_peers.py

One hypothesis per stock, fixed before looking: on the days its sector's bellwether
(below) reports, does the stock move more beyond the S&P 500 than on ordinary days?
The stock's own earnings window and the original seven releases' days are left out.
Bellwethers are the largest company in each GICS sector today, which is a choice made
with hindsight about who is big: the question answered is "has this company's report
moved this stock", not "the sector leader at the time".

Tests, as for every catalyst: the rule (p <= 0.002 and range above 1.05x) on the real
bellwether dates, on 10 fake calendars per sector (same count per year and weekday,
from ordinary days), and a walk-forward (10 years measured, the next checked).
Writes /tmp/catalysts05/peers.json. Research only.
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
from utils import earnings_dates as ed  # noqa: E402
from utils import event_study as es  # noqa: E402

BELLWETHER = {
    "Information Technology": "NVDA", "Communication Services": "GOOGL", "Consumer Discretionary": "AMZN",
    "Consumer Staples": "WMT", "Energy": "XOM", "Financials": "JPM", "Health Care": "LLY",
    "Industrials": "CAT", "Materials": "LIN", "Real Estate": "PLD", "Utilities": "NEE",
}
FAKES = 10
# Four reports a year, less the days shared with the original seven releases (bank reports
# often fall on CPI or PPI days): 6 years held fewer than 24 events, so no walk-forward pair
# could be measured. 10 years measured, the next checked (the 2026-12-09 rerun).
TRAIN = 10


def _fake(days: pd.DatetimeIndex, pool: pd.DatetimeIndex, rng) -> pd.DatetimeIndex:
    out = []
    for (y, w), n in pd.Series(1, index=pd.MultiIndex.from_arrays([days.year, days.weekday])).groupby(level=[0, 1]).sum().items():
        cand = pool[(pool.year == y) & (pool.weekday == w)]
        if len(cand):
            out += list(rng.choice(cand, size=min(int(n), len(cand)), replace=False))
    return pd.DatetimeIndex(sorted(out))


def run(n_perm: int = 1000) -> dict:
    cal = sc._cal()
    rets = sc._returns([])
    idx = rets["SPY"].dropna().index
    earn = sc._earnings()
    uni = cat.universe()
    t1 = es.event_sets({k: v for k, v in cal.items() if k in es.TIER1}, idx)
    tier1 = pd.DatetimeIndex(sorted(set().union(*[set(t1[k]) for k in es.TIER1 if k in t1])))
    base = es.event_sets(cal, idx)["__ordinary_major__"]
    bdays = {}
    for sector, b in BELLWETHER.items():
        f = earn.get(b)
        bdays[sector] = ed.days(f, idx).difference(tier1) if f else pd.DatetimeIndex([])
        print(sector, b, len(bdays[sector]), "report days", flush=True)
    rng = np.random.default_rng(17)
    fakes = {s: [_fake(d, base.difference(d), rng) for _ in range(FAKES)] for s, d in bdays.items()}

    real, fake_rows, wf = [], [], []
    test_years = range(sc.FIRST + TRAIN, 2026)
    for t in [x for x in sc._universe() if x in rets]:
        sector = uni.get(t, ("", ""))[1]
        b = BELLWETHER.get(sector)
        if not b or t == b or not len(bdays.get(sector, [])):
            continue
        inp = sc._inputs(t, rets, earn)
        if inp is None:
            continue
        stock, w = inp
        excl = w[1] if w else pd.DatetimeIndex([])
        ordn = base.difference(excl).difference(bdays[sector])
        moves = es.beyond_market(stock, rets["SPY"], ordn)
        if moves.empty:
            continue
        moves.loc[moves.index.intersection(excl)] = np.nan
        ev = bdays[sector].difference(excl)
        r = es.reaction(moves, ev, ordn, rng, n_perm, 200)
        if r:
            real.append({"t": t, "s": sector, **r.as_dict()})
        for i, fd in enumerate(fakes[sector]):
            fr = es.reaction(moves, fd.difference(excl), ordn.difference(fd), rng, n_perm, 50)
            if fr:
                fake_rows.append({"i": i, "t": t, "s": sector, **fr.as_dict()})
        for y in test_years:
            tr0, tr1 = pd.Timestamp(f"{y - TRAIN}-01-01"), pd.Timestamp(f"{y - 1}-12-31")
            te0, te1 = pd.Timestamp(f"{y}-01-01"), pd.Timestamp(f"{y}-12-31")
            o_tr, e_tr = ordn[(ordn >= tr0) & (ordn <= tr1)], ev[(ev >= tr0) & (ev <= tr1)]
            rt = es.reaction(moves, e_tr, o_tr, rng, n_perm, 50) if len(e_tr) >= es.MIN_EVENTS else None
            if not rt:          # too few days to test the stock: its test year still counts at sector level
                cap = float(np.percentile(moves.loc[tr0:tr1].dropna().abs(), es.CAP_PCT)) if moves.loc[tr0:tr1].notna().sum() > 100 else None
                test = es.raw_ratio(moves.loc[te0:te1], ev[(ev >= te0) & (ev <= te1)], ordn[(ordn >= te0) & (ordn <= te1)], cap)
                if test is not None:
                    wf.append({"t": t, "s": sector, "year": y, "pass": False, "train": None, "test": test})
                continue
            cap = float(np.percentile(moves.loc[tr0:tr1].dropna().abs(), es.CAP_PCT))
            test = es.raw_ratio(moves.loc[te0:te1], ev[(ev >= te0) & (ev <= te1)], ordn[(ordn >= te0) & (ordn <= te1)], cap)
            if test is not None:
                wf.append({"t": t, "s": sector, "year": y, "pass": rt.p <= es.P_MAX and rt.lo > es.LO_MIN,
                           "train": rt.ratio, "test": test})

    rule = lambda r: r["p"] <= es.P_MAX and r["lo"] > es.LO_MIN  # noqa: E731

    def block(sel_real, sel_fake, sel_wf):
        real_rate = sum(map(rule, sel_real)) / max(1, len(sel_real))
        per_fake = [sum(rule(r) for r in sel_fake if r["i"] == i) / max(1, sum(r["i"] == i for r in sel_fake))
                    for i in range(FAKES)]
        held = [p for p in sel_wf if p["pass"]]
        fs = float(np.mean(per_fake)) / real_rate if real_rate else None
        oos = {"pairs": len(held), "windows": len({p["year"] for p in held}),
               "held_up": round(sum(p["test"] > 1 for p in held) / len(held), 3) if held else None,
               "median_test": round(float(np.median([p["test"] for p in held])), 3) if held else None}
        return {"stocks": len(sel_real), "real_rate": round(real_rate, 4), "fake_rate": round(float(np.mean(per_fake)), 4),
                "fake_max": round(float(np.max(per_fake)), 4), "false_share": round(fs, 3) if fs is not None else None,
                "median_ratio": round(median(r["ratio"] for r in sel_real), 3) if sel_real else None,
                "out_of_sample": oos,
                "status": es.event_status(fs, oos["held_up"], oos["pairs"], oos["windows"])}

    def sector_level(s):
        """The sector's median ratio on the real report days against its median on each fake
        calendar: a claim about the sector, tested on dates shared by all its stocks."""
        rr = [r["ratio"] for r in real if r["s"] == s]
        fk = [median([r["ratio"] for r in fake_rows if r["s"] == s and r["i"] == i] or [1.0]) for i in range(FAKES)]
        if not rr:
            return None
        halves = {}
        for lo, hi in (("2005", "2015"), ("2016", "2026")):
            ys = [p["test"] for p in wf if p["s"] == s and lo <= str(p["year"]) <= hi]
            halves[f"{lo}-{hi}"] = round(median(ys), 3) if ys else None
        return {"median_real": round(median(rr), 3), "fake_medians_max": round(max(fk), 3),
                "fake_medians": [round(x, 3) for x in fk], "beats_every_fake": median(rr) > max(fk),
                "test_year_medians": halves}

    out = {"all": block(real, fake_rows, wf),
           "sector_level": {s: sector_level(s) for s in BELLWETHER},
           "by_sector": {s: {"bellwether": b, **block([r for r in real if r["s"] == s], [r for r in fake_rows if r["s"] == s],
                                                      [p for p in wf if p["s"] == s])} for s, b in BELLWETHER.items()},
           "top": sorted(({"t": r["t"], "bellwether": BELLWETHER[r["s"]], "ratio": r["ratio"], "lo": r["lo"]}
                          for r in real if rule(r)), key=lambda x: -x["ratio"])[:25]}
    (sc.OUT / "peers_rows.json").write_text(json.dumps({"real": real, "wf": wf}))
    (sc.OUT / "peers.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1), flush=True)
    return out


if __name__ == "__main__":
    run()
