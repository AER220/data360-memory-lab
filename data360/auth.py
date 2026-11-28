from __future__ import annotations

import time

import streamlit as st

from . import cloud, session_cookie
from .config import setting
from .paths import logo

SQLITE, SUPABASE = "sqlite", "supabase"
CONFIRM_EMAIL = "Account created. Check your email to confirm it, then sign in."
GUEST_IDLE_SECONDS = 30 * 60
REFRESH_MARGIN_SECONDS = 60
KEEP_HELP = "Stay signed in on this browser for up to 7 days. Leave this unticked on shared or lab computers."


def backend() -> str:
    return SUPABASE if setting("DATA360_BACKEND").lower() == SUPABASE else SQLITE


def is_configured() -> bool:
    return bool(setting("SUPABASE_URL") and setting("SUPABASE_ANON_KEY"))


def _create_client():
    from supabase import create_client

    try:
        from supabase.lib.client_options import SyncClientOptions
    except ImportError:
        return create_client(setting("SUPABASE_URL"), setting("SUPABASE_ANON_KEY"))
    return create_client(setting("SUPABASE_URL"), setting("SUPABASE_ANON_KEY"),
                         options=SyncClientOptions(auto_refresh_token=False))


def get_client():
    ss = st.session_state
    if ss.get("sb_client") is None:
        ss["sb_client"] = _create_client()
    return ss["sb_client"]


def current_user() -> dict | None:
    return st.session_state.get("sb_user")


def start_guest() -> None:
    st.session_state["guest_mode"] = True
    st.session_state["_guest_seen"] = time.time()


def leave_guest() -> None:
    for key in ("guest_mode", "_guest_seen", "guest_chat", "guest_used"):
        st.session_state.pop(key, None)


def in_guest_mode() -> bool:
    ss = st.session_state
    if not ss.get("guest_mode"):
        return False
    now = time.time()
    if now - ss.get("_guest_seen", now) > GUEST_IDLE_SECONDS:
        leave_guest()
        return False
    ss["_guest_seen"] = now
    return True


def needs_sign_in() -> bool:
    return backend() == SUPABASE and not in_guest_mode() and current_user() is None


def _error(exc: Exception) -> str:
    message = getattr(exc, "message", "")
    if message and type(exc).__name__.startswith("Auth"):
        return str(message)
    return "Could not reach the sign-in service. Please try again."


def _remember(resp, keep: bool = False) -> bool:
    user, session = getattr(resp, "user", None), getattr(resp, "session", None)
    if user is None or session is None:
        return False
    ss = st.session_state
    ss["sb_user"] = {"id": str(user.id), "email": user.email}
    ss["_rt"] = getattr(session, "refresh_token", "") or ""
    ss["_keep"] = keep
    if keep:
        session_cookie.want_cookie(ss["_rt"])
    return True


def sign_in(email: str, password: str, keep: bool = False) -> str:
    if not email.strip() or not password:
        return "Enter your email and password."
    try:
        resp = get_client().auth.sign_in_with_password({"email": email.strip(), "password": password})
    except Exception as exc:
        return _error(exc)
    return "" if _remember(resp, keep) else "Sign-in failed. Please try again."


def sign_up(email: str, password: str, keep: bool = False) -> tuple[bool, str]:
    if not email.strip() or not password:
        return False, "Enter your email and a password."
    try:
        resp = get_client().auth.sign_up({"email": email.strip(), "password": password})
    except Exception as exc:
        return False, _error(exc)
    if _remember(resp, keep):
        return True, ""
    return True, CONFIRM_EMAIL


def restore_session() -> None:
    ss = st.session_state
    if ss.get("_restore_tried"):
        return
    ss["_restore_tried"] = True
    token = session_cookie.read_cookie()
    ss["_cookie_seen"] = bool(token)
    if backend() != SUPABASE or current_user() or in_guest_mode() or not is_configured() or not token:
        return
    try:
        resp = get_client().auth.refresh_session(token)
    except Exception:
        ss.pop("sb_client", None)
        session_cookie.want_no_cookie()
        return
    if not _remember(resp, keep=True):
        session_cookie.want_no_cookie()


def ensure_fresh() -> None:
    ss = st.session_state
    client = ss.get("sb_client")
    if not current_user() or client is None:
        return
    try:
        session = client.auth.get_session()
        expires_at = getattr(session, "expires_at", None)
        if session is not None and expires_at and expires_at - time.time() < REFRESH_MARGIN_SECONDS:
            session = client.auth.refresh_session().session
    except Exception:
        return
    token = getattr(session, "refresh_token", "") or ""
    if token and token != ss.get("_rt"):
        ss["_rt"] = token
        if ss.get("_keep"):
            session_cookie.want_cookie(token)


def reset_user_state() -> None:
    for key in ("sb_manager", "cloud_chat", "pending", "last", "session_ids", "memory_on", "_profile_loaded",
                "_confirm_privacy", "_confirm_chat_delete", "memory_jobs"):
        st.session_state.pop(key, None)


def sign_out() -> None:
    client = st.session_state.get("sb_client")
    try:
        if client is not None:
            client.auth.sign_out()
    except Exception:
        pass
    reset_user_state()
    for key in ("sb_client", "sb_user", "_rt", "_keep"):
        st.session_state.pop(key, None)
    session_cookie.want_no_cookie()


def account_page() -> None:
    from .paths import LOGO_FILE
    from .theme import inject_css

    st.set_page_config(page_title="Data360 R Tutor", page_icon=logo(), layout="centered")
    inject_css()
    with st.container(key="signin_head"):
        if LOGO_FILE.exists():
            left, mid, right = st.columns([3, 2, 3])
            mid.image(str(LOGO_FILE), width="stretch")
        st.title("Data360 R Tutor")
        st.markdown('<p class="d360-tagline">Your R tutor that remembers you.</p>', unsafe_allow_html=True)
    if not is_configured():
        st.error("Supabase is not configured. Add SUPABASE_URL and SUPABASE_ANON_KEY to the app's secrets.")
    else:
        with st.container(border=True, key="signin_card"):
            t_in, t_up = st.tabs(["Sign in", "Create account"])
            with t_in:
                email = st.text_input("Email", key="_signin_email")
                password = st.text_input("Password", type="password", key="_signin_password")
                keep = st.checkbox("Keep me signed in", value=False, key="_keep_signin", help=KEEP_HELP)
                if st.button("Sign in", type="primary", width="stretch"):
                    err = sign_in(email, password, keep)
                    if err:
                        st.error(err)
                    else:
                        st.rerun()
            with t_up:
                email = st.text_input("Email", key="_signup_email")
                password = st.text_input("Password", type="password", key="_signup_password")
                keep_new = st.checkbox("Keep me signed in", value=False, key="_keep_signup", help=KEEP_HELP)
                if st.button("Create account", type="primary", width="stretch"):
                    ok, msg = sign_up(email, password, keep_new)
                    if not ok:
                        st.error(msg)
                    elif msg:
                        st.success(msg)
                    else:
                        st.rerun()
    with st.container(key="guest_area"):
        st.caption("Just looking? Try the tutor with a sample learner. Nothing you type is saved.")
        if st.button("Try it as a guest", type="secondary"):
            start_guest()
            st.rerun()
        st.page_link("product/about.py", label="About & privacy", icon=":material/lock:")


def account_sidebar() -> None:
    if backend() != SUPABASE:
        return
    user = current_user()
    if user:
        st.sidebar.text(f"Signed in as {user['email']}")
        if st.sidebar.button("Sign out", width="stretch"):
            sign_out()
            st.rerun()
