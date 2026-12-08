"""Stand-in chat models for the agent tests.

A scripted model returns the tool calls and sentences we list, in order, so we can check the agent
loop without a real API.
"""
import json

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult


# Pops the next scripted message on each call, and remembers what the agent sent, so a test can assert on the prompt.
class ScriptedChatModel(BaseChatModel):
    script: list
    seen: list = []

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _next(self, messages):
        self.seen.append(messages)
        return self.script.pop(0) if self.script else AIMessage(content="")

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return ChatResult(generations=[ChatGeneration(message=self._next(messages))])

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        message = self._next(messages)
        if message.tool_calls:
            yield ChatGenerationChunk(message=AIMessageChunk(content="", tool_call_chunks=[
                {"name": t["name"], "args": json.dumps(t["args"]), "id": t["id"], "index": i}
                for i, t in enumerate(message.tool_calls)]))
            return
        for word in message.content.split(" "):
            yield ChatGenerationChunk(message=AIMessageChunk(content=word + " "))


def call(name, args, call_id="c1"):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def say(text):
    return AIMessage(content=text)


def scripted(*messages):
    return ScriptedChatModel(script=list(messages), seen=[])
