import sys
import tomllib
import types
from pathlib import Path

import pytest
from fake_supabase import FakeSupabase
from streamlit.testing.v1 import AppTest

from data360 import product_ui
from data360.avatar import avatar_png, initials

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def user(monkeypatch, tmp_path):
    db = FakeSupabase(rls=True)
    monkeypatch.setitem(sys.modules, "supabase", types.SimpleNamespace(create_client=lambda url, key: db))
    monkeypatch.setenv("DATA360_DB", str(tmp_path / "u.db"))
    monkeypatch.setenv("DATA360_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://example-project.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-test-key")
    monkeypatch.chdir(ROOT)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run()
    at.text_input(key="_signin_email").set_value("edouard.agbor@example.com")
    at.text_input(key="_signin_password").set_value("right-password")
    next(b for b in at.button if b.label == "Sign in").click().run()
    assert not at.exception, [e.value for e in at.exception]
    return types.SimpleNamespace(at=at, db=db)


def _markdown(at):
    return " ".join(m.value for m in at.markdown)


def test_name_in_settings_greets_the_user(user):
    at = user.at
    at.switch_page("product/settings.py").run()
    at.text_input(key="_settings_name").set_value("Edouard").run()
    assert user.db.tables["profiles"][0]["display_name"] == "Edouard"
    at.switch_page("product/chat.py").run()
    assert "Hi Edouard! What would you like to learn in R today?" in _markdown(at)


def test_starters_and_prefill(user):
    at = user.at
    assert set(product_ui.EXAMPLES) <= {b.label for b in at.button}
    next(b for b in at.button if b.label == "Fix my R error").click().run()
    assert at.chat_input[0].value == "Fix my R error: "


def test_user_avatar_is_an_initials_image(user):
    at = user.at
    at.chat_input[0].set_value("What is a vector in R?").run()
    users = [m for m in at.chat_message if m.name == "user"]
    assert users and all(m.avatar.startswith("/") and "media" in m.avatar for m in users)
    assert initials("", "edouard.agbor@example.com") == "EA" and initials("Sam") == "SA"
    assert avatar_png("EA")[:8] == b"\x89PNG\r\n\x1a\n"


def test_labels_are_small_chips(user):
    at = user.at
    at.chat_input[0].set_value("tell me about AI and R connection").run()
    tags = [m.value for m in at.markdown if "d360-tag" in m.value]
    assert tags and not any(product_ui.GENERAL_LABEL == c.value for c in at.caption)


def test_empty_notes_checked_is_hidden():
    def blank():
        from data360.product_ui import render_sources

        render_sources([{"id": "", "title": "", "url": "", "cited": False}], key="k")

    def one_note():
        from data360.product_ui import render_sources

        render_sources([{"id": "N004", "title": "Assigning", "url": "https://x.org", "cited": False}], key="k")

    at = AppTest.from_function(blank)
    at.run()
    assert not at.exception and not at.expander
    at2 = AppTest.from_function(one_note)
    at2.run()
    assert [e.label for e in at2.expander] == ["Notes checked"]


def test_theme_and_css():
    cfg = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text())
    assert cfg["theme"]["primaryColor"] == "#2563C0"
    assert 'input[type="file"]' in product_ui.CSS and "@media (max-width: 640px)" in product_ui.CSS


def test_sidebar_groups_today_yesterday_earlier():
    from datetime import datetime, timezone

    now = datetime(2026, 11, 28, 9, 0, tzinfo=timezone.utc)
    chats = [{"id": "t", "updated_at": "2026-11-28T08:00:00+00:00"},
             {"id": "y", "updated_at": "2026-11-27T08:00:00+00:00"},
             {"id": "e", "updated_at": "2026-11-20T08:00:00+00:00"}]
    assert [(g, [c["id"] for c in items]) for g, items in product_ui.group_chats(chats, now)] == [
        ("Today", ["t"]), ("Yesterday", ["y"]), ("Earlier", ["e"])]
