"""The progress sums, without Streamlit.

We check topic tidying, the 70 percent weak-topic rule, the switch from quizzes to days, and that a
new learner gets no practise-next suggestions.
"""
from datetime import datetime, timedelta, timezone

from data360 import progress as prog
from data360.store import Memory

T0 = datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)


def attempt(topic, correct, minutes, chat="c1"):
    return {"topic": topic, "is_correct": correct, "conversation_id": chat,
            "created_at": (T0 + timedelta(minutes=minutes)).isoformat()}


def mem(mid, event_type, text, days=0, topic="", slot="", memory_type="episodic", status="active", valid_to=""):
    return Memory(memory_id=mid, learner_id="u1", session_id="s", created_at=(T0 + timedelta(days=days)).isoformat(),
                  memory_type=memory_type, text=text, event_type=event_type, topic=topic, slot=slot, status=status,
                  valid_to=valid_to)


def test_topic_tidying_rule():
    assert prog.normalise_topic("Data frames") == prog.normalise_topic("data  frame") == "data frame"
    assert prog.normalise_topic("  Factors! ") == "factor"
    assert [prog.normalise_topic(t) for t in ("class", "aes", "ggplot2", "lm")] == ["class", "aes", "ggplot2", "lm"]


def test_quiz_summary_sessions_and_accuracy():
    rows = [attempt("Data frames", True, 0), attempt("data frame", False, 0.1), attempt("Data frames", False, 0.2),
            attempt("ggplot2", True, 60), attempt("ggplot2", True, 60.1), attempt("ggplot2", True, 60.2)]
    assert prog.quiz_summary(rows) == {"answered": 6, "correct": 4, "percent": 67}
    sess = prog.sessions(rows)
    assert [(s["number"], s["topic"], s["correct"], s["answered"]) for s in sess] == [(1, "data frame", 1, 3),
                                                                                     (2, "ggplot2", 3, 3)]
    acc = prog.topic_accuracy(rows)
    assert [(t["topic"], t["percent"]) for t in acc] == [("data frame", 33), ("ggplot2", 100)]
    assert [t["topic"] for t in prog.weak_topics(acc)] == ["data frame"]


def test_weak_needs_three_answers_and_under_seventy():
    acc = prog.topic_accuracy([attempt("joins", False, 0), attempt("joins", False, 0.1),
                               attempt("factors", True, 5), attempt("factors", True, 5.1), attempt("factors", True, 5.2),
                               attempt("factors", False, 5.3)])
    assert prog.weak_topics(acc) == []


def test_trend_switches_from_sessions_to_days_after_ten():
    few = [attempt("vectors", True, i * 600) for i in range(10)]
    assert prog.trend(few)[0] == "session" and len(prog.trend(few)[1]) == 10
    many = [attempt("vectors", i % 2 == 0, i * 600) for i in range(11)]
    mode, days = prog.trend(many)
    assert mode == "day" and sum(d["answered"] for d in days) == 11


def test_studied_mistakes_profile_and_practise_next():
    records = [mem("t1", "topic_studied", "Learner studies joins.", 1, topic="dplyr joins"),
               mem("t2", "topic_studied", "Learner studies factors.", 2, topic="Factors"),
               mem("e1", "error_encountered", "could not find function %>%", 3, topic="dplyr"),
               mem("e2", "error_encountered", "could not find function %>% again", 4, topic="dplyr"),
               mem("e3", "error_encountered", "old error", 0, topic="lm", status="archived"),
               mem("p1", "preference_stated", "Learner is new to R.", 0, slot="background", memory_type="semantic"),
               mem("p2", "preference_stated", "Learner prefers short answers.", 0, slot="style", memory_type="semantic"),
               mem("p3", "preference_stated", "Learner uses Posit Cloud.", 0, slot="environment", memory_type="semantic")]
    rows = [attempt("Data frames", False, 0), attempt("Data frames", False, 0.1), attempt("Data frames", True, 0.2)]
    studied = prog.studied_topics(records, rows)
    assert [t["topic"] for t in studied] == ["factor", "dplyr join", "data frame"]
    groups = prog.mistakes(records)
    assert [(g["topic"], g["count"]) for g in groups] == [("dplyr", 2)]
    assert groups[0]["examples"][0] == "could not find function %>% again"
    card = prog.profile_card(records)
    assert card == {"level": "Learner is new to R.", "goal": "", "preferences": ["Learner prefers short answers."],
                    "setup": "Learner uses Posit Cloud."}
    picks = prog.practise_next(prog.topic_accuracy(rows), groups, studied)
    assert [p["label"] for p in picks] == ["Data frames", "dplyr", "Factors"]
    assert [(p["topic"], p["reason"]) for p in picks] == [("data frame", "1 of 3 correct"),
                                                          ("dplyr", "2 mistakes since Nov 04"),
                                                          ("factor", "Studied, not quizzed yet")]


def test_practise_next_is_empty_for_new_users():
    assert prog.practise_next([], [], []) == []
