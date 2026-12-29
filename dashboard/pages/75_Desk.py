"""The crash test — your holdings through five real crashes, and the trades that fix it.

One stage does the work: components/crash (the same file the landing page runs). Below
it, the other things worth doing, charts and holdings. Works with no account and no
database. Investor Pro unlocks every repair trade, the daily crash number and the broker.
Arithmetic: components/crash/crash-engine.js, utils/crash_test.py, utils/action_plan.py.
"""

from __future__ import annotations

import os
from dataclasses import replace
from datetime import date

import streamlit as st

from utils.css_files import css_link  # noqa: E402

st.set_page_config(page_title="Crash test — Unstructured Alpha", layout="wide")

from utils import action_plan as ap  # noqa: E402
from utils import broker  # noqa: E402
from utils import crash_test as ct  # noqa: E402
from utils import desk_chart as chart  # noqa: E402
from utils import desk_data as dd  # noqa: E402
from utils import desk_keep as keep  # noqa: E402
from utils import desk_store as ds  # noqa: E402
from utils import desk_ui as dui  # noqa: E402
from utils import report_ui as ui  # noqa: E402
from utils.crash_stage import stage as crash_stage  # noqa: E402
from utils.guards import MAX_ACCOUNT_HOLDINGS  # noqa: E402
from utils.header import render_header  # noqa: E402
from utils.week_ahead import today_ny  # noqa: E402

FREE_ACTIONS = 2
APP_BASE = os.environ.get("APP_BASE_URL", "https://app.unstructuredalpha.com").rstrip("/")

render_header("Crash test")
st.markdown(css_link(ui.REPORT_CSS), unsafe_allow_html=True)
st.markdown(css_link(dui.DESK_CSS), unsafe_allow_html=True)
try:
    from utils.instrumentation import record, record_once
except Exception:
    def record(*_a, **_k):
        return None

    def record_once(*_a, **_k):
        return None
record_once("desk_viewed")

S = st.session_state
user = S.get("user")
uid = int(user["id"]) if user and user.get("id") else None
try:
    from utils.billing import effective_is_pro
    is_pro = bool(effective_is_pro(user))
except Exception:
    is_pro = False
today = today_ny()

TOO_MANY = (f"That's {{n}} holdings and the crash test takes up to {MAX_ACCOUNT_HOLDINGS}. Testing only some of them would get your "
            "account's size wrong, so nothing was changed.")

st.html('<div class="udk"><h1 class="udk-h1">Crash your portfolio. Then fix it.</h1></div>')


def _allowed(action: str) -> bool:
    try:
        from utils.ratelimit import guard
        ok, _ = guard(action)
        return ok
    except Exception:
        return True


def _keep(preset: ap.Rules) -> ap.Rules:
    """A preset changes the other limits, never the crash limit or the kind of account."""
    return replace(preset, taxable=rules.taxable, max_crash_loss=rules.max_crash_loss, crash=rules.crash, crash_mode=rules.crash_mode)


def _use(rows: list, cash: float, source: str, *, save: bool) -> None:
    """Make these the holdings on the desk, and keep them if there is an account."""
    S.update(desk_rows=rows, desk_cash=float(cash or 0), desk_source=source, desk_edit=False, desk_too_many=0)
    for k in ("desk_ticket", "crash_state", "crash_init", "desk_unsaved"):
        S.pop(k, None)
    S.pop("desk_saved", None)
    if save and uid and keep.claim(S, uid, today, asked=True) == "failed":
        st.toast("Couldn't save to your account just now. Your desk still works.")


def _upgrade(campaign: str) -> None:
    """To the upgrade page in this session, so the holdings go along."""
    S["desk_wants_pro"] = campaign
    record("desk_upgrade_clicked", campaign=campaign)
    st.switch_page("pages/29_Upgrade.py")


# ── the reader's rules and holdings ─────────────────────────────────────────
if S.get("desk_loaded_for", "none") != uid:
    S["desk_loaded_for"] = uid
    saved_rules, saved_cash = ds.load_rules(uid) if uid else (None, 0.0)
    if saved_rules:
        S["desk_rules"], S["desk_rules_set"] = saved_rules, True
    if uid and "desk_rows" not in S:
        try:
            from utils.portfolio_workspace import get_default_holdings
            kept = get_default_holdings(uid)
        except Exception:
            kept = []
        if kept:
            S.update(desk_rows=[{k: r.get(k) for k in ("ticker", "shares", "cost_basis", "weight_pct")} | {"is_fund": None}
                                for r in kept], desk_cash=saved_cash, desk_source="saved",
                     desk_saved=uid if all(r.get("shares") for r in kept) else None)
S.setdefault("desk_rules", ap.PRESETS["Balanced"])
rules: ap.Rules = S["desk_rules"]
is_sample = not S.get("desk_rows")

# A mix built on the landing page or the report arrives as ?h=NVDA:40,KO:60&amount=50000.
_h = str(st.query_params.get(ui.HOLDINGS_PARAM, "") or "")
if _h and S.get("desk_link") != _h:
    S["desk_link"] = _h
    _linked = ui.parse_holdings_param(_h)
    S["desk_too_many"] = len(_linked) if len(_linked) > MAX_ACCOUNT_HOLDINGS else 0
    if S["desk_too_many"]:
        _linked = []
    if _linked and not all(r["weight_pct"] for r in _linked):      # tickers alone (a saved list): an equal amount in each
        _linked = [{**r, "weight_pct": 100 / len(_linked)} for r in _linked]
    if _linked:
        try:
            S["desk_account_size"] = min(1e9, max(100.0, float(st.query_params.get("amount") or 10_000)))
        except ValueError:
            S["desk_account_size"] = 10_000.0
        S.update(desk_rows=[{"ticker": r["ticker"], "weight_pct": r["weight_pct"], "shares": None, "cost_basis": None, "is_fund": None}
                            for r in _linked], desk_cash=0.0, desk_source="link", desk_saved=None)
        S.pop("crash_state", None)
        record("crash_link_opened", n=len(_linked))
is_sample = not S.get("desk_rows")

# ── coming back from the broker's sign-in page ──────────────────────────────
if st.query_params.get("broker") == "connected":
    del st.query_params["broker"]
    S["desk_broker_open"] = True
    record("broker_connected")

# ── where holdings come from ────────────────────────────────────────────────
bar1, bar3, bar2, _sp = st.columns([1.25, 1.1, 1.35, 2.3])
if bar1.button("Enter my holdings" if is_sample else "Edit holdings", type="primary" if is_sample else "secondary",
               key="desk_enter", width="stretch"):
    S["desk_edit"] = not S.get("desk_edit", False)
    S["desk_broker_open"] = S["desk_rules_open"] = False
if broker.configured() and bar2.button("Connect my broker", key="desk_connect", width="stretch"):
    S["desk_broker_open"] = not S.get("desk_broker_open", False)
    S["desk_edit"] = S["desk_rules_open"] = False
    record("broker_opened")
if bar3.button("Other limits", key="desk_rules_btn", width="stretch"):
    S["desk_rules_open"] = not S.get("desk_rules_open", False)
    S["desk_edit"] = S["desk_broker_open"] = False

if S.get("desk_edit"):
    with st.container(border=True):
        st.markdown("### Your holdings")
        with st.form("desk_form", border=False):
            text = st.text_area("One per line: ticker, shares, and what you paid per share if you know it.",
                                value=dd.positions_text(S.get("desk_rows") or []),
                                placeholder="NVDA 40 @ 112.50\nVOO 25\nAAPL 30 @ 171", height=170)
            cash_in = st.number_input("Cash in the account ($)", min_value=0.0, step=100.0, value=float(S.get("desk_cash") or 0))
            go = st.form_submit_button("Show my actions", type="primary")
        if go:
            rows, bad = dd.parse_positions_text(text)
            if len(rows) > MAX_ACCOUNT_HOLDINGS:
                S["desk_too_many"] = len(rows)
            elif rows:
                S["desk_unread"] = bad
                _use(rows, cash_in, "typed", save=True)
                record("desk_holdings_entered", n=len(rows), signed_in=bool(uid))
                st.rerun()              # everything above was drawn for the holdings before these
            else:
                st.error("Add at least one holding with a share count, for example: AAPL 30")

if S.get("desk_rules_open"):
    with st.container(border=True):
        st.markdown("### Other limits")
        st.caption("Checks that run under the crash test. Pick a starting point, then change anything.")
        pcols = st.columns(3)
        for col, (name, preset) in zip(pcols, ap.PRESETS.items()):
            col.caption(f"{preset.max_position_pct:g}% in one company, {preset.max_event_loss_pct:g}% on one report"
                        + (", trailing exits on" if preset.exit_atr else ""))
            if col.button(name, key=f"desk_preset_{name}", width="stretch",
                          type="primary" if rules == _keep(preset) else "secondary"):
                rules = S["desk_rules"] = _keep(preset)
                S["desk_rules_set"] = True
                S["desk_rules_v"] = S.get("desk_rules_v", 0) + 1
                if uid:
                    ds.save_rules(uid, rules, S.get("desk_cash") or 0)
                st.rerun()
        with st.form(f"desk_rules_form_{S.get('desk_rules_v', 0)}", border=False):
            a, b = st.columns(2)
            size = a.number_input("Most of my account in one company (%)", 1.0, 100.0, float(rules.max_position_pct), 1.0)
            event = b.number_input("Most I'll risk on one earnings report (% of account)", 0.1, 25.0, float(rules.max_event_loss_pct), 0.1)
            exit_k = b.number_input("Trailing exit, in average daily ranges below the 22-day high (0 = off)", 0.0, 10.0, float(rules.exit_atr), 0.5)
            harvest = a.number_input("Point out losses over ($, 0 = off)", 0.0, 100000.0, float(rules.min_harvest_loss), 50.0)
            taxable = b.checkbox("This is a taxable account", value=rules.taxable, help="Leave off for an IRA or 401(k): losses there can't be used.")
            if st.form_submit_button("Save my rules", type="primary"):
                rules = S["desk_rules"] = ap.Rules(size, event, exit_k, harvest, taxable, rules.max_crash_loss, rules.crash, rules.crash_mode).clean()
                S["desk_rules_set"], S["desk_rules_open"] = True, False
                if uid and not ds.save_rules(uid, rules, S.get("desk_cash") or 0):
                    st.toast("Couldn't save to your account just now. They apply on this page.")
                record("desk_rules_saved")
                st.rerun()


def _broker_panel() -> None:
    st.markdown("### Connect my broker")
    if not broker.configured():
        st.info("Broker connections are being switched on. Until then, enter your holdings; every action works the same.")
        return
    if not uid:
        st.write("Create a free account or sign in (top right) first, so the connection belongs to you.")
        return
    if not is_pro:
        st.write("Investor Pro reads your real positions, cost basis and cash from Robinhood, Schwab, Fidelity and other "
                 "supported brokers, and can send the sell orders you approve.")
        if st.button("Try Pro free for 7 days", key="desk_up_broker", type="primary"):
            _upgrade("broker")
        return
    try:
        registered = broker.is_registered(uid)
        if registered and "desk_accounts" not in S and _allowed("broker_sync"):
            S["desk_accounts"] = broker.accounts(uid)
        accounts = S.get("desk_accounts") or []
        for acc in accounts:
            left, right = st.columns([4, 1])
            state = "sign-in expired, connect again" if acc["disabled"] else "can send orders" if acc["can_trade"] else "read only"
            left.write(f"**{acc['broker']}** · {acc['name']}{' (paper)' if acc['paper'] else ''} · {state}")
            if right.button("Use this", key=f"desk_acc_{acc['id']}", width="stretch", disabled=acc["disabled"]) and _allowed("broker_sync"):
                h = broker.holdings(uid, acc["id"])
                if not h["positions"]:
                    st.warning("That account has no stocks or funds in it.")
                elif len(h["positions"]) > MAX_ACCOUNT_HOLDINGS:
                    S["desk_too_many"] = len(h["positions"])
                else:
                    rows = sorted(h["positions"], key=lambda p: -((p["price"] or 0) * p["shares"]))
                    S["desk_left_out"] = h["left_out"]
                    S["desk_account"] = acc
                    _use(rows, h["cash"], "broker", save=True)
                    S["desk_broker_open"] = False
                    record("broker_synced", n=len(rows))
                    st.rerun()
        st.caption("You sign in on SnapTrade's page, never here. We store an encrypted access key, and no order is ever sent "
                   "without your click.")
        c1, c2, _ = st.columns([1.4, 1.1, 3])
        if c1.button("Add a broker" if accounts else "Choose my broker", type="primary", key="desk_new_broker", width="stretch") and _allowed("broker_sync"):
            S["desk_portal"] = broker.connect_url(uid, f"{APP_BASE}/desk?broker=connected")
            S.pop("desk_accounts", None)
        if registered and c2.button("Disconnect", key="desk_disconnect", width="stretch"):
            broker.disconnect(uid)
            for k in ("desk_accounts", "desk_portal", "desk_account"):
                S.pop(k, None)
            st.rerun()
        if S.get("desk_portal"):
            st.link_button("Open the secure sign-in page", S["desk_portal"], type="primary")
    except broker.BrokerError as exc:
        st.error(str(exc))
    except Exception:
        st.error("Your account couldn't be reached just now. Nothing was changed; please try again in a few minutes.")


if S.get("desk_broker_open"):
    with st.container(border=True):
        _broker_panel()

# ── the plan ────────────────────────────────────────────────────────────────
rows = S.get("desk_rows") or []
tickers = [r["ticker"] for r in rows] if rows else [t for t, _, _ in dd.SAMPLE]
sig = (tuple(sorted(tickers)), today)
if S.get("desk_sig") != sig and not _allowed("desk_plan"):
    st.warning("That's a lot of portfolios in a short time. Please wait a few minutes and try again.")
    st.stop()
S["desk_sig"] = sig
with st.spinner("Pricing your holdings and checking your rules…"):
    frames = dd.bars(tickers, today)
if not frames:
    st.error("Prices aren't available right now, so there is nothing to work from. Please try again in a few minutes.")
    ui.render_report_footer()
    st.stop()

account = None
if rows and any(not r.get("shares") for r in rows):
    account = st.number_input("Your saved portfolio has percentages only. What is the account worth ($)?", 100.0, 1e9,
                              float(S.get("desk_account_size") or S.get("desk_worth") or 10_000), 500.0, key="desk_account_size")
    S["desk_worth"] = account              # a widget's own key is forgotten on another page
pos = dd.price_positions(rows, frames, account) if rows else dd.sample_positions(frames)
nexts, moves, edays = dd.earnings_context([p["ticker"] for p in pos if not p["is_fund"]], frames, today)
cash = float(S.get("desk_cash") or 0) if rows else 2500.0
plan = ap.build_plan(pos, rules, today, cash=cash, ohlc=frames, earnings=nexts, moves=moves)
record_once("desk_plan_shown", dedupe_key="sample" if is_sample else "own", sample=is_sample, actions=len(plan["actions"]))

if plan["partial"]:
    _miss = ", ".join(plan["partial"])
    st.warning(f"No price for {_miss} today, so your account's real size isn't known. Anything measured against it is paused: "
               "position size, earnings risk, crash trades and your crash number. If the ticker is wrong or no longer trades, "
               "fix it under Edit holdings.")
if S.get("desk_unsaved"):
    st.warning(f"Not saved to your account yet: {', '.join(S['desk_unsaved'])} had no price. Your last saved portfolio is unchanged.")
if S.get("desk_too_many"):
    st.error(TOO_MANY.format(n=S["desk_too_many"]))
if S.get("desk_unread"):
    st.warning("Not understood, so left out: " + "; ".join(S["desk_unread"][:6]))
if is_sample:
    st.markdown('<div class="udk"><div class="udk-note"><b>Sample account.</b> Made-up holdings, real prices. '
                'Enter yours to crash your own.</div></div>', unsafe_allow_html=True)
if S.get("desk_left_out") and S.get("desk_source") == "broker":
    st.caption("Not covered here: " + ", ".join(S["desk_left_out"][:8]) + ". Options, shorts and non-dollar holdings are left out of the totals.")

# ── the crash test ──────────────────────────────────────────────────────────
with st.spinner("Loading five crashes of real prices…"):
    past = ct.history([p["ticker"] for p in pos])
stage = ct.stage_positions(pos, past.get("paths") or {})
number = ct.crash_number(stage) if past and not plan["partial"] else None
crash_orders: list = []
tested = False             # "none needed" is only true once the test has run on the whole account
if not past or not any(ct._covered(stage, k) for k in ct.YEAR):
    st.warning("Crash-era prices can't be read right now, so the crash test is resting. The rest of this page works.")
else:
    total = sum(p["value"] for p in stage) + cash
    # What the stage opens on. Fixed until the holdings change: feeding a dragged limit
    # back in as a new prop would rebuild the stage under the reader's thumb.
    init = S.get("crash_init") or {"limit": min(rules.max_crash_loss, total) if rules.max_crash_loss else round(total * 0.25),
                                       "mode": rules.crash_mode, "crash": rules.crash or None}
    if not plan["partial"]:                  # a limit set from part of the account must not outlive the gap
        S["crash_init"] = init
    got = crash_stage(
        props={"positions": stage, "cash": round(cash, 2), "dates": past["dates"], "market": past["market"],
               "locked": bool(not is_sample and not is_pro), "partial": plan["partial"], **init},
        key="crash_stage", default=None)
    unlock = bool(got and got.get("unlock"))
    got = {k: v for k, v in got.items() if k != "unlock"} if got else got
    record_once("crash_stage_shown", dedupe_key="sample" if is_sample else "own", sample=is_sample)
    if plan["partial"]:
        got = None
    if got and got != S.get("crash_state"):
        first = "crash_state" not in S
        S["crash_state"] = got
        if not is_sample and not first and got.get("crash") in ct.YEAR:
            rules = S["desk_rules"] = replace(rules, max_crash_loss=float(got["limit"]), crash=got["crash"], crash_mode=got["mode"]).clean()
            if uid:
                ds.save_rules(uid, rules, cash)
            record("crash_limit_set", crash=got["crash"], mode=got["mode"])
    if got and got.get("crash") in ct.YEAR:
        # Worked out again here, not taken from the browser: these become orders.
        tested = True
        fix = ct.orders(stage, got["crash"], float(got.get("limit") or 0), got.get("mode") or "fewest")
        crash_orders = fix["orders"]
        if not is_sample:                    # what the upgrade page opens with: this reader's own numbers
            S["desk_pitch"] = {"year": ct.YEAR[got["crash"]], "before": ct.worst(stage, got["crash"])["loss"], "after": fix["loss"],
                               "limit": float(got.get("limit") or 0), "trades": len(crash_orders),
                               "cover": ct.cover_pct(ct.coverage(stage, got["crash"])), "worth": total}
    if tested and not is_sample and not is_pro:
        with st.container(border=True, key="desk_watch"):
            w1, w2 = st.columns([2.2, 1], vertical_alignment="center")
            w1.markdown(f"**This number moves every trading day, even when you don't.** Pro checks it each morning and emails you the day "
                        f"it passes ${float(got.get('limit') or 0):,.0f}.".replace("$", "\\$"))
            if w2.button("Watch it for me", key="desk_watch_btn", type="primary", width="stretch"):
                unlock = "watch"
    if unlock:
        rules = S["desk_rules"] = keep.with_limit(rules, got)
        if uid and S.get("desk_saved") == uid:
            ds.save_rules(uid, rules, cash)
        _upgrade("watch" if unlock == "watch" else "crash_repair")
    if uid and not is_sample and number:
        before = ds.last_crash(uid, today)
        ds.record_crash(uid, today, number["loss"], total, number["key"])
        if before:
            d = number["loss"] - before["loss"]
            st.markdown(f"**Your crash number is −${number['loss']:,.0f}**, the most these holdings would have lost in any of the five "
                        f"({ct.YEAR[number['key']]}, covering {ct.cover_pct(number['coverage'])} of them). "
                        + (f"That's ${abs(d):,.0f} {'worse' if d > 0 else 'better'} than on {ap._nice(date.fromisoformat(before['day']))}."
                           if abs(d) >= 1 else "It hasn't moved since you last looked."))

# ── keeping it ──────────────────────────────────────────────────────────────
if uid and rows and S.get("desk_saved") != uid and not plan["partial"]:
    state = keep.claim(S, uid, today)
    if state == "saved":
        record("desk_portfolio_kept", n=len(rows))
        st.rerun()
    elif state == "ask":
        with st.container(border=True, key="desk_keep"):
            k1, k2 = st.columns([3, 1], vertical_alignment="center")
            k1.write("Your saved portfolio has no share counts, so the morning check can't run on it. Save it at this account size?"
                     if S.get("desk_source") == "saved" else
                     "This portfolio isn't saved to your account. Saving it replaces any you saved before.")
            if k2.button("Save it", key="desk_keep_btn", type="primary", width="stretch"):
                if keep.claim(S, uid, today, asked=True) == "saved":
                    record("desk_portfolio_kept", n=len(rows))
                    st.rerun()
                st.error("Couldn't save it just now. Please try again.")

hidden = (ds.hidden_keys(uid, today) if uid else set()) | S.get("desk_hidden", set())
if is_sample:
    hidden = set()
# A repair trade that already sells as much of a stock says it once, not twice.
repaired = {o["t"]: o["shares"] for o in crash_orders}
raw = [a for a in plan["actions"] if a["key"] not in hidden
       and not (a["side"] == "SELL" and a["shares"] and a["kind"] == "size" and a["shares"] <= repaired.get(a["ticker"], 0))]
live = ap.one_per_stock(raw)
open_ = live if (is_pro or is_sample) else live[:FREE_ACTIONS]
locked = live[len(open_):]
if not is_pro and not is_sample:
    crash_orders = crash_orders[:1]
sheet = [{"ticker": o["t"], "name": "", "side": "SELL", "shares": o["shares"], "held": o["held"], "price": o["price"],
          "dollars": o["dollars"], "by": None, "realised": None, "rules": ["Crash limit"]} for o in crash_orders]

main, side = st.columns([1.9, 1], gap="medium")
with main:
    st.markdown("## Also worth doing" if live else "## Nothing else to do" if not plan["partial"] else "## Some checks are paused")
    if not live:
        st.write("Every other limit you set is met." if not plan["partial"] else "They start again once every holding has a price.")
    for i, a in enumerate(open_):
        with st.container(border=True, key=f"desk_act_{i}"):
            st.markdown(dui.action_html(a), unsafe_allow_html=True)
            c1, c2, c3, _ = st.columns([1, 1, 1.2, 1.6])
            showing = S.get("desk_card_chart") == a["key"]
            if c1.button("Hide chart" if showing else "See chart", key=f"desk_see_{a['key']}", width="stretch"):
                S["desk_card_chart"] = None if showing else a["key"]
                record("desk_card_chart", kind=a["kind"])
                st.rerun()
            if not is_sample:
                for col, label, state in ((c2, "Done", "done"), (c3, "Skip a week", "skipped")):
                    if col.button(label, key=f"desk_{state}_{a['key']}", width="stretch"):
                        S["desk_hidden"] = S.get("desk_hidden", set()) | set(a["keys"])
                        for k in a["keys"] if uid else ():
                            ds.mark(uid, k, state, today)
                        record("desk_action", state=state, kind=a["kind"])
                        st.rerun()
            if showing and a["ticker"] in frames:
                p_ = next(p for p in plan["positions"] if p["ticker"] == a["ticker"])
                chart.render(a["ticker"], chart.payload(
                    frames[a["ticker"]], earnings_days=edays.get(a["ticker"], ()),
                    lines=[{"kind": "cost", "label": "Your cost", "price": p_["cost_basis"]},
                           {"kind": "exit", "label": "Exit line", "price": p_["exit_line"]}]), height=300)
    if locked:
        st.markdown(dui.locked_html(locked), unsafe_allow_html=True)
        record_once("desk_locked_shown", n=len(locked))
        if st.button("See all of them, free for 7 days", key="desk_up_locked", type="primary"):
            _upgrade("locked_actions")

with side:
    st.markdown(dui.sheet_html(sheet, cash, paused=not tested), unsafe_allow_html=True)
    if sheet:
        st.download_button("Download these trades (CSV)", ap.orders_csv(sheet), file_name=f"crash-repair-{today}.csv", mime="text/csv",
                           key="desk_csv", width="stretch", on_click=lambda: record("desk_csv", n=len(sheet)))
    st.markdown(dui.checks_html(plan), unsafe_allow_html=True)
    if uid and is_pro and not is_sample:
        on = S.setdefault("desk_alerts_on", ds.get_alerts(uid))
        want = st.checkbox("Track my crash number and email me when it passes my limit", value=on, key="desk_alerts_box",
                           help="Checked every trading morning. You hear from us only when something new crosses a limit.")
        if want and S.get("desk_saved") != uid:
            st.caption("Save this portfolio first (above). The email checks what is saved to your account.")
        elif want and want != on and not plan["partial"]:
            rules = S["desk_rules"] = keep.with_limit(rules, S.get("crash_state") or S.get("crash_init"))
        if want != on and not (want and S.get("desk_saved") != uid):
            if ds.set_alerts(uid, want) and (not want or ds.save_rules(uid, rules, cash)):
                S["desk_alerts_on"] = want
                record("desk_alerts_on" if want else "desk_alerts_off")
                st.caption("Saved.")
            else:
                st.caption("Couldn't save that just now. Please try again.")
    elif not is_sample and not uid:
        st.caption("A free account (Sign In, top right) keeps this portfolio.")

# ── sending an order to the broker ──────────────────────────────────────────
acc = S.get("desk_account")
if is_pro and uid and S.get("desk_source") == "broker" and acc and acc["can_trade"]:
    st.markdown(f"## Send to {acc['broker']}")
    held = {r["ticker"]: r for r in rows}
    with st.container(border=True, key="desk_ticket_box"):
        by_t = {o["ticker"]: o for o in sheet}
        t = st.selectbox("Holding", list(held), index=list(held).index(sheet[0]["ticker"]) if sheet else 0, key="desk_t")
        c1, c2, c3 = st.columns(3)
        kind = c1.radio("Order", ["Market", "Limit", "Stop"], horizontal=True, key="desk_kind",
                        help="Stop places a protective sell that waits at the broker until you cancel it.")
        most = float(held[t]["shares"])
        n = c2.number_input("Shares to sell", 0.0, most, min(most, float(by_t[t]["shares"])) if t in by_t else most, key=f"desk_n_{t}")
        line = next((p["exit_line"] for p in plan["positions"] if p["ticker"] == t), None)
        px_now = float(held[t]["price"] or 0)
        px = None
        if kind != "Market":
            px = c3.number_input("Limit price" if kind == "Limit" else "Stop price", 0.0, value=float(
                (line if kind == "Stop" and line and line < px_now else px_now * (0.9 if kind == "Stop" else 1)) or 0), key=f"desk_px_{t}_{kind}")
        if st.button("Preview order", key="desk_preview") and _allowed("broker_order"):
            S.pop("desk_ticket", None)
            try:
                S["desk_ticket"] = broker.preview(uid, acc["id"], held[t], n, kind, px)
            except broker.BrokerError as exc:
                st.error(str(exc))
            except Exception:
                st.error("That couldn't be previewed just now. Nothing was sent.")
        tk = S.get("desk_ticket")
        # Only the order exactly as previewed can be sent.
        if tk and (tk["ticker"], tk["shares"], tk["order_type"], tk["account_id"]) == (t, float(n), kind, acc["id"]) \
                and (px is None or tk["price"] == round(float(px), 2)):
            at = f" at ${tk['price']:,.2f}" if tk["price"] else " at the market price"
            st.markdown(f"**Sell {ap.fmt_shares(tk['shares'])} {tk['ticker']}{at}** in {acc['broker']} · {acc['name']}"
                        + (" (paper)" if acc["paper"] else "")
                        + (f". Commission about ${tk['commission']:,.2f}" if tk["commission"] is not None else "")
                        + (f". Cash after about ${tk['cash_after']:,.0f}" if tk["cash_after"] is not None else "")
                        + (". Stays open until filled or cancelled." if kind == "Stop" else ". Expires at today's close."))
            if st.button(f"Send this order to {acc['broker']}", type="primary", key="desk_send") and _allowed("broker_order"):
                S.pop("desk_ticket", None)          # one click, one order, whatever happens next
                try:
                    done = broker.place(uid, tk)
                    record("broker_order_sent", kind=kind)
                    st.success(f"Sent. {acc['broker']} answered: {str(done['status']).replace('_', ' ').lower()}.")
                except broker.OrderUnknown as exc:
                    st.warning(str(exc))
                except broker.BrokerError as exc:
                    st.error(str(exc))
                except Exception:
                    st.warning("Something went wrong on our side. Check your broker before sending it again.")

# ── charts and holdings ─────────────────────────────────────────────────────
t_chart, t_hold = st.tabs(["Charts", "Holdings"])
with t_chart:
    names = [p["ticker"] for p in plan["positions"]]
    pick_col, look_col = st.columns([2.4, 1])
    other = look_col.text_input("Any other ticker", key="desk_other", placeholder="MSFT", max_chars=10).strip().upper().replace(".", "-")
    sym = other or pick_col.radio("Holding to chart", names, horizontal=True, key="desk_pick", label_visibility="collapsed")
    if sym not in frames and _allowed("desk_plan"):
        frames = {**frames, **dd.bars([sym], today)}
        edays = {**edays, **dd.earnings_context([sym], frames, today)[2]}
    f = frames.get(sym)
    if f is None:
        st.info(f"No price history found for {sym}.")
    else:
        here = next((p for p in plan["positions"] if p["ticker"] == sym), None)
        chart.render(sym, chart.payload(f, earnings_days=edays.get(sym, ()), lines=[
            {"kind": "cost", "label": "Your cost", "price": here["cost_basis"]},
            {"kind": "exit", "label": "Exit line", "price": here["exit_line"]}] if here else []))
        st.caption(f"Daily prices from Yahoo Finance through {ui.fmt_date(str(f.index[-1])[:10])}, adjusted for splits and dividends. "
                   "E marks an earnings day and the stock's move that day.")
with t_hold:
    st.markdown(dui.table_html(plan["positions"]), unsafe_allow_html=True)

st.caption("The crash test replays today's holdings through past crashes at real prices with dividends, then applies limits you choose. "
           "The next crash won't match any of them. It is not a forecast and not personalised investment or tax advice, and it "
           "doesn't know your full circumstances. Trades use the last daily close; check a live price first.")
ui.render_report_footer()
