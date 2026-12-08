"""Shared setup for one tutor turn: load memory, search the notes, build the prompt.

Chat, the guest preview and the lab all call this, so a question is prepared the same way everywhere.
"""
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
                 use_refs: bool = True, learner_label: str | None = None, tutor: bool = False,
                 attachment: str = "", search_text: str = "", touch: bool = True) -> Turn:
    # If memory cannot be read we still answer, and the page says so. search_text lets an image reading join the note search. touch=False is for a preview that must not refresh recency.
    memory_error = False
    try:
        ctx = mm.context(learner, question, touch=touch) if memory_on else None
    except Exception:
        ctx, memory_error = None, True
    refs = knowledge.search(f"{question} {search_text}".strip()) if use_refs else []
    prompt = build_prompt(question, ctx, refs, memory_on=memory_on, budget=mm.policy.k, history=history,
                          learner_label=learner_label, tutor=tutor, attachment=attachment)
    return Turn(ctx, refs, prompt, memory_error)
