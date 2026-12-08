"""The tutor's tools, with search and the quiz model faked.

Course-note ids are kept for citation. The budget blocks a further call. Web search is absent
unless a key is set, and only http links are kept.
"""
from data360 import quiz, tutor_tools
from data360.tutor_tools import LIMIT_REPLY, ToolRun, build_tools


def _tools(run, with_web=False):
    return {t.name: t for t in build_tools(run, with_web=with_web)}


def test_search_course_notes_keeps_note_ids_and_logs():
    run = ToolRun(budget=3)
    out = _tools(run)["search_course_notes"].invoke({"query": "difference between <- and ="})
    assert "[N004]" in out and run.refs[0]["chunk_id"] == "N004"
    assert run.used == ["search_course_notes"] and run.log[0]["input"] == {"query": "difference between <- and ="}


def test_explain_r_error_finds_error_material():
    run = ToolRun(budget=3)
    out = _tools(run)["explain_r_error"].invoke({"error_message": 'Error: could not find function "%>%"'})
    assert run.refs and "[" in out and run.used == ["explain_r_error"]


def test_budget_blocks_extra_calls():
    run = ToolRun(budget=1)
    tools = _tools(run)
    tools["search_course_notes"].invoke({"query": "vectors"})
    assert tools["search_course_notes"].invoke({"query": "factors"}) == LIMIT_REPLY
    assert len(run.log) == 1


def test_make_quiz_records_one_quiz(monkeypatch):
    made = {"topic": "data frames", "questions": [{"question": "q", "choices": ["a", "b", "c", "d"],
                                                   "answer_index": 1, "explanation": "e", "source_id": ""}]}
    monkeypatch.setattr(quiz, "generate_quiz", lambda topic, refs: made)
    run = ToolRun(budget=3)
    tools = _tools(run)
    assert "Quiz ready" in tools["make_quiz"].invoke({"topic": "data frames"})
    assert "already" in tools["make_quiz"].invoke({"topic": "vectors"})
    assert run.quiz == made and len(run.log) == 1


def test_make_quiz_failure_is_reported_not_raised():
    run = ToolRun(budget=3)
    out = _tools(run)["make_quiz"].invoke({"topic": "data frames"})
    assert "Could not create a quiz" in out and run.quiz is None


def test_web_search_only_offered_with_key(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    assert "web_search" not in [t.name for t in build_tools(ToolRun(budget=3))]
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key")
    assert "web_search" in [t.name for t in build_tools(ToolRun(budget=3))]


def test_web_search_keeps_only_http_links(monkeypatch):
    monkeypatch.setattr(tutor_tools, "_tavily_search", lambda q: [
        {"title": "Posit blog", "url": "https://posit.co/blog/x", "content": "news"},
        {"title": "Bad", "url": "javascript:alert(1)", "content": "nope"}])
    run = ToolRun(budget=3)
    out = _tools(run, with_web=True)["web_search"].invoke({"query": "latest dplyr release"})
    assert run.web == [{"title": "Posit blog", "url": "https://posit.co/blog/x"}]
    assert "javascript" not in out and run.used == ["web_search"]
