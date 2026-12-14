"""The guest preview.

We show memory with a made-up learner, Sam, and we never write what the visitor types. Two limits
apply: five messages in this browser, and one hundred guest messages a day for the whole app.
"""
from __future__ import annotations

import threading
from datetime import date, datetime, timedelta, timezone

import streamlit as st

from .embeddings import get_embedder
from .memory import MemoryManager
from .store import MemoryStore

SESSION_LIMIT = 5
DAILY_LIMIT = 100
TOOL_BUDGET = 2
SAMPLE_LEARNER = "guest-sam"
SAMPLE_NAME = "Sam"
BANNER = ("You're trying Data360 R Tutor as a guest. The tutor remembers a sample learner, **Sam**, so you can see "
          "memory at work. Nothing you type is saved.")
SESSION_DONE = "That's the end of the guest preview. Create a free account to keep chatting and have the tutor remember you."
DAILY_DONE = "The guest preview is busy today. Create a free account to keep chatting."


# A made-up learner, Sam, with a level, a style preference and a repeated dplyr mistake. Every guest sees the same story.
def _sample_events() -> list[dict]:
    start = datetime.now(timezone.utc) - timedelta(days=12)

    def at(days):
        return (start + timedelta(days=days)).isoformat()

    return [
        {"event_id": "sam_level", "learner_id": SAMPLE_LEARNER, "session_id": "sample", "timestamp": at(0),
         "memory_type": "semantic", "event_type": "preference_stated", "topic": "background", "slot": "background",
         "importance": 7, "text": "Learner is new to R.", "synthetic": True},
        {"event_id": "sam_style", "learner_id": SAMPLE_LEARNER, "session_id": "sample", "timestamp": at(0),
         "memory_type": "semantic", "event_type": "preference_stated", "topic": "style", "slot": "style",
         "importance": 8, "text": "Learner prefers short answers with a comment on every line of R code.",
         "synthetic": True},
        {"event_id": "sam_env", "learner_id": SAMPLE_LEARNER, "session_id": "sample", "timestamp": at(1),
         "memory_type": "semantic", "event_type": "preference_stated", "topic": "environment", "slot": "environment",
         "importance": 6, "text": "Learner uses Posit Cloud.", "synthetic": True},
        {"event_id": "sam_err1", "learner_id": SAMPLE_LEARNER, "session_id": "sample", "timestamp": at(3),
         "memory_type": "episodic", "event_type": "error_encountered", "topic": "dplyr", "importance": 6,
         "text": 'Learner got could not find function "%>%" because library(dplyr) was not loaded.',
         "synthetic": True},
        {"event_id": "sam_err2", "learner_id": SAMPLE_LEARNER, "session_id": "sample", "timestamp": at(9),
         "memory_type": "episodic", "event_type": "error_encountered", "topic": "dplyr", "importance": 7,
         "text": "Learner forgot library(dplyr) again in a new Posit Cloud project.", "synthetic": True},
    ]


@st.cache_resource(show_spinner=False)
def sample_manager() -> MemoryManager:
    mm = MemoryManager(MemoryStore(":memory:"), get_embedder())
    mm.load_events(_sample_events())
    return mm


# The daily guest cap is for the whole server, not one browser, so the counter lives on the process and the lock stops two requests adding at once.
@st.cache_resource(show_spinner=False)
def _counter() -> dict:
    return {"day": date.today(), "count": 0, "lock": threading.Lock()}


def used_today() -> int:
    c = _counter()
    with c["lock"]:
        if c["day"] != date.today():
            c["day"], c["count"] = date.today(), 0
        return c["count"]


def record(messages: int) -> None:
    c = _counter()
    with c["lock"]:
        if c["day"] != date.today():
            c["day"], c["count"] = date.today(), 0
        c["count"] += max(1, int(messages))
    st.session_state["guest_used"] = st.session_state.get("guest_used", 0) + 1


def session_left() -> int:
    return max(0, SESSION_LIMIT - st.session_state.get("guest_used", 0))


def daily_left() -> int:
    return max(0, DAILY_LIMIT - used_today())


def can_ask() -> tuple[bool, str]:
    if session_left() <= 0:
        return False, SESSION_DONE
    if daily_left() <= 0:
        return False, DAILY_DONE
    return True, ""


# Leave one guest message for the answer itself.
def tool_budget() -> int:
    return max(0, min(TOOL_BUDGET, daily_left() - 1))
