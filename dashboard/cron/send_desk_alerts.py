#!/usr/bin/env python3
# cron/send_desk_alerts.py
# Unstructured Alpha — Investor Pro: the morning email from the Action Desk
#
# Daily in the lifecycle group (15:00 UTC, after the open). utils/desk_alerts.py
# decides who hears what. Exits 2 when there was an email to send and no Resend
# key, 1 if any account failed, 0 otherwise (same contract as send_earnings_confirmed).

from __future__ import annotations

import os
import sys
from pathlib import Path

_here = Path(__file__).resolve().parent.parent
if str(_here) not in sys.path:
    sys.path.insert(0, str(_here))

FROM_EMAIL = os.environ.get("RESEND_FROM_EMAIL", "Unstructured Alpha <brief@unstructuredalpha.com>")
APP_BASE = os.environ.get("APP_BASE_URL", "https://app.unstructuredalpha.com").rstrip("/")


def main() -> int:
    api_key = os.environ.get("RESEND_API_KEY", "")
    no_key: list = []
    from utils import desk_alerts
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
                                   html=body["html"], email_type="desk_alert", idempotency_key=key)
            return r.status_code < 300
        except Exception as exc:
            print(f"[desk-alerts] send failed: {type(exc).__name__}", flush=True)
            return False

    stats = desk_alerts.run(send, today_ny(), APP_BASE)
    print(f"[desk-alerts] {stats}", flush=True)
    if no_key:
        print(f"[desk-alerts] RESEND_API_KEY is not set on this service: {len(no_key)} email(s) not sent.", flush=True)
        return 2
    return 1 if stats["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
