"""Tools the tutor can call: course notes, an R error lookup, a quiz, and web search.

Web search is only offered when a Tavily key is set. Each call goes through ToolRun so we can cap
calls, keep a log for the developer view, and collect the notes and links the answer may cite.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from langchain_core.tools import tool

from . import knowledge, quiz
from .config import setting

MAX_TOOL_CALLS = 3
WEB_RESULTS = 3
LIMIT_REPLY = "Tool limit reached for this answer, so this tool is not available. Answer without it."


@dataclass
# One answer's worth of tool calls: how many are allowed, what they returned, and the notes, links and quiz they produced.
class ToolRun:
    budget: int
    log: list = field(default_factory=list)
    refs: list = field(default_factory=list)
    web: list = field(default_factory=list)
    quiz: dict | None = None

    def allow(self) -> bool:
        return len(self.log) < self.budget

    def record(self, name: str, args: dict, result: str, started: float) -> None:
        self.log.append({"tool": name, "input": args, "result": " ".join(result.split())[:200],
                         "ms": int((time.perf_counter() - started) * 1000)})

    def add_refs(self, refs: list[dict]) -> None:
        seen = {r.get("chunk_id") for r in self.refs}
        for r in refs:
            if r.get("chunk_id") not in seen:
                self.refs.append(r)
                seen.add(r.get("chunk_id"))

    @property
    def used(self) -> list[str]:
        return list(dict.fromkeys(entry["tool"] for entry in self.log))


def web_enabled() -> bool:
    return bool(setting("TAVILY_API_KEY"))


def _format_refs(refs: list[dict]) -> str:
    kinds = {"note": "course note", "stackoverflow": "Stack Overflow"}
    return "\n".join(f"- [{r.get('chunk_id')}] ({kinds.get(r.get('kind'), 'R doc')}) {r.get('title', '')}: "
                     f"{r.get('text', '')[:400]}" for r in refs)


def _tavily_search(query: str) -> list[dict]:
    from langchain_tavily import TavilySearch
    from langchain_tavily._utilities import TavilySearchAPIWrapper

    search = TavilySearch(max_results=WEB_RESULTS,
                          api_wrapper=TavilySearchAPIWrapper(tavily_api_key=setting("TAVILY_API_KEY")))
    return list(search.invoke({"query": query}).get("results", []))


# The tool descriptions below are what the model reads. Web search is added only when we have a key, or when a caller forces it on or off.
def build_tools(run: ToolRun, with_web: bool | None = None) -> list:
    @tool
    def search_course_notes(query: str) -> str:
        """Search the Data360 R course notes, R documentation excerpts and Stack Overflow threads. Use it when the
        REFERENCE block does not cover the question or a different search could help. Returns items with ids such
        as [N028] that you cite in square brackets."""
        if not run.allow():
            return LIMIT_REPLY
        started = time.perf_counter()
        refs = knowledge.search(query)
        run.add_refs(refs)
        result = _format_refs(refs) or "No matching course notes. Answer from general knowledge."
        run.record("search_course_notes", {"query": query}, result, started)
        return result

    @tool
    def explain_r_error(error_message: str, code: str = "") -> str:
        """Look up an R error or warning message in the course notes and real Stack Overflow threads about beginner
        errors. Use it when the learner pastes an R error. Returns matching items with ids to cite; then explain the
        cause in plain words and show the fix."""
        if not run.allow():
            return LIMIT_REPLY
        started = time.perf_counter()
        refs = knowledge.search(f"{error_message} {code}".strip(), k_so=2)
        run.add_refs(refs)
        result = _format_refs(refs) or "No matching notes for this error. Explain it from general R knowledge."
        run.record("explain_r_error", {"error_message": error_message[:200], "code": code[:200]}, result, started)
        return result

    @tool
    def make_quiz(topic: str) -> str:
        """Create a 3-question multiple-choice quiz on an R topic, based on the course notes. Use it when the learner
        asks to be quizzed or tested. The app shows the quiz as an interactive card, so after calling it introduce
        the quiz in one short sentence and do not repeat the questions or the answers."""
        if not run.allow():
            return LIMIT_REPLY
        if run.quiz is not None:
            return "A quiz was already created in this answer."
        started = time.perf_counter()
        try:
            run.quiz = quiz.generate_quiz(topic, knowledge.search_notes(topic))
            result = f"Quiz ready: {len(run.quiz['questions'])} questions on {run.quiz['topic']}. The app shows it."
        except Exception:
            result = "Could not create a quiz right now. Offer a few practice questions in text instead."
        run.record("make_quiz", {"topic": topic}, result, started)
        return result

    @tool
    def web_search(query: str) -> str:
        """Search the web. Use it only when the course notes and your general knowledge are not enough, for example
        recent package versions, news, or a specific outside page. Returns up to 3 results with titles and links;
        the app shows the links to the learner."""
        if not run.allow():
            return LIMIT_REPLY
        started = time.perf_counter()
        try:
            # Only http(s) links are shown. Anything else is dropped before it can reach the page.
            hits = [h for h in _tavily_search(query) if str(h.get("url", "")).startswith(("https://", "http://"))]
        except Exception:
            hits = []
        for h in hits[:WEB_RESULTS]:
            if h["url"] not in {w["url"] for w in run.web}:
                run.web.append({"title": str(h.get("title") or h["url"])[:120], "url": h["url"]})
        result = "\n".join(f"- {h.get('title', '')} ({h['url']}): {str(h.get('content', ''))[:300]}"
                           for h in hits[:WEB_RESULTS]) or "No web results. Answer from general knowledge."
        run.record("web_search", {"query": query}, result, started)
        return result

    tools = [search_course_notes, explain_r_error, make_quiz]
    if web_enabled() if with_web is None else with_web:
        tools.append(web_search)
    return tools
