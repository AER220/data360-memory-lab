"""The Supabase memory store against the in-memory fake.

Ranking, superseded rows, and who owns a write should match the SQLite store. Logging in must not
re-embed every memory.
"""
import pytest
from fake_supabase import FakeSupabase

from data360 import datasets
from data360.embeddings import OpenAIEmbedder, get_embedder
from data360.memory import MemoryManager
from data360.prompting import SYSTEM, build_prompt
from data360.supabase_store import SupabaseStore
from data360.timeutil import iso, now


def _manager(uid="syn_L01"):
    fake = FakeSupabase()
    fake.uid = uid
    return fake, MemoryManager(SupabaseStore(fake, uid, signature=get_embedder().signature))


def test_match_memories_path_ranks_like_python_path():
    fake, mm = _manager()
    mm.load_events(datasets.canonical_events())
    probes = [p for p in datasets.canonical_probes() if p["learner_id"] == "syn_L01"]
    assert probes
    for p in probes:
        before = len(fake.rpc_calls)
        via_search = mm.retrieve("syn_L01", p["question"])
        assert fake.rpc_calls[before:] == ["match_memories"]
        via_python = mm.retrieve("syn_L01", p["question"], as_of=iso(now()))
        assert [r.memory.memory_id for r in via_search] == [r.memory.memory_id for r in via_python]
        for a, b in zip(via_search, via_python):
            assert a.score == pytest.approx(b.score, abs=1e-4)


def test_search_skips_superseded_and_archived():
    fake, mm = _manager("u1")
    for i, text in enumerate(["I use RStudio Desktop.", "I use Posit Cloud now."]):
        mm.write({"event_id": f"a{i + 1}", "learner_id": "u1", "session_id": "s", "timestamp": f"2026-10-0{i + 1}T10:00:00+00:00",
                  "memory_type": "semantic", "event_type": "preference_stated", "topic": "environment",
                  "importance": 6, "text": text})
    mm.write({"event_id": "a3", "learner_id": "u1", "session_id": "s", "timestamp": "2026-10-03T10:00:00+00:00",
              "memory_type": "episodic", "event_type": "error_encountered", "topic": "environment",
              "importance": 6, "text": "Posit Cloud project would not open."})
    mm.store.update("a3", status="archived")
    hits = mm.store.search("u1", get_embedder().encode(["Posit Cloud RStudio environment"])[0], min_sim=0.0)
    assert [m.memory_id for m, _ in hits] == ["a2"]


def test_writes_carry_owner_and_null_timestamps_and_audit():
    fake, mm = _manager("u1")
    status, mid = mm.write({"learner_id": "u1", "session_id": "chat-1", "timestamp": "2026-11-01T10:00:00+00:00",
                            "memory_type": "semantic", "event_type": "preference_stated", "topic": "style",
                            "importance": 7, "text": "I prefer short answers", "synthetic": False})
    assert status == "saved"
    row = fake.tables["memories"][0]
    assert row["user_id"] == "u1" and row["valid_to"] is None and row["last_accessed"] is None
    assert row["synthetic"] is False and len(row["embedding"]) > 0
    assert mm.store.get(mid).valid_to == "" and mm.store.get(mid).learner_id == "u1"
    assert [(a["learner_id"], a["action"], a["memory_id"]) for a in mm.store.audit("u1")] == [("u1", "write", mid)]
    assert mm.delete(mid) and mm.store.get(mid) is None
    assert [a["action"] for a in mm.store.audit("u1")] == ["write", "delete"]


def test_no_reembedding_at_login():
    class NoCalls:
        name, signature = "openai", OpenAIEmbedder.signature

        def encode(self, texts):
            raise AssertionError("must not call the embedding API at login")

    fake = FakeSupabase()
    fake.tables["memories"].append({"user_id": "u1", "memory_id": "m1", "memory_type": "semantic", "text": "x",
                                    "created_at": "2026-11-01T10:00:00+00:00", "importance": 5, "embedding": [1.0]})
    MemoryManager(SupabaseStore(fake, "u1"), NoCalls())


def test_prompt_history_block_and_learner_label():
    fake, mm = _manager("user-uuid-123")
    ctx = mm.context("user-uuid-123", "How do I filter rows?")
    plain = build_prompt("How do I filter rows?", ctx, [], learner_label="me")
    assert plain.system == SYSTEM and "RECENT CONVERSATION" not in plain.user
    assert "learner=me" in plain.user and "user-uuid-123" not in plain.user
    history = []
    for i in range(7):
        history += [{"role": "user", "content": f"question {i}"},
                    {"role": "assistant", "content": f"answer {i}\n\n---\n**Sources**\n- [N001] note: http://x"}]
    p = build_prompt("Next?", ctx, [], history=history, learner_label="me")
    assert p.system.startswith(SYSTEM) and "RECENT CONVERSATION" in p.system
    assert "question 0" not in p.user and "question 1" in p.user and "answer 6" in p.user
    assert "**Sources**" not in p.user.split("<<RECENT CONVERSATION")[1]
    assert p.user.index("<<END RECENT CONVERSATION>>") < p.user.index("LEARNER QUESTION: Next?")
