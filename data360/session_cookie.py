"""Keep-me-signed-in cookie.

On the server we set an HttpOnly cookie through our routes. If that has not finished within ten
seconds we fall back to a script cookie, so a demo still keeps the session. We only accept tokens
that match a tight pattern.
"""
from __future__ import annotations

import json
import os
import re
import time

import streamlit as st

COOKIE_NAME = "d360_session"
MAX_AGE = 7 * 24 * 3600
TOKEN = re.compile(r"^[A-Za-z0-9._~-]{8,2048}$")
FALLBACK_AFTER_SECONDS = 10


# server.py sets this. Without it (a plain streamlit run) we fall back to a script cookie.
def server_mode() -> bool:
    return os.environ.get("DATA360_SERVER_ROUTES", "") == "1"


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


# Only tokens that match our pattern are written, so a bad value cannot become script on the page.
def cookie_script(op: str, token: str = "") -> str:
    if op == "set" and TOKEN.match(token):
        cookie = f"{COOKIE_NAME}={token}; Max-Age={MAX_AGE}; Path=/; Secure; SameSite=Strict"
    else:
        cookie = f"{COOKIE_NAME}=; Max-Age=0; Path=/; Secure; SameSite=Strict"
    return f"<script>document.cookie = {json.dumps(cookie)};</script>"


def server_set_script(code: str) -> str:
    body = json.dumps(json.dumps({"code": code}))
    return ("<script>fetch('d360/session', {method: 'POST', credentials: 'same-origin', "
            f"headers: {{'Content-Type': 'application/json'}}, body: {body}}});</script>")


def server_clear_script() -> str:
    clear = json.dumps(f"{COOKIE_NAME}=; Max-Age=0; Path=/; Secure; SameSite=Strict")
    return ("<script>fetch('d360/signout', {method: 'POST', credentials: 'same-origin'})"
            f".catch(() => {{}}); document.cookie = {clear};</script>")


def _emit(html: str) -> None:
    import streamlit.components.v1 as components

    components.html(html, height=0)


# We ask the route to set an HttpOnly cookie. If that has not happened within ten seconds, we write a script cookie so a demo still stays signed in.
def _sync_server(state: tuple[str, str]) -> None:
    from . import cookie_routes

    ss = st.session_state
    op, token = state
    if op != "set":
        _emit(server_clear_script())
        return
    pending = ss.get("_cookie_code")
    if not pending or pending["token"] != token:
        pending = {"token": token, "code": cookie_routes.issue_code(token), "issued": time.time()}
        ss["_cookie_code"] = pending
    done = cookie_routes.redeemed_at(pending["code"])
    if done:
        ss["_cookie_server_at"] = done
        return
    if time.time() - pending["issued"] > FALLBACK_AFTER_SECONDS:
        ss["_cookie_mode"] = "script"
        _emit(cookie_script("set", token))
        return
    _emit(server_set_script(pending["code"]))


def sync() -> None:
    ss = st.session_state
    state = ss.get("_cookie_state")
    if not state:
        return
    if server_mode() and ss.get("_cookie_mode") != "script":
        _sync_server(state)
    else:
        _emit(cookie_script(*state))


# Times and yes/no only. The token itself never appears here.
def diagnostics() -> dict:
    ss = st.session_state
    updated, server_at = ss.get("_cookie_updated_at"), ss.get("_cookie_server_at")

    def clock(t):
        return time.strftime("%H:%M:%S", time.localtime(t)) if t else "never"

    mode = "script" if not server_mode() or ss.get("_cookie_mode") == "script" else "server (HttpOnly)"
    return {"cookie seen at page load": "yes" if ss.get("_cookie_seen") else "no",
            "keep me signed in": "on" if ss.get("_keep") else "off",
            "cookie wanted": {"set": "yes", "clear": "cleared"}.get((ss.get("_cookie_state") or ("",))[0], "no"),
            "cookie mode": mode,
            "cookie set by server": clock(server_at) if server_at else "no",
            "last cookie update": clock(updated)}
