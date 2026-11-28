from __future__ import annotations

import streamlit as st

from . import cloud
from .config import setting

SQLITE, SUPABASE = "sqlite", "supabase"
CONFIRM_EMAIL = "Account created. Check your email to confirm it, then sign in."


def backend() -> str:
    return SUPABASE if setting("DATA360_BACKEND").lower() == SUPABASE else SQLITE


def is_configured() -> bool:
    return bool(setting("SUPABASE_URL") and setting("SUPABASE_ANON_KEY"))


def _create_client():
    from supabase import create_client

    return create_client(setting("SUPABASE_URL"), setting("SUPABASE_ANON_KEY"))


def get_client():
    ss = st.session_state
    if ss.get("sb_client") is None:
        ss["sb_client"] = _create_client()
    return ss["sb_client"]


def current_user() -> dict | None:
    return st.session_state.get("sb_user")


def in_demo_mode() -> bool:
    return bool(st.session_state.get("demo_mode"))


def needs_sign_in() -> bool:
    return backend() == SUPABASE and not in_demo_mode() and current_user() is None


def _error(exc: Exception) -> str:
    message = getattr(exc, "message", "")
    if message and type(exc).__name__.startswith("Auth"):
        return str(message)
    return "Could not reach the sign-in service. Please try again."


def _remember(resp) -> bool:
    user, session = getattr(resp, "user", None), getattr(resp, "session", None)
    if user is None or session is None:
        return False
    st.session_state["sb_user"] = {"id": str(user.id), "email": user.email}
    return True


def sign_in(email: str, password: str) -> str:
    if not email.strip() or not password:
        return "Enter your email and password."
    try:
        resp = get_client().auth.sign_in_with_password({"email": email.strip(), "password": password})
    except Exception as exc:
        return _error(exc)
    return "" if _remember(resp) else "Sign-in failed. Please try again."


def sign_up(email: str, password: str) -> tuple[bool, str]:
    if not email.strip() or not password:
        return False, "Enter your email and a password."
    try:
        resp = get_client().auth.sign_up({"email": email.strip(), "password": password})
    except Exception as exc:
        return False, _error(exc)
    if _remember(resp):
        return True, ""
    return True, CONFIRM_EMAIL


def reset_user_state() -> None:
    for key in ("sb_manager", "cloud_chat", "pending", "last", "session_ids", "memory_on", "_profile_loaded",
                "_confirm_privacy", "_confirm_chat_delete"):
        st.session_state.pop(key, None)


def sign_out() -> None:
    client = st.session_state.get("sb_client")
    try:
        if client is not None:
            client.auth.sign_out()
    except Exception:
        pass
    reset_user_state()
    for key in ("sb_client", "sb_user"):
        st.session_state.pop(key, None)


def _privacy_sidebar() -> None:
    ss = st.session_state
    with st.sidebar.expander("Privacy"):
        if ss.get("_privacy_msg"):
            st.success(ss.pop("_privacy_msg"))
        if st.button("Delete all my data", width="stretch"):
            ss["_confirm_privacy"] = "data"
        if st.button("Delete my account", width="stretch"):
            ss["_confirm_privacy"] = "account"
        confirm = ss.get("_confirm_privacy")
        if confirm == "data":
            st.warning("This deletes all your chats, messages, memories, memory log and quiz attempts. "
                       "Your account stays. This cannot be undone.")
            if st.button("Yes, delete all my data", type="primary", width="stretch"):
                try:
                    cloud.delete_my_data(get_client())
                except Exception:
                    st.error("Could not delete your data. Please try again.")
                else:
                    reset_user_state()
                    ss["_privacy_msg"] = "All your data was deleted."
                    st.rerun()
        elif confirm == "account":
            st.warning("This deletes your account and everything in it. This cannot be undone.")
            if st.button("Yes, delete my account", type="primary", width="stretch"):
                try:
                    cloud.delete_my_account(get_client())
                except Exception:
                    st.error("Could not delete your account. Please try again.")
                else:
                    sign_out()
                    st.rerun()
        if confirm and st.button("Cancel", width="stretch"):
            ss.pop("_confirm_privacy", None)
            st.rerun()


def account_page() -> None:
    st.title("Sign in to Data360")
    if not is_configured():
        st.error("Supabase is not configured. Add SUPABASE_URL and SUPABASE_ANON_KEY to the app's secrets.")
    else:
        t_in, t_up = st.tabs(["Sign in", "Create account"])
        with t_in:
            email = st.text_input("Email", key="_signin_email")
            password = st.text_input("Password", type="password", key="_signin_password")
            if st.button("Sign in", type="primary"):
                err = sign_in(email, password)
                if err:
                    st.error(err)
                else:
                    st.rerun()
        with t_up:
            email = st.text_input("Email", key="_signup_email")
            password = st.text_input("Password", type="password", key="_signup_password")
            if st.button("Create account"):
                ok, msg = sign_up(email, password)
                if not ok:
                    st.error(msg)
                elif msg:
                    st.success(msg)
                else:
                    st.rerun()
    st.divider()
    if st.button("Continue in demo mode"):
        st.session_state["demo_mode"] = True
        st.rerun()


def account_sidebar() -> None:
    if backend() != SUPABASE:
        return
    user = current_user()
    if user:
        st.sidebar.text(f"Signed in as {user['email']}")
        if st.sidebar.button("Sign out", width="stretch"):
            sign_out()
            st.rerun()
        _privacy_sidebar()
    elif in_demo_mode():
        st.sidebar.info("Demo mode: fictional learners on SQLite.")
        if st.sidebar.button("Leave demo mode", width="stretch"):
            st.session_state.pop("demo_mode", None)
            st.rerun()
