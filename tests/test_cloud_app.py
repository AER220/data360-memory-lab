import sys
import types
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fake_supabase import FakeSupabase
from streamlit.testing.v1 import AppTest

from data360 import cloud
from data360.embeddings import OpenAIEmbedder, get_embedder

ROOT = Path(__file__).resolve().parents[1]
CHAT = "pages/2_Chat_and_Memory.py"


@pytest.fixture()
def db(monkeypatch, tmp_path):
    fake = FakeSupabase(rls=True)
    monkeypatch.setitem(sys.modules, "supabase", types.SimpleNamespace(create_client=lambda url, key: fake))
    monkeypatch.setattr(OpenAIEmbedder, "encode", lambda self, texts: get_embedder().encode(texts))
    monkeypatch.setenv("DATA360_DB", str(tmp_path / "cloud.db"))
    monkeypatch.setenv("DATA360_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://example-project.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-test-key")
    monkeypatch.chdir(ROOT)
    return fake


def _signed_in_chat():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run()
    at.text_input(key="_signin_email").set_value("ann@example.com")
    at.text_input(key="_signin_password").set_value("right-password")
    next(b for b in at.button if b.label == "Sign in").click().run()
    at.switch_page(CHAT).run()
    assert not at.exception
    return at


def _ask(at, text):
    at.chat_input[0].set_value(text).run()
    assert not at.exception
    return at


def _button(at, label):
    return next(b for b in at.button if b.label == label)


def test_signed_in_chat_saves_and_uses_history(db):
    at = _signed_in_chat()
    assert not [s for s in at.selectbox if s.label == "Learner"]
    assert any("ann@example.com" in t.value for t in at.text)
    _ask(at, "I prefer short answers")
    chats = db.tables["conversations"]
    assert len(chats) == 1 and chats[0]["title"] == "I prefer short answers" and chats[0]["user_id"] == "user-1"
    assert [m["role"] for m in db.tables["messages"]] == ["user", "assistant"]
    assert db.tables["usage"][0]["messages"] == 1
    _button(at, "Approve").click().run()
    mem = db.tables["memories"][0]
    assert mem["user_id"] == "user-1" and mem["synthetic"] is False and mem["session_id"] == chats[0]["id"]
    assert any(a["action"] == "write" for a in db.tables["memory_audit"])
    _ask(at, "How do I filter rows in R?")
    prompt = str(at.session_state["last"]["user-1"]["prompt"])
    assert "<<RECENT CONVERSATION" in prompt and 'LEARNER: "I prefer short answers"' in prompt
    assert "learner=me" in prompt and "user-1" not in prompt
    assert len(db.tables["messages"]) == 4 and db.tables["usage"][0]["messages"] == 2


def test_chat_list_new_open_rename_delete(db):
    at = _signed_in_chat()
    _ask(at, "What is a tibble in R?")
    chat_id = db.tables["conversations"][0]["id"]
    _button(at, "New chat").click().run()
    assert at.session_state["cloud_chat"] == {"id": None, "messages": []}
    _ask(at, "How do I read a CSV file?")
    assert len(db.tables["conversations"]) == 2
    _button(at, "What is a tibble in R?").click().run()
    assert at.session_state["cloud_chat"]["id"] == chat_id
    assert [m["content"] for m in at.session_state["cloud_chat"]["messages"]][0] == "What is a tibble in R?"
    at.text_input(key=f"rename_{chat_id}").set_value("Tibbles")
    _button(at, "Rename").click().run()
    assert next(c for c in db.tables["conversations"] if c["id"] == chat_id)["title"] == "Tibbles"
    _button(at, "Delete chat").click().run()
    _button(at, "Confirm delete chat").click().run()
    assert [c["id"] for c in db.tables["conversations"]] != [] and chat_id not in [c["id"] for c in db.tables["conversations"]]
    assert all(m["conversation_id"] != chat_id for m in db.tables["messages"])


def test_memory_toggle_is_saved_to_profile(db):
    at = _signed_in_chat()
    next(t for t in at.toggle if t.label == "Use long-term memory").set_value(False).run()
    assert db.tables["profiles"][0]["memory_enabled"] is False
    _ask(at, "I prefer short answers")
    assert not at.session_state["pending"].get("user-1")
    assert "MEMORY: off" in str(at.session_state["last"]["user-1"]["prompt"])


def test_daily_limit_blocks_with_friendly_message(db):
    at = _signed_in_chat()
    day = datetime.now(timezone.utc).date().isoformat()
    db.tables["usage"].append({"user_id": "user-1", "day": day, "messages": cloud.DAILY_LIMIT,
                               "input_tokens": 0, "output_tokens": 0})
    _ask(at, "How do I filter rows in R?")
    assert any("today's limit" in w.value for w in at.warning)
    assert db.tables["messages"] == [] and db.tables["conversations"] == []
    assert db.tables["usage"][0]["messages"] == cloud.DAILY_LIMIT


def test_delete_all_my_data_keeps_account(db):
    at = _signed_in_chat()
    _ask(at, "I prefer short answers")
    _button(at, "Approve").click().run()
    _button(at, "Delete all my data").click().run()
    _button(at, "Yes, delete all my data").click().run()
    assert not at.exception
    assert all(db.tables[t] == [] for t in ["conversations", "messages", "memories", "memory_audit"])
    assert len(db.tables["profiles"]) == 1 and len(db.tables["usage"]) == 1
    assert any("Signed in as" in t.value for t in at.sidebar.text)


def test_delete_my_account_signs_out(db):
    at = _signed_in_chat()
    _ask(at, "I prefer short answers")
    _button(at, "Delete my account").click().run()
    _button(at, "Yes, delete my account").click().run()
    assert not at.exception
    assert all(db.tables[t] == [] for t in db.tables)
    assert "sb_user" not in at.session_state and "sb_client" not in at.session_state
    at.switch_page("app.py").run()
    assert [t.value for t in at.title] == ["Sign in to Data360"]


def test_demo_mode_still_uses_sqlite_learner_picker(db):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run()
    _button(at, "Continue in demo mode").click().run()
    at.switch_page(CHAT).run()
    assert not at.exception
    assert [s for s in at.selectbox if s.label == "Learner"]
    _ask(at, "How do I filter rows in R?")
    assert db.tables["messages"] == [] and db.rpc_calls == []
