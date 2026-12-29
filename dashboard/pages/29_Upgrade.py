# pages/29_Upgrade.py
# Unstructured Alpha — Investor Pro
#
# WHY THIS WAS REWRITTEN (2026-09-23)
# -----------------------------------
# Walking the funnel as a customer: the marketing site's paid-tier call to
# action, "See Investor Pro", landed here — on 1,069 lines selling the product
# the 2026-09-20 redesign withdrew. "Never miss when the macro around your
# holdings turns." "47 registered signals." "Alerts the moment a Confluence
# Score materially moves." "Validated against forward returns." Every one of
# those is a claim testing did not support, and this was the page a prospect
# reached at the moment they decided whether to pay.
#
# It also promised things that do not exist (Signal Backtester, Pro API,
# Catalyst Command Center, a 7 AM morning digest), quoted prices that disagree
# with /pricing, offered Discord and Slack alerts that were never built, and
# presented a block headed "WHAT PRO MEMBERS SAW AT 7 AM TODAY" with specific
# market claims — social proof for a product that is not being sold.
#
# The route has to stay: Pro gates, referral links and several emails point at
# it, and Stripe's own success_url comes back here. So it is now the honest
# Investor Pro page, and /pricing remains the full plan comparison.
#
# Three states, same as before, and all three had to be rewritten rather than
# trimmed — the success screen alone sent a paying customer to Today's Brief,
# Ticker Deep Dive and Factor Exposure, three pages that carry a "no longer
# maintained" notice.

import streamlit as st

from utils.css_files import css_link  # noqa: E402

st.set_page_config(page_title="Investor Pro — Unstructured Alpha", layout="wide")

from utils import report_ui as ui  # noqa: E402
from utils.app_theme import product_page_header  # noqa: E402
from utils.auth_ui import get_cookies, try_restore_session  # noqa: E402
from utils.billing import (  # noqa: E402
    check_and_sync_subscription, create_checkout_session, create_portal_session,
    get_stripe_ids, get_user_tier, handle_checkout_success,
)
from utils.header import render_header  # noqa: E402

from utils.guards import MAX_SAVED_PORTFOLIOS  # noqa: E402

SUPPORT_EMAIL = "support@unstructuredalpha.com"
DESK_PAGE = "pages/75_Desk.py"

render_header("Investor Pro")
st.markdown(css_link(ui.REPORT_CSS), unsafe_allow_html=True)

try:
    from utils.instrumentation import record, record_once
except Exception:  # measurement must never break a billing page
    def record(*_a, **_k):
        return None

    def record_once(*_a, **_k):
        return None


def _page_url(path: str = "/upgrade-to-pro") -> str:
    import os

    base = os.environ.get("APP_BASE_URL", "https://app.unstructuredalpha.com").rstrip("/")
    return base + path


cookies = get_cookies()
user = try_restore_session(cookies)

# Fired once per session, not per rerun: Streamlit re-executes the script on
# every widget interaction, and counting those would inflate the top of the
# funnel against a checkout count that can only happen once.
if not st.session_state.get("_pro_page_tracked"):
    st.session_state["_pro_page_tracked"] = True
    try:
        from utils.analytics import Event as _Event, track as _track
        _track(_Event.PRICING_VIEWED, user_id=(user or {}).get("id"))
    except Exception:
        pass

params = st.query_params
# They get the pitch for the page they came from.
tax_pitch = st.session_state.get("tax_pitch") if str(st.session_state.get("desk_wants_pro") or "").startswith("tax") else None
pitch = None if tax_pitch else st.session_state.get("desk_pitch")
if not (pitch or tax_pitch) or params.get("stripe_session_id"):
    product_page_header(
        "Investor Pro",
        "Free crashes your portfolio and shows the first repair trade. Pro shows all of them, and emails you the day you need one.",
        eyebrow="Your plan",
    )

# The portfolio they were just looking at goes into the account the moment there is one, so it is
# still there after Stripe, which comes back in a new session.
if user:
    try:
        from utils.desk_keep import claim
        from utils.week_ahead import today_ny
        if claim(st.session_state, int(user["id"]), today_ny()) == "saved":
            record("desk_portfolio_kept", where="upgrade")
    except Exception as exc:
        print(f"[upgrade] portfolio not kept: {type(exc).__name__}", flush=True)

stripe_session_id = params.get("stripe_session_id", "")


from utils.broker import configured as _broker_live  # noqa: E402


_FIRST = (
    "<li>Every trade that keeps a replayed crash inside your limit, with share counts (free shows the first)</li>"
    "<li>Your crash number, worked out again every trading morning</li>"
    "<li>An email the day it passes your limit, with the trades that fix it</li>"
    "<li>Every loss you can use on your taxes, all year: what to sell, what to hold meanwhile, and an email the day you can buy back (free shows the biggest)</li>"
    "<li>Every other check: earnings nights, oversized positions, duplicate funds (free shows the top two)</li>")


def _more() -> str:
    return (
        "<li>The weeks ahead: four weeks of earnings dates and economic releases that have moved "
        "your holdings before, in the app and in your Sunday email (free shows the next 7 days)</li>"
        "<li>An email when a holding's earnings date is confirmed, with how much its earnings days "
        "have moved it before</li>"
        "<li>Your holdings' earnings dates in your own calendar: Google, Apple or Outlook, kept up to "
        "date on its own</li>"
        f"<li>Up to {ui.PRO_MAX_HOLDINGS} holdings in the exposure report, instead of {ui.FREE_MAX_HOLDINGS}</li>"
        f"<li>Up to {MAX_SAVED_PORTFOLIOS} saved portfolios, opened and compared from one page</li>"
        "<li>A one-page client summary, ready to print or save as a PDF</li>"
        "<li>The report's numbers as a CSV</li>"
        "<li>Alerts when an exposure crosses a threshold you set, checked every week</li>"
        "<li>Holdings entered as percentages, dollar values or share counts</li>"
        "<li>Everything in Free</li>")


def _what_pro_is_html(heading: str = "What Investor Pro gives you today", *, all_of_it: bool = True) -> str:
    """The truthful list. The page this replaced ran fifteen features, of which most did not exist."""
    return (
        '<div class="uar"><div class="uar-card"><div class="uar-head"><div>'
        f'<div class="uar-title">{ui.escape(heading)}</div></div></div><div class="uar-body"><ul class="uar-tier-list">'
        + _FIRST
        + ("<li>Your broker, synced: real positions and cost basis, and sell orders you approve</li>" if _broker_live() else "")
        + (_more() if all_of_it else "") + '</ul>'
        '<div class="uar-sub" style="margin-top:12px">Early-access pricing, and it may change. '
        'Nothing here forecasts markets or recommends a security.</div></div></div></div>')


def _tax_pitch_html(p: dict) -> str:
    worth = f"worth about ${p['worth']:,.0f} off this year's federal tax at your rates" if p["worth"] >= 1 else "to carry against later years' taxes"
    body = (f"That's {worth}. You've seen the biggest swap. " + (f"{'One more is' if p['n'] == 2 else str(p['n'] - 1) + ' more are'} waiting. " if p["n"] > 1 else "")
            if p["n"] else "") + "Pro checks every trading morning, and tells you the day you can buy back."
    return _PITCH_CSS + (f'<div class="up-pitch"><b>{"$" + format(p["loss"], ",.0f") + " of losses you can use" if p["n"] else "The next loss worth taking, caught the day it appears"}</b>'
                         f'<p>{ui.escape(body)}</p></div>')


_PITCH_CSS = ('<style>.up-pitch{padding:26px 0 8px}.up-pitch b{display:block;font-family:Archivo,Inter,sans-serif;font-stretch:125%;font-weight:850;'
              'letter-spacing:-.04em;line-height:1;font-size:var(--ua-text-3xl,2.6rem);text-wrap:balance}.up-pitch p{margin:14px 0 0;max-width:46ch}</style>')


def _pitch_html(p: dict) -> str:
    """The reader's own numbers, straight from the crash test they just ran."""
    fits = p["before"] <= p["limit"] + 0.01
    head = (f"The {p['year']} crash would have cost you ${p['before']:,.0f}")
    if fits:
        body = f"That is inside your ${p['limit']:,.0f} limit today. Pro tells you the morning it isn't."
    else:
        n = p["trades"] - 1
        body = (f"Your limit is ${p['limit']:,.0f}. You've seen the first trade. "
                + (f"{'One more takes' if n == 1 else f'{n} more take'} the same crash to ${p['after']:,.0f}." if n > 0
                   else f"It takes the same crash to ${p['after']:,.0f}. Pro tells you when it's needed again."))
    return (_PITCH_CSS +
            f'<div class="up-pitch"><b>{ui.escape(head)}</b><p>{ui.escape(body)}</p>'
            f'<p class="uar-sub">Today\'s ${p["worth"]:,.0f} account at that crash\'s real prices, covering {ui.escape(p["cover"])} of your holdings.</p></div>')


def _morning_email(who: dict) -> None:
    """What they paid for, one click away: the morning email on the portfolio in their account."""
    from utils import desk_store as ds
    from utils.portfolio_workspace import get_default_holdings
    try:
        rules, _cash = ds.load_rules(int(who["id"]))
        held = get_default_holdings(int(who["id"]))
        ready = bool(rules and rules.max_crash_loss > 0 and held and all(r.get("shares") for r in held))
        on = ds.get_alerts(int(who["id"]))
    except Exception:
        ready = on = False
    if on:
        st.write("Your morning check is on. You'll hear from us only when something new crosses a limit.")
    elif ready:
        st.write(f"Your {len(held)} holdings and your ${rules.max_crash_loss:,.0f} crash limit are saved.")
        if st.button("Email me when I pass my limit", type="primary", key="pro_alerts_on"):
            if ds.set_alerts(int(who["id"]), True):
                record("desk_alerts_on", where="welcome")
                st.rerun()
            st.error("Couldn't switch that on just now. You can do it on the crash test too.")
    else:
        st.write("Next: enter your holdings on the crash test and set the most you could stand to lose. The morning check runs on those.")
    if st.button("See all my trades", type="secondary" if ready and not on else "primary", key="pro_open_desk"):
        st.switch_page(DESK_PAGE)


# ── State 1: back from Stripe Checkout ──────────────────────────────────────
if stripe_session_id:
    if not user:
        st.error("Your session expired while you were at Stripe. Sign in again (top right) "
                 "and this page will show your plan. Nothing was lost — if the payment went "
                 f"through, it is on your account. Email {SUPPORT_EMAIL} if anything looks wrong.")
        st.stop()

    done_key = f"_stripe_done_{stripe_session_id}"
    if not st.session_state.get(done_key):
        with st.spinner("Confirming your payment with Stripe…"):
            result = handle_checkout_success(stripe_session_id, user["id"])
        st.session_state[done_key] = True
        st.session_state.pop(f"_tier_{user['id']}", None)
        if result.get("ok"):
            record("pro_checkout_completed")
            try:
                from utils.email import send_pro_welcome_email
                send_pro_welcome_email(user["email"])
            except Exception as exc:  # a failed email must not break the receipt
                print(f"[upgrade] Pro welcome email failed: {exc}", flush=True)
    else:
        result = {"ok": True, "tier": get_user_tier(user["id"]), "error": ""}

    if result["ok"]:
        st.success("You're on Investor Pro. Thank you.")
        st.markdown(_what_pro_is_html("What is active on your account now"),
                    unsafe_allow_html=True)
        _morning_email(user)
        st.caption("Manage or cancel your subscription any time from this page.")
    else:
        st.error(f"Stripe could not confirm that payment: {result.get('error', 'unknown error')}. "
                 f"Nothing has been changed on your account. Email {SUPPORT_EMAIL} and we will "
                 f"sort it out.")
        if st.button("Try again", key="pro_retry"):
            st.query_params.clear()
            st.rerun()
    ui.render_report_footer()
    st.stop()


# ── State 2: already on Pro ─────────────────────────────────────────────────
tier = "free"
if user:
    cache_key = f"_tier_{user['id']}"
    if cache_key not in st.session_state:
        st.session_state[cache_key] = get_user_tier(user["id"])
    tier = st.session_state[cache_key]

if user and tier == "pro":
    customer_id, _sub_id = get_stripe_ids(user["id"])
    st.markdown(
        '<div class="uar"><div class="uar-note uar-note-back">'
        '<b>You are on Investor Pro.</b> Thank you — this is a small product and '
        'early subscriptions are what pays for the next thing on the list.'
        '</div></div>', unsafe_allow_html=True)

    manage_col, sync_col, report_col = st.columns(3)
    if customer_id and manage_col.button("Manage subscription", width="stretch",
                                         key="pro_portal"):
        try:
            portal_url = create_portal_session(customer_id, return_url=_page_url())
            st.link_button("Continue to Stripe", portal_url, type="primary")
            st.caption("Cancel, change your card or download invoices at Stripe.")
        except Exception:
            st.error(f"Stripe's billing portal isn't responding. Nothing has changed on "
                     f"your subscription; try again shortly or email {SUPPORT_EMAIL}.")
    if sync_col.button("Re-check my plan", width="stretch", key="pro_resync"):
        with st.spinner("Asking Stripe…"):
            live = check_and_sync_subscription(user["id"])
        st.session_state[cache_key] = live
        if live == "pro":
            st.success("Confirmed active.")
        else:
            st.warning("Stripe reports no active subscription, so the account is back on Free.")
            st.rerun()
    if report_col.button("Open my crash test", width="stretch", key="pro_report"):
        st.switch_page(DESK_PAGE)

    st.markdown(_what_pro_is_html("What your plan includes"), unsafe_allow_html=True)

    # Referrals are real and they work, so they stay. The 14-day trial they
    # promise is honoured by the checkout below.
    try:
        from utils.referral import get_referral_stats
        stats = get_referral_stats(user["id"])
        st.markdown(
            '<div class="uar"><div class="uar-card"><div class="uar-head"><div>'
            '<div class="uar-title">Refer someone, get a free month</div>'
            '<div class="uar-sub">If they subscribe, a month is added to your plan and they '
            'start on a 14-day trial instead of 7.</div></div></div>'
            f'<div class="uar-body"><div class="uar-sub">Referred {stats["total_referred"]} · '
            f'subscribed {stats["total_converted"]} · months earned {stats["months_earned"]}'
            '</div></div></div></div>', unsafe_allow_html=True)
        st.code(stats["link"], language=None)
    except Exception:
        pass  # a referral lookup must never take the billing page down

    ui.render_report_footer()
    st.stop()


# ── State 3: not on Pro ─────────────────────────────────────────────────────
from utils.product_metrics import PRO_PRICE_MONTHLY  # noqa: E402

# A referral has to be verified rather than inferred from a query string, and a
# recorded referral stays valid after navigation drops ?ref=.
from utils.referral import has_recorded_referral, is_valid_referral_code  # noqa: E402

referred = is_valid_referral_code(params.get("ref", ""))
if user and not referred:
    referred = has_recorded_referral(user["email"])
trial_days = 14 if referred else 7

if pitch or tax_pitch:
    st.markdown(_pitch_html(pitch) if pitch else _tax_pitch_html(tax_pitch), unsafe_allow_html=True)
_left, _right = st.columns([1.15, 1], gap="large")
with _left:
    st.markdown(_what_pro_is_html("What Pro does", all_of_it=False), unsafe_allow_html=True)
    with st.expander("Everything else in Pro"):
        st.markdown(f'<div class="uar"><ul class="uar-tier-list">{_more()}</ul></div>', unsafe_allow_html=True)
_right.markdown(
    f'<div class="uar"><p class="uar-lead"><b>{trial_days} days free, then ${PRO_PRICE_MONTHLY} a month.</b> Cancel any time. '
    f'{"Your referral gives you 14 days instead of 7. " if referred else ""}</p></div>',
    unsafe_allow_html=True)

# The annual plan is offered only where its Stripe price is configured on this
# service: checkout would otherwise fail after the visitor chose it.
import os as _os  # noqa: E402
from utils.product_metrics import PRO_PRICE_ANNUAL_PER_MONTH  # noqa: E402

annual_available = bool(_os.environ.get("STRIPE_ANNUAL_PRICE_ID", "").strip())
plan = "monthly"

with _right:
    if not user:
        # Inline, not "sign in at the top right": that sent people looking for a widget,
        # through email verification, and back here on their own -- most never came back.
        # The same forms as the top-right widget (utils/auth_ui.render_auth_forms);
        # once the account is verified, this page reruns with the trial button.
        st.markdown("First, a free account. We email you a code, then checkout opens from here."
                    + (" Your portfolio is kept." if pitch or tax_pitch else ""))
        record_once("upgrade_signup_shown")
        try:
            from utils.auth_ui import render_auth_forms
            with st.container(key="upg_auth"):
                render_auth_forms(get_cookies(), key_prefix="upg_", signup_first=True)
        except Exception:
            st.info("Create a free account or sign in (top right) to start a trial.")
    else:
        if annual_available:
            _choice = st.radio(
                "Billing", ["monthly", "annual"], horizontal=True, key="pro_plan_choice",
                format_func=lambda p: (f"${PRO_PRICE_MONTHLY} a month" if p == "monthly" else
                                       f"${PRO_PRICE_ANNUAL_PER_MONTH * 12} a year "
                                       f"(${PRO_PRICE_ANNUAL_PER_MONTH} a month)"),
            )
            plan = _choice or "monthly"
    if user and st.button(f"Start the {trial_days}-day trial", type="primary", key="pro_start"):
        try:
            from utils.ratelimit import limit_action
            allowed, retry_after = limit_action(f"u{user['id']}", "checkout")
        except Exception:
            allowed, retry_after = True, 0
        if not allowed:
            st.warning(f"That's a lot of checkout attempts. Please wait about "
                       f"{retry_after // 60 + 1} minutes and try again.")
        else:
            try:
                url = create_checkout_session(
                    user_id=user["id"],
                    user_email=user["email"],
                    success_url=_page_url() + "?stripe_session_id={CHECKOUT_SESSION_ID}",
                    cancel_url=_page_url() + "?stripe_cancel=1",
                    trial_days=trial_days,
                    plan=plan,
                )
                record("pro_checkout_started", trial_days=trial_days, referred=bool(referred), plan=plan)
                st.link_button("Continue to secure checkout", url, type="primary")
                st.caption("Payment is handled by Stripe. We never see your card details.")
            except Exception:
                st.error(f"Checkout isn't available right now. Nothing was charged. "
                         f"Please try again shortly, or email {SUPPORT_EMAIL}.")

if user and st.session_state.get("desk_saved") == user["id"] and st.session_state.get("desk_rows"):
    _right.caption(f"Your {len(st.session_state['desk_rows'])} holdings are saved to your account.")

if params.get("stripe_cancel"):
    st.info("Checkout was cancelled and nothing was charged.")

st.caption("Comparing plans? The full comparison is on the pricing page.")
if st.button("See all plans", key="pro_all_plans"):
    st.switch_page("pages/65_Pricing.py")

ui.render_report_footer()
