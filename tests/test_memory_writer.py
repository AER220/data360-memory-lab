"""The background memory writer, with the model faked.

We check the three-action cap, updates that supersede, the rules fallback, and that passwords,
grades and other sensitive text are never saved.
"""
import json

import pytest

from data360 import memory_writer as mw
from data360.memory import MemoryManager
from data360.store import MemoryStore

UID = "u1"


@pytest.fixture()
def mem(tmp_path):
    m = MemoryManager(MemoryStore(tmp_path / "w.db"))
    yield m
    m.store.close()


def _model(monkeypatch, actions):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-memory-writer-123456")
    sent = []

    def fake(system, user):
        sent.append((system, user))
        return json.dumps({"actions": actions}) if not isinstance(actions, str) else actions
    monkeypatch.setattr(mw, "_call_memory_model", fake)
    return sent


def test_parse_actions_validates_and_caps():
    raw = json.dumps({"actions": [
        {"op": "add", "category": "goal", "text": "Learner is preparing an IST 687 project."},
        {"op": "add", "category": "nonsense", "text": "x"},
        {"op": "update", "memory_id": "unknown", "text": "y"},
        {"op": "update", "memory_id": "m1", "text": "Learner now uses Posit Cloud."},
        {"op": "add", "category": "topic", "text": "Learner studies ggplot2 facets. " * 20},
        {"op": "add", "category": "mistake", "text": "Learner forgot library(dplyr)."},
    ]})
    out = mw.parse_actions(raw, {"m1"})
    assert [a["op"] for a in out] == ["add", "update", "add"]
    assert len(out[2]["text"]) <= mw.MAX_TEXT
    with pytest.raises(ValueError):
        mw.parse_actions("not json", set())
    with pytest.raises(ValueError):
        mw.parse_actions(json.dumps({"actions": "nope"}), set())


def test_model_adds_profile_preference_and_level(mem, monkeypatch):
    sent = _model(monkeypatch, [
        {"op": "add", "category": "preference", "slot": "style", "text": "Learner prefers short answers."},
        {"op": "add", "category": "level", "text": "Learner is new to R but knows Excel."},
        {"op": "add", "category": "preference", "slot": "accessibility", "text": "Learner uses a screen reader."}])
    result = mw.update_memory(mem, UID, "chat-1", "I prefer short answers, I'm new to R", "Sure.")
    assert result.source == "model" and len(result.saved) == 3
    ctx = mem.context(UID, "anything")
    assert {m.slot for m in ctx.preferences} == {"style", "accessibility"}
    assert [m.slot for m in ctx.facts] == ["background"]
    assert next(m for m in ctx.profile if m.slot == "accessibility").importance == 9
    system, user = sent[0]
    assert system == mw.MEMORY_SYSTEM and "- (none)" in user and 'LEARNER: "I prefer short answers' in user


def test_model_update_supersedes_and_duplicates_are_skipped(mem, monkeypatch):
    _model(monkeypatch, [{"op": "add", "category": "environment", "text": "Learner uses RStudio Desktop."}])
    first = mw.update_memory(mem, UID, "c", "I use RStudio", "ok").saved[0]
    _model(monkeypatch, [{"op": "update", "memory_id": first, "text": "Learner now uses Posit Cloud."},
                         {"op": "add", "category": "environment", "text": "Learner now uses Posit Cloud."}])
    result = mw.update_memory(mem, UID, "c", "I switched to Posit Cloud", "ok")
    assert len(result.saved) == 1
    assert mem.store.get(first).superseded_by == result.saved[0]
    assert [m.text for m in mem.current(UID)] == ["Learner now uses Posit Cloud."]


def test_sensitive_actions_are_never_saved(mem, monkeypatch):
    _model(monkeypatch, [{"op": "add", "category": "level", "text": "Learner's password is hunter2."},
                         {"op": "add", "category": "level", "text": "Learner has a GPA of 3.1."},
                         {"op": "add", "category": "level", "text": "Learner was diagnosed with ADHD."}])
    result = mw.update_memory(mem, UID, "c", "stuff", "ok")
    assert result.saved == [] and result.skipped_sensitive == 3 and mem.current(UID) == []


def test_bad_model_reply_falls_back_to_rules(mem, monkeypatch):
    _model(monkeypatch, "this is not json")
    result = mw.update_memory(mem, UID, "c", "I prefer comments on every line of R code.", "ok")
    assert result.source == "rules" and [m.text for m in mem.current(UID)] == ["I prefer comments on every line of R code."]


def test_no_key_uses_rules_but_skips_plain_questions(mem, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    result = mw.update_memory(mem, UID, "c", "How do I use dplyr filter on a data frame?", "ok")
    assert result.source == "rules" and result.saved == [] and mem.current(UID) == []


def test_rules_fallback_is_filtered_too(mem, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    result = mw.update_memory(mem, UID, "c", "I prefer short answers, my password is hunter2", "ok")
    assert result.saved == [] and result.skipped_sensitive == 1


def test_do_not_remember_request_saves_nothing(mem, monkeypatch):
    sent = _model(monkeypatch, [{"op": "add", "category": "goal", "text": "Learner wants a job."}])
    result = mw.update_memory(mem, UID, "c", "Don't remember this, but I want a data job", "ok")
    assert result.saved == [] and sent == []


def test_memory_prompt_lists_current_memories_and_cuts_answer(mem, monkeypatch):
    _model(monkeypatch, [{"op": "add", "category": "goal", "text": "Learner wants to learn Shiny."}])
    mid = mw.update_memory(mem, UID, "c", "I want to learn Shiny", "ok").saved[0]
    sent = _model(monkeypatch, [])
    mw.update_memory(mem, UID, "c", "next", "A" * 5000 + "\n\n---\n**Sources**\n- [N1] x")
    user = sent[0][1]
    assert f"- {mid} | semantic | Learner wants to learn Shiny." in user
    assert "**Sources**" not in user and len(user) < 1600


@pytest.mark.parametrize("text, blocked", [
    ("Learner's password is hunter2", True), ("Learner's key is sk-abc123def456ghi789", True),
    ("Learner got an A- in IST 687", True), ("Learner was diagnosed with ADHD", True),
    ("Learner works with friend Sarah", True), ("Learner's email is a.b@syr.edu", True),
    ("Learner's phone is +1 315 555 0199", True), ("Learner's NetID is abc123", True),
    ("Learner uses a screen reader", False), ("Learner needs colour-blind-friendly plots", False),
    ("Learner studies tokenization with tidytext", False), ("Learner's data frame has 150 rows", False),
    ("Learner keeps getting could not find function %>%", False), ("Learner uses RStudio on a Mac", False),
])
def test_sensitive_filter(text, blocked):
    assert mw.is_sensitive(text) is blocked
