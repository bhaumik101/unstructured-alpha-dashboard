#!/usr/bin/env python3
# cron/send_earnings_confirmed.py
# Unstructured Alpha — Investor Pro: a holding's earnings date was confirmed
#
# Daily, in the lifecycle group (15:00 UTC, after the 07:00 date fetch). Emails
# each opted-in Investor Pro account the confirmations the fetch recorded for
# companies in its saved portfolios (utils/earnings_alerts.py).
#
# Exits 2 when there was an email to send and no Resend key, 1 if any send failed,
# 0 otherwise. The key is needed only for an actual send: on 2026-12-16 the
# lifecycle service turned out to have no RESEND_API_KEY value (render.yaml
# declares it with sync: false), and refusing up front failed the whole group
# every day while nobody had opted in -- a daily red run that hides real ones.
#
# Run manually from dashboard/:
#   python -m cron.send_earnings_confirmed

from __future__ import annotations

import os
import sys
from pathlib import Path

_here = Path(__file__).resolve().parent.parent
if str(_here) not in sys.path:
    sys.path.insert(0, str(_here))

FROM_EMAIL = os.environ.get("RESEND_FROM_EMAIL", "Unstructured Alpha <brief@unstructuredalpha.com>")
APP_BASE = os.environ.get("APP_BASE_URL", "https://app.unstructuredalpha.com").rstrip("/")


SITE_BASE = os.environ.get("SEO_BASE_URL", "https://www.unstructuredalpha.com").rstrip("/")


def _watches(api_key: str, no_key: list) -> dict:
    from utils import earnings_watch as ew
    from utils.public_weekly import _post
    from utils.week_ahead import today_ny

    def send(to: str, mail: dict, key: str) -> bool:
        if not api_key:
            no_key.append(to)
            return False
        try:
            return _post(to, mail, "earnings_watch", key)
        except Exception as exc:
            print(f"[earnings-watch] send failed: {type(exc).__name__}", flush=True)
            return False
    try:
        return ew.notify(send, today_ny(), SITE_BASE, APP_BASE)
    except Exception as exc:
        print(f"[earnings-watch] skipped: {type(exc).__name__}", flush=True)
        return {"sent": 0, "failed": 0}


def main() -> int:
    api_key = os.environ.get("RESEND_API_KEY", "")
    no_key: list = []
    from utils import earnings_alerts as ea
    from utils.db import init_db
    from utils.email import _post_resend_email
    from utils.week_ahead import today_ny
    init_db()

    def send(to: str, body: dict, key: str) -> bool:
        if not api_key:
            no_key.append(to)
            return False
        try:
            r = _post_resend_email(api_key=api_key, from_email=FROM_EMAIL, to_email=to, subject=body["subject"],
                                   html=body["html"], email_type="earnings_confirmed", idempotency_key=key)
            return r.status_code < 300
        except Exception as exc:
            print(f"[earnings-confirmed] send failed: {type(exc).__name__}", flush=True)
            return False

    stats = ea.run(send, today_ny(), APP_BASE)
    print(f"[earnings-confirmed] {stats}", flush=True)
    # The free earnings-date watches from the public earnings pages (utils/earnings_watch.py).
    watched = _watches(api_key, no_key)
    print(f"[earnings-watch] {watched}", flush=True)
    stats["failed"] += watched.get("failed", 0)
    if no_key:
        print(f"[earnings-confirmed] RESEND_API_KEY is not set on this service: {len(no_key)} email(s) "
              "not sent; they go out on the first run after it is set.", flush=True)
        return 2
    return 1 if stats["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
