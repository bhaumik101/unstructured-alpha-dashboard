"""Build the bundled catalyst calendar (utils/data/event_calendar.json.gz) from official sources.

    python scripts/build_event_calendar.py            # full history from 2015, ~10 minutes
    python scripts/build_event_calendar.py --check    # validate the bundled file only

Past data releases are ALFRED first prints; FOMC from the Federal Reserve's
pages; EIA from its report archive and schedule. Upcoming data-release dates
need FRED_API_KEY and are filled by cron/refresh_event_calendar.py in
production. Any source that fails is reported and leaves that event type out
of the file, never estimated.
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils import event_calendar as ec  # noqa: E402


def build(today: date) -> dict:
    events: dict = {}
    hist = []
    for y in range(ec.START.year, 2021):
        hist += ec.fomc_from_historical(ec.http_get(ec.FED_HISTORICAL.format(year=y)), y)
    events["fomc"] = ec.merge(hist, ec.fomc_from_calendar(ec.http_get(ec.FED_CALENDAR)))
    events["eia_crude"] = ec.merge(ec.eia_from_archive(ec.http_get(ec.EIA_ARCHIVE)),
                                   ec.eia_upcoming(ec.http_get(ec.EIA_SCHEDULE), today))
    minutes = []
    for y in range(ec.START.year, 2021):
        minutes += ec.fomc_minutes(ec.http_get(ec.FED_HISTORICAL.format(year=y)))
    events["fomc_minutes"] = [r for r in ec.merge(minutes, ec.fomc_minutes(ec.http_get(ec.FED_CALENDAR)))
                              if r["date"] >= ec.START.isoformat()]
    end = date(today.year + 1, 12, 31)
    events["opex"] = ec.opex_events(ec.START, end, today, quarterly=False)
    events["quad_witching"] = ec.opex_events(ec.START, end, today, quarterly=True)
    alfred = [e for e in ec.EVENT_TYPES if e.source == "alfred"]
    done_dir = Path("/tmp/event_calendar_build")       # finished series survive a rerun
    done_dir.mkdir(exist_ok=True)

    def one(e):
        f = done_dir / f"{e.key}_{today.isoformat()}.json"
        if f.exists():
            return json.loads(f.read_text())
        rows = ec.first_prints(e.series_id, ec.START, today)
        f.write_text(json.dumps(rows))
        return rows

    with ThreadPoolExecutor(max_workers=2) as pool:
        events.update(dict(zip([e.key for e in alfred], pool.map(one, alfred))))
    return events


def main() -> int:
    today = date.today()
    if "--check" not in sys.argv:
        events = build(today)
        ec.write_snapshot(events)
        print({k: len(v) for k, v in events.items()})
    problems = ec.check(ec.load_snapshot(), today)
    for p in problems:
        print("CHECK", p)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
