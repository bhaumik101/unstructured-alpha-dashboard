# pages/38_Admin.py
# Unstructured Alpha — Admin Dashboard
#
# Gated to the admin email (ADMIN_EMAIL below). Anyone else sees a blank
# "access denied" message — no information leakage, no error stack traces.
#
# Operations view (numbers defined and tested in utils/admin_kpis.py):
#   • Accounts: users (admins left out), paying Pro, trial, Advisor, comped, free
#   • Revenue estimate: MRR as a range (plan not stored), Advisor at list price
#   • Traffic, people only: bots, internal visitors and automated bursts are
#     excluded with all their events, and the exclusions are shown
#   • Engagement, acquisition funnel, recent signups, events
# Conversion Measurement view: the redesign's pre/post evidence.

import json

import streamlit as st

st.set_page_config(
    page_title="Admin — UA",
    layout="wide",
    initial_sidebar_state="expanded",
)

from datetime import datetime, timezone, timedelta
from sqlalchemy import select, func, text

from utils import ua_charts
from utils.conversion_measurement import (
    build_conversion_measurement,
    load_conversion_rows,
    build_acquisition_funnel,
    load_acquisition_rows,
)
from utils.header import render_header, render_page_header, render_sidebar_base
from utils.db import engine, users, referrals
from utils.billing import is_admin

render_header("Admin")

# ── Access gate ───────────────────────────────────────────────────────────────
# Uses the centralized is_admin() allowlist (utils/billing.py) — single source
# of truth shared with the header's ADMIN badge and admin-only nav link.

if not is_admin(st.session_state.get("user")):
    st.error("Access denied.")
    st.stop()

_admin_section = render_sidebar_base(
    page_title="Admin",
    sections=("Conversion Measurement", "Operations"),
    section_key="admin_section_rail",
)

render_page_header(
    "Admin Dashboard",
    (
        "Pre/post redesign conversion evidence — live from stored records."
        if _admin_section == "Conversion Measurement"
        else "Accounts, revenue, and traffic from people only — live from the database."
    ),
    icon="",
)

# ── Query helpers ─────────────────────────────────────────────────────────────

def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S")


@st.cache_data(ttl=60, max_entries=1, show_spinner=False)  # refresh every minute
def load_accounts() -> dict:
    """Accounts, revenue estimate, referrals and recent signups (utils/admin_kpis.accounts).

    Admin accounts are left out of every user count; trial and comped Pro
    accounts are not counted as paying."""
    from utils import admin_kpis as ak
    from utils.billing import ADMIN_EMAILS
    from utils.db import portfolios

    admins = [e.lower() for e in ADMIN_EMAILS]
    with engine.connect() as conn:
        rows = [dict(r) for r in conn.execute(select(
            users.c.email, users.c.subscription_tier, users.c.stripe_subscription_id, users.c.trial_end_at,
            users.c.email_verified, users.c.digest_opted_in, users.c.created_at, users.c.last_login_at,
        )).mappings()]
        saved = conn.execute(
            select(func.count(func.distinct(portfolios.c.user_id)))
            .select_from(portfolios.join(users, users.c.id == portfolios.c.user_id))
            .where(func.lower(users.c.email).notin_(admins))
        ).scalar() or 0
        try:
            ref_total = conn.execute(select(func.count()).select_from(referrals)).scalar() or 0
            ref_converted = conn.execute(
                select(func.count()).where(referrals.c.status == "converted")).scalar() or 0
        except Exception:
            ref_total = ref_converted = None
    out = ak.accounts(rows, _now_utc(), ADMIN_EMAILS)
    recent = sorted((r for r in rows if (r.get("email") or "").lower() not in admins),
                    key=lambda r: str(r.get("created_at") or ""), reverse=True)[:50]
    out.update(saved=saved, ref_total=ref_total, ref_converted=ref_converted, recent=recent)
    return out


@st.cache_data(ttl=60, max_entries=1, show_spinner=False)
def load_traffic() -> dict:
    """Page views of people only (utils/admin_kpis): bots, internal visitors and
    automated bursts are excluded with all their events, and counted."""
    from utils import admin_kpis as ak

    now = _now_utc()
    with engine.connect() as conn:
        rows = [dict(r) for r in conn.execute(
            text(
                "SELECT visitor_id, session_id, user_id, properties, "
                "created_at, device_type FROM analytics_events "
                "WHERE event_name='page_view' AND created_at >= :d"
            ),
            {"d": _iso(now - timedelta(days=30))},
        ).mappings()]
        first_seen = {
            str(v): str(t) for v, t in conn.execute(text(
                "SELECT visitor_id, MIN(created_at) FROM analytics_events "
                "WHERE event_name='page_view' AND visitor_id IS NOT NULL GROUP BY visitor_id"
            )).fetchall()
        }
        events = conn.execute(text(
            "SELECT event_name, COUNT(*) c FROM analytics_events "
            "WHERE created_at >= :d GROUP BY event_name ORDER BY c DESC"
        ), {"d": _iso(now - timedelta(days=30))}).fetchall()
        admin_ids = ak.admin_user_ids(conn)
    kept, excluded = ak.people_only(rows, admin_ids)
    out = ak.traffic(kept, first_seen, now)
    out.update(excluded=excluded, raw_views=len(rows),
               raw_visitors=len({str(r["visitor_id"]) for r in rows if r.get("visitor_id")}),
               events=[(e[0], e[1]) for e in events][:12])
    return out


@st.cache_data(ttl=60, max_entries=1, show_spinner=False)
def load_conversion_measurement() -> dict:
    """Load the five redesign-conversion questions from stored records only."""
    page_rows, signup_rows = load_conversion_rows()
    return build_conversion_measurement(page_rows, signup_rows)


def _pct(value: float | None) -> str:
    return "Unavailable" if value is None else f"{value:.1f}%"


def _render_conversion_measurement(data: dict) -> None:
    """Render only the five questions requested by the redesign audit."""
    import pandas as pd

    st.markdown(ua_charts.CHART_CSS, unsafe_allow_html=True)
    st.markdown(
        """
<style>
.ua-conversion-boundary {
    background:linear-gradient(135deg,rgba(var(--ua-purple-rgb),0.12),
        rgba(var(--ua-cyan-rgb),0.05));
    border:1px solid rgba(var(--ua-purple-rgb),0.30);
    border-left:3px solid var(--ua-purple);
    border-radius:12px;
    color:var(--ua-ink);
    margin:4px 0 18px;
    padding:14px 16px;
}
.ua-conversion-boundary strong {
    color:var(--ua-ink);
}
.ua-conversion-boundary span {
    color:var(--ua-ink-mut);
}
</style>
""",
        unsafe_allow_html=True,
    )

    totals = data["totals"]
    st.markdown("## Redesign conversion measurement")
    st.caption(
        f"Real stored records only · {data['window_start']} through "
        f"{data['window_end']} UTC · refreshes every 60 seconds"
    )
    st.markdown(
        f"""
<div class="ua-conversion-boundary">
  <strong>Redesign boundary: {data["redesign_start"]} → {data["redesign_end"]}</strong><br>
  <span>Weeks touching these dates are labelled “Redesign rollout overlap” rather
  than being presented as clean pre- or post-redesign evidence.</span>
</div>
""",
        unsafe_allow_html=True,
    )

    summary_cols = st.columns(4)
    summary_cols[0].metric(
        "Unique visitors (30d)",
        (
            f"{totals['unique_visitors']:,}"
            if totals["unique_visitors"] is not None
            else "Unavailable"
        ),
        help=(
            "Exact only when every stored page view carries the privacy-safe "
            "visitor identifier."
        ),
    )
    summary_cols[1].metric("Signups (30d)", f"{totals['signups']:,}")
    summary_cols[2].metric(
        "Visitor → signup (30d)", _pct(totals["conversion_rate"])
    )
    summary_cols[3].metric(
        "Visitor identity coverage", f"{totals['identity_coverage']:.1f}%"
    )

    if totals["page_views"] and totals["signups"] == 0:
        st.warning(
            "The stored traffic window contains real page views and zero signups. "
            "That points to distribution or the value proposition—not missing "
            "product features. The next move should be user conversations and "
            "funnel testing, not feature 21."
        )
    elif totals["conversion_rate"] is None:
        st.info(
            "An exact 30-day conversion rate is unavailable because "
            f"{totals['excluded_page_views']:,} page view(s) lack the visitor "
            "identity required for a defensible denominator. Those views are "
            "excluded, not treated as new visitors."
        )
    else:
        st.success(
            f"The exact observed 30-day visitor → signup rate is "
            f"{totals['conversion_rate']:.1f}% "
            f"({totals['signups']:,} signup(s) from "
            f"{totals['unique_visitors']:,} unique visitor(s))."
        )

    st.markdown("### 1. Unique visitors per day")
    daily = data["daily"]
    visitor_rows = [
        {
            "Date (UTC)": row["date"],
            "Unique visitors": (
                row["unique_visitors"]
                if row["unique_visitors"] is not None
                else "Unavailable"
            ),
            "Identity coverage": f"{row['identity_coverage']:.1f}%",
            "Excluded page views": row["excluded_page_views"],
        }
        for row in daily
    ]
    st.dataframe(pd.DataFrame(visitor_rows), width="stretch", hide_index=True)
    if any(row["excluded_page_views"] for row in daily):
        st.caption(
            "A day is marked Unavailable if even one stored page view lacks "
            "visitor identity; the view does not invent a distinct-visitor count."
        )
    else:
        labels = [
            row["date"][5:] if index % 5 == 0 or index == len(daily) - 1 else ""
            for index, row in enumerate(daily)
        ]
        st.markdown(
            ua_charts.bar_v(
                labels,
                [row["unique_visitors"] or 0 for row in daily],
                y_title="Unique visitors",
                H=230,
            ),
            unsafe_allow_html=True,
        )

    st.markdown("### 2. Signups per day")
    signup_rows = [
        {"Date (UTC)": row["date"], "Signups": row["signups"]}
        for row in daily
    ]
    st.dataframe(pd.DataFrame(signup_rows), width="stretch", hide_index=True)
    signup_labels = [
        row["date"][5:] if index % 5 == 0 or index == len(daily) - 1 else ""
        for index, row in enumerate(daily)
    ]
    st.markdown(
        ua_charts.bar_v(
            signup_labels,
            [row["signups"] for row in daily],
            y_title="Signups",
            H=230,
        ),
        unsafe_allow_html=True,
    )

    st.markdown("### 3. Weekly visitor → signup conversion")
    weekly_rows = [
        {
            "Week": f"{row['week_start']} → {row['week_end']}",
            "Design phase": row["phase"],
            "Unique visitors": (
                row["unique_visitors"]
                if row["unique_visitors"] is not None
                else "Unavailable"
            ),
            "Signups": row["signups"],
            "Conversion": _pct(row["conversion_rate"]),
            "Identity coverage": f"{row['identity_coverage']:.1f}%",
            "Excluded page views": row["excluded_page_views"],
        }
        for row in data["weekly"]
    ]
    st.dataframe(pd.DataFrame(weekly_rows), width="stretch", hide_index=True)
    exact_weeks = [
        row for row in data["weekly"] if row["conversion_rate"] is not None
    ]
    if exact_weeks:
        st.markdown(
            ua_charts.bar_v(
                [row["week_start"][5:] for row in exact_weeks],
                [row["conversion_rate"] for row in exact_weeks],
                max_v=max(
                    1.0,
                    max(row["conversion_rate"] for row in exact_weeks) * 1.15,
                ),
                y_title="Conversion %",
                H=230,
            ),
            unsafe_allow_html=True,
        )
    else:
        st.info(
            "No week in this window has both a non-zero visitor denominator and "
            "complete visitor identity, so a weekly conversion chart would be "
            "misleading and is not rendered."
        )

    st.markdown("### 4. Landing-page bounce proxy")
    bounce = data["bounce"]
    if bounce.get("unavailable_reason"):
        # Withheld rather than estimated. Showing a rate derived only from the
        # identified minority would describe a different population than the
        # visitor counts above, without saying so.
        st.warning(
            f"**Not measurable yet.** {bounce['unavailable_reason']}",
            icon=":material/query_stats:",
        )
        st.caption(bounce["method"])
    elif bounce["landing_sessions"]:
        bounce_cols = st.columns(3)
        bounce_cols[0].metric("Landing visits", bounce["landing_sessions"])
        bounce_cols[1].metric("Exactly one page", bounce["one_page_sessions"])
        bounce_cols[2].metric("More than one page", bounce["multi_page_sessions"])
        st.markdown(
            ua_charts.bar_h(
                ["Exactly one page", "More than one page"],
                [bounce["one_page_sessions"], bounce["multi_page_sessions"]],
                H=180,
            ),
            unsafe_allow_html=True,
        )
        st.caption(
            f"One-page rate: {_pct(bounce['one_page_rate'])}. Counts visits whose "
            "first recorded page is Home/Landing; it does not measure dwell time. "
            f"{bounce['method']}"
        )
    else:
        st.info("No reconstructed visit in this window starts on Home/Landing.")

    st.markdown("### 5. Last page viewed before signup")
    attribution = data["attribution"]
    attr_cols = st.columns(3)
    attr_cols[0].metric("Signups", totals["signups"])
    attr_cols[1].metric("Attributable", attribution["attributed_count"])
    attr_cols[2].metric("Unattributed", attribution["unattributed_count"])
    if attribution["pages"]:
        st.dataframe(
            pd.DataFrame(
                [
                    {"Last page before signup": row["page"], "Signups": row["signups"]}
                    for row in attribution["pages"]
                ]
            ),
            width="stretch",
            hide_index=True,
        )
    elif totals["signups"]:
        st.info("No signup in this window can be linked to a prior page view.")
    else:
        st.info("There are no signups in this window to attribute.")
    st.warning(
        f"Stored-schema limit: {attribution['schema_gap']} "
        f"Attribution coverage is {_pct(attribution['coverage'])}. "
        f"Smallest future addition: {attribution['smallest_addition']}"
    )

    excluded = data["excluded"]
    if excluded["invalid_page_timestamps"] or excluded["invalid_signup_timestamps"]:
        st.caption(
            "Excluded malformed timestamps: "
            f"{excluded['invalid_page_timestamps']} page view(s), "
            f"{excluded['invalid_signup_timestamps']} signup(s)."
        )


# ── Load data ─────────────────────────────────────────────────────────────────

if _admin_section == "Conversion Measurement":
    try:
        with st.spinner("Measuring the redesign against stored traffic…"):
            with st.container(key="admin_conversion_measurement"):
                _render_conversion_measurement(load_conversion_measurement())
    except Exception as exc:
        st.error(
            "Conversion measurement is unavailable because the stored analytics "
            f"records could not be read ({type(exc).__name__}). "
            "No values were substituted."
        )
    st.stop()

# ── Operations ────────────────────────────────────────────────────────────────

_ADMIN_CSS = """<style>
.ak-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:4px 0 6px;}
.ak{padding:12px 14px;border-radius:14px;border:1px solid rgba(148,180,210,.18);
  background:linear-gradient(180deg,rgba(255,255,255,.045),rgba(255,255,255,.008)),rgba(16,24,36,.6);
  box-shadow:inset 0 1px 0 rgba(255,255,255,.05);}
.ak b{display:block;font-size:1.45rem;line-height:1.2;color:#e8edf5;font-variant-numeric:tabular-nums;}
.ak span{display:block;font-size:.76rem;font-weight:650;letter-spacing:.04em;text-transform:uppercase;color:#8394ab;margin-top:2px;}
.ak i{display:block;font-style:normal;font-size:.78rem;color:#b7c3d4;margin-top:4px;}
.ak.hl{border-color:rgba(108,229,210,.45);}
.ak-note{font-size:.8rem;color:#8394ab;margin:2px 0 14px;line-height:1.5;}
html[data-ua-theme="light"] .ak{background:#fff;border-color:rgba(15,23,42,.1);box-shadow:0 10px 26px -22px rgba(15,23,42,.4);}
html[data-ua-theme="light"] .ak b{color:#13213a;}html[data-ua-theme="light"] .ak span,html[data-ua-theme="light"] .ak-note{color:#526176;}
html[data-ua-theme="light"] .ak i{color:#3d4a5f;}html[data-ua-theme="light"] .ak.hl{border-color:rgba(11,111,100,.45);}
</style>"""


def _tiles(items) -> str:
    """items: (value, label, note, highlight). One glass grid of KPI tiles."""
    from html import escape
    cells = "".join(
        f'<div class="ak{" hl" if hl else ""}"><b>{escape(str(v))}</b><span>{escape(lbl)}</span>'
        + (f"<i>{escape(note)}</i>" if note else "") + "</div>"
        for v, lbl, note, hl in items)
    return f'<div class="ak-grid">{cells}</div>'


def _money(low: int, high: int) -> str:
    from utils.admin_kpis import money
    return money(low, high)


def _share(n, d) -> str:
    return f"{100 * n / d:.0f}%" if d else "—"


def _days_chart(series: dict, title: str, color: str) -> str:
    today = _now_utc().date()
    days = [(today - timedelta(days=i)).isoformat() for i in range(29, -1, -1)]
    labels = [d[5:] if i % 5 == 0 or i == 29 else "" for i, d in enumerate(days)]
    from utils.admin_kpis import nice_max
    vals = [series.get(d, 0) for d in days]
    return ua_charts.bar_v(labels, vals, max_v=nice_max(vals), color=color, y_title=title, H=210)


st.markdown(_ADMIN_CSS, unsafe_allow_html=True)
st.markdown(ua_charts.CHART_CSS, unsafe_allow_html=True)

try:
    with st.spinner("Loading metrics..."):
        acc = load_accounts()
        tr = load_traffic()
except Exception as exc:
    st.error(f"Admin metrics could not be read ({type(exc).__name__}). No values were substituted.")
    st.stop()

st.markdown("## Accounts")
st.markdown(_tiles([
    (f"{acc['total']:,}", "Users", f"{acc['admins']} admin account(s) left out", False),
    (f"{acc['paying_pro']:,}", "Paying Pro", "Stripe subscription, past any trial", True),
    (f"{acc['trial']:,}", "On trial", "trial still running", False),
    (f"{acc['advisor']:,}", "Advisor pilot", "hand-sold", False),
    (f"{acc['comped']:,}", "Comped Pro", "granted, no subscription", False),
    (f"{acc['free']:,}", "Free", "", False),
    (_share(acc["verified"], acc["total"]), "Email verified", f"{acc['verified']:,} of {acc['total']:,}", False),
    (_share(acc["saved"], acc["total"]), "Saved a portfolio", f"{acc['saved']:,} users", False),
]), unsafe_allow_html=True)

st.markdown("## Revenue (estimate)")
st.markdown(_tiles([
    (_money(acc["mrr_low"], acc["mrr_high"]), "MRR", "paying Pro x $16-$20 + Advisor at $149 list", True),
    (_money(acc["mrr_low"] * 12, acc["mrr_high"] * 12), "ARR", "MRR x 12", False),
    ("—" if acc["paid_share"] is None else f"{100 * acc['paid_share']:.1f}%", "Paid share",
     "paying Pro + Advisor, of users", False),
    (f"{acc['trial']:,}", "Trials that could convert", "at $16-$20 each", False),
]), unsafe_allow_html=True)
st.markdown('<div class="ak-note">The plan (monthly $20 or annual $16 a month) is not stored, so MRR is a '
            'range. Trial and comped accounts are not counted as revenue. Stripe is the record; this is an '
            'estimate from the users table.</div>', unsafe_allow_html=True)

st.markdown("## Traffic: people only")
ex = tr["excluded"]
st.markdown(_tiles([
    (f"{tr['uniq_today']:,}", "Visitors (24h)", f"{tr['pv_today']:,} page views", False),
    (f"{tr['uniq_7d']:,}", "Visitors (7d)", f"{tr['pv_7d']:,} page views", True),
    (f"{tr['uniq_30d']:,}", "Visitors (30d)", f"{tr['pv_30d']:,} page views", False),
    (f"{tr['new_7d']:,} / {tr['returning_7d']:,}", "New / returning (7d)", "", False),
    (_share(tr["engaged_7d"], tr["uniq_7d"]), "Engaged (7d)", "2+ page views", False),
    (f"{tr['sessions_7d']:,}", "Sessions (7d)", f"{_share(tr['signed_in_7d'], tr['pv_7d'])} of views signed in",
     False),
]), unsafe_allow_html=True)
st.markdown(
    f'<div class="ak-note"><b>Excluded from every figure above:</b> {ex["views"]:,} page views from '
    f'{ex["visitors"]:,} visitor ids ({ex["bot"]:,} bots and headless browsers, {ex["internal"]:,} internal: '
    f'your signed-in visits, your marked browsers and our checks, {ex["automated"]:,} automated bursts of 20+ views in 5 minutes). '
    f'Before exclusions: {tr["raw_visitors"]:,} visitor ids over 30 days. A visitor is a salted hash of '
    'network address and device type, with no cookie, so a phone that changes networks can count more than '
    'once and people sharing one network can count once.</div>', unsafe_allow_html=True)

if tr["pv_30d"]:
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Visitors per day (30 days)**")
        st.markdown(_days_chart(tr["daily_visitors"], "Visitors", "#14a38b"), unsafe_allow_html=True)
    with c2:
        st.markdown("**Signups per day (30 days)**")
        st.markdown(_days_chart(acc["daily_signups"], "Signups", "#c4932f"), unsafe_allow_html=True)
    import pandas as pd
    p1, p2 = st.columns([2, 1])
    with p1:
        st.markdown("**Pages (30d)**")
        st.dataframe(pd.DataFrame([{"Page": r["page"], "Views": r["views"], "Visitors": r["visitors"],
                                    "Share of views": _share(r["views"], tr["pv_30d"])} for r in tr["pages"]]),
                     width="stretch", hide_index=True)
    with p2:
        st.markdown("**Devices (30d)**")
        st.dataframe(pd.DataFrame([{"Device": r["device"], "Visitors": r["visitors"], "Views": r["views"]}
                                   for r in tr["devices"]]), width="stretch", hide_index=True)
else:
    st.info("No page views from people in the last 30 days.")

st.markdown("## Engagement")
st.markdown(_tiles([
    (f"{acc['active_7d']:,}", "Signed in (7d)", _share(acc["active_7d"], acc["total"]) + " of users", False),
    (f"{acc['active_30d']:,}", "Signed in (30d)", _share(acc["active_30d"], acc["total"]) + " of users", False),
    (f"{acc['new_1d']:,} / {acc['new_7d']:,} / {acc['new_30d']:,}", "Signups 24h / 7d / 30d", "", False),
    (f"{acc['digest']:,}", "Weekly email opt-in", _share(acc["digest"], acc["total"]) + " of users", False),
    ("—" if acc["ref_total"] is None else f"{acc['ref_converted']:,} of {acc['ref_total']:,}",
     "Referrals converted", "", False),
]), unsafe_allow_html=True)

# ── Acquisition funnel ────────────────────────────────────────────────────────
st.markdown("## Acquisition funnel")
st.markdown('<div class="ak-note">Visitor to subscriber over the last 30 days: distinct people per step, '
            'bots and internal visitors excluded.</div>', unsafe_allow_html=True)
try:
    _acq = build_acquisition_funnel(load_acquisition_rows())
except Exception as _acq_exc:      # admin page must never die on one panel
    _acq = None
    st.warning(f"Acquisition funnel unavailable ({type(_acq_exc).__name__}). No values were substituted.")
if _acq and not _acq["instrumented"]:
    st.info("No funnel events recorded yet: earlier periods have no data rather than zero conversions.")
elif _acq:
    _steps = _acq["steps"]
    _drop = _acq.get("biggest_drop")
    _worst = _drop["event"] if _drop else None
    st.markdown(ua_charts.bar_h(
        [s["label"] for s in _steps], [s["count"] for s in _steps],
        colors=["#c8505a" if s["event"] == _worst else "#14a38b" for s in _steps], H=40 + 34 * len(_steps)),
        unsafe_allow_html=True)
    if _drop:
        st.caption(f"Biggest drop: **{_drop['label']}**, {_drop['lost']:,} people lost"
                   + (f"; {_drop['pct_of_prev']:.0f}% of the previous step continue."
                      if _drop["pct_of_prev"] is not None else "."))

# ── Recent signups ────────────────────────────────────────────────────────────
st.markdown("## Recent signups")
if acc["recent"]:
    import pandas as pd
    _now = _now_utc().isoformat()
    st.dataframe(pd.DataFrame([{
        "Email": r["email"],
        "Signed up": str(r.get("created_at") or "")[:16].replace("T", " ") or "—",
        "Verified": "Yes" if r.get("email_verified") else "No",
        "Plan": ((r.get("subscription_tier") or "free").title()
                 + (" (trial)" if (r.get("subscription_tier") == "pro" and str(r.get("trial_end_at") or "") > _now)
                    else " (comped)" if r.get("subscription_tier") == "pro" and not r.get("stripe_subscription_id")
                    else "")),
        "Last sign-in": str(r.get("last_login_at") or "")[:16].replace("T", " ") or "never",
        "Weekly email": "Yes" if r.get("digest_opted_in") else "No",
    } for r in acc["recent"]]), width="stretch", hide_index=True)
else:
    st.info("No users yet.")

with st.expander("Events recorded (30d)", expanded=False):
    import pandas as pd
    st.dataframe(pd.DataFrame(tr["events"], columns=["Event", "Count"]), width="stretch", hide_index=True)

# ── System health ─────────────────────────────────────────────────────────────
try:
    from utils.ratelimit import backend as _rl_backend
    _rlb = _rl_backend()
    if _rlb == "redis":
        st.caption(" Rate limiter: **Redis** (distributed, shared across instances)")
    else:
        st.caption(" Rate limiter: **in-process fallback** — REDIS_URL unset or Redis "
                   "unreachable. Limits are per-process only; check the Key Value service.")
except Exception:
    pass

# The latest timing summary is deliberately anonymous and process-local: no
# visitor identifier, request metadata, or database record is created. The
# process fallback is necessary because top-nav page changes start a fresh
# Streamlit session and therefore cannot rely on session state alone.
with st.expander("Home render diagnostics", expanded=False):
    from utils.performance import get_latest_page_profile

    _session_home_perf = st.session_state.get("_ua_home_perf_last")
    _home_perf = (
        _session_home_perf
        if isinstance(_session_home_perf, dict)
        else get_latest_page_profile("home")
    )
    if not isinstance(_home_perf, dict) or not _home_perf.get("phases"):
        st.info(
            "No Home render has completed since this app process started. "
            "Open Home once, then return to Operations."
        )
    else:
        _home_phases = _home_perf["phases"]
        _slowest = max(
            _home_phases,
            key=lambda phase: float(phase.get("duration_ms", 0)),
        )
        _hp1, _hp2, _hp3 = st.columns(3)
        _hp1.metric("Total Home render", f"{float(_home_perf.get('total_ms', 0)) / 1000:.2f}s")
        _hp2.metric("Slowest phase", str(_slowest.get("phase", "Unknown")).replace("_", " ").title())
        _hp3.metric("Slowest duration", f"{float(_slowest.get('duration_ms', 0)) / 1000:.2f}s")
        st.caption(
            f"Captured {_home_perf.get('captured_at', 'during the latest Home render')}. "
            "This is the latest anonymous Home render in the current app process; "
            "sequential timings are also emitted to application logs."
        )
        st.dataframe(
            [
                {
                    "Phase": str(phase.get("phase", "")).replace("_", " ").title(),
                    "Duration (ms)": float(phase.get("duration_ms", 0)),
                    "Status": "Complete" if phase.get("success", False) else "Failed",
                }
                for phase in sorted(
                    _home_phases,
                    key=lambda item: float(item.get("duration_ms", 0)),
                    reverse=True,
                )
            ],
            width="stretch",
            hide_index=True,
        )


st.caption(f"Data refreshes every 60 seconds · last loaded {_now_utc().strftime('%H:%M:%S UTC')}")
