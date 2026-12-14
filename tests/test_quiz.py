"""Quiz generation and grading, with a scripted model.

A question of the wrong shape is dropped. A source id is kept only when we sent that note. Grading
writes one row per question.
"""
import pytest

from data360 import quiz
from data360.quiz import Quiz, QuizQuestion


class FakeStructured:
    def __init__(self, result):
        self.result, self.calls = result, []

    def invoke(self, messages):
        self.calls.append(messages)
        return self.result


def _q(text, choices=("a", "b", "c", "d"), index=0, source=""):
    return QuizQuestion(question=text, choices=list(choices), answer_index=index, explanation="because", source_id=source)


def test_generate_quiz_keeps_valid_questions(monkeypatch):
    fake = FakeStructured(Quiz(questions=[_q("One?", source="N005"), _q("Bad", choices=("a", "b")),
                                          _q("Two?", index=3, source="N999"), _q("Three?"), _q("Four?")]))
    monkeypatch.setattr(quiz, "_quiz_model", lambda: fake)
    out = quiz.generate_quiz("vectors  in R", [{"chunk_id": "N005", "title": "Vectors", "text": "c() combines"}])
    assert out["topic"] == "vectors in R"
    assert [q["question"] for q in out["questions"]] == ["One?", "Two?", "Three?"]
    assert out["questions"][0]["source_id"] == "N005" and out["questions"][1]["source_id"] == ""
    system, user = fake.calls[0]
    assert system == ("system", quiz.QUIZ_SYSTEM) and "[N005] Vectors" in user[1]


def test_generate_quiz_rejects_empty(monkeypatch):
    monkeypatch.setattr(quiz, "_quiz_model", lambda: FakeStructured(Quiz(questions=[_q("x", index=7)])))
    with pytest.raises(ValueError):
        quiz.generate_quiz("t", [])


def test_attempt_rows_grade_answers():
    data = {"topic": "vectors", "questions": [
        {"question": "q1", "choices": ["a", "b", "c", "d"], "answer_index": 1, "explanation": "", "source_id": "N005"},
        {"question": "q2", "choices": ["a", "b", "c", "d"], "answer_index": 2, "explanation": "", "source_id": ""}]}
    rows = quiz.attempt_rows(data, [1, 0], "u1", "chat-1")
    assert [(r["given_answer"], r["correct_answer"], r["is_correct"]) for r in rows] == [("b", "b", True), ("a", "c", False)]
    assert rows[0]["source_ids"] == ["N005"] and rows[1]["source_ids"] == [] and rows[0]["conversation_id"] == "chat-1"
