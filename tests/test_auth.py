"""The account screen, with a fake Supabase client.

SQLite (the lab) has no sign-in. With Supabase configured, the app stays on the account screen until
someone signs in or starts a guest preview. Guest mode ends after the idle time.
"""
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest
from fake_supabase import FakeSupabase
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
GOOD_PASSWORD = "right-password"
SIGN_IN_TITLE = "Data360 R Tutor"


@pytest.fixture()
def fake_supabase(monkeypatch, tmp_path):
    db, created = FakeSupabase(rls=True), []

    def create_client(url, key):
        created.append((url, key))
        return db

    monkeypatch.setitem(sys.modules, "supabase", types.SimpleNamespace(create_client=create_client))
    monkeypatch.setenv("DATA360_DB", str(tmp_path / "auth.db"))
    monkeypatch.setenv("DATA360_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://example-project.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-test-key")
    monkeypatch.chdir(ROOT)
    return SimpleNamespace(log=db.log, created=created, db=db)


def _app():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run()
    return at


def _labels(at):
    return {b.label for b in at.button}


def _sign_in(at, password=GOOD_PASSWORD):
    at.text_input(key="_signin_email").set_value("ann@example.com")
    at.text_input(key="_signin_password").set_value(password)
    next(b for b in at.button if b.label == "Sign in").click().run()
    return at


def test_sqlite_backend_has_no_account_screen(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA360_DB", str(tmp_path / "plain.db"))
    monkeypatch.chdir(ROOT)
    at = _app()
    assert not at.exception
    assert not {"Sign in", "Sign out", "Try it as a guest"} & _labels(at)
    assert any(t.value == "Data360-Memory" for t in at.title)


def test_supabase_backend_locks_the_app(fake_supabase):
    at = _app()
    assert not at.exception
    assert [t.value for t in at.title] == [SIGN_IN_TITLE]
    assert {"Sign in", "Create account", "Try it as a guest"} <= _labels(at)
    assert fake_supabase.created == []


def test_sign_in_shows_email_and_keeps_one_client(fake_supabase):
    at = _sign_in(_app())
    assert not at.exception
    assert any("What shall we learn in R today?" in m.value for m in at.markdown)
    assert not any(t.value == "Data360-Memory" for t in at.title)
    assert any("ann@example.com" in c.value for c in at.sidebar.caption)
    assert "Sign out" in _labels(at)
    at.run()
    at.run()
    assert fake_supabase.created == [("https://example-project.supabase.co", "anon-test-key")]


def test_wrong_password_stays_locked(fake_supabase):
    at = _sign_in(_app(), password="wrong")
    assert not at.exception
    assert any("Invalid login credentials" in e.value for e in at.error)
    assert [t.value for t in at.title] == [SIGN_IN_TITLE]
    assert "Sign out" not in _labels(at)


def test_sign_up_asks_to_confirm_email(fake_supabase):
    at = _app()
    at.text_input(key="_signup_email").set_value("new@example.com")
    at.text_input(key="_signup_password").set_value("a-new-password")
    next(b for b in at.button if b.label == "Create account").click().run()
    assert not at.exception
    assert any("Check your email" in s.value for s in at.success)
    assert ("sign_up", "new@example.com") in fake_supabase.log
    assert [t.value for t in at.title] == [SIGN_IN_TITLE]


def test_sign_out_returns_to_account_screen(fake_supabase):
    at = _sign_in(_app())
    next(b for b in at.button if b.label == "Sign out").click().run()
    assert not at.exception
    assert ("sign_out", None) in fake_supabase.log
    assert [t.value for t in at.title] == [SIGN_IN_TITLE]
    assert "sb_user" not in at.session_state and "sb_client" not in at.session_state


def test_guest_opens_product_chat_not_the_lab(fake_supabase):
    at = _app()
    next(b for b in at.button if b.label == "Try it as a guest").click().run()
    assert not at.exception
    assert any("as a guest" in i.value for i in at.info)
    assert not any(t.value == "Data360-Memory" for t in at.title)
    assert not [s for s in at.sidebar.selectbox if s.label == "Provider"]
    assert not any(t.label == "Admin password" for t in at.text_input)
    assert fake_supabase.created == []
    next(b for b in at.button if b.label == "Create a free account").click().run()
    assert "guest_mode" not in at.session_state
    assert [t.value for t in at.title] == [SIGN_IN_TITLE]


def test_missing_config_shows_message_and_demo_still_works(fake_supabase, monkeypatch):
    monkeypatch.delenv("SUPABASE_ANON_KEY")
    at = _app()
    assert not at.exception
    assert any("not configured" in e.value for e in at.error)
    assert "Sign in" not in _labels(at)
    next(b for b in at.button if b.label == "Try it as a guest").click().run()
    assert any("as a guest" in i.value for i in at.info)


def test_auth_never_mentions_service_role():
    assert "service_role" not in (ROOT / "data360" / "auth.py").read_text().lower()


def test_backend_found_from_any_working_folder(monkeypatch, tmp_path):
    from data360 import auth, config

    secrets = tmp_path / "repo" / ".streamlit" / "secrets.toml"
    secrets.parent.mkdir(parents=True)
    secrets.write_text('DATA360_BACKEND = "supabase"\n[section]\nDATA360_BACKEND = "ignored"\n', encoding="utf-8")
    elsewhere = tmp_path / "somewhere_else"
    elsewhere.mkdir()
    monkeypatch.setattr(config, "SECRETS_FILE", secrets)
    monkeypatch.setattr(config, "_from_secrets", lambda name: "")
    monkeypatch.delenv("DATA360_SKIP_LOCAL_CONFIG")
    monkeypatch.delenv("DATA360_BACKEND", raising=False)
    monkeypatch.chdir(elsewhere)
    assert config.setting("DATA360_BACKEND") == "supabase" and auth.backend() == auth.SUPABASE
    monkeypatch.setenv("DATA360_BACKEND", "sqlite")
    assert auth.backend() == auth.SQLITE


def test_guest_mode_ends_after_idle_time():
    def page():
        import streamlit as st

        from data360.auth import in_guest_mode

        st.write(f"demo={in_guest_mode()}")

    import time

    at = AppTest.from_function(page)
    at.session_state["guest_mode"] = True
    at.session_state["_guest_seen"] = time.time() - 60
    at.run()
    assert at.markdown[0].value == "demo=True"
    at.session_state["_guest_seen"] = time.time() - 31 * 60
    at.run()
    assert at.markdown[0].value == "demo=False" and "guest_mode" not in at.session_state


def test_try_as_guest_starts_the_idle_clock(fake_supabase):
    at = _app()
    next(b for b in at.button if b.label == "Try it as a guest").click().run()
    assert at.session_state["guest_mode"] is True and "_guest_seen" in at.session_state
