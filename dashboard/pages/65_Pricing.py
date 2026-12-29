"""Pricing — early-access tiers. Unbuilt features are labelled as in development.

Investor Pro uses the existing live Stripe price. The Advisor tier is a
hand-sold pilot, so it has no checkout.
"""

from __future__ import annotations

import os

import streamlit as st

from utils.css_files import css_link  # noqa: E402

st.set_page_config(page_title="Pricing — Unstructured Alpha", layout="wide")

from utils import report_ui as ui  # noqa: E402
from utils.app_theme import product_page_header  # noqa: E402
from utils.guards import MAX_SAVED_PORTFOLIOS  # noqa: E402
from utils.header import render_header  # noqa: E402

APP_BASE = os.environ.get("APP_BASE_URL", "https://app.unstructuredalpha.com").rstrip("/")
PILOT_EMAIL = "support@unstructuredalpha.com"

render_header("Pricing")
st.markdown(css_link(ui.REPORT_CSS), unsafe_allow_html=True)
try:
    from utils.instrumentation import record, record_once
    record_once("pricing_viewed")
except Exception:
    def record(*_a, **_k):
        return None

product_page_header("Pricing",
                    "Early-access pricing. Prices are being tested with early users and may change.",
                    eyebrow="Plans")


def _tier(name: str, price: str, sub: str, now: list[str], later: list[str],
          *, badge: str = "") -> str:
    """One pricing card. `badge` turns it navy, as on the landing page.

    Investor Pro is the featured plan here and on the landing page (the two pages
    must feature the same one or they are selling different things). The Advisor
    tier is faded since 2026-12-09, until there are paying Pro users and a fuller
    product: no card and no price, one line for anyone who asks.
    """
    items = "".join(f"<li>{i}</li>" for i in now)
    later_html = ""
    if later:
        later_items = "".join(f"<li>{i}</li>" for i in later)
        later_html = (f'<div class="uar-sub uar-tier-kicker">IN DEVELOPMENT</div>'
                      f'<ul class="uar-tier-list uar-tier-later">{later_items}</ul>')
    badge_html = f'<div class="uar-tier-badge">{badge}</div>' if badge else ""
    feature = " uar-tier-feature" if badge else ""
    return (f'<div class="uar"><div class="uar-card uar-tier{feature}">{badge_html}<div class="uar-body">'
            f'<div class="uar-tier-name">{name}</div>'
            f'<div class="uar-tier-price">{price}</div>'
            f'<div class="uar-sub">{sub}</div>'
            f'<ul class="uar-tier-list">{items}</ul>{later_html}'
            f'</div></div></div>')


# Equal-height plans with their buttons on one line. Each card used to be as
# tall as its own list, so the three calls to action sat at three different
# heights. The keyed container lets the stylesheet stretch every column to the
# row and every card to its column.
st.markdown(
    "<style>"
    ".st-key-pricing_tiers [data-testid='stHorizontalBlock']{align-items:stretch!important;}"
    ".st-key-pricing_tiers [data-testid='stColumn'] > [data-testid='stVerticalBlock']{height:100%;}"
    ".st-key-pricing_tiers [data-testid='stElementContainer']:has(.uar-tier){flex:1 1 auto!important;}"
    ".st-key-pricing_tiers [data-testid='stElementContainer']:has(.uar-tier) div:has(.uar-tier),"
    ".st-key-pricing_tiers .uar-tier{height:100%!important;box-sizing:border-box;}"
    # The featured card drops 16px for its badge; every card takes the same
    # margin so tops and bottoms both line up and none overlaps its button.
    ".st-key-pricing_tiers .uar-tier{margin-top:16px!important;height:calc(100% - 16px)!important;}"
    "</style>", unsafe_allow_html=True)
_tiers = st.container(key="pricing_tiers")
free_col, pro_col = _tiers.columns(2)
with free_col:
    st.markdown(_tier("Free", "$0", "No card needed", [
        "Your holdings through five real crashes, and the first repair trade",
        "The losses you could use on this year's taxes, and the biggest swap",
        "The top two of the other checks: earnings nights, oversized positions, duplicate funds",
        "Candlestick charts with earnings days marked",
        f"Exposure report for one portfolio, up to {ui.FREE_MAX_HOLDINGS} holdings",
        "Holdings behind each exposure",
        "The week ahead: earnings and releases that have moved your holdings, next 7 days",
        "Range and evidence label on every number",
        "Save one portfolio with a free account",
        "A weekly email when its exposures change, with a free account",
        "Public methodology and research record",
    ], []), unsafe_allow_html=True)
    if st.button("Crash my portfolio", key="price_free", width="stretch"):
        st.switch_page("pages/75_Desk.py")

with pro_col:
    # The annual price is shown only where checkout can sell it (its Stripe price set here).
    import os as _os
    from utils.product_metrics import PRO_PRICE_ANNUAL_PER_MONTH as _ANNUAL
    _pro_sub = ("7-day free trial · cancel anytime"
                + (f" · or ${_ANNUAL * 12} a year (${_ANNUAL} a month)"
                   if _os.environ.get("STRIPE_ANNUAL_PRICE_ID", "").strip() else ""))
    from utils.broker import configured as _broker_live
    st.markdown(_tier("Investor Pro", "$20 / month", _pro_sub, [
        "Every crash repair trade, with share counts, and every other check",
        "Your crash number, worked out again every trading morning",
        "An email the day it passes your limit",
        "Every tax loss worth taking, all year, with the day you can buy back",
        # Sold only where it works: the connection needs its keys (docs/BROKER_SETUP.md).
        *(["Your broker, synced: real positions and cost basis, and sell orders you approve"] if _broker_live() else []),
        "The weeks ahead: four weeks of earnings and releases, in your Sunday email",
        "An email when a holding's earnings date is confirmed",
        "Your holdings' earnings dates in your own calendar (Google, Apple, Outlook)",
        f"Measure up to {ui.PRO_MAX_HOLDINGS} holdings per portfolio, instead of "
        f"{ui.FREE_MAX_HOLDINGS}",
        f"Save up to {MAX_SAVED_PORTFOLIOS} portfolios and switch between them",
        "Enter holdings as percentages, dollar values or share counts",
        "A one-page client summary, ready to print or save as a PDF",
        "Download the report's numbers as a CSV",
        "Alerts when an exposure crosses a threshold you set",
        "Everything in Free",
    ], [], badge="Early access"), unsafe_allow_html=True)
    user = st.session_state.get("user")
    try:
        from utils.billing import effective_is_pro
        already_pro = bool(effective_is_pro(user))
    except Exception:
        already_pro = False
    if already_pro:
        st.success("You're on Investor Pro.")
    elif not user:
        # A button in every state, so the three plans end on one line. Signed
        # out, it says what to do rather than being replaced by a notice.
        if st.button("Start Investor Pro", type="primary", key="price_pro_signin", width="stretch"):
            st.switch_page("pages/29_Upgrade.py")        # the signup form and checkout are both there
    elif st.button("Start Investor Pro", type="primary", key="price_pro", width="stretch"):
        try:
            from utils.ratelimit import guard
            allowed, _ = guard("checkout")
        except Exception:
            allowed = True
        if not allowed:
            st.warning("Please wait a few minutes before trying checkout again.")
        else:
            try:
                from utils.billing import create_checkout_session
                url = create_checkout_session(
                    user_id=int(user["id"]),
                    user_email=user.get("email", ""),
                    success_url=f"{APP_BASE}/upgrade-to-pro?stripe_session_id={{CHECKOUT_SESSION_ID}}",
                    cancel_url=f"{APP_BASE}/pricing?stripe_cancel=1",
                )
                record("pricing_checkout_started")
                st.link_button("Continue to secure checkout", url, type="primary")
            except Exception:
                st.error("Checkout isn't available right now. Nothing was charged; please try again later.")

st.markdown(f'<p class="uar-sub" style="margin-top:14px">Advising clients? '
            f'<a href="mailto:{PILOT_EMAIL}?subject=Advisers">Write to us</a>.</p>', unsafe_allow_html=True)
st.caption("Unstructured Alpha is an educational and informational tool, not investment advice.")
ui.render_report_footer()
