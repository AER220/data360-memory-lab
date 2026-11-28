import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
GOOD_PASSWORD = "right-password"


class AuthApiError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


class FakeAuth:
    def __init__(self, log):
        self.log = log

    def sign_in_with_password(self, creds):
        self.log.append(("sign_in", creds["email"]))
        if creds["password"] != GOOD_PASSWORD:
            raise AuthApiError("Invalid login credentials")
        return SimpleNamespace(user=SimpleNamespace(id="user-1", email=creds["email"]),
                               session=SimpleNamespace(access_token="token-1"))

    def sign_up(self, creds):
        self.log.append(("sign_up", creds["email"]))
        return SimpleNamespace(user=SimpleNamespace(id="user-2", email=creds["email"]), session=None)

    def sign_out(self):
        self.log.append(("sign_out", None))


@pytest.fixture()
def fake_supabase(monkeypatch, tmp_path):
    log, created = [], []

    def create_client(url, key):
        created.append((url, key))
        return SimpleNamespace(auth=FakeAuth(log))

    monkeypatch.setitem(sys.modules, "supabase", types.SimpleNamespace(create_client=create_client))
    monkeypatch.setenv("DATA360_DB", str(tmp_path / "auth.db"))
    monkeypatch.setenv("DATA360_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://example-project.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-test-key")
    monkeypatch.chdir(ROOT)
    return SimpleNamespace(log=log, created=created)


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
    assert not {"Sign in", "Sign out", "Continue in demo mode"} & _labels(at)
    assert any(t.value == "Data360-Memory" for t in at.title)


def test_supabase_backend_locks_the_app(fake_supabase):
    at = _app()
    assert not at.exception
    assert [t.value for t in at.title] == ["Sign in to Data360"]
    assert {"Sign in", "Create account", "Continue in demo mode"} <= _labels(at)
    assert fake_supabase.created == []


def test_sign_in_shows_email_and_keeps_one_client(fake_supabase):
    at = _sign_in(_app())
    assert not at.exception
    assert any(t.value == "Data360-Memory" for t in at.title)
    assert any("ann@example.com" in t.value for t in at.sidebar.text)
    assert "Sign out" in _labels(at)
    at.run()
    at.run()
    assert fake_supabase.created == [("https://example-project.supabase.co", "anon-test-key")]


def test_wrong_password_stays_locked(fake_supabase):
    at = _sign_in(_app(), password="wrong")
    assert not at.exception
    assert any("Invalid login credentials" in e.value for e in at.error)
    assert [t.value for t in at.title] == ["Sign in to Data360"]
    assert "Sign out" not in _labels(at)


def test_sign_up_asks_to_confirm_email(fake_supabase):
    at = _app()
    at.text_input(key="_signup_email").set_value("new@example.com")
    at.text_input(key="_signup_password").set_value("a-new-password")
    next(b for b in at.button if b.label == "Create account").click().run()
    assert not at.exception
    assert any("Check your email" in s.value for s in at.success)
    assert ("sign_up", "new@example.com") in fake_supabase.log
    assert [t.value for t in at.title] == ["Sign in to Data360"]


def test_sign_out_returns_to_account_screen(fake_supabase):
    at = _sign_in(_app())
    next(b for b in at.button if b.label == "Sign out").click().run()
    assert not at.exception
    assert ("sign_out", None) in fake_supabase.log
    at.switch_page("app.py").run()
    assert [t.value for t in at.title] == ["Sign in to Data360"]
    assert "sb_user" not in at.session_state and "sb_client" not in at.session_state


def test_demo_mode_opens_app_without_sign_in(fake_supabase):
    at = _app()
    next(b for b in at.button if b.label == "Continue in demo mode").click().run()
    assert not at.exception
    assert any(t.value == "Data360-Memory" for t in at.title)
    assert any("Demo mode" in i.value for i in at.sidebar.info)
    assert fake_supabase.created == []
    next(b for b in at.button if b.label == "Leave demo mode").click().run()
    assert "demo_mode" not in at.session_state
    at.switch_page("app.py").run()
    assert [t.value for t in at.title] == ["Sign in to Data360"]


def test_missing_config_shows_message_and_demo_still_works(fake_supabase, monkeypatch):
    monkeypatch.delenv("SUPABASE_ANON_KEY")
    at = _app()
    assert not at.exception
    assert any("not configured" in e.value for e in at.error)
    assert "Sign in" not in _labels(at)
    next(b for b in at.button if b.label == "Continue in demo mode").click().run()
    assert any(t.value == "Data360-Memory" for t in at.title)


def test_auth_never_mentions_service_role():
    assert "service_role" not in (ROOT / "data360" / "auth.py").read_text().lower()
