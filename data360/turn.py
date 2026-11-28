from __future__ import annotations

from dataclasses import dataclass, field

from . import knowledge
from .memory import Context, MemoryManager
from .prompting import Prompt, build_prompt


@dataclass
class Turn:
    ctx: Context | None
    refs: list = field(default_factory=list)
    prompt: Prompt | None = None
    memory_error: bool = False


def prepare_turn(mm: MemoryManager, learner: str, question: str, history: list[dict] | None, memory_on: bool,
                 use_refs: bool = True, learner_label: str | None = None, tutor: bool = False) -> Turn:
    memory_error = False
    try:
        ctx = mm.context(learner, question, touch=True) if memory_on else None
    except Exception:
        ctx, memory_error = None, True
    refs = knowledge.search(question) if use_refs else []
    prompt = build_prompt(question, ctx, refs, memory_on=memory_on, budget=mm.policy.k, history=history,
                          learner_label=learner_label, tutor=tutor)
    return Turn(ctx, refs, prompt, memory_error)
