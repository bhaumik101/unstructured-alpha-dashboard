# utils/auth_ui.py
# Unstructured Alpha — Login/Signup/Email-Verification UI
#
# Per explicit user request, this app no longer gates every page behind a
# forced login wall. Most pages are browsable by anyone; only the
# Watchlist page (inherently per-account) still calls require_login() to
# require one. Everywhere else, app.py calls the non-blocking
# try_restore_session() so a returning logged-in user is still recognized
# (via the "remember me" cookie or an already-active tab session), without
# ever forcing an anonymous visitor through a gate. The top-right account
# widget (render_account_widget(), called from utils/header.py on every
# page) is how an anonymous visitor signs in or creates an account
# voluntarily, from anywhere in the app -- not a forced first step.
#
# st.session_state["user"] is the source of truth for "who's logged in"
# WITHIN the current browser tab session -- but that alone resets on
# every browser restart, which is the exact "log in over and over" problem
# the "remember me" cookie below fixes. Streamlit itself still has no
# built-in cookie API (st.login()/st.user are OIDC-only, delegating to an
# external identity provider like Google -- a different mechanism
# entirely from this app's own email+password accounts, not a drop-in fit
# here), so this uses the third-party streamlit-cookies-manager-v2
# component instead. st.session_state["pending_verification_email"]
# tracks an account that exists but hasn't entered its emailed code yet --
# set right after signup, or when login() reports EmailNotVerifiedError.
#
# Cookie component lifecycle, the part that's easy to get wrong: the
# CookieManager's underlying browser component needs one render round-trip
# before cookies.ready() is True. try_restore_session() returns None if
# not ready yet rather than blocking the page -- a deliberate tradeoff:
# someone with a valid remember-me cookie might see one render pass as
# "not logged in" before the cookie data arrives and the very next rerun
# (e.g. the header widget) picks them up correctly. That's a strictly
# better tradeoff than the old behavior of st.stop()-ing every single page
# load until the cookie component responds, now that pages aren't gated.

from html import escape

import streamlit as st
from streamlit_cookies_manager import CookieManager

from utils.auth import (
    signup, login, verify_email, resend_verification_code, AuthError, EmailNotVerifiedError,
    AccountLockedError,
    issue_remember_token, verify_remember_token, revoke_remember_token,
    request_password_reset, reset_password,
)
from utils.email import EmailSendError
from utils.analytics import Event  # noqa: E402

_REMEMBER_COOKIE_NAME = "ua_remember_token"


_COOKIES_SESSION_KEY = "_cookies_this_run"



def _track_funnel(event: str, user_id: int | None = None,
                  properties: dict | None = None) -> None:
    """Fire a funnel event without letting analytics break an auth flow.

    track() is already non-blocking and documented never to raise, but these
    call sites sit inside login and signup: if that contract ever changes, the
    cost of finding out here is a user who cannot get into their account.

    Carries session_id and last_page as well as user_id. The admin dashboard
    asks for exactly this, in its own words:

        "signup_completed is declared but never recorded ... Smallest future
         addition: Record one signup_completed event with user_id, visitor_id,
         session_id, and last_page when account creation commits."

    visitor_id is filled by track() itself from visitor_context(). The other two
    are already in hand: utils.header._track_page_view() stores the current page
    label in session_state["_pv_tracked"], which IS the last page viewed, and
    the Streamlit session id is read the same way that function reads it.

    Without these, "Last page viewed before signup" can only attribute a signup
    by finding a later identified page view for the same person -- which is why
    the admin panel reports attribution as a stored-schema limitation.
    """
    try:
        import streamlit as _st
        from utils.analytics import track

        sid = None
        try:
            from streamlit.runtime.scriptrunner import get_script_run_ctx
            _ctx = get_script_run_ctx()
            sid = getattr(_ctx, "session_id", None) if _ctx else None
        except Exception:
            sid = None

        props = dict(properties or {})
        props.setdefault("last_page", _st.session_state.get("_pv_tracked"))
        track(event, user_id=user_id, properties=props, session_id=sid)
    except Exception:
        pass

def init_cookies_for_this_run() -> CookieManager:
    """
    Construct the CookieManager EXACTLY ONCE per script run and cache it in
    session_state for everything else in that same run to read. Caught
    live, not assumed: constructing CookieManager() more than once in a
    single run raises StreamlitDuplicateElementKey (its __init__ registers
    a Streamlit component under a fixed internal key, and Streamlit
    doesn't allow two elements with the same key in one run) -- this bit
    the very first version of the top-right account widget, which called
    get_cookies() independently from both app.py and utils/header.py.
    app.py calls this exactly once, unconditionally, at the very top of
    every run (before pg.run() executes whichever page was selected) --
    that ordering is what guarantees there's always a fresh instance ready
    by the time any page's render_header() needs one.
    """
    cookies = CookieManager()
    st.session_state[_COOKIES_SESSION_KEY] = cookies
    return cookies


def get_cookies() -> CookieManager:
    """
    Read the single CookieManager instance for this run -- constructing
    one if app.py's own top-level call somehow hasn't happened yet for
    this specific request.

    Caught live in production (2026-06-22): right after a deploy restarts
    the server, a browser tab left open from before the restart can
    reconnect to the new process using its old session id -- a session id
    the new process has NO session_state for at all, including
    "_cookies_this_run", which app.py otherwise sets unconditionally at
    the top of every run. Indexing st.session_state directly turned that
    into a raw KeyError that crashed the whole page (render_header() ->
    render_account_widget() -> get_cookies(), on every single page) for
    whoever's tab reconnected at the wrong moment.

    Falling back to init_cookies_for_this_run() here is safe specifically
    BECAUSE this branch only runs when nothing has constructed a
    CookieManager yet this run -- the double-construction bug this
    get_cookies()/init_cookies_for_this_run() split exists to prevent
    (StreamlitDuplicateElementKey) only happens when something calls the
    constructor a SECOND time in the same run, which by definition can't
    happen if the cache was empty a moment ago.
    """
    if _COOKIES_SESSION_KEY not in st.session_state:
        return init_cookies_for_this_run()
    return st.session_state[_COOKIES_SESSION_KEY]


def try_restore_session(cookies: CookieManager) -> dict | None:
    """
    Non-blocking session check -- NEVER renders anything, NEVER calls
    st.stop(). Returns the logged-in user dict if there is one (already
    in this tab's session_state, or recoverable from a valid "remember
    me" cookie), else None. Callers that need to require login should use
    require_login() instead; this is for the common case of "recognize a
    returning user if there is one, but don't force anyone."
    """
    if "user" in st.session_state:
        return st.session_state["user"]

    if not cookies.ready():
        return None

    remember_token = cookies.get(_REMEMBER_COOKIE_NAME)
    if not remember_token:
        return None

    remembered_user = verify_remember_token(remember_token)
    if remembered_user:
        st.session_state["user"] = remembered_user
        st.session_state["_remember_token"] = remember_token
        return remembered_user

    # Stale, expired, or already-revoked -- clear it so this same dead
    # cookie isn't re-checked (and re-found invalid) on every page load.
    del cookies[_REMEMBER_COOKIE_NAME]
    cookies.save()
    return None


def _render_verification_form(cookies: CookieManager, key_prefix: str = "") -> None:
    email = st.session_state["pending_verification_email"]

    # A message queued by the signup handler before routing here (e.g. "the
    # account was created but the email failed to send") -- queued instead
    # of shown directly via st.error() there, because that call immediately
    # follows an st.rerun(): Streamlit reruns restart script execution from
    # scratch, so anything rendered in the OLD run (including an error
    # message) is gone before the user ever sees it. This was caught live,
    # not assumed -- a real first version of this silently swallowed the
    # "email failed to send" warning behind the rerun.
    pending_message = st.session_state.pop("pending_verification_message", None)
    if pending_message:
        st.warning(pending_message)

    st.info(f"We emailed a 6-digit code to **{email}**. Enter it below to finish setting up your account.")

    with st.form(f"{key_prefix}verify_form"):
        code = st.text_input("Verification code", max_chars=6, key=f"{key_prefix}verify_code")
        submitted = st.form_submit_button("Verify", type="primary", width="stretch")
    if submitted:
        if not code:
            st.error("Enter the 6-digit code from your email.")
        else:
            try:
                user = verify_email(email, code)
                # Here, not at the signup form: an unverified account cannot log
                # in, so counting the form submit as a completed signup would
                # report conversions that never became users.
                _track_funnel(Event.SIGNUP_COMPLETED, user_id=user.get("id"))
                st.session_state["user"] = user
                # Auto-remember right after verification, no checkbox shown
                # here -- the device that just typed in the emailed code is,
                # by construction, the account owner's own device, so
                # defaulting to "remember this device" is the helpful
                # choice rather than logging them out again moments later.
                token = issue_remember_token(user["id"])
                cookies[_REMEMBER_COOKIE_NAME] = token
                cookies.save()
                st.session_state["_remember_token"] = token
                st.session_state.pop("pending_verification_email", None)
                st.session_state["_account_setup_route_attempted"] = True
                st.switch_page("pages/47_Account_Setup.py")
            except AuthError as e:
                st.error(str(e))

    col1, col2 = st.columns(2)
    with col1:
        if st.button("Resend code", width="stretch", key=f"{key_prefix}resend_code"):
            try:
                resend_verification_code(email)
                st.success("A new code is on its way.")
            except (AuthError, EmailSendError) as e:
                st.error(str(e))
    with col2:
        if st.button("Use a different email", width="stretch", key=f"{key_prefix}diff_email"):
            st.session_state.pop("pending_verification_email", None)
            st.rerun()


def _render_password_reset_request(key_prefix: str = "") -> None:
    """Step 1 of password reset — collect the email address and send the code."""
    st.info("Enter the email address for your account and we'll send a 6-digit reset code.")
    with st.form(f"{key_prefix}reset_request_form"):
        email = st.text_input("Email", key=f"{key_prefix}reset_email")
        submitted = st.form_submit_button("Send reset code", type="primary", width="stretch")
    if submitted:
        if not email:
            st.error("Enter your email address.")
        else:
            try:
                request_password_reset(email)
            except Exception:
                pass  # silent — never reveal whether the email is registered
            # Always show the same message to prevent email enumeration.
            st.session_state["_reset_email"] = email.strip().lower()
            st.session_state["_reset_step"] = "confirm"
            st.rerun()
    if st.button("← Back to login", key=f"{key_prefix}reset_back", width="stretch"):
        st.session_state.pop("_reset_step", None)
        st.session_state.pop("_reset_email", None)
        st.rerun()


def _render_password_reset_confirm(key_prefix: str = "") -> None:
    """Step 2 of password reset — enter the code and new password."""
    email = st.session_state.get("_reset_email", "")
    st.info(
        f"If **{email}** is registered, a 6-digit code is on its way. "
        "Enter it below with your new password."
    )
    with st.form(f"{key_prefix}reset_confirm_form"):
        code = st.text_input("Reset code", max_chars=6, key=f"{key_prefix}reset_code")
        new_pw = st.text_input("New password (min 8 characters)", type="password", key=f"{key_prefix}reset_new_pw")
        new_pw2 = st.text_input("Confirm new password", type="password", key=f"{key_prefix}reset_new_pw2")
        submitted = st.form_submit_button("Reset password", type="primary", width="stretch")
    if submitted:
        if not code or not new_pw:
            st.error("Enter both the reset code and a new password.")
        elif new_pw != new_pw2:
            st.error("Passwords don't match.")
        else:
            try:
                reset_password(email, code, new_pw)
                st.success("Password updated. You can now log in with your new password.")
                st.session_state.pop("_reset_step", None)
                st.session_state.pop("_reset_email", None)
            except AuthError as e:
                st.error(str(e))
    if st.button("← Back", key=f"{key_prefix}reset_confirm_back", width="stretch"):
        st.session_state["_reset_step"] = "request"
        st.rerun()


# The sign-in panel renders in a BaseWeb PORTAL, outside .stApp. Every themed
# rule in the app is scoped to .stApp, so none of them reach it: the panel kept
# the dark skin's near-black background while its text picked up the LIGHT
# theme's ink. Measured on production with light as the default — "Log In" and
# "Create Account" rendered #2c3149 on #0b0d12, a contrast ratio of 1.5:1, and
# "Forgot password?" was no better. This is the first thing anyone touches when
# they try to make an account.
#
# So these selectors are deliberately NOT .stApp-scoped, and the colours are
# literals rather than --p-* tokens, which are declared on .stApp and therefore
# do not exist inside the portal either.
_AUTH_CSS = """<style>
html[data-ua-theme="light"] [data-testid="stPopoverBody"]{
  background:#ffffff!important;border:1px solid #dfe5ee!important;
  box-shadow:0 24px 50px -30px rgba(13,34,59,.35)!important;border-radius:14px!important;}
/* The panel's own inner wrapper carries the background, not the panel. */
html[data-ua-theme="light"] [data-testid="stPopoverBody"] > div{background:#ffffff!important;}
/* Purple is the retired skin's accent; the active tab and the checkbox are the
   last two places it survived on this panel. */
[data-testid="stPopoverBody"] [data-baseweb="tab-highlight"]{background:#1f5fae!important;}
[data-testid="stPopoverBody"] [data-baseweb="checkbox"] span[aria-hidden="true"]{
  background-color:#1f5fae!important;border-color:#1f5fae!important;}
html[data-ua-theme="light"] [data-testid="stPopoverBody"] p,
html[data-ua-theme="light"] [data-testid="stPopoverBody"] label,
html[data-ua-theme="light"] [data-testid="stPopoverBody"] h1,
html[data-ua-theme="light"] [data-testid="stPopoverBody"] h2,
html[data-ua-theme="light"] [data-testid="stPopoverBody"] h3{color:#13213a!important;}
html[data-ua-theme="light"] [data-testid="stPopoverBody"] [data-testid="stCaptionContainer"],
html[data-ua-theme="light"] [data-testid="stPopoverBody"] [data-testid="stCaptionContainer"] p,
html[data-ua-theme="light"] [data-testid="stPopoverBody"] small{color:#5b6780!important;}
/* The dark did not stop at the panel. st.form keeps its own near-black
   background and each field sits in a BaseWeb wrapper with another one, so
   whitening only the panel and the <input> left a black slab between them
   with the new dark ink written on top of it. */
html[data-ua-theme="light"] [data-testid="stPopoverBody"] [data-testid="stForm"],
html[data-ua-theme="light"] [data-testid="stPopoverBody"] [data-testid="stTextInputRootElement"],
html[data-ua-theme="light"] [data-testid="stPopoverBody"] [data-baseweb="input"],
html[data-ua-theme="light"] [data-testid="stPopoverBody"] [data-baseweb="base-input"],
html[data-ua-theme="light"] [data-testid="stPopoverBody"] input{
  background:#ffffff!important;color:#13213a!important;}
html[data-ua-theme="light"] [data-testid="stPopoverBody"] [data-testid="stForm"],
html[data-ua-theme="light"] [data-testid="stPopoverBody"] [data-testid="stTextInputRootElement"]{
  border:1px solid #dfe5ee!important;border-radius:10px!important;}
html:not([data-ua-theme="light"]) [data-testid="stPopoverBody"] p,
html:not([data-ua-theme="light"]) [data-testid="stPopoverBody"] label{color:#e8edf5!important;}
/* The tab strip is the part that disappeared. Both themes, explicitly. */
[data-testid="stPopoverBody"] [data-testid="stTab"] p{font-weight:600!important;}
html[data-ua-theme="light"] [data-testid="stPopoverBody"] [data-testid="stTab"] p{color:#3a4760!important;}
html[data-ua-theme="light"] [data-testid="stPopoverBody"] [data-testid="stTab"][aria-selected="true"] p{
  color:#1f5fae!important;}
html:not([data-ua-theme="light"]) [data-testid="stPopoverBody"] [data-testid="stTab"] p{color:#bdc7d8!important;}
html:not([data-ua-theme="light"]) [data-testid="stPopoverBody"] [data-testid="stTab"][aria-selected="true"] p{
  color:#8cb8f2!important;}
/* Sign in and Create Account are the product's primary action here, so they
   wear the product's blue rather than the retired skin's purple. */
[data-testid="stPopoverBody"] button[data-testid="stBaseButton-primary"],
[data-testid="stPopoverBody"] button[data-testid="stBaseButton-primaryFormSubmit"]{
  background:#1f5fae!important;border:1px solid #1f5fae!important;box-shadow:none!important;}
[data-testid="stPopoverBody"] button[data-testid="stBaseButton-primary"] p,
[data-testid="stPopoverBody"] button[data-testid="stBaseButton-primaryFormSubmit"] p{
  color:#ffffff!important;}
html[data-ua-theme="light"] [data-testid="stPopoverBody"] button[data-testid="stBaseButton-secondary"]{
  background:#ffffff!important;border:1px solid #dfe5ee!important;}
html[data-ua-theme="light"] [data-testid="stPopoverBody"] button[data-testid="stBaseButton-secondary"] p{
  color:#13213a!important;}
</style>"""


def render_auth_forms(cookies: CookieManager, key_prefix: str = "", signup_first: bool = False) -> None:
    """
    Renders the Log In / Create Account tabs (or, mid-verification, the
    code-entry form) -- WITHOUT calling st.stop() or assuming it owns the
    whole page. Shared by require_login()'s full-page gate (Watchlist) and
    utils.header's top-right popover widget (every other page), so the
    actual form logic exists exactly once. `key_prefix` keeps widget keys
    unique between those two call sites in case both somehow render in the
    same script run.
    """
    from utils.css_files import css_link
    st.markdown(css_link(_AUTH_CSS), unsafe_allow_html=True)
    if "pending_verification_email" in st.session_state:
        _render_verification_form(cookies, key_prefix)
        return

    # Password reset flow — steps injected into session_state
    reset_step = st.session_state.get("_reset_step")
    if reset_step == "request":
        _render_password_reset_request(key_prefix)
        return
    if reset_step == "confirm":
        _render_password_reset_confirm(key_prefix)
        return

    # signup_first: where most visitors have no account yet (the Upgrade page's trial),
    # "Create Account" is the tab that opens.
    if signup_first:
        tab_signup, tab_login = st.tabs(["Create Account", "Log In"])
    else:
        tab_login, tab_signup = st.tabs(["Log In", "Create Account"])

    with tab_login:
        with st.form(f"{key_prefix}login_form"):
            email = st.text_input("Email", key=f"{key_prefix}login_email")
            password = st.text_input("Password", type="password", key=f"{key_prefix}login_password")
            remember_me = st.checkbox(
                "Remember me on this device", value=True, key=f"{key_prefix}login_remember_me",
            )
            submitted = st.form_submit_button("Log In", type="primary", width="stretch")
        if submitted:
            if not email or not password:
                st.error("Enter both your email and password.")
            else:
                # Per-IP login rate limit (supplements the DB per-account lockout).
                _lg_ok, _lg_retry = True, 0
                try:
                    from utils.ratelimit import guard as _rl_guard, client_ip as _rl_ip
                    _lg_ok, _lg_retry = _rl_guard("login_ip", actor=_rl_ip())
                except Exception:
                    _lg_ok, _lg_retry = True, 0
                if not _lg_ok:
                    st.error(
                        f"Too many login attempts from your network. Please wait "
                        f"~{max(1, _lg_retry // 60)} min and try again."
                    )
                else:
                    try:
                        user = login(email, password)
                        _track_funnel(Event.LOGIN, user_id=user.get("id"))
                        st.session_state["user"] = user
                        if remember_me:
                            token = issue_remember_token(user["id"])
                            cookies[_REMEMBER_COOKIE_NAME] = token
                            cookies.save()
                            st.session_state["_remember_token"] = token
                        st.rerun()
                    except EmailNotVerifiedError:
                        st.session_state["pending_verification_email"] = email.strip().lower()
                        st.rerun()
                    except AccountLockedError as e:
                        st.error(str(e))
                    except AuthError as e:
                        st.error(str(e))
        if st.button(
            "Forgot password?",
            key=f"{key_prefix}forgot_pw",
            width="stretch",
        ):
            st.session_state["_reset_step"] = "request"
            st.rerun()

    with tab_signup:
        with st.form(f"{key_prefix}signup_form"):
            email = st.text_input("Email", key=f"{key_prefix}signup_email")
            password = st.text_input("Password (min 8 characters)", type="password", key=f"{key_prefix}signup_password")
            password2 = st.text_input("Confirm password", type="password", key=f"{key_prefix}signup_password2")
            submitted = st.form_submit_button("Create Account", type="primary", width="stretch")
        if submitted:
            _su_ok, _su_retry = True, 0
            try:
                from utils.ratelimit import guard as _rl_guard, client_ip as _rl_ip
                _su_ok, _su_retry = _rl_guard("signup_ip", actor=_rl_ip())
            except Exception:
                _su_ok, _su_retry = True, 0
            if not _su_ok:
                st.error(
                    f"Too many sign-ups from your network. Please wait "
                    f"~{max(1, _su_retry // 60)} min and try again."
                )
            elif not email or not password:
                st.error("Enter both an email and a password.")
            elif password != password2:
                st.error("Passwords don't match.")
            else:
                try:
                    _ref = st.query_params.get("ref", "")
                    _track_funnel(Event.SIGNUP_STARTED,
                                  properties={"referred": bool(_ref)})
                    signup(email, password, ref_code=_ref)
                    # SIGNUP_STARTED fires before signup() because the account is
                    # what we are measuring the attempt at; SIGNUP_COMPLETED is
                    # deliberately NOT here -- the account is not usable until the
                    # emailed code is verified, and counting it here would report
                    # a conversion for someone who never returns.
                    st.session_state["pending_verification_email"] = email.strip().lower()
                    st.rerun()
                except EmailSendError as e:
                    # Account was created (signup() only raises this AFTER
                    # the insert succeeds), but the user can't verify yet --
                    # route them to the same screen so "Resend code" can
                    # retry once email sending is actually working. The
                    # warning is QUEUED (read by _render_verification_form
                    # on the next run), not shown directly here -- this
                    # st.rerun() would wipe out an st.error() called
                    # immediately before it, since a rerun restarts script
                    # execution from scratch.
                    st.session_state["pending_verification_email"] = email.strip().lower()
                    st.session_state["pending_verification_message"] = (
                        "Account created, but we couldn't email your verification code right now "
                        f"({e}). This usually means our sending domain is still being verified -- "
                        "try \"Resend code\" again in a little while, or let us know if it keeps failing."
                    )
                    st.rerun()
                except AuthError as e:
                    st.error(str(e))

    st.caption(
        "\"Remember me\" keeps you logged in on this device for 30 days. "
        "Uncheck it on a shared or public computer."
    )


def _render_gate_brand(prompt: str) -> None:
    """The gate's masthead. Its own function because the not-ready branch has
    to render it too -- see require_login()."""
    st.markdown(f"""
    <div style="text-align:center; margin-top:40px; margin-bottom:20px;">
        <div style="font-size:2.2rem;font-weight:700;color:var(--ua-ink);font-family:Inter,sans-serif;">
            UNSTRUCTURED <span style="background:linear-gradient(135deg,var(--ua-green),var(--ua-cyan));-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;">ALPHA</span>
        </div>
        <div style="font-size:0.9rem;color:var(--ua-ink-mut);font-family:Inter,sans-serif;">
            {escape(prompt)}
        </div>
    </div>
    """, unsafe_allow_html=True)


def require_login(prompt: str = "Sign in to continue") -> dict:
    """
    Returns the logged-in user identity ({"id", "email", "display_name"}) if already
    authenticated. Otherwise renders a full-page login/signup gate (or the
    email-verification step, if mid-signup) and calls st.stop() -- this
    function never returns None; it either returns a real, verified user
    or halts the script.

    `prompt` is the one line under the wordmark. It was hard-coded to "Sign in
    to use your watchlist" back when Watchlist was the only caller; Thesis
    Journal and Account Setup have since been added and both showed watchlist
    copy. Observed live on /thesis-journal.

    The not-ready branch renders the brand rather than stopping on a blank
    screen. That is not only cosmetic: CookieManager is a Streamlit component
    and reports readiness only once it has rendered, so a page that calls this
    before emitting anything -- Account Setup does, at module line 30 -- could
    stop with nothing flushed, leaving /welcome permanently blank for a
    signed-out visitor. Verified blank live on 2026-08-11; emitting markup
    first gives the component something to render with.
    """
    cookies = get_cookies()
    user = try_restore_session(cookies)
    if user:
        return user

    if not cookies.ready():
        _render_gate_brand(prompt)
        st.caption("Checking your session…")
        st.stop()

    _render_gate_brand(prompt)

    _, center, _ = st.columns([1, 2, 1])
    with center:
        render_auth_forms(cookies, key_prefix="gate_")

    st.stop()


def render_account_widget() -> None:
    """
    Persistent, non-blocking sign-in affordance for the top-right of the
    main content area (NOT a full-page gate) -- shows "Logged in as
    {email}" + Log Out for an authenticated visitor, or a compact "Sign
    In / Create Account" popover for an anonymous one. Called from
    utils.header.render_header() on every page, so it's available
    everywhere without any page needing to opt in individually.
    """
    cookies = get_cookies()
    user = try_restore_session(cookies)

    _, widget_col = st.columns([5, 1.4])
    with widget_col:
        if user:
            # Email is already shown in the header pill — just expose Log Out here
            with st.popover("⚙ Account", width="stretch"):
                if st.button("Log Out", key="topright_logout", width="stretch"):
                    logout()
                    st.rerun()
        else:
            with st.popover("Sign In", width="stretch"):
                render_auth_forms(cookies, key_prefix="widget_")


def logout() -> None:
    """
    Clear the current session's login, and revoke + clear any "remember
    me" cookie too -- so logging out actually ends the persistent session,
    not just the in-tab one. The DB-side revoke always runs regardless of
    cookie-component readiness (it's a plain DB call with no browser
    round-trip dependency); the browser-side cookie deletion is
    best-effort if the component isn't ready, since the token is already
    dead server-side either way. Caller is responsible for st.rerun().
    """
    token = st.session_state.pop("_remember_token", None)
    if token:
        revoke_remember_token(token)
        cookies = get_cookies()
        if cookies.ready():
            del cookies[_REMEMBER_COOKIE_NAME]
            cookies.save()
    st.session_state.pop("user", None)
