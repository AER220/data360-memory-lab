"""The LangChain agent: tool calls, streaming, and the per-turn tool budget.

The model is scripted. Nothing here reaches OpenAI.
"""
from agent_fakes import call, say, scripted

from data360 import agent
from data360.agent import TOOL_RULES, AgentStream, tool_budget
from data360.prompting import TUTOR_SYSTEM, Prompt


def _stream(model, budget=3, question="What is <- ?"):
    return AgentStream(question, Prompt(TUTOR_SYSTEM, f"LEARNER QUESTION: {question}"), None, [], False,
                       "gpt-6-luna", budget, model=model, with_web=False)


def test_agent_calls_tool_and_streams_answer():
    model = scripted(call("search_course_notes", {"query": "assignment <-"}), say("Use <- to assign values [N004]."))
    s = _stream(model)
    pieces = list(s)
    assert len(pieces) > 1 and "".join(pieces).strip() == "Use <- to assign values [N004]."
    assert s.run.used == ["search_course_notes"] and any(r["chunk_id"] == "N004" for r in s.result.references)
    assert s.result.provider == "openai" and s.result.model == "gpt-6-luna" and not s.fell_back
    system = model.seen[0][0].content
    assert system.startswith(TUTOR_SYSTEM) and system.endswith(TOOL_RULES)


def test_answer_without_tools():
    s = _stream(scripted(say("A vector holds values of one type.")))
    assert "".join(s).strip() == "A vector holds values of one type." and s.run.log == []


def test_tool_calls_are_capped_by_budget():
    model = scripted(*[call("search_course_notes", {"query": f"topic {i}"}, f"c{i}") for i in range(6)], say("done"))
    s = _stream(model, budget=2)
    assert "".join(s).strip() == "done" and len(s.run.log) == 2


def test_budget_follows_remaining_messages():
    assert [tool_budget(n) for n in (0, 1, 2, 3, 4, 50)] == [0, 0, 1, 2, 3, 3]


def test_failure_before_text_falls_back_to_plain_answer(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    s = AgentStream("How do I filter rows in R?", Prompt(TUTOR_SYSTEM, "LEARNER QUESTION: How do I filter rows in R?"),
                    None, [], False, "gpt-6-luna", 3)
    text = "".join(s)
    assert s.fell_back and text and s.result.provider == "offline" and "OPENAI_API_KEY is not set" in s.result.warning


def test_tools_need_openai_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert not agent.tools_available("openai")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-agent-123456")
    assert agent.tools_available("openai") and not agent.tools_available("anthropic")
