"""Keep me signed in, without a browser.

We capture the cookie script the page would send. A kept session survives a fresh run, a reused
refresh token is rejected, and the diagnostics never include the token.
"""
import re
import sys
import time
import types
from pathlib import Path

import pytest
from fake_supabase import FakeSupabase
from streamlit.testing.v1 import AppTest

from data360 import session_cookie
from data360.product_ui import GREETING

ROOT = Path(__file__).resolve().parents[1]
SIGN_IN_TITLE = "Data360 R Tutor"


# We replace the cookie reader and the script emitter, so the test never touches a browser.
@pytest.fixture()
def env(monkeypatch, tmp_path):
    db = FakeSupabase(rls=True)
    writes, cookie = [], {"value": ""}
    monkeypatch.setitem(sys.modules, "supabase", types.SimpleNamespace(create_client=lambda url, key: db))
    monkeypatch.setattr(session_cookie, "_emit", writes.append)
    monkeypatch.setattr(session_cookie, "read_cookie", lambda: cookie["value"])
    monkeypatch.setenv("DATA360_DB", str(tmp_path / "c.db"))
    monkeypatch.setenv("DATA360_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://example-project.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-test-key")
    monkeypatch.chdir(ROOT)
    return types.SimpleNamespace(db=db, writes=writes, cookie=cookie)


def _app():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run()
    return at


def _sign_in(at, keep):
    at.text_input(key="_signin_email").set_value("ann@example.com")
    at.text_input(key="_signin_password").set_value("right-password")
    if keep:
        at.checkbox(key="_keep_signin").check()
    next(b for b in at.button if b.label == "Sign in").click().run()
    return at


def _set_tokens(writes):
    return [w.split("d360_session=")[1].split(";")[0] for w in writes if "Max-Age=604800" in w]


def _greeting(at):
    return any(GREETING in m.value for m in at.markdown)


def test_keep_me_signed_in_is_unticked_and_writes_nothing(env):
    at = _app()
    assert at.checkbox(key="_keep_signin").value is False
    _sign_in(at, keep=False)
    assert _greeting(at) and _set_tokens(env.writes) == []


def test_kept_session_survives_a_refresh_and_rotates(env):
    _sign_in(_app(), keep=True)
    first = _set_tokens(env.writes)
    assert first == ["rt-user-1-0001"]
    assert "Secure; SameSite=Strict" in env.writes[0] and "Path=/" in env.writes[0]
    env.writes.clear()
    env.cookie["value"] = first[0]
    fresh = _app()
    assert _greeting(fresh) and fresh.session_state["sb_user"]["email"] == "ann@example.com"
    assert ("refresh", "rt-user-1-0001") in env.db.log and _set_tokens(env.writes) == ["rt-user-1-0002"]


def test_reused_token_is_rejected_and_cookie_cleared(env):
    _sign_in(_app(), keep=True)
    env.cookie["value"] = "rt-user-1-0001"
    _app()
    env.writes.clear()
    stale = _app()
    assert [t.value for t in stale.title] == [SIGN_IN_TITLE]
    assert env.writes and "Max-Age=0" in env.writes[-1]


def test_sign_out_revokes_and_clears_cookie(env):
    at = _sign_in(_app(), keep=True)
    env.writes.clear()
    next(b for b in at.button if b.label == "Sign out").click().run()
    assert ("sign_out", None) in env.db.log and "Max-Age=0" in env.writes[-1]
    assert env.db.auth.refresh_tokens == {}


def test_expiring_session_is_refreshed_and_cookie_updated(env):
    at = _sign_in(_app(), keep=True)
    env.writes.clear()
    env.db.auth.session.expires_at = time.time() + 10
    fresh_run = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    fresh_run.session_state["sb_user"] = at.session_state["sb_user"]
    fresh_run.session_state["sb_client"] = env.db
    fresh_run.session_state["_rt"] = at.session_state["_rt"]
    fresh_run.session_state["_keep"] = True
    fresh_run.run()
    assert ("refresh", "rt-user-1-0001") in env.db.log and _set_tokens(env.writes) == ["rt-user-1-0002"]


def test_cookie_script_only_writes_safe_tokens():
    ok = session_cookie.cookie_script("set", "rt-abc_123.XYZ")
    assert 'd360_session=rt-abc_123.XYZ; Max-Age=604800; Path=/; Secure; SameSite=Strict' in ok
    bad = session_cookie.cookie_script("set", 'x"; alert(1); //')
    assert "Max-Age=0" in bad and "alert" not in bad


def test_cookie_is_written_on_every_run_so_a_page_swap_cannot_lose_it(env):
    at = _sign_in(_app(), keep=True)
    before = len(env.writes)
    at.run()
    at.run()
    assert len(env.writes) >= before + 2 and set(_set_tokens(env.writes)) == {"rt-user-1-0001"}


def test_longer_supabase_style_tokens_are_accepted():
    long_token = "v1." + "Ab9_-" * 200
    assert session_cookie.TOKEN.match(long_token)
    assert f"d360_session={long_token};" in session_cookie.cookie_script("set", long_token)


def test_diagnostics_never_show_the_token():
    def page():
        import streamlit as st

        from data360.session_cookie import diagnostics

        st.write(str(diagnostics()))

    at = AppTest.from_function(page)
    at.session_state["_cookie_state"] = ("set", "rt-very-secret-token")
    at.session_state["_cookie_seen"] = True
    at.session_state["_keep"] = True
    at.run()
    shown = at.markdown[0].value
    assert "rt-very-secret-token" not in shown
    assert "'cookie seen at page load': 'yes'" in shown and "'cookie wanted': 'yes'" in shown


def _code_from(html):
    return re.search(r"code\W+([A-Za-z0-9_-]{20,})", html).group(1)


def test_server_mode_sends_only_a_one_time_code(env, monkeypatch):
    from data360 import cookie_routes

    monkeypatch.setenv("DATA360_SERVER_ROUTES", "1")
    at = _sign_in(_app(), keep=True)
    sets = [w for w in env.writes if "d360/session" in w]
    assert sets and all("rt-user-1-0001" not in w for w in sets)
    code = _code_from(sets[-1])
    assert cookie_routes.redeem(code) == "rt-user-1-0001"
    env.writes.clear()
    at.run()
    assert not [w for w in env.writes if "d360/session" in w or "d360_session=rt" in w]
    assert at.session_state["_cookie_server_at"]


def test_server_mode_falls_back_to_script_cookie(env, monkeypatch):
    monkeypatch.setenv("DATA360_SERVER_ROUTES", "1")
    at = _sign_in(_app(), keep=True)
    pending = dict(at.session_state["_cookie_code"])
    pending["issued"] -= 30
    at.session_state["_cookie_code"] = pending
    env.writes.clear()
    at.run()
    assert _set_tokens(env.writes) == ["rt-user-1-0001"] and at.session_state["_cookie_mode"] == "script"


def test_server_mode_sign_out_calls_the_route(env, monkeypatch):
    monkeypatch.setenv("DATA360_SERVER_ROUTES", "1")
    at = _sign_in(_app(), keep=True)
    env.writes.clear()
    next(b for b in at.button if b.label == "Sign out").click().run()
    assert any("d360/signout" in w for w in env.writes)
