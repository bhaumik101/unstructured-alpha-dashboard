"""What the forces scene draws (components/forces): measured readings in, nothing worked out here.

push(report)      the report's holdings on a pane; push a force and each rises or sinks by its own reading
pillars(report)   one stock's five readings with their 90% ranges
cloud(stocks)     every stored stock, placed by its readings for three forces at a time
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

import streamlit.components.v1 as components

from utils import exposure as ex

scene = components.declare_component("forces_scene", path=str(Path(__file__).resolve().parent.parent / "components" / "forces"))

SHORT = {"rates": "rates", "inflation": "inflation", "dollar": "the dollar", "oil": "oil", "credit": "credit spreads"}
FALLS = {"rates": "the 10-year Treasury yield fell 0.25 percentage points", "inflation": "10-year inflation expectations fell 0.25 percentage points",
         "dollar": "the trade-weighted U.S. dollar fell 2%", "oil": "the price of oil fell 10%", "credit": "corporate credit spreads narrowed 0.25 percentage points"}
SURE = ("clear", "tentative")


def _forces(keys) -> List[dict]:
    return [{"key": f.key, "label": f.label, "short": SHORT[f.key], "up": f.shock_phrase, "down": FALLS[f.key]} for f in ex.FACTORS if f.key in keys]


def _r(x: dict) -> dict:
    return {"v": round(float(x["impact"]), 4), "e": x["evidence"]}


def push(report: dict) -> Optional[dict]:
    """None for a single holding: that is a pillar, not a portfolio."""
    readings = (report.get("portfolio") or {}).get("readings") or {}
    rows: dict = {}
    for key, items in (report.get("contributions") or {}).items():
        for c in items:
            rows.setdefault(c["ticker"], {"t": c["ticker"], "w": round(float(c["weight_pct"]), 3), "r": {}})["r"][key] = _r(c)
    keys = [k for k in readings if any(k in h["r"] for h in rows.values())]
    forces = _forces(keys)
    if len(rows) < 2 or not forces:
        return None
    sure = [abs(x["v"]) for h in rows.values() for x in h["r"].values() if x["e"] in SURE]
    order = [k for k in report.get("top_exposures") or []]
    forces.sort(key=lambda f: order.index(f["key"]) if f["key"] in order else 99)
    return {"kind": "push", "forces": forces, "rows": sorted(rows.values(), key=lambda h: -h["w"]),
            "total": {k: _r(readings[k]) for k in keys if readings[k].get("impact") is not None}, "top": max(sure, default=1.0)}


def pillars(report: dict, name: str) -> Optional[dict]:
    readings = {k: x for k, x in ((report.get("portfolio") or {}).get("readings") or {}).items() if x.get("impact") is not None and x.get("low") is not None}
    forces = _forces(readings)
    if not forces:
        return None
    total = {f["key"]: {**_r(readings[f["key"]]), "lo": round(float(readings[f["key"]]["low"]), 4), "hi": round(float(readings[f["key"]]["high"]), 4)} for f in forces}
    return {"kind": "pillars", "name": name, "forces": forces, "total": total, "top": max(max(abs(x["lo"]), abs(x["hi"])) for x in total.values()) or 1.0}


def cloud(stocks: List[dict]) -> Optional[dict]:
    """Each axis runs to the 97th percentile of what is stored, so one wild stock can't flatten the rest;
    anything past it sits at the edge and its label still gives the real figure."""
    keys = [f.key for f in ex.FACTORS]
    points = []
    for s in stocks:
        e = s.get("exposures") or {}
        v = [e[k]["impact"] if k in e and e[k].get("impact") is not None else None for k in keys]
        if any(x is not None for x in v):
            points.append({"t": s["ticker"], "n": (s.get("name") or "")[:40], "v": [None if x is None else round(float(x), 3) for x in v],
                           "c": [1 if (e.get(k) or {}).get("evidence") == "clear" else 0 for k in keys]})
    if len(points) < 20:
        return None
    forces = _forces(keys)
    for i, f in enumerate(forces):
        a = sorted(abs(p["v"][i]) for p in points if p["v"][i] is not None)
        f["span"] = round(a[min(len(a) - 1, int(0.97 * len(a)))], 4) if a and a[-1] > 0 else 1.0
    return {"kind": "cloud", "forces": forces, "points": points}
