import sys
import types
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fake_supabase import FakeSupabase
from streamlit.testing.v1 import AppTest

from data360 import cloud
from data360.embeddings import OpenAIEmbedder, get_embedder
from data360.product_ui import EXAMPLES, GREETING

ROOT = Path(__file__).resolve().parents[1]
CHAT, MEMORY, PROGRESS, SETTINGS = "product/chat.py", "product/memory.py", "product/progress.py", "product/settings.py"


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


def _signed_in(page=CHAT):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run()
    at.text_input(key="_signin_email").set_value("ann@example.com")
    at.text_input(key="_signin_password").set_value("right-password")
    next(b for b in at.button if b.label == "Sign in").click().run()
    if page != CHAT:
        at.switch_page(page).run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _ask(at, text):
    at.chat_input[0].set_value(text).run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _button(at, label):
    return next(b for b in at.button if b.label == label)


def _markdown(at):
    return " ".join(m.value for m in at.markdown)


def test_chat_is_a_clean_product_page(db):
    at = _signed_in()
    assert GREETING in _markdown(at)
    assert set(EXAMPLES) <= {b.label for b in at.button}
    assert not [s for s in at.selectbox if s.label == "Learner"]
    assert not [s for s in at.sidebar.selectbox if s.label == "Provider"]
    assert not [m for m in at.metric if m.label == "Memories in store"]
    assert not any("fictional" in c.value or "Embeddings" in c.value for c in at.caption)
    assert {"+ New chat", "Sign out"} <= {b.label for b in at.sidebar.button}


def test_example_card_sends_question_and_saves_chat(db):
    at = _signed_in()
    _button(at, EXAMPLES[0]).click().run()
    assert not at.exception
    chats = db.tables["conversations"]
    assert len(chats) == 1 and chats[0]["title"] == EXAMPLES[0][:40]
    user_msg, tutor_msg = db.tables["messages"]
    assert user_msg["content"] == EXAMPLES[0] and tutor_msg["role"] == "assistant"
    assert "**Sources**" not in tutor_msg["content"]
    sources = tutor_msg["metadata"]["sources"]
    assert sources and all(s["cited"] == (f"[{s['id']}]" in tutor_msg["content"]) for s in sources)
    assert db.tables["usage"][0]["messages"] == 1
    assert GREETING not in _markdown(at)
    labels = [e.label for e in at.expander]
    assert any(label.startswith("Sources · ") or label == "Notes checked" for label in labels)


def test_remember_this_card_and_history(db):
    at = _signed_in()
    _ask(at, "I prefer short answers")
    assert "Remember this?" in _markdown(at)
    _button(at, "Remember").click().run()
    mem = db.tables["memories"][0]
    assert mem["text"] == "I prefer short answers" and mem["user_id"] == "user-1" and mem["synthetic"] is False
    assert mem["session_id"] == db.tables["conversations"][0]["id"]
    _ask(at, "How do I filter rows in R?")
    prompt = str(at.session_state["last"]["user-1"]["prompt"])
    assert 'LEARNER: "I prefer short answers"' in prompt and "learner=me" in prompt and "user-1" not in prompt
    _button(at, "Not now").click().run()
    assert not at.session_state["pending"].get("user-1")


def test_remember_with_edit(db):
    at = _signed_in()
    _ask(at, "I prefer short answers")
    cid = at.session_state["pending"]["user-1"][0]["cid"]
    at.text_area(key=f"edit_text_{cid}").set_value("Keep answers short, please")
    _button(at, "Save memory").click().run()
    assert [m["text"] for m in db.tables["memories"]] == ["Keep answers short, please"]


def test_sidebar_groups_rename_delete_and_new_chat(db):
    at = _signed_in()
    _ask(at, "What is a tibble in R?")
    cid = db.tables["conversations"][0]["id"]
    assert "Today" in [c.value for c in at.sidebar.caption]
    at.text_input(key=f"rename_{cid}").set_value("Tibbles")
    _button(at, "Save name").click().run()
    assert db.tables["conversations"][0]["title"] == "Tibbles"
    _button(at, "+ New chat").click().run()
    assert at.session_state["cloud_chat"] == {"id": None, "messages": []}
    next(b for b in at.button if b.key == f"chat_{cid}").click().run()
    assert at.session_state["cloud_chat"]["id"] == cid
    next(b for b in at.button if b.key == f"delete_{cid}").click().run()
    next(b for b in at.button if b.key == f"confirm_{cid}").click().run()
    assert db.tables["conversations"] == [] and db.tables["messages"] == []
    assert at.session_state["cloud_chat"] == {"id": None, "messages": []}


def test_daily_limit_blocks_with_friendly_message(db):
    at = _signed_in()
    day = datetime.now(timezone.utc).date().isoformat()
    db.tables["usage"].append({"user_id": "user-1", "day": day, "messages": cloud.DAILY_LIMIT,
                               "input_tokens": 0, "output_tokens": 0})
    _ask(at, "How do I filter rows in R?")
    assert any("today's limit" in w.value for w in at.warning)
    assert db.tables["messages"] == [] and db.tables["usage"][0]["messages"] == cloud.DAILY_LIMIT


def test_my_memory_groups_edit_delete_and_developer_view(db):
    at = _signed_in()
    _ask(at, "I prefer short answers")
    _button(at, "Remember").click().run()
    at.switch_page(MEMORY).run()
    assert not at.exception
    assert "About you" in [h.value for h in at.subheader]
    mid = db.tables["memories"][0]["memory_id"]
    at.text_area(key=f"text_{mid}").set_value("I prefer very short answers")
    next(b for b in at.button if b.key == f"save_{mid}").click().run()
    current = [m for m in db.tables["memories"] if m["valid_to"] is None]
    assert [m["text"] for m in current] == ["I prefer very short answers"]
    new_id = current[0]["memory_id"]
    next(b for b in at.button if b.key == f"del_{new_id}").click().run()
    next(b for b in at.button if b.key == f"confirm_{new_id}").click().run()
    assert all(m["memory_id"] != new_id for m in db.tables["memories"])
    assert "Developer view" in [e.label for e in at.expander]
    assert any("LEARNER QUESTION" in c.value for c in at.code)


def test_progress_shows_three_numbers(db):
    at = _signed_in()
    _ask(at, "What is a vector in R?")
    at.switch_page(PROGRESS).run()
    assert not at.exception
    values = {m.label: m.value for m in at.metric}
    assert values["Chats"] == "1" and values["Messages today"] == f"1 of {cloud.DAILY_LIMIT}"
    assert any("coming soon" in i.value for i in at.info)


def test_settings_memory_toggle_and_delete_data(db):
    at = _signed_in(SETTINGS)
    next(t for t in at.toggle if t.label == "Remember things about me between chats").set_value(False).run()
    assert db.tables["profiles"][0]["memory_enabled"] is False
    assert next(t for t in at.toggle if t.label == "Read answers aloud").disabled
    db.tables["memories"].append({"user_id": "user-1", "memory_id": "m1", "memory_type": "semantic", "text": "x",
                                  "created_at": "2026-11-01T10:00:00+00:00", "importance": 5})
    _button(at, "Delete all my data").click().run()
    _button(at, "Yes, delete all my data").click().run()
    assert not at.exception
    assert db.tables["memories"] == [] and len(db.tables["profiles"]) == 1
    assert any("All your data was deleted" in s.value for s in at.success)


def test_settings_delete_account_signs_out(db):
    at = _signed_in(SETTINGS)
    _button(at, "Delete my account").click().run()
    _button(at, "Yes, delete my account").click().run()
    assert all(db.tables[t] == [] for t in db.tables)
    assert "sb_user" not in at.session_state
    assert [t.value for t in at.title] == ["🧠 Data360 R Tutor"]


def test_demo_mode_keeps_academic_pages_on_sqlite(db):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run()
    _button(at, "Try the demo").click().run()
    assert any(t.value == "Data360-Memory" for t in at.title)
    at.switch_page("pages/2_Chat_and_Memory.py").run()
    assert not at.exception
    assert [s for s in at.selectbox if s.label == "Learner"]
    _ask(at, "How do I filter rows in R?")
    assert db.tables["messages"] == [] and db.rpc_calls == []
