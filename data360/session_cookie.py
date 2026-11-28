from __future__ import annotations

import json
import re
import time

import streamlit as st

COOKIE_NAME = "d360_session"
MAX_AGE = 7 * 24 * 3600
TOKEN = re.compile(r"^[A-Za-z0-9._~-]{8,2048}$")


def read_cookie() -> str:
    try:
        token = str(st.context.cookies.get(COOKIE_NAME) or "")
    except Exception:
        return ""
    return token if TOKEN.match(token) else ""


def want_cookie(token: str) -> None:
    if token and TOKEN.match(token):
        st.session_state["_cookie_state"] = ("set", token)
        st.session_state["_cookie_updated_at"] = time.time()


def want_no_cookie() -> None:
    st.session_state["_cookie_state"] = ("clear", "")
    st.session_state["_cookie_updated_at"] = time.time()


def cookie_script(op: str, token: str = "") -> str:
    if op == "set" and TOKEN.match(token):
        cookie = f"{COOKIE_NAME}={token}; Max-Age={MAX_AGE}; Path=/; Secure; SameSite=Strict"
    else:
        cookie = f"{COOKIE_NAME}=; Max-Age=0; Path=/; Secure; SameSite=Strict"
    return f"<script>document.cookie = {json.dumps(cookie)};</script>"


def _emit(html: str) -> None:
    import streamlit.components.v1 as components

    components.html(html, height=0)


def sync() -> None:
    state = st.session_state.get("_cookie_state")
    if state:
        _emit(cookie_script(*state))


def diagnostics() -> dict:
    ss = st.session_state
    updated = ss.get("_cookie_updated_at")
    return {"cookie seen at page load": "yes" if ss.get("_cookie_seen") else "no",
            "keep me signed in": "on" if ss.get("_keep") else "off",
            "cookie wanted": {"set": "yes", "clear": "cleared"}.get((ss.get("_cookie_state") or ("",))[0], "no"),
            "last cookie update": time.strftime("%H:%M:%S", time.localtime(updated)) if updated else "never"}
