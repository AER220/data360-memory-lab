"""Numbers behind the Progress page.

Topics are tidied so "filters" and "filter" count as one. A topic is weak only after three answers
and under 70 percent. Practise next prefers weak topics, then repeated mistakes, then topics
studied but not quizzed, and it stops at three.
"""
from __future__ import annotations

import re
from datetime import timedelta

from .timeutil import parse

WEAK_PERCENT = 70
WEAK_MIN_ANSWERS = 3
REPEATED_MISTAKES = 2
SESSION_GAP_SECONDS = 120
SESSION_POINTS_MAX = 10
TREND_DAYS = 30
PRACTISE_MAX = 3
IGNORED_TOPICS = {"", "general"}
PREFERENCE_SLOTS = ("style", "pace", "accessibility")


# Lower case, and a simple trailing plural is trimmed, so "filters" and "filter" land in the same bucket. A word ending in ss, such as "class", is left as it is.
def normalise_topic(topic: str | None) -> str:
    words = re.sub(r"[^\w\s+#.:-]", " ", (topic or "").lower()).split()
    if words and len(words[-1]) > 3 and words[-1].endswith("s") and not words[-1].endswith("ss"):
        words[-1] = words[-1][:-1]
    return " ".join(words)


def display_name(topic: str | None) -> str:
    return " ".join((topic or "").split())[:60]


def _relabel(entry: dict, raw: str | None, at) -> None:
    if raw and (entry.get("_label_at") is None or at >= entry["_label_at"]):
        entry["label"], entry["_label_at"] = display_name(raw), at


def _clean(entry: dict) -> dict:
    return {k: v for k, v in entry.items() if k != "_label_at"}


def _percent(correct: int, answered: int) -> int:
    return round(100 * correct / answered) if answered else 0


def quiz_summary(rows: list[dict]) -> dict:
    answered = len(rows)
    correct = sum(1 for r in rows if r.get("is_correct"))
    return {"answered": answered, "correct": correct, "percent": _percent(correct, answered)}


# A new quiz session starts when the chat changes, the topic changes, or two minutes pass with no answer.
def sessions(rows: list[dict]) -> list[dict]:
    out, last = [], None
    for r in sorted(rows, key=lambda r: parse(r["created_at"])):
        at, topic = parse(r["created_at"]), normalise_topic(r.get("topic"))
        if (last is None or r.get("conversation_id") != last["conversation_id"] or topic != last["topic"]
                or (at - last["end"]).total_seconds() > SESSION_GAP_SECONDS):
            last = {"start": at, "end": at, "topic": topic, "label": display_name(r.get("topic")),
                    "conversation_id": r.get("conversation_id"), "answered": 0, "correct": 0}
            out.append(last)
        last["end"] = at
        last["answered"] += 1
        last["correct"] += 1 if r.get("is_correct") else 0
    for i, s in enumerate(out, 1):
        s["number"], s["percent"] = i, _percent(s["correct"], s["answered"])
    return out


# Up to ten quizzes are plotted one by one. After that we switch to days over the last month, or the chart becomes a comb.
def trend(rows: list[dict]) -> tuple[str, list[dict]]:
    sess = sessions(rows)
    if len(sess) <= SESSION_POINTS_MAX:
        return "session", sess
    cutoff = max(s["start"] for s in sess) - timedelta(days=TREND_DAYS)
    days: dict = {}
    for s in sess:
        if s["start"] >= cutoff:
            d = days.setdefault(s["start"].date(), {"answered": 0, "correct": 0})
            d["answered"] += s["answered"]
            d["correct"] += s["correct"]
    return "day", [{"day": day, "answered": v["answered"], "correct": v["correct"],
                    "percent": _percent(v["correct"], v["answered"])} for day, v in sorted(days.items())]


def topic_accuracy(rows: list[dict]) -> list[dict]:
    by: dict = {}
    for r in rows:
        topic = normalise_topic(r.get("topic"))
        if topic in IGNORED_TOPICS:
            continue
        t = by.setdefault(topic, {"topic": topic, "label": topic, "answered": 0, "correct": 0})
        _relabel(t, r.get("topic"), parse(r["created_at"]))
        t["answered"] += 1
        t["correct"] += 1 if r.get("is_correct") else 0
    out = [dict(_clean(t), percent=_percent(t["correct"], t["answered"])) for t in by.values()]
    return sorted(out, key=lambda t: (t["percent"], -t["answered"], t["topic"]))


def weak_topics(accuracy: list[dict]) -> list[dict]:
    return [t for t in accuracy if t["answered"] >= WEAK_MIN_ANSWERS and t["percent"] < WEAK_PERCENT]


def studied_topics(memories: list, rows: list[dict]) -> list[dict]:
    by: dict = {}
    for m in memories:
        if m.event_type == "topic_studied":
            topic = normalise_topic(m.topic)
            if topic not in IGNORED_TOPICS:
                t = by.setdefault(topic, {"topic": topic, "label": topic, "last": parse(m.created_at), "answered": 0})
                t["last"] = max(t["last"], parse(m.created_at))
                _relabel(t, m.topic, parse(m.created_at))
    for r in rows:
        topic = normalise_topic(r.get("topic"))
        if topic not in IGNORED_TOPICS:
            t = by.setdefault(topic, {"topic": topic, "label": topic, "last": parse(r["created_at"]), "answered": 0})
            t["last"] = max(t["last"], parse(r["created_at"]))
            _relabel(t, r.get("topic"), parse(r["created_at"]))
            t["answered"] += 1
    return sorted((_clean(t) for t in by.values()), key=lambda t: t["last"], reverse=True)


def mistakes(records: list) -> list[dict]:
    by: dict = {}
    for m in records:
        if m.event_type != "error_encountered" or m.status == "archived" or m.valid_to:
            continue
        topic = normalise_topic(m.topic) or "general"
        g = by.setdefault(topic, {"topic": topic, "label": topic, "count": 0, "first": parse(m.created_at),
                                  "last": parse(m.created_at), "examples": []})
        _relabel(g, m.topic, parse(m.created_at))
        g["count"] += 1
        g["first"] = min(g["first"], parse(m.created_at))
        g["last"] = max(g["last"], parse(m.created_at))
        g["examples"].append((parse(m.created_at), m.text))
    for g in by.values():
        g["examples"] = [text[:120] for _, text in sorted(g["examples"], reverse=True)[:3]]
    return sorted((_clean(g) for g in by.values()), key=lambda g: (g["count"], g["last"]), reverse=True)


def profile_card(memories: list) -> dict:
    latest: dict = {}
    for m in sorted(memories, key=lambda m: m.created_at):
        if m.memory_type == "semantic" and m.slot:
            latest[m.slot] = m.text
    return {"level": latest.get("background", ""), "goal": latest.get("goal", ""),
            "preferences": [latest[s] for s in PREFERENCE_SLOTS if latest.get(s)],
            "setup": latest.get("environment", "")}


# Weak topics first, then mistakes that happened more than once, then topics studied but never quizzed. Three suggestions is enough.
def practise_next(accuracy: list[dict], mistake_groups: list[dict], studied: list[dict]) -> list[dict]:
    out, seen = [], set()

    def add(entry: dict, reason: str) -> None:
        topic = entry["topic"]
        if topic not in seen and topic not in IGNORED_TOPICS and len(out) < PRACTISE_MAX:
            seen.add(topic)
            out.append({"topic": topic, "label": entry.get("label") or topic, "reason": reason})

    for t in weak_topics(accuracy):
        add(t, f"{t['correct']} of {t['answered']} correct")
    for g in sorted((g for g in mistake_groups if g["count"] >= REPEATED_MISTAKES), key=lambda g: g["last"],
                    reverse=True):
        add(g, f"{g['count']} mistakes since {g['first'].strftime('%b %d')}")
    for t in studied:
        if t["answered"] == 0:
            add(t, "Studied, not quizzed yet")
    return out
