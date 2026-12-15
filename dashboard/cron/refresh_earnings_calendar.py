#!/usr/bin/env python3
# cron/refresh_earnings_calendar.py
# Unstructured Alpha — refresh each company's next earnings date (daily)
#
# Feeds "the week ahead" (utils/week_ahead.py): the report and the Sunday email
# say which holdings report earnings soon, with each date labelled confirmed or
# Yahoo's estimate (utils/earnings_calendar.py).
#
# Daily, in the "health" group. Each run fetches the PER_RUN stalest companies
# (never-fetched first) out of every saved portfolio's holdings plus the stock
# library, one small request each, so the ~950 companies turn over about every
# three days and a saved holding is fetched within a day of being saved. Funds
# have no earnings and are skipped.
#
# Exits 1 only when it asked and every request failed (Yahoo unreachable or
# throttling the whole run), so the run shows red on Render. A company with no
# date published is not a failure.
#
# Run manually from dashboard/:
#   python -m cron.refresh_earnings_calendar

from __future__ import annotations

import sys
from pathlib import Path

_here = Path(__file__).resolve().parent.parent
if str(_here) not in sys.path:
    sys.path.insert(0, str(_here))

PER_RUN = 320


def targets() -> list[str]:
    """Saved holdings first (what the email and Pro read), then the stock library."""
    from sqlalchemy import select

    from utils import db, stock_library
    from utils.catalysts import universe
    try:
        with db.engine.begin() as conn:
            saved = [r[0] for r in conn.execute(select(db.portfolio_holdings.c.ticker).distinct()).all()]
    except Exception:
        saved = []
    library = [s["ticker"] for s in stock_library.latest(limit=5000)]
    funds = {t for t, (_, sector) in universe().items() if sector == "Funds"}
    return [t for t in dict.fromkeys(str(x).upper() for x in saved + library if x) if t not in funds]


def main() -> int:
    from utils import earnings_calendar as ecal
    from utils.db import init_db
    init_db()
    every = targets()
    batch = ecal.stalest(every, PER_RUN)
    stats = ecal.refresh(batch)
    print(f"[earnings-calendar] {len(every)} companies; this run {stats}", flush=True)
    return 1 if stats["asked"] and stats["failed"] == stats["asked"] else 0


if __name__ == "__main__":
    sys.exit(main())
