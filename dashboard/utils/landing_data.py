# utils/landing_data.py
# Unstructured Alpha — the small live feed behind the landing page's demo
#
# The landing page (Next.js, on Vercel) lets a visitor pick a core force and
# a size of move and see real stocks that rose and fell most in weeks like
# it. It needs only a few rows per force, not the library, so this builds a
# compact JSON document the page fetches through www (/landing.json).
#
# RULES
#   * Only readings that held up (Clear or Tentative) are listed, largest
#     first on each side; how many stocks showed no link is carried too, so
#     the page can say so.
#   * The data date travels with the rows; an empty library gives an empty
#     list of forces and the page hides the demo rather than invent one.

from __future__ import annotations

from typing import Iterable

from utils import exposure as ex
from utils.explore_page import _unit
from utils.force_pages import ALL_FORCES, force_stats

PER_SIDE = 6


def landing_data(stocks: Iterable[dict]) -> dict:
    stocks = list(stocks)
    forces, newest = [], ""
    for f in ex.FACTORS:
        st = force_stats(f.key, stocks)
        if not st["measured"]:
            continue
        newest = max(newest, st["as_of"])

        def rows(side):
            return [[r["ticker"], r.get("name") or "", round(float(r["impact"]), 4), r["evidence"]]
                    for r in side[:PER_SIDE]]
        forces.append({"key": f.key, "label": f.label, "lower": ex.lower_label(f.label), "phrase": f.shock_phrase,
                       "step": abs(f.shock), "unit": _unit(f), "measured": st["measured"],
                       "none": st["none"], "held_up": len(st["up"]), "held_down": len(st["down"]),
                       "up": rows(st["up"]), "down": rows(st["down"])})
    # How many forces (of every group) have at least one reading: the landing's
    # stats strip states it from here, never as a number written into copy.
    measured = sum(1 for f in ALL_FORCES if any(f.key in (s.get("exposures") or {}) for s in stocks))
    out = {"as_of": newest, "stocks": len(stocks), "forces_measured": measured, "forces": forces}
    # The out-of-sample record for the landing's proof strip (2026-12-09), from the one summary
    # file every page quotes (utils/record_pages), never typed into copy. Left out if unreadable.
    try:
        from utils import record_pages as rp
        s = rp.load_summary()
        clear = rp.pooled(s, "clear")
        if clear is not None:
            out["record"] = {"clear_held_up": clear, "test_years": len(s.get("test_years") or [])}
    except Exception:
        pass
    # The week ahead's live example (utils/week_ahead.market_week): confirmed earnings dates
    # in the next 7 days with a measured reaction, and measured releases. Left out on failure.
    try:
        from utils import week_ahead as wa
        names = {s["ticker"]: s.get("name") or "" for s in stocks}
        out["week"] = wa.market_week(list(names), wa.today_ny(), names=names)
    except Exception:
        pass
    return out
