"""Streaming replies, with both providers faked.

The offline template is yielded in small pieces. If a call fails before any text we fall back to
that template. If it fails halfway we keep the partial answer and attach a warning.
"""
import sys
import types
from types import SimpleNamespace

from data360.answer import ReplyStream, template_reply
from data360.prompting import Prompt

FAKE_OPENAI = "sk-test-openai-stream-123456"
FAKE_ANTHROPIC = "sk-ant-test-stream-654321"


def _keys(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_OPENAI)
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_ANTHROPIC)


def _fake_openai(pieces, fail_after=None, calls=None):
    def create(**kw):
        (calls if calls is not None else []).append(kw)
        assert kw.get("stream") is True

        def gen():
            for i, p in enumerate(pieces):
                if fail_after is not None and i == fail_after:
                    raise ConnectionError("connection dropped")
                yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=p))])
        return gen()

    class OpenAI:
        def __init__(self, **kw):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))
    return types.SimpleNamespace(OpenAI=OpenAI)


def _fake_anthropic(pieces, calls=None):
    class Stream:
        def __init__(self, kw):
            (calls if calls is not None else []).append(kw)
            self.text_stream = iter(pieces)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class Anthropic:
        def __init__(self, **kw):
            self.messages = SimpleNamespace(stream=lambda **kw: Stream(kw))
    return types.SimpleNamespace(Anthropic=Anthropic)


def _run(stream):
    return "".join(stream), stream.result


def test_offline_stream_matches_template():
    s = ReplyStream("How do I filter rows in R?", "prompt", None, [], False, provider_name="offline")
    text, result = _run(s)
    assert text == template_reply("How do I filter rows in R?", None, [], False)
    assert result.provider == "offline" and result.text == text and not result.warning


def test_openai_streams_pieces(monkeypatch):
    _keys(monkeypatch)
    calls = []
    monkeypatch.setitem(sys.modules, "openai", _fake_openai(["Use ", "dplyr::filter", "()."], calls=calls))
    s = ReplyStream("q", Prompt("rules", "question"), None, [], False, provider_name="openai", model="gpt-6-luna")
    pieces = list(s)
    assert pieces == ["Use ", "dplyr::filter", "()."]
    assert s.result.text == "Use dplyr::filter()." and s.result.provider == "openai" and s.result.model == "gpt-6-luna"
    assert calls[0]["messages"][0] == {"role": "system", "content": "rules"}


def test_anthropic_streams_pieces(monkeypatch):
    _keys(monkeypatch)
    calls = []
    monkeypatch.setitem(sys.modules, "anthropic", _fake_anthropic(["Hello ", "from Claude"], calls=calls))
    s = ReplyStream("q", Prompt("rules", "question"), None, [], False, provider_name="anthropic")
    text, result = _run(s)
    assert text == "Hello from Claude" and result.provider == "anthropic" and calls[0]["system"] == "rules"


def test_failure_before_any_text_falls_back_to_offline(monkeypatch):
    _keys(monkeypatch)
    monkeypatch.setitem(sys.modules, "openai", _fake_openai(["never"], fail_after=0))
    s = ReplyStream("How do I filter rows in R?", "prompt", None, [], False, provider_name="openai")
    text, result = _run(s)
    assert result.provider == "offline" and result.requested == "openai"
    assert "failed" in result.warning and "offline template" in result.warning
    assert text == template_reply("How do I filter rows in R?", None, [], False)
    assert FAKE_OPENAI not in result.warning


def test_failure_mid_stream_keeps_partial_text(monkeypatch):
    _keys(monkeypatch)
    monkeypatch.setitem(sys.modules, "openai", _fake_openai(["Part one. ", "Part two."], fail_after=1))
    s = ReplyStream("q", "prompt", None, [], False, provider_name="openai")
    text, result = _run(s)
    assert text == "Part one. " and result.text == "Part one." and result.provider == "openai"
    assert "stopped early" in result.warning and FAKE_OPENAI not in result.warning


def test_missing_key_falls_back(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    s = ReplyStream("q", "prompt", None, [], False, provider_name="openai")
    _, result = _run(s)
    assert result.provider == "offline" and "OPENAI_API_KEY is not set" in result.warning
