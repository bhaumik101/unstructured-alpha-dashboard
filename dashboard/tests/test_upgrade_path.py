"""The path from "I want Pro" to checkout: no dead ends, the week ahead sells itself, annual only when sellable."""
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _page(monkeypatch, path, user=None, env=None, state=None):
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    for k, v in (env or {}).items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(st, "page_link", lambda *a, **k: None)
    monkeypatch.setattr(st, "switch_page", lambda p, *a, **k: st.session_state.__setitem__("_test_switch_page", p))
    at = AppTest.from_file(str(ROOT / path), default_timeout=120)
    if user:
        at.session_state["user"] = user
        at.session_state[f"_tier_{user['id']}"] = "free"
        at.session_state[f"_sync_done_{user['id']}"] = True
    for k, v in (state or {}).items():
        at.session_state[k] = v
    at.run()
    return at


def _text(at):
    return " ".join([m.value for m in at.markdown] + [c.value for c in at.caption] + [i.value for i in at.info])


def test_a_signed_out_visitor_can_create_an_account_right_there(monkeypatch):
    at = _page(monkeypatch, "pages/29_Upgrade.py")
    assert not at.exception
    keys = {w.key for w in at.text_input}
    assert {"upg_signup_email", "upg_login_email"} <= keys
    # The top-right widget's pair renders first (Log In first); the page's own opens on Create Account.
    labels = [t.label for t in at.tabs]
    assert labels[-2:] == ["Create Account", "Log In"]
    assert "First, a free account" in _text(at) and "7 days free, then $" in _text(at)
    assert "adviser pilot" not in _text(at)
    assert not [b for b in at.button if b.key == "pro_start"]


def test_the_page_opens_on_the_readers_own_crash(monkeypatch):
    p = {"year": "2008", "before": 31590.0, "after": 12447.0, "limit": 12500.0, "trades": 3, "cover": "100%", "worth": 50000.0}
    text = _text(_page(monkeypatch, "pages/29_Upgrade.py", state={"desk_pitch": p}))
    assert "The 2008 crash would have cost you $31,590" in text and "2 more take the same crash to $12,447" in text
    assert "Your portfolio is kept" in text
    inside = _text(_page(monkeypatch, "pages/29_Upgrade.py", state={"desk_pitch": {**p, "before": 9000.0, "trades": 0}}))
    assert "inside your $12,500 limit" in inside and "more take" not in inside
    assert "would have cost you" not in _text(_page(monkeypatch, "pages/29_Upgrade.py"))


def test_pro_is_sold_on_what_recurs(monkeypatch):
    text = _text(_page(monkeypatch, "pages/29_Upgrade.py"))
    assert "The weeks ahead: four weeks of earnings dates" in text
    assert "An email when a holding&#39;s earnings date is confirmed" in text or \
           "An email when a holding's earnings date is confirmed" in text


@pytest.mark.parametrize("env,offered", [({}, False), ({"STRIPE_ANNUAL_PRICE_ID": "price_x"}, True)])
def test_annual_is_offered_only_where_checkout_can_sell_it(monkeypatch, env, offered):
    monkeypatch.delenv("STRIPE_ANNUAL_PRICE_ID", raising=False)
    at = _page(monkeypatch, "pages/29_Upgrade.py", user={"id": 7, "email": "a@b.c"}, env=env)
    assert not at.exception
    radios = [r for r in at.radio if r.key == "pro_plan_choice"]
    assert bool(radios) is offered
    assert [b for b in at.button if b.key == "pro_start"]
    pricing = _text(_page(monkeypatch, "pages/65_Pricing.py", env=env))
    assert ("or $192 a year ($16 a month)" in pricing) is offered


def test_checkout_carries_the_chosen_plan():
    src = (ROOT / "pages/29_Upgrade.py").read_text()
    assert "plan=plan," in src and 'record("pro_checkout_started", trial_days=trial_days, referred=bool(referred), plan=plan)' in src


def test_the_free_week_ahead_counts_what_pro_would_add():
    import sys
    sys.path.insert(0, str(ROOT / "tests"))
    import test_week_ahead as t
    from utils import week_ahead as wa
    earn = {**t.EARN, "XOM": {"date": "2027-02-01", "end_date": None, "confirmed": True}}   # past four weeks
    free = t._build(7, earnings=earn)
    assert free["beyond"] == 2                         # KO earnings Jan 5, jobs Jan 8; not XOM Feb 1
    assert free["next"]["ticker"] == "KO"
    html = wa.html(free, pro=False)
    assert "2 more scheduled events in the next four weeks have moved these holdings" in html
    assert 'href="/upgrade-to-pro?utm_source=app&amp;utm_medium=week_ahead' in html
    assert "uwa-upsell" not in wa.html(t._build(28), pro=True)
    assert "/upgrade-to-pro?utm_source=weekly_email" in wa.email_teaser_html(free, "https://app")
