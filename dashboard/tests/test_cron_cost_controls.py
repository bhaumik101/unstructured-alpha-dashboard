"""Regression coverage for the Render cron cost and reliability pass."""

from pathlib import Path

import yaml


DASHBOARD = Path(__file__).resolve().parent.parent


def _cron_services() -> dict[str, dict]:
    blueprint = yaml.safe_load((DASHBOARD / "render.yaml").read_text())
    return {
        service["name"]: service
        for service in blueprint["services"]
        if service.get("type") == "cron"
    }


def test_paid_standard_web_service_has_no_keep_warm_cron():
    crons = _cron_services()
    assert "unstructured-alpha-keep-warm" not in crons


RETIRED_SERVICES = {
    "unstructured-alpha-threshold-alerts", "unstructured-alpha-score-core", "unstructured-alpha-score-rest",
    "unstructured-alpha-brief-subscribers", "unstructured-alpha-signal-flip-alerts", "unstructured-alpha-weekly-brief",
    "unstructured-alpha-tweet-best-ideas", "unstructured-alpha-tweet-flips",
}


def test_retired_signal_jobs_are_gone_from_the_blueprint():
    """Deleted on Render on 2026-12-09 with the retired macro-signal product (utils/retired_jobs.py).
    Left in render.yaml, a Blueprint sync would recreate them."""
    crons = _cron_services()
    assert not RETIRED_SERVICES & set(crons)
    assert "unstructured-alpha-webhooks" not in crons and "unstructured-alpha-watchlist-alerts" not in crons


def test_low_frequency_jobs_are_grouped():
    crons = _cron_services()
    assert crons["unstructured-alpha-lifecycle"]["startCommand"].endswith(
        "run_group lifecycle"
    )
    assert crons["unstructured-alpha-watchlist-insights"]["startCommand"].endswith(
        "run_group watchlist-insights"
    )
    # The freshness watchdog runs the "health" group rather than its own module:
    # the canonical-host check shares its slot instead of becoming a 15th
    # service. Grouping was only safe once run_group started honouring a
    # non-zero RETURN -- both health jobs report failure that way, and the
    # loop previously only caught exceptions.
    assert crons["unstructured-alpha-check-freshness"]["startCommand"].endswith(
        "run_group health"
    )
    # Pinned so cron sprawl has to be a deliberate decision — each one is a
    # separate Render service with its own build and monthly cost.
    # 13 -> 14 on 2026-08-09: unstructured-alpha-check-freshness. It earns the
    # slot because score_snapshots once stopped advancing for ten days while
    # the site looked healthy; it reads only max(date), writes nothing, and
    # exits non-zero so a stalled pipeline surfaces as a failed cron.
    # 14 -> 15 on 2026-09-03: unstructured-alpha-nowcast. Monthly, the cheapest
    # cadence on the board — Render bills crons per run-minute, so one run a
    # month costs pennies beside the daily and hourly jobs. It is deliberately
    # NOT grouped: it is the only job whose value depends on running at a
    # specific point in the release calendar (after the Employment Situation,
    # before Industrial Production), which no shared group schedule can honour.
    # 15 -> 16 on 2026-09-20: unstructured-alpha-exposure-weekly. Weekly, and
    # it is the retention loop for saved portfolios — the one job whose output a
    # user has explicitly asked to receive.
    # 16 -> 8 on 2026-12-09: the eight suspended jobs of the retired macro-signal
    # product (each exited at once, see utils/retired_jobs.py) deleted from Render and here.
    assert len(crons) == 8


def test_threshold_dispatcher_evaluates_each_user_once(monkeypatch):
    from cron import send_threshold_alerts as dispatcher

    evaluated: list[int] = []
    screens_evaluated: list[int] = []
    emailed: list[str] = []
    webhook_users: list[int] = []
    monkeypatch.setattr(dispatcher, "init_db", lambda: None)
    monkeypatch.setattr(
        dispatcher,
        "get_all_watchlist_users",
        lambda: [{"id": 1, "email": "one@example.com"},
                 {"id": 2, "email": "two@example.com"}],
    )
    monkeypatch.setattr(dispatcher, "get_all_webhook_users", lambda: [{"id": 2}])
    monkeypatch.setattr(
        dispatcher,
        "get_enabled_screen_users",
        lambda: [{"id": 2, "email": "two@example.com"},
                 {"id": 3, "email": "three@example.com"}],
    )

    def evaluate(user_id):
        evaluated.append(user_id)
        return [{"ticker": "AAPL"}]

    monkeypatch.setattr(dispatcher, "evaluate_watchlist", evaluate)

    def evaluate_screens(user_id, *, rankings_by_horizon):
        screens_evaluated.append(user_id)
        rankings_by_horizon.setdefault("All", [])
        return [{"ticker": "NVDA"}]

    monkeypatch.setattr(dispatcher, "evaluate_saved_screens", evaluate_screens)
    monkeypatch.setattr(
        dispatcher, "send_watchlist_alert_email", lambda email, alerts: emailed.append(email)
    )

    def fire(user_id, alerts):
        webhook_users.append(user_id)
        return 1

    monkeypatch.setattr(dispatcher, "fire_alerts_for_user", fire)
    dispatcher.main()

    assert evaluated == [1, 2]
    assert screens_evaluated == [2, 3]
    assert emailed == ["one@example.com", "two@example.com", "three@example.com"]
    assert webhook_users == [2]
