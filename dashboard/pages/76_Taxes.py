"""Taxes — losses you can use, what to hold meanwhile, and the day to go back.

Uses the holdings already on the crash test. Free: the whole number and the biggest
swap. Investor Pro: every swap, the all-year watch and the go-back reminder.
Arithmetic: utils/tax_swaps.py. Evidence: utils/data/tax_study.json.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import streamlit as st

from utils.css_files import css_link  # noqa: E402

st.set_page_config(page_title="Tax losses you can use — Unstructured Alpha", layout="wide")

from utils import action_plan as ap  # noqa: E402
from utils import desk_data as dd  # noqa: E402
from utils import desk_keep as keep  # noqa: E402
from utils import desk_store as ds  # noqa: E402
from utils import desk_ui as dui  # noqa: E402
from utils import report_ui as ui  # noqa: E402
from utils import tax_swaps as tx  # noqa: E402
from utils import tax_ui as tui  # noqa: E402
from utils.guards import MAX_ACCOUNT_HOLDINGS  # noqa: E402
from utils.header import render_header  # noqa: E402
from utils.sector_pages import sector_by_ticker  # noqa: E402
from utils.week_ahead import now_ny  # noqa: E402

render_header("Taxes")
for css in (ui.REPORT_CSS, dui.DESK_CSS, tui.TAX_CSS):
    st.markdown(css_link(css), unsafe_allow_html=True)
try:
    from utils.instrumentation import record, record_once
except Exception:
    def record(*_a, **_k):
        return None

    def record_once(*_a, **_k):
        return None
record_once("tax_viewed")

S = st.session_state
user = S.get("user")
uid = int(user["id"]) if user and user.get("id") else None
try:
    from utils.billing import effective_is_pro
    is_pro = bool(effective_is_pro(user))
except Exception:
    is_pro = False
now = now_ny()
today, day = now.date(), tx.sale_day(now)      # `day`: when a sale ordered now would trade

keep.open_desk(S, uid)
rules: ap.Rules = S["desk_rules"]
if rules.tax_year != day.year and rules.tax_gains:          # last year's gains are last year's
    rules = S["desk_rules"] = replace(rules, tax_gains=0.0, tax_year=day.year)


def _upgrade(campaign: str) -> None:
    S["tax_pitch"] = {"n": len(found), "loss": sum(o["loss"] for o in found), "worth": tx.worth(sum(o["loss"] for o in found), taken, rules)}
    S["desk_wants_pro"] = campaign
    record("desk_upgrade_clicked", campaign=campaign)
    st.switch_page("pages/29_Upgrade.py")


st.html('<div class="udk"><h1 class="udk-h1">Turn a losing stock into a smaller tax bill.</h1></div>')

# ── holdings ────────────────────────────────────────────────────────────────
rows = S.get("desk_rows") or []
costed = [r for r in rows if r.get("cost_basis") and r.get("shares")]
is_sample = not costed
if st.button("Enter what I own and what I paid" if is_sample else "Edit holdings", type="primary" if is_sample else "secondary", key="tax_edit"):
    S["tax_edit_open"] = not S.get("tax_edit_open", False)
if S.get("tax_edit_open"):
    with st.container(border=True), st.form("tax_form", border=False):
        text = st.text_area("One per line: ticker, shares, @ what you paid per share.", value=dd.positions_text(rows), height=170,
                            placeholder="NKE 40 @ 98.20\nMSFT 12 @ 310\nPYPL 60 @ 84")
        st.caption("Losses need the price you paid. A taxable account only: an IRA or 401(k) can't use them.")
        if st.form_submit_button("Find my losses", type="primary"):
            got, bad = dd.parse_positions_text(text)
            if len(got) > MAX_ACCOUNT_HOLDINGS:
                st.error(f"That's {len(got)} holdings and the limit is {MAX_ACCOUNT_HOLDINGS}. Nothing was changed.")
            elif not any(r.get("cost_basis") for r in got):
                st.error("Add what you paid for at least one holding, for example: NKE 40 @ 98.20")
            else:
                S.update(desk_rows=got, desk_source="typed", desk_unread=bad, tax_edit_open=False)
                for k in ("desk_saved", "crash_state", "crash_init", "desk_ask"):
                    S.pop(k, None)
                if uid and keep.claim(S, uid, today, asked=True) in ("failed", "missing"):
                    st.toast("Couldn't save to your account just now.")
                record("tax_holdings_entered", n=len(got), signed_in=bool(uid))
                st.rerun()
if not is_sample and S.get("desk_unread"):
    st.warning("Not understood, so left out: " + "; ".join(S["desk_unread"]))
if not is_sample and uid and S.get("desk_saved") != uid:
    keep.claim(S, uid, today)

# ── the numbers ─────────────────────────────────────────────────────────────
swaps = ds.swaps(uid) if uid else []
open_swaps = [s for s in swaps if s["status"] == "away"]
want = [r["ticker"] for r in rows] if not is_sample else [t for t, *_ in dd.TAX_SAMPLE]
frames = dd.bars(sorted({*want, *tx.SECTOR_FUND.values(), tx.BROAD, "SPY", *(s["ticker"] for s in open_swaps), *(s["standin"] for s in open_swaps)}), today)
price = {t: float(f["Close"].iloc[-1]) for t, f in frames.items() if f is not None and len(f)}
if not price:
    st.error("Prices aren't coming through right now, so no loss can be worked out. Please try again in a few minutes.")
    st.stop()
pos = dd.sample_positions(frames, dd.TAX_SAMPLE) if is_sample else dd.price_positions(rows, frames, S.get("desk_worth"))
found = tx.find(pos, sector_by_ticker(), day, swaps) if rules.taxable or is_sample else []
taken = max(0.0, tx.year_total(swaps, day.year))
if is_sample:
    st.html('<div class="udk"><p class="udk-note"><b>Sample account.</b> Made-up holdings and costs, real prices. Enter yours to see your own number.</p></div>')
elif not rules.taxable:
    st.info("This account is marked as an IRA or 401(k), where losses can't be used. Change that under Other limits on the crash test.")
st.html(tui.hero_html(found, tx.worth(sum(o["loss"] for o in found), taken, rules), taken, rules, day))
missing = [p["ticker"] for p in pos if p.get("shares") and not p.get("price")]
nocost = [p["ticker"] for p in pos if p.get("price") and not p.get("cost_basis")]
if missing or nocost:
    st.caption(" ".join(x for x in (f"No price today for {', '.join(missing)}." if missing else "",
                                    f"Not checked, because what you paid isn't here: {', '.join(nocost)}." if nocost else "") if x))

with st.expander("My tax rates"):
    a, b, c = st.columns(3)
    r1 = a.selectbox("Federal rate on my income", tx.ORDINARY_RATES, index=min(range(len(tx.ORDINARY_RATES)), key=lambda i: abs(tx.ORDINARY_RATES[i] - rules.tax_rate)),
                     format_func=lambda v: f"{v}%", key="tax_r1", help="Your bracket. In 2026 a single filer's 22% bracket ends at $105,700 of taxable income.")
    g = b.number_input(f"Gains I've already taken in {day.year} ($)", 0.0, 1e9, float(rules.tax_gains), 500.0, key="tax_g")
    r2 = c.selectbox("Rate on those gains", tx.GAIN_RATES, index=min(range(len(tx.GAIN_RATES)), key=lambda i: abs(tx.GAIN_RATES[i] - rules.gain_rate)),
                     format_func=lambda v: f"{v}%", key="tax_r2", help="Held over a year: 0%, 15% or 20%, by income. Held less, gains are taxed at your income rate, so this understates the saving.")
    new = replace(rules, tax_rate=float(r1), gain_rate=float(r2), tax_gains=float(g), tax_year=day.year if g else rules.tax_year)
    if new != rules:
        S["desk_rules"] = new
        if uid:
            ds.save_rules(uid, new, float(S.get("desk_cash") or 0))
        st.rerun()


def _apply(new_rows: list) -> None:
    """The holdings list follows the swap. A broker's list updates itself on the next sync."""
    if S.get("desk_source") == "broker":
        return
    S["desk_rows"] = new_rows
    for k in ("desk_saved", "crash_state", "crash_init"):
        S.pop(k, None)
    keep.claim(S, uid, today, asked=True)


# ── swaps under way ─────────────────────────────────────────────────────────
if open_swaps:
    st.markdown("## Waiting to go back")
    for s in open_swaps:
        ready = s["back_on"] <= today.isoformat()
        with st.container(border=True, key=f"tax_card_away_{s['id']}"):
            st.html(tui.away_html(s, today))
            c1, c2, c3, _ = st.columns([1.2, 1.2, 1, 1.6])
            fp, tp = price.get(s["standin"]), price.get(s["ticker"])
            if c1.button(f"I'm back in {s['ticker']}", key=f"tax_back_{s['id']}", type="primary" if ready else "secondary", disabled=not ready, width="stretch"):
                result = round((fp - s["standin_price"]) * s["standin_shares"], 2) if fp else None
                if ds.close_swap(uid, s["id"], "back", today, result):
                    if fp and tp:
                        _apply(tx.rows_after_return(S.get("desk_rows") or [], s, fp, tp))
                    record("tax_swap_back")
                    st.rerun()
                st.error("Couldn't save that. Please try again.")
            if c2.button(f"Staying in {s['standin']}", key=f"tax_keep_{s['id']}", width="stretch") and ds.close_swap(uid, s["id"], "kept", today):
                st.rerun()
            if c3.button("Remove", key=f"tax_drop_{s['id']}", width="stretch", help="Entered by mistake. Your holdings list doesn't change back.") and ds.drop_swap(uid, s["id"]):
                st.rerun()

# ── what to swap ────────────────────────────────────────────────────────────
if found:
    st.markdown("## Swaps worth making")
    show = found if is_pro or is_sample else found[:1]
    run = taken
    for o in show:
        w = tx.worth(o["loss"], run, rules)
        run += o["loss"]
        with st.container(border=True, key=f"tax_card_{o['ticker'].replace('-', '_')}"):
            st.html(tui.swap_html(o, w, price.get(o["standin"] or "", 0.0)))
            if not is_sample and o["standin"] and price.get(o["standin"]):
                b1, b2, _ = st.columns([1, 1, 1.6] if uid else [0.01, 1, 2], vertical_alignment="bottom")
                sold = b1.date_input("Day I sold", value=tx.last_session(now), min_value=today - timedelta(days=60), max_value=today,
                                     key=f"tax_day_{o['ticker']}", help="The go-back date counts from this day.") if uid else None
                if b2.button("I made this swap" if uid else "Sign in to track this swap", key=f"tax_did_{o['ticker']}", type="primary", width="stretch"):
                    if not uid:
                        _upgrade("tax_track")
                    if ds.add_swap(uid, {**o, "back_on": tx.back_on(sold).isoformat()}, price[o["standin"]], sold):
                        _apply(tx.rows_after_swap(rows, o, price[o["standin"]]))
                        record("tax_swap_made")
                        st.rerun()
                    st.error("Couldn't save that. Please try again.")
    if len(show) < len(found):
        st.html(tui.locked_html(found[1:]))
        if st.button("See all of them, free for 7 days", key="tax_up", type="primary"):
            _upgrade("tax_swaps")
if not is_pro and not is_sample:
    with st.container(border=True, key="desk_watch"):
        w1, w2 = st.columns([2.2, 1], vertical_alignment="center")
        w1.markdown("**A loss worth taking can appear any week, and disappear the next.** Pro checks every trading morning, emails you when one does, and tells you the day you can buy back.")
        if w2.button("Watch it for me", key="tax_watch_btn", type="primary", width="stretch"):
            _upgrade("tax_watch")
elif is_pro and uid and not is_sample:
    on = ds.get_alerts(uid)
    flip = st.checkbox("Email me when a new loss is worth taking, and when I can buy back", value=on, key="tax_alerts",
                       help="The same morning email as the crash test: one switch for both.")
    if flip != on and S.get("desk_saved") == uid and ds.set_alerts(uid, flip):
        if flip:
            rules = S["desk_rules"] = keep.with_limit(rules, S.get("crash_state") or S.get("crash_init"))
            ds.save_rules(uid, rules, float(S.get("desk_cash") or 0))
        record("desk_alerts_on" if flip else "desk_alerts_off", where="taxes")

st.markdown("## Why all year")
st.html(tui.study_html())
st.html(tui.FINE)
