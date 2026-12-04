"""The admin page's numbers: people only, and revenue that counts only paying accounts."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from utils import admin_kpis as ak
from utils import growth_metrics as gm

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


def _pv(visitor, hours_ago=1, device="desktop", internal=False, session="s", user=None, page="Report"):
    props = {"page": page, **({"internal": "1"} if internal else {})}
    return {"visitor_id": visitor, "session_id": session, "user_id": user, "device_type": device,
            "properties": json.dumps(props), "created_at": (NOW - timedelta(hours=hours_ago)).isoformat()}


def test_bots_internal_visitors_and_bursts_are_left_out_with_every_event():
    known = next(iter(gm.INTERNAL_VISITORS))
    rows = ([_pv("person1"), _pv("person1", hours_ago=30), _pv("person2")]
            + [_pv("crawler", device="bot")]                                      # headless browser
            + [_pv("owner", internal=True), _pv("owner", hours_ago=50)]           # flagged once: all out
            + [_pv(known)]                                                        # known test id
            + [_pv("burst", hours_ago=2 + i / 3600) for i in range(gm.BURST_VIEWS)]   # 20 views in 20s
            + [_pv(None, device="bot")])                                          # anonymous bot view
    kept, summary = ak.people_only(rows)
    assert {r["visitor_id"] for r in kept} == {"person1", "person2"}
    assert summary["bot"] == 1 and summary["internal"] == 2 and summary["automated"] == 1   # owner + known id
    assert summary["visitors"] == 4
    assert summary["views"] == len(rows) - 3
    t = ak.traffic(kept, {}, NOW)
    assert (t["uniq_today"], t["uniq_7d"], t["pv_7d"]) == (2, 2, 3)
    raw = ak.traffic(rows, {}, NOW)                                               # what the page used to show
    assert raw["uniq_7d"] == 6 and t["uniq_7d"] < raw["uniq_7d"]


def test_new_returning_engaged_and_daily_series():
    rows = [_pv("a"), _pv("a", hours_ago=26), _pv("b"), _pv("c", hours_ago=24 * 10)]
    first = {"a": (NOW - timedelta(days=40)).isoformat(), "b": (NOW - timedelta(hours=1)).isoformat()}
    t = ak.traffic(rows, first, NOW)
    assert (t["uniq_7d"], t["new_7d"], t["returning_7d"]) == (2, 1, 1)
    assert t["engaged_7d"] == 1                                                   # only "a" viewed twice
    assert t["uniq_30d"] == 3 and sum(t["daily_views"].values()) == 4
    assert t["pages"][0] == {"page": "Report", "views": 4, "visitors": 3}


def _u(email, tier="free", sub=None, trial_days=None, **kw):
    trial = (NOW + timedelta(days=trial_days)).isoformat() if trial_days is not None else None
    return {"email": email, "subscription_tier": tier, "stripe_subscription_id": sub, "trial_end_at": trial,
            "email_verified": kw.get("verified", True), "digest_opted_in": kw.get("digest", False),
            "created_at": kw.get("created", (NOW - timedelta(days=2)).isoformat()),
            "last_login_at": kw.get("login")}


def test_only_paying_accounts_count_as_revenue_and_admins_are_not_users():
    rows = [_u("owner@x.com", "pro"),                                     # the admin
            _u("pay@x.com", "pro", sub="sub_1"),                          # paying
            _u("old-trial@x.com", "pro", sub="sub_2", trial_days=-3),     # trial ended: paying
            _u("trial@x.com", "pro", sub="sub_3", trial_days=4),          # still on trial
            _u("comp@x.com", "pro"),                                      # granted, no subscription
            _u("adv@x.com", "advisor"),
            _u("free@x.com", verified=False)]
    a = ak.accounts(rows, NOW, ["Owner@X.com"])
    assert (a["total"], a["admins"]) == (6, 1)
    assert (a["paying_pro"], a["trial"], a["comped"], a["advisor"], a["free"]) == (2, 1, 1, 1, 1)
    assert (a["mrr_low"], a["mrr_high"]) == (2 * 16 + 149, 2 * 20 + 149)
    assert a["paid_share"] == 3 / 6 and a["verified"] == 5
    assert ak.money(a["mrr_low"], a["mrr_high"]) == "$181–$189"
    assert ak.money(0, 0) == "$0"


def test_the_admin_page_uses_these_definitions_everywhere():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    page = (root / "pages" / "38_Admin.py").read_text(encoding="utf-8")
    assert "ak.people_only(rows, admin_ids)" in page and "ak.accounts(rows" in page
    assert '"Verified": "Yes" if' in page                         # the column used to render blank
    assert "No values were substituted" in page and "except Exception:\n        pass" not in page
    cm = (root / "utils" / "conversion_measurement.py").read_text(encoding="utf-8")
    assert cm.count("people_only(") == 2 and cm.count("admin_user_ids(conn)") == 2   # conversion view and funnel too


def test_the_admins_own_visits_are_internal_including_their_anonymous_ones():
    rows = [_pv("me", user=7, page="Admin"), _pv("me", hours_ago=3), _pv("you")]   # signed in once: all out
    kept, summary = ak.people_only(rows, admin_ids={7})
    assert [r["visitor_id"] for r in kept] == ["you"] and summary["internal"] == 1
    kept, _ = ak.people_only([_pv(None, user=7)], admin_ids={7})                   # no visitor id, still out
    assert kept == []


def test_chart_scale_gives_whole_number_ticks():
    assert ak.nice_max([2, 1, 0]) == 4 and ak.nice_max([11]) == 16 and ak.nice_max([]) == 4
    for top in (3, 9, 23, 101):
        assert ak.nice_max([top]) % 4 == 0 and ak.nice_max([top]) > top
