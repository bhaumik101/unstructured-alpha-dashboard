#!/usr/bin/env python3
# cron/send_earnings_confirmed.py
# Unstructured Alpha — Investor Pro: a holding's earnings date was confirmed
#
# Daily, in the lifecycle group (15:00 UTC, after the 07:00 date fetch). Emails
# each opted-in Investor Pro account the confirmations the fetch recorded for
# companies in its saved portfolios (utils/earnings_alerts.py).
#
# Exits 2 without a Resend key (nothing sent), 1 if any send failed.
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


def main() -> int:
    api_key = os.environ.get("RESEND_API_KEY", "")
    if not api_key:
        print("[earnings-confirmed] RESEND_API_KEY is not set. Nothing was sent.", flush=True)
        return 2
    from utils import earnings_alerts as ea
    from utils.db import init_db
    from utils.email import _post_resend_email
    from utils.week_ahead import today_ny
    init_db()

    def send(to: str, body: dict, key: str) -> bool:
        try:
            r = _post_resend_email(api_key=api_key, from_email=FROM_EMAIL, to_email=to, subject=body["subject"],
                                   html=body["html"], email_type="earnings_confirmed", idempotency_key=key)
            return r.status_code < 300
        except Exception as exc:
            print(f"[earnings-confirmed] send failed: {type(exc).__name__}", flush=True)
            return False

    stats = ea.run(send, today_ny(), APP_BASE)
    print(f"[earnings-confirmed] {stats}", flush=True)
    return 1 if stats["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
