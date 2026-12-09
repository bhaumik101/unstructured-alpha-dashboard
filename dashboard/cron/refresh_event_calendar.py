"""Weekly: refresh the catalyst calendar (cron/run_group weekly-universe).

Stores, into event_dates, what each official source shows now:
  * the last 120 days of ALFRED first prints for each data release;
  * FOMC decisions and scheduled meetings from the Federal Reserve's calendar;
  * EIA's report archive and its schedule of the coming weeks;
  * Fed minutes release dates; options expirations from the OCC's third-Friday rule;
  * upcoming data-release dates from FRED's release calendar (FRED_API_KEY),
    each cross-checked against ALFRED's first prints for the past year.
utils/event_calendar.calendar() merges these over the bundled history. A
source that fails is reported and leaves what was stored; nothing is filled
in. Exits non-zero if any source failed, so Render shows it.
"""

from __future__ import annotations

import os
import sys
from datetime import date, datetime, timedelta, timezone

from utils import event_calendar as ec


def _store(rows_by_key: dict) -> int:
    from utils import db
    if db.IS_SQLITE:
        from sqlalchemy.dialects.sqlite import insert as _ins
    else:
        from sqlalchemy.dialects.postgresql import insert as _ins
    now = datetime.now(timezone.utc).isoformat()[:19]
    rows = [{"event_key": k, "event_date": r["date"], "kind": r["kind"], "source": r["source"][:64],
             "period": r.get("period"), "unscheduled": bool(r.get("unscheduled")), "updated_at": now}
            for k, rs in rows_by_key.items() for r in rs]
    if not rows:
        return 0
    stmt = _ins(db.event_dates).values(rows)
    stmt = stmt.on_conflict_do_update(index_elements=["event_key", "event_date"],
                                      set_={c: stmt.excluded[c] for c in ("kind", "source", "period",
                                                                         "unscheduled", "updated_at")})
    with db.engine.begin() as conn:
        conn.execute(stmt)
    return len(rows)


def _drop_future_scheduled(key: str, today: date) -> int:
    from sqlalchemy import delete
    from utils import db
    t = db.event_dates
    with db.engine.begin() as conn:
        return conn.execute(delete(t).where(t.c.event_key == key, t.c.kind == "scheduled",
                                            t.c.event_date >= today.isoformat(),
                                            t.c.source == "FRED release calendar")).rowcount or 0


def main() -> int:
    today = date.today()
    got, failed = {}, []
    key = os.environ.get("FRED_API_KEY", "")
    for e in ec.EVENT_TYPES:
        try:
            if e.source == "alfred" and key:     # one small request per series
                got[e.key] = ec.first_prints_fred(e.series_id, today - timedelta(days=120), today, key)
            elif e.source == "alfred":
                got[e.key] = ec.first_prints(e.series_id, today - timedelta(days=120), today)
            elif e.source == "fomc":
                got[e.key] = ec.fomc_from_calendar(ec.http_get(ec.FED_CALENDAR))
            elif e.source == "fomc_minutes":
                got[e.key] = ec.fomc_minutes(ec.http_get(ec.FED_CALENDAR))
            elif e.source == "rule":
                got[e.key] = ec.opex_events(today - timedelta(days=60), today + timedelta(days=200), today,
                                            quarterly=e.key == "quad_witching")
            elif e.source == "eia":
                got[e.key] = ec.merge(ec.eia_from_archive(ec.http_get(ec.EIA_ARCHIVE)),
                                      ec.eia_upcoming(ec.http_get(ec.EIA_SCHEDULE), today))
        except Exception as exc:
            failed.append(e.key)
            print(f"[calendar] {e.key}: {type(exc).__name__}: {str(exc)[:140]}", file=sys.stderr, flush=True)
    if key:
        for e in (x for x in ec.EVENT_TYPES if x.source == "alfred"):
            try:
                official = ec.fred_release_dates(e.series_id, key, start=today - timedelta(days=400))
                agree = ec.cross_check(ec.calendar(today).get(e.key, []), official, today)
                print(f"[calendar] {e.key}: FRED schedule vs ALFRED first prints, past year: {agree}", flush=True)
                if not ec.schedule_trusted(agree):
                    # FRED's release also carries later estimates (GDP's second and third,
                    # durable goods' full report, ...): its dates are not this event's.
                    dropped = _drop_future_scheduled(e.key, today)
                    print(f"[calendar] {e.key}: FRED schedule is not first prints only; no upcoming "
                          f"dates kept ({dropped} removed)", flush=True)
                    continue
                got.setdefault(e.key, [])
                got[e.key] = ec.merge(got[e.key], [{"date": r["date"], "kind": "scheduled",
                                                    "source": "FRED release calendar"}
                                                   for r in official if r["date"] >= today.isoformat()])
            except Exception as exc:
                failed.append(f"{e.key}:fred")
                print(f"[calendar] {e.key} FRED schedule: {type(exc).__name__}: {str(exc)[:140]}",
                      file=sys.stderr, flush=True)
    else:
        print("[calendar] FRED_API_KEY unset: no upcoming dates for data releases this run", flush=True)
    n = _store(got)
    print(f"[calendar] stored {n} rows: " + ", ".join(f"{k} {len(v)}" for k, v in got.items()), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
