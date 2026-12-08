"""Setup page, About and privacy, and a few production checks.

About is readable before sign-in. The developer view stays hidden unless the email is listed. We
also check the app code does not print, so a key cannot leak into the logs.
"""
import re
import sys
import tomllib
import types
from pathlib import Path

import pytest
from fake_supabase import FakeSupabase
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def supa(monkeypatch, tmp_path):
    db = FakeSupabase(rls=True)
    monkeypatch.setitem(sys.modules, "supabase", types.SimpleNamespace(create_client=lambda url, key: db))
    monkeypatch.setenv("DATA360_DB", str(tmp_path / "h.db"))
    monkeypatch.setenv("DATA360_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://example-project.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-test-key")
    monkeypatch.chdir(ROOT)
    return db


def _app():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run()
    return at


def test_setup_page_names_missing_settings_only(supa, monkeypatch):
    monkeypatch.delenv("SUPABASE_ANON_KEY")
    at = _app()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "`SUPABASE_ANON_KEY`" in text and "SUPABASE_URL" not in text
    assert "example-project" not in text and "Sign in" not in [b.label for b in at.button]
    next(b for b in at.button if b.label == "Try it as a guest").click().run()
    assert any("as a guest" in i.value for i in at.info)


def test_about_page_is_readable_before_signing_in(supa):
    at = _app()
    at.switch_page("product/about.py").run()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown)
    assert [t.value for t in at.title] == ["About & privacy"]
    for phrase in ("What we store", "What we never store", "Delete my account", "written by an AI model",
                   "Edouard Agbor, eagbor@syr.edu", "Keep me signed in"):
        assert phrase in text


def test_developer_view_hidden_unless_listed(supa, monkeypatch):
    monkeypatch.delenv("DATA360_DEVELOPER_EMAILS", raising=False)
    at = _app()
    at.text_input(key="_signin_email").set_value("ann@example.com")
    at.text_input(key="_signin_password").set_value("right-password")
    next(b for b in at.button if b.label == "Sign in").click().run()
    at.switch_page("product/memory.py").run()
    assert not at.exception and "Developer view" not in [e.label for e in at.expander]
    monkeypatch.setenv("DATA360_DEVELOPER_EMAILS", "ann@example.com")
    at.run()
    assert "Developer view" in [e.label for e in at.expander]


def test_production_settings():
    cfg = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text())
    assert cfg["client"]["showErrorDetails"] == "none" and cfg["server"]["maxUploadSize"] == 10
    assert cfg["client"]["toolbarMode"] == "minimal"


def test_no_print_in_app_code():
    cli_only = {"synthetic.py", "evaluate.py"}
    files = [ROOT / "app.py", *(ROOT / "product").glob("*.py"), *(ROOT / "pages").glob("*.py"),
             *[p for p in (ROOT / "data360").glob("*.py") if p.name not in cli_only]]
    offenders = [p.name for p in files if re.search(r"^\s*print\(", p.read_text(), re.M)]
    assert offenders == []


def test_requirements_pin_what_the_app_needs():
    reqs = (ROOT / "requirements.txt").read_text()
    for line in ("streamlit>=1.67", "supabase>=2.34.1,<3", "langchain>=1.5.0,<2", "langgraph>=1.2.21,<2"):
        assert line in reqs
