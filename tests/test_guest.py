"""The guest preview as a visitor sees it.

Messages are limited, nothing typed is saved, and Sam's sample memory is read-only. A quiz can be
graded on the page without writing an attempt.
"""
import sys
import types
from pathlib import Path

import pytest
from fake_supabase import FakeSupabase
from streamlit.testing.v1 import AppTest

from data360 import guest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def visitor(monkeypatch, tmp_path):
    db = FakeSupabase(rls=True)
    monkeypatch.setitem(sys.modules, "supabase", types.SimpleNamespace(create_client=lambda url, key: db))
    monkeypatch.setenv("DATA360_DB", str(tmp_path / "g.db"))
    monkeypatch.setenv("DATA360_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://example-project.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-test-key")
    monkeypatch.chdir(ROOT)
    counter = guest._counter()
    counter["count"] = 0
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run()
    next(b for b in at.button if b.label == "Try it as a guest").click().run()
    assert not at.exception, [e.value for e in at.exception]
    return types.SimpleNamespace(at=at, db=db)


def _ask(at, text):
    at.chat_input[0].set_value(text).run()
    assert not at.exception, [e.value for e in at.exception]


def test_guest_chat_is_the_product_ui_without_extras(visitor):
    at = visitor.at
    assert {"Explain a data frame", "Quiz me on dplyr", "Fix my R error", "Make a ggplot"} <= {b.label for b in at.button}
    box = at.chat_input[0].proto
    assert not box.accept_audio and not box.accept_file
    assert not any(t.label == "Admin password" for t in at.text_input)
    assert not [s for s in at.sidebar.selectbox if s.label == "Provider"]
    assert any("5 of 5 guest messages left" in c.value for c in at.sidebar.caption)


def test_guest_messages_are_limited_and_never_saved(visitor):
    at = visitor.at
    for i in range(guest.SESSION_LIMIT):
        _ask(at, f"What is a vector in R? ({i})")
    assert any("0 of 5 guest messages left" in c.value for c in at.sidebar.caption)
    _ask(at, "One more question about vectors in R")
    assert any("end of the guest preview" in w.value for w in at.warning)
    assert len(at.session_state["guest_chat"]) == 2 * guest.SESSION_LIMIT
    assert all(rows == [] for rows in visitor.db.tables.values()) and visitor.db.rpc_calls == []
    assert guest.used_today() == guest.SESSION_LIMIT


def test_app_wide_guest_limit(visitor):
    guest._counter()["count"] = guest.DAILY_LIMIT
    _ask(visitor.at, "What is a data frame in R?")
    assert any("busy today" in w.value for w in visitor.at.warning)
    assert visitor.at.session_state["guest_chat"] == []


def test_fix_my_r_error_prefills_the_box(visitor):
    at = visitor.at
    next(b for b in at.button if b.label == "Fix my R error").click().run()
    assert at.chat_input[0].value == "Fix my R error: " and at.session_state["guest_chat"] == []


def test_sample_memory_is_sam_and_read_only():
    from data360.turn import prepare_turn

    mm = guest.sample_manager()
    before = [(m.memory_id, m.access_count) for m in mm.store.list(guest.SAMPLE_LEARNER)]
    turn = prepare_turn(mm, guest.SAMPLE_LEARNER, "Why does %>% not work?", [], True, learner_label="Sam",
                        tutor=True, touch=False)
    assert any("short answers" in m.text for m in turn.ctx.preferences)
    assert "learner=Sam" in str(turn.prompt) and "guest-sam" not in str(turn.prompt)
    assert [(m.memory_id, m.access_count) for m in mm.store.list(guest.SAMPLE_LEARNER)] == before


def test_guest_quiz_is_graded_without_saving(visitor, monkeypatch):
    from agent_fakes import call, say, scripted

    from data360 import agent, quiz

    made = {"topic": "dplyr", "questions": [
        {"question": "Which verb keeps rows?", "choices": ["filter()", "select()", "mutate()", "arrange()"],
         "answer_index": 0, "explanation": "filter() keeps rows.", "source_id": ""}]}
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-guest-123456")
    monkeypatch.setattr(quiz, "generate_quiz", lambda topic, refs: made)
    monkeypatch.setattr(agent, "chat_model", lambda name: scripted(call("make_quiz", {"topic": "dplyr"}),
                                                                    say("Here is a quick quiz.")))
    at = visitor.at
    _ask(at, "Quiz me on dplyr")
    at.radio(key="quiz_guest-0_0").set_value("filter()")
    next(b for b in at.button if b.key == "check_guest-0").click().run()
    assert not at.exception and "1 of 1 correct" in " ".join(m.value for m in at.markdown)
    assert visitor.db.tables["quiz_attempts"] == [] and guest.used_today() == 2
