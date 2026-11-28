from __future__ import annotations

import json
import re

import streamlit as st

COOKIE_NAME = "d360_session"
MAX_AGE = 7 * 24 * 3600
TOKEN = re.compile(r"^[A-Za-z0-9._~-]{8,512}$")


def read_cookie() -> str:
    try:
        token = str(st.context.cookies.get(COOKIE_NAME) or "")
    except Exception:
        return ""
    return token if TOKEN.match(token) else ""


def schedule_write(token: str) -> None:
    if token and TOKEN.match(token):
        st.session_state["_cookie_op"] = ("set", token)


def schedule_clear() -> None:
    st.session_state["_cookie_op"] = ("clear", "")


def cookie_script(op: str, token: str = "") -> str:
    if op == "set" and TOKEN.match(token):
        cookie = f"{COOKIE_NAME}={token}; Max-Age={MAX_AGE}; Path=/; Secure; SameSite=Strict"
    else:
        cookie = f"{COOKIE_NAME}=; Max-Age=0; Path=/; Secure; SameSite=Strict"
    return f"<script>document.cookie = {json.dumps(cookie)};</script>"


def _emit(html: str) -> None:
    import streamlit.components.v1 as components

    components.html(html, height=0)


def flush() -> None:
    op = st.session_state.pop("_cookie_op", None)
    if op:
        _emit(cookie_script(*op))
