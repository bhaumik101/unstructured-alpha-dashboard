#!/usr/bin/env python3
"""Run compatible low-frequency maintenance tasks in one Render invocation.

Render bills and boots cron jobs independently.  These tasks already share the
same schedule and environment, so separate services paid the startup cost four
times while doing mostly small database checks.  Grouping them keeps every
task's existing idempotency and failure isolation while using one process.
"""

from __future__ import annotations

import argparse
import importlib
import sys

from utils.memory import release_memory


GROUPS = {
    "lifecycle": (
        "cron.send_trial_reminder",
        "cron.send_onboarding_day3",
        "cron.send_onboarding_day7",
        "cron.send_reengagement",
        # Investor Pro: a holding's earnings date was confirmed (utils/earnings_alerts.py).
        # Here because this service has the Resend key; the 07:00 health run records them.
        "cron.send_earnings_confirmed",
        # Investor Pro: a rule on the Action Desk needs a decision (utils/desk_alerts.py).
        "cron.send_desk_alerts",
    ),
    "watchlist-insights": (
        "cron.send_score_moved",
        "cron.send_velocity_alerts",
    ),
    # Both watchdogs in one service. They answer complementary questions -- is
    # the data still arriving, and is what we publish still reachable where we
    # publish it -- and each signals failure by returning non-zero, which the
    # loop above now honours.
    "health": (
        "cron.check_data_freshness",
        "cron.check_public_surfaces",
        # Not a watchdog, but daily and light (~320 small Yahoo requests, ~3
        # minutes): each company's next earnings date for "the week ahead"
        # (utils/week_ahead.py). Last, so a slow Yahoo never delays the checks.
        "cron.refresh_earnings_calendar",
        # Every stock through five crashes, for the public /crash pages. Fills in
        # over the first runs, then does almost nothing (each stock monthly).
        "cron.measure_crashes",
    ),
    # Both weekly, both warm data before a visitor asks for it. The stock
    # library goes first: it has a memory guard, and the pre-warm after it
    # does not need the headroom back.
    "weekly-universe": (
        "cron.measure_library",
        # cron.grow_universe retired 2026-12-09 (utils/retired_jobs.py).
        # Announces the re-measured pages to search engines (IndexNow). After
        # the library, so every page it names already carries the new week.
        "cron.ping_indexnow",
        # Fund look-through from new SEC N-PORT filings: ~80 small feed
        # requests most weeks, parsing only funds whose filing changed.
        # Light (~100s, no library-sized memory), so before track_record.
        "cron.refresh_lookthrough",
        # The NY Fed's 10-year yield split (term premium / expected path):
        # one 10 MB download, parsed here so the web app never does.
        "cron.refresh_acm",
        # Kenneth French's weekly factors (~40 KB): the independent check of
        # the report's market adjustment and style tilts.
        "cron.refresh_famafrench",
        # The catalyst calendar: ALFRED first prints, Fed and EIA pages, and
        # FRED's release schedule (a few dozen small requests).
        "cron.refresh_event_calendar",
        # Each stock's reaction to each event type (catalysts step 3): prices
        # since 2015 in batches of 50, ~0.25s of arithmetic per stock, ~5 minutes.
        # After the calendar, so last week's releases are in it.
        "cron.measure_catalysts",
        # Monthly in practice: it skips itself if a result from the last 28
        # days exists. Last, so it never holds the library's memory headroom.
        "cron.track_record",
    ),
}


# Groups whose jobs each run in a fresh interpreter. Render counts every process in the
# container against 512MB, and a job run in-process leaves its imports and caches in
# run_group's own process: on 2026-12-09 the catalyst job's memory guard (which counts
# its parents) found no room left and measured nothing. Every module in these groups
# exits with its main()'s return code, so failures still count.
ISOLATED_GROUPS = frozenset({"weekly-universe"})


def _run_in_subprocess(module_name: str) -> int:
    import subprocess
    from pathlib import Path
    return subprocess.run([sys.executable, "-m", module_name],
                          cwd=str(Path(__file__).resolve().parent.parent)).returncode


def run_group(name: str, run_isolated=_run_in_subprocess) -> int:
    failures: list[str] = []
    for module_name in GROUPS[name]:
        label = module_name.rsplit(".", 1)[-1]
        print(f"[cron-group] starting group={name} job={label}", flush=True)
        try:
            rc = (run_isolated(module_name) if name in ISOLATED_GROUPS
                  else importlib.import_module(module_name).main())
            # A job may report failure by RETURNING non-zero rather than
            # raising -- cron/check_data_freshness.py does exactly that, and so
            # does check_public_surfaces. Ignoring the return value meant a
            # grouped watchdog could report a stalled pipeline and the group
            # would still exit 0, which is the failure the watchdog exists to
            # prevent. Harmless until now only because every previously grouped
            # job returns None.
            if isinstance(rc, int) and rc != 0:
                failures.append(label)
                print(
                    f"[cron-group] failed group={name} job={label} exit={rc}",
                    file=sys.stderr, flush=True,
                )
            else:
                print(f"[cron-group] completed group={name} job={label}", flush=True)
        except Exception as exc:
            failures.append(label)
            print(
                f"[cron-group] failed group={name} job={label} "
                f"error={str(exc)[:180]}",
                file=sys.stderr,
                flush=True,
            )
        finally:
            release_memory()

    if failures:
        print(f"[cron-group] group={name} failures={','.join(failures)}", flush=True)
        return 1
    print(f"[cron-group] group={name} all_jobs_completed", flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("group", choices=sorted(GROUPS))
    args = parser.parse_args()
    return run_group(args.group)


if __name__ == "__main__":
    raise SystemExit(main())
