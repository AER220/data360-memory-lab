"""Product layout details a learner would notice.

The greeting uses the saved name, starter cards prefill the box, avatars are initials, and the
developer view stays off the page unless the email is listed.
"""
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
    assert "Hi Edouard! What shall we learn in R today?" in _markdown(at)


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


def test_sidebar_is_chat_first_with_an_account_menu(user):
    at = user.at
    labels = [b.label for b in at.sidebar.button]
    assert labels[0] == "+ New chat" and "Sign out" in labels
    links = [str(e.proto) for e in at.get("page_link")]
    assert any("My memory" in l for l in links) and any("About & privacy" in l for l in links)
    assert not any('label: "Chat"' in l for l in links)


def test_starter_cards_have_icon_and_hint(user):
    at = user.at
    captions = [c.value for c in at.caption]
    for starter in product_ui.STARTERS:
        assert starter["hint"] in captions
    buttons = {b.label: b for b in at.button}
    assert buttons["Quiz me on dplyr"].proto.icon == ":material/quiz:"


def test_used_chip_for_everyone_but_tool_details_for_developers_only(user, monkeypatch):
    from agent_fakes import call, say, scripted

    from data360 import agent, memory_writer

    monkeypatch.delenv("DATA360_DEVELOPER_EMAILS", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-ui-123456")
    monkeypatch.setattr(memory_writer, "_call_memory_model", lambda system, user: '{"actions": []}')
    monkeypatch.setattr(agent, "chat_model", lambda name: scripted(call("search_course_notes", {"query": "x"}),
                                                                    say("Use <- [N004].")))
    at = user.at
    at.chat_input[0].set_value("What is the difference between <- and =?").run()
    assert "Used: course notes" in " ".join(m.value for m in at.markdown)
    at.switch_page("product/memory.py").run()
    assert "Developer view" not in [e.label for e in at.expander]
    assert not any("search_course_notes" in str(df.value.to_dict()) for df in at.dataframe)


def test_no_brain_emoji_in_the_product():
    files = [ROOT / "app.py", *(ROOT / "product").glob("*.py"),
             *[ROOT / "data360" / n for n in ("auth.py", "health.py", "product_ui.py", "navigation.py", "paths.py")]]
    assert [f.name for f in files if "🧠" in f.read_text()] == []
