"""The owner's weekly revenue funnel: every step from search visitor to Pro, internal traffic left out."""
import json
from datetime import date, datetime

from utils import revenue_funnel as rf

TODAY = date(2026, 12, 18)                       # a Friday; the week of Dec 14 is in progress


def _ev(name, day, visitor, **props):
    return (name, datetime(2026, 12, day, 12), visitor, json.dumps(props))


EVENTS = [
    _ev("page_view", 8, "a", site="marketing", page="Earnings page"),
    _ev("page_view", 8, "a", site="marketing", page="Earnings"),            # same visitor: one
    _ev("page_view", 9, "b", site="marketing", page="Landing"),
    _ev("app_opened", 9, "b", site="marketing", action="week_ahead"),
    _ev("app_opened", 9, "b", site="marketing", action="hero_own"),         # not this step
    _ev("week_ahead_shown", 10, "c"),
    _ev("signup_completed", 10, "c"),
    _ev("upgrade_signup_shown", 10, "c"),
    _ev("checkout_started", 11, "c"),
    _ev("checkout_completed", 11, "c"),
    _ev("earnings_alert_opt_in", 11, "c"),
    _ev("calendar_feed_shown", 11, "c"),
    _ev("page_view", 9, "me", site="marketing", page="Earnings page", internal="1"),   # the owner
    _ev("checkout_completed", 9, "me"),                                                # also the owner
    _ev("page_view", 15, "d", site="marketing", page="Earnings page"),
]


def test_each_step_counts_and_internal_traffic_is_left_out():
    rows = rf.weekly(EVENTS, TODAY, weeks=2)
    week, now = rows
    assert week["week"] == date(2026, 12, 7) and not week["partial"] and now["partial"]
    assert {k: week[k] for k, _ in rf.STEPS} == {
        "site_visitors": 2, "earnings_visitors": 1, "week_ahead_clicks": 1, "week_ahead_shown": 1,
        "signups": 1, "upgrade_signup_shown": 1, "checkout_started": 1, "checkout_completed": 1, "pro_engaged": 2}
    assert now["earnings_visitors"] == 1 and now["checkout_completed"] == 0


def test_the_email_states_pro_and_never_more_revenue_than_list_price():
    rows = rf.weekly(EVENTS, TODAY, weeks=2)
    body = rf.email_html(rows, pro_accounts=3, list_price=20, app_base="https://app.x")
    # The newest week, even in progress, labelled "so far": sent on Sunday, hours before it ends.
    assert body["subject"] == "Funnel, week of Dec 14 so far: 1 visitors, 0 checkouts, 3 Pro"
    complete = rf.email_html(rows[:1], pro_accounts=3, list_price=20, app_base="https://app.x")
    assert complete["subject"] == "Funnel, week of Dec 07: 2 visitors, 1 checkouts, 3 Pro"
    assert "at most $60 a month" in body["html"] and "Stripe has the exact figure" in body["html"]
    assert body["html"].count("<tr>") == 1 + len(rf.STEPS) and "Dec 14*" in body["html"]


def test_the_sunday_job_sends_it_to_the_owner_and_never_fails_over_it(monkeypatch):
    from cron import send_exposure_weekly as job
    from utils import billing
    monkeypatch.setattr(rf, "recent_events", lambda: EVENTS)
    monkeypatch.setattr(rf, "pro_accounts", lambda admins: 3)
    sent = []
    assert job._owner_funnel("k", send=lambda to, body, key: sent.append((to, key)) or True)
    assert [t for t, _ in sent] == sorted(billing.ADMIN_EMAILS) and sent[0][1].startswith("owner-funnel-")
    monkeypatch.setattr(rf, "recent_events", lambda: (_ for _ in ()).throw(RuntimeError("db down")))
    assert job._owner_funnel("k", send=lambda *a: True) is False
    src = open(job.__file__).read()
    assert "    _owner_funnel(api_key)          # the owner's weekly numbers; never fails the job\n    return rc or pub" in src


def test_the_earnings_pages_now_send_a_page_view():
    from utils.exposure_pages import page_label
    assert page_label("https://www.x/earnings") == "Earnings"
    assert page_label("https://www.x/earnings/NKE") == "Earnings page"
    assert page_label("https://www.x/catalysts") == "Catalysts"
    from seo.track_api import ALLOWED_PAGES
    assert {"Earnings", "Earnings page", "Catalysts"} <= ALLOWED_PAGES
