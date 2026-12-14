"""The signed-in product, end to end, with a fake Supabase and a scripted model.

We walk chat, memory, progress, settings, the daily limit, quizzes and the tutor team the way a
learner would, and we check the academic lab stays hidden on the public app.
"""
import json
import re
import sys
import types
from concurrent.futures import Future
from datetime import datetime, timezone
from types import SimpleNamespace
from pathlib import Path

import pytest
from fake_supabase import FakeSupabase
from streamlit.testing.v1 import AppTest

from data360 import cloud, memory_writer
from data360.embeddings import OpenAIEmbedder, get_embedder
from data360.product_ui import EXAMPLES, GENERAL_LABEL, GREETING, NOT_CONFIGURED
from data360.prompting import TUTOR_SYSTEM

ROOT = Path(__file__).resolve().parents[1]
CHAT, MEMORY, PROGRESS, SETTINGS = "product/chat.py", "product/memory.py", "product/progress.py", "product/settings.py"


# Row checks on, and the memory writer runs immediately so the test can see what was saved.
@pytest.fixture()
def db(monkeypatch, tmp_path):
    fake = FakeSupabase(rls=True)
    monkeypatch.setitem(sys.modules, "supabase", types.SimpleNamespace(create_client=lambda url, key: fake))
    monkeypatch.setattr(OpenAIEmbedder, "encode", lambda self, texts: get_embedder().encode(texts))
    monkeypatch.setattr(memory_writer, "submit", _run_now)
    monkeypatch.setenv("DATA360_DB", str(tmp_path / "cloud.db"))
    monkeypatch.setenv("DATA360_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://example-project.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-test-key")
    monkeypatch.chdir(ROOT)
    return fake


# The page expects a Future. We run the job now and store the result, so there is no background thread in the test.
def _run_now(fn, *args):
    future = Future()
    future.set_result(fn(*args))
    return future


# The stand-in memory model adds a preference, or updates one if a memory is already listed. One action includes a password, so we can check it is not saved.
def _fake_openai(calls):
    def create(**kw):
        calls.append(kw)
        if kw.get("stream"):
            return iter([SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=p))])
                         for p in ["AI in R ", "uses packages like tidymodels."]])
        found = re.search(r"^- (\S+) \| semantic \|", kw["messages"][1]["content"], re.M)
        if found:
            actions = [{"op": "update", "memory_id": found.group(1), "text": "Learner prefers very short answers."}]
        else:
            actions = [{"op": "add", "category": "preference", "slot": "style", "text": "Learner prefers short answers."},
                       {"op": "add", "category": "level", "text": "Learner's password is hunter2."}]
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({"actions": actions})))])

    class OpenAI:
        def __init__(self, **kw):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))
    return types.SimpleNamespace(OpenAI=OpenAI)


def _memory_links(at):
    return [e for e in at.get("page_link") if "Memory updated" in str(e.proto)]


def _signed_in(page=CHAT):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run()
    at.text_input(key="_signin_email").set_value("ann@example.com")
    at.text_input(key="_signin_password").set_value("right-password")
    next(b for b in at.button if b.label == "Sign in").click().run()
    if page != CHAT:
        at.switch_page(page).run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _ask(at, text):
    at.chat_input[0].set_value(text).run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _button(at, label):
    return next(b for b in at.button if b.label == label)


def _markdown(at):
    return " ".join(m.value for m in at.markdown)


def test_chat_is_a_clean_product_page(db):
    at = _signed_in()
    assert GREETING in _markdown(at)
    assert set(EXAMPLES) <= {b.label for b in at.button}
    assert not [s for s in at.selectbox if s.label == "Learner"]
    assert not [s for s in at.sidebar.selectbox if s.label == "Provider"]
    assert not [m for m in at.metric if m.label == "Memories in store"]
    assert not any("fictional" in c.value or "Embeddings" in c.value for c in at.caption)
    assert {"+ New chat", "Sign out"} <= {b.label for b in at.sidebar.button}


def test_example_card_sends_question_and_saves_chat(db):
    at = _signed_in()
    _button(at, EXAMPLES[0]).click().run()
    assert not at.exception
    chats = db.tables["conversations"]
    assert len(chats) == 1 and chats[0]["title"] == EXAMPLES[0][:40]
    user_msg, tutor_msg = db.tables["messages"]
    assert user_msg["content"] == EXAMPLES[0] and tutor_msg["role"] == "assistant"
    assert "**Sources**" not in tutor_msg["content"]
    sources = tutor_msg["metadata"]["sources"]
    assert sources and all(s["cited"] == (f"[{s['id']}]" in tutor_msg["content"]) for s in sources)
    assert db.tables["usage"][0]["messages"] == 1
    assert GREETING not in _markdown(at)
    labels = [e.label for e in at.expander]
    assert any(label.startswith("Sources · ") or label == "Notes checked" for label in labels)


def test_background_memory_without_key_uses_rules_and_shows_note(db):
    at = _signed_in()
    assert NOT_CONFIGURED in [w.value for w in at.warning]
    _ask(at, "I prefer short answers")
    assert "Remember this?" not in _markdown(at)
    mem = db.tables["memories"][0]
    assert mem["text"] == "I prefer short answers" and mem["user_id"] == "user-1" and mem["synthetic"] is False
    assert mem["session_id"] == db.tables["conversations"][0]["id"]
    assert db.tables["messages"][1]["metadata"]["memory_updated"] is True
    assert _memory_links(at)
    _ask(at, "How do I filter rows in R?")
    prompt = at.session_state["last"]["user-1"]["prompt"]
    assert 'LEARNER: "I prefer short answers"' in str(prompt) and "learner=me" in str(prompt)
    assert "user-1" not in str(prompt) and prompt.system.startswith(TUTOR_SYSTEM)
    assert len(db.tables["memories"]) == 1


def test_background_memory_with_model_adds_updates_and_filters(db, monkeypatch):
    calls = []
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-openai-background-123456")
    monkeypatch.setitem(sys.modules, "openai", _fake_openai(calls))
    at = _signed_in()
    assert NOT_CONFIGURED not in [w.value for w in at.warning]
    _ask(at, "tell me about AI and R connection")
    assert "AI in R uses packages like tidymodels." in _markdown(at)
    assert GENERAL_LABEL in _markdown(at)
    assert [m["text"] for m in db.tables["memories"]] == ["Learner prefers short answers."]
    memory_call = next(c for c in calls if not c.get("stream"))
    assert memory_call["model"] == "gpt-6-luna" and memory_call["response_format"] == {"type": "json_object"}
    assert memory_call["messages"][0]["content"] == memory_writer.MEMORY_SYSTEM
    assert _memory_links(at)
    _ask(at, "Even shorter please")
    current = [m["text"] for m in db.tables["memories"] if m["valid_to"] is None]
    assert current == ["Learner prefers very short answers."] and len(db.tables["memories"]) == 2


def test_memory_off_skips_background_memory(db):
    at = _signed_in(SETTINGS)
    next(t for t in at.toggle if t.label == "Remember things about me between chats").set_value(False).run()
    at.switch_page(CHAT).run()
    _ask(at, "I prefer short answers")
    assert db.tables["memories"] == [] and not at.session_state["memory_jobs"]
    assert "MEMORY: off" in str(at.session_state["last"]["user-1"]["prompt"])


def test_sidebar_groups_rename_delete_and_new_chat(db):
    at = _signed_in()
    _ask(at, "What is a tibble in R?")
    cid = db.tables["conversations"][0]["id"]
    assert "Today" in [c.value for c in at.sidebar.caption]
    at.text_input(key=f"rename_{cid}").set_value("Tibbles")
    _button(at, "Save name").click().run()
    assert db.tables["conversations"][0]["title"] == "Tibbles"
    _button(at, "+ New chat").click().run()
    assert at.session_state["cloud_chat"] == {"id": None, "messages": []}
    next(b for b in at.button if b.key == f"chat_{cid}").click().run()
    assert at.session_state["cloud_chat"]["id"] == cid
    next(b for b in at.button if b.key == f"delete_{cid}").click().run()
    next(b for b in at.button if b.key == f"confirm_{cid}").click().run()
    assert db.tables["conversations"] == [] and db.tables["messages"] == []
    assert at.session_state["cloud_chat"] == {"id": None, "messages": []}


def test_daily_limit_blocks_with_friendly_message(db):
    at = _signed_in()
    day = datetime.now(timezone.utc).date().isoformat()
    db.tables["usage"].append({"user_id": "user-1", "day": day, "messages": cloud.DAILY_LIMIT,
                               "input_tokens": 0, "output_tokens": 0})
    _ask(at, "How do I filter rows in R?")
    assert any("today's limit" in w.value for w in at.warning)
    assert db.tables["messages"] == [] and db.tables["usage"][0]["messages"] == cloud.DAILY_LIMIT


def test_my_memory_groups_edit_delete_and_developer_view(db, monkeypatch):
    monkeypatch.setenv("DATA360_DEVELOPER_EMAILS", "someone@else.edu, Ann@Example.com")
    at = _signed_in()
    _ask(at, "I prefer short answers")
    at.switch_page(MEMORY).run()
    assert not at.exception
    assert "About you" in [h.value for h in at.subheader]
    mid = db.tables["memories"][0]["memory_id"]
    at.text_area(key=f"text_{mid}").set_value("I prefer very short answers")
    next(b for b in at.button if b.key == f"save_{mid}").click().run()
    current = [m for m in db.tables["memories"] if m["valid_to"] is None]
    assert [m["text"] for m in current] == ["I prefer very short answers"]
    new_id = current[0]["memory_id"]
    next(b for b in at.button if b.key == f"del_{new_id}").click().run()
    next(b for b in at.button if b.key == f"confirm_{new_id}").click().run()
    assert all(m["memory_id"] != new_id for m in db.tables["memories"])
    assert "Developer view" in [e.label for e in at.expander]
    assert any("LEARNER QUESTION" in c.value for c in at.code)


def _seed_progress(db):
    for i, (topic, ok) in enumerate([("Data frames", False), ("data frame", False), ("Data frames", True)]):
        db.tables["quiz_attempts"].append({"user_id": "user-1", "topic": topic, "is_correct": ok, "conversation_id": "q1",
                                           "created_at": f"2026-11-20T10:00:0{i}+00:00", "id": f"a{i}"})
    for mid, etype, mtype, topic, slot, text in [
            ("t1", "topic_studied", "episodic", "Factors", "", "Learner studies factors."),
            ("e1", "error_encountered", "episodic", "dplyr", "", "could not find function %>%"),
            ("e2", "error_encountered", "episodic", "dplyr", "", "could not find function %>% again"),
            ("p1", "preference_stated", "semantic", "background", "background", "Learner is new to R."),
            ("p2", "preference_stated", "semantic", "goal", "goal", "Learner is preparing an IST 687 project.")]:
        db.tables["memories"].append({"user_id": "user-1", "memory_id": mid, "event_type": etype, "memory_type": mtype,
                                      "topic": topic, "slot": slot, "text": text, "importance": 6,
                                      "created_at": f"2026-11-2{mid[-1]}T09:00:00+00:00", "status": "active"})


def test_progress_empty_state(db):
    at = _signed_in(PROGRESS)
    assert "Your progress shows up here as you chat and take quizzes" in _markdown(at)
    assert "Take a quick quiz" in [b.label for b in at.button] and not at.metric


def test_progress_page_from_saved_data(db):
    _seed_progress(db)
    at = _signed_in(PROGRESS)
    assert not at.exception
    values = {m.label: m.value for m in at.metric}
    assert values == {"Quiz answers": "3", "Correct": "33%", "Topics studied": "2"}
    text = _markdown(at)
    assert "**Data frames**" in text and "**dplyr**" in text and "**Factors**" in text
    captions = [c.value for c in at.caption]
    assert "1 of 3 correct" in captions and "Studied, not quizzed yet" in captions
    assert any(c.startswith("2 mistakes since") for c in captions)
    assert "Learner is new to R." in text and "Learner is preparing an IST 687 project." in text
    assert len(at.get("vega_lite_chart")) == 2
    assert db.rpc_calls.count("match_memories") == 0


def test_quiz_me_opens_a_new_quiz_chat(db, monkeypatch):
    from data360 import quiz

    _seed_progress(db)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-openai-progress-123456")
    made = []
    monkeypatch.setattr(quiz, "generate_quiz", lambda topic, refs: made.append(topic) or dict(QUIZ, topic=topic))
    at = _signed_in(PROGRESS)
    next(b for b in at.button if b.key == "practise_0").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert made == ["Data frames"]
    chat = db.tables["conversations"][-1]
    assert chat["title"] == "Quiz: Data frames" and at.session_state["cloud_chat"]["id"] == chat["id"]
    msgs = [m for m in db.tables["messages"] if m["conversation_id"] == chat["id"]]
    assert len(msgs) == 1 and msgs[0]["role"] == "assistant" and msgs[0]["metadata"]["quiz"]["topic"] == "Data frames"
    assert db.tables["usage"][0]["messages"] == 1
    assert "Quiz: Data frames" in _markdown(at)


def test_settings_memory_toggle_and_delete_data(db):
    at = _signed_in(SETTINGS)
    next(t for t in at.toggle if t.label == "Remember things about me between chats").set_value(False).run()
    assert db.tables["profiles"][0]["memory_enabled"] is False
    next(t for t in at.toggle if t.label == "Read answers aloud").set_value(True).run()
    assert at.session_state["read_aloud"] is True
    db.tables["memories"].append({"user_id": "user-1", "memory_id": "m1", "memory_type": "semantic", "text": "x",
                                  "created_at": "2026-11-01T10:00:00+00:00", "importance": 5})
    _button(at, "Delete all my data").click().run()
    _button(at, "Yes, delete all my data").click().run()
    assert not at.exception
    assert db.tables["memories"] == [] and len(db.tables["profiles"]) == 1
    assert any("All your data was deleted" in s.value for s in at.success)


def test_settings_delete_account_signs_out(db):
    at = _signed_in(SETTINGS)
    _button(at, "Delete my account").click().run()
    _button(at, "Yes, delete my account").click().run()
    assert all(db.tables[t] == [] for t in db.tables)
    assert "sb_user" not in at.session_state
    assert [t.value for t in at.title] == ["Data360 R Tutor"]


def test_academic_lab_only_on_sqlite_backend(db, monkeypatch):
    from data360.navigation import ACADEMIC_PAGES, GUEST_PAGES, PRODUCT_PAGES

    lab = {p for p, _, _, _ in ACADEMIC_PAGES}
    assert not lab & {p for p, _, _, _ in PRODUCT_PAGES + GUEST_PAGES}
    monkeypatch.setenv("DATA360_BACKEND", "sqlite")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run()
    assert any(t.value == "Data360-Memory" for t in at.title)
    at.switch_page("pages/2_Chat_and_Memory.py").run()
    assert not at.exception
    assert [s for s in at.selectbox if s.label == "Learner"]
    _ask(at, "How do I filter rows in R?")
    assert db.tables["messages"] == [] and db.rpc_calls == []


QUIZ = {"topic": "data frames", "questions": [
    {"question": "Which function shows the first rows?", "choices": ["head()", "tail()", "str()", "nrow()"],
     "answer_index": 0, "explanation": "head() shows the first rows.", "source_id": ""},
    {"question": "Which gives the number of rows?", "choices": ["ncol()", "nrow()", "dim()[2]", "length()"],
     "answer_index": 1, "explanation": "nrow() counts rows.", "source_id": ""},
    {"question": "How do you pick a column?", "choices": ["df$col", "df@col", "df#col", "df&col"],
     "answer_index": 0, "explanation": "$ extracts a column.", "source_id": ""}]}


@pytest.fixture()
def tools_on(db, monkeypatch):
    from data360 import agent

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-openai-tools-123456")
    monkeypatch.setattr(memory_writer, "_call_memory_model", lambda system, user: '{"actions": []}')
    scripts = []
    monkeypatch.setattr(agent, "chat_model", lambda name: scripts.pop(0))
    return scripts


def test_tool_use_caption_usage_and_developer_view(db, tools_on, monkeypatch):
    monkeypatch.setenv("DATA360_DEVELOPER_EMAILS", "ann@example.com")
    from agent_fakes import call, say, scripted

    tools_on.append(scripted(call("search_course_notes", {"query": "assignment <- ="}),
                             say("Use <- for assignment; = also works at top level [N004].")))
    at = _signed_in()
    _ask(at, "What is the difference between <- and =?")
    assert "Used: course notes" in _markdown(at)
    assert any(e.label == "Sources · 1" for e in at.expander)
    assert db.tables["usage"][0]["messages"] == 2
    meta = db.tables["messages"][1]["metadata"]
    assert meta["tools_used"] == ["search_course_notes"] and meta["tool_log"][0]["tool"] == "search_course_notes"
    at.switch_page(MEMORY).run()
    assert not at.exception
    assert any("search_course_notes" in str(df.value.to_dict()) for df in at.dataframe)


def test_web_search_shows_from_the_web_links(db, tools_on, monkeypatch):
    from agent_fakes import call, say, scripted

    from data360 import tutor_tools

    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key")
    monkeypatch.setattr(tutor_tools, "_tavily_search", lambda q: [
        {"title": "dplyr 1.2 released", "url": "https://posit.co/blog/dplyr-1-2", "content": "New release."}])
    tools_on.append(scripted(call("web_search", {"query": "latest dplyr release"}),
                             say("The newest dplyr release adds new helpers.")))
    at = _signed_in()
    _ask(at, "What is new in the latest dplyr release?")
    text = _markdown(at)
    assert "From the web" in text and GENERAL_LABEL not in text and "Used: web search" in text
    assert "https://posit.co/blog/dplyr-1-2" in _markdown(at)


def test_quiz_card_saves_attempts(db, tools_on, monkeypatch):
    from agent_fakes import call, say, scripted

    from data360 import quiz

    monkeypatch.setattr(quiz, "generate_quiz", lambda topic, refs: QUIZ)
    tools_on.append(scripted(call("make_quiz", {"topic": "data frames"}), say("Here is a short quiz on data frames.")))
    at = _signed_in()
    _ask(at, "Quiz me on data frames")
    mid = db.tables["messages"][1]["id"]
    assert "Quiz: data frames" in _markdown(at) and "Used: quiz maker" in _markdown(at)
    at.radio(key=f"quiz_{mid}_0").set_value("head()")
    at.radio(key=f"quiz_{mid}_1").set_value("ncol()")
    at.radio(key=f"quiz_{mid}_2").set_value("df$col")
    next(b for b in at.button if b.key == f"check_{mid}").click().run()
    assert not at.exception
    rows = db.tables["quiz_attempts"]
    assert [r["is_correct"] for r in rows] == [True, False, True] and all(r["user_id"] == "user-1" for r in rows)
    assert rows[0]["conversation_id"] == db.tables["conversations"][0]["id"]
    assert "2 of 3 correct" in _markdown(at)
    assert db.tables["messages"][1]["metadata"]["quiz_result"]["score"] == 2


def test_no_tools_when_only_one_message_left(db, tools_on, monkeypatch):
    from data360 import agent

    asked = []
    monkeypatch.setattr(agent, "chat_model", lambda name: asked.append(name))
    day = datetime.now(timezone.utc).date().isoformat()
    db.tables["usage"].append({"user_id": "user-1", "day": day, "messages": cloud.DAILY_LIMIT - 1,
                               "input_tokens": 0, "output_tokens": 0})
    at = _signed_in()
    _ask(at, "What is a vector in R?")
    assert db.tables["usage"][0]["messages"] == cloud.DAILY_LIMIT
    assert not any(c.value.startswith("Used:") for c in at.caption) and asked == []


@pytest.fixture()
def team_fakes(tools_on, monkeypatch):
    from data360 import team
    from data360.team import Plan, Review

    asked = []

    class Fake:
        def __init__(self, schema):
            self.schema = schema

        def invoke(self, messages):
            asked.append(self.schema.__name__)
            if self.schema is Plan:
                return Plan(parts=["Reading a CSV", "Plotting two columns"], tools=[], learner_notes="", watch_out="")
            return Review(approved=False, issues=["Added the missing library(ggplot2) line."],
                          revised_answer="Use read.csv(), then library(ggplot2) and ggplot().")

    monkeypatch.setattr(team, "_structured_model", Fake)
    return asked


MULTI = "How do I read a CSV file into R? And how do I then plot two of its columns against each other?"


def test_multi_part_question_uses_team(db, tools_on, team_fakes):
    from agent_fakes import say, scripted

    from data360.product_ui import TEAM_REVIEWED

    tools_on.append(scripted(say("Use read.csv(), then ggplot().")))
    at = _signed_in()
    _ask(at, MULTI)
    assert team_fakes == ["Plan", "Review"]
    assert "Use read.csv(), then library(ggplot2) and ggplot()." in _markdown(at)
    assert TEAM_REVIEWED in _markdown(at)
    assert any(e.label.startswith("Behind the scenes · tutor team") for e in at.expander)
    assert "Fixed 1 thing: Added the missing library(ggplot2) line" in _markdown(at)
    assert db.tables["usage"][0]["messages"] == 3
    team_meta = db.tables["messages"][1]["metadata"]["team"]
    assert [s["role"] for s in team_meta["steps"]] == ["Planner", "Explainer", "Reviewer"] and team_meta["reviewed"]


def test_simple_question_stays_fast_and_button_asks_team(db, tools_on, team_fakes):
    from agent_fakes import say, scripted

    from data360.product_ui import TEAM_BUTTON

    tools_on.extend([scripted(say("A vector holds values of one type.")), scripted(say("A vector is a 1-D container."))])
    at = _signed_in()
    _ask(at, "What is a vector in R?")
    assert team_fakes == [] and db.tables["usage"][0]["messages"] == 1
    _button(at, TEAM_BUTTON).click().run()
    assert not at.exception
    assert team_fakes == ["Plan", "Review"] and db.tables["usage"][0]["messages"] == 4
    roles = [m["role"] for m in db.tables["messages"]]
    assert roles == ["user", "assistant", "assistant"] and db.tables["messages"][2]["metadata"]["team"]["reviewed"]
    assert TEAM_BUTTON not in [b.label for b in at.button]


def test_team_needs_four_messages_left(db, tools_on, team_fakes):
    from agent_fakes import say, scripted

    day = datetime.now(timezone.utc).date().isoformat()
    db.tables["usage"].append({"user_id": "user-1", "day": day, "messages": cloud.DAILY_LIMIT - 3,
                               "input_tokens": 0, "output_tokens": 0})
    tools_on.append(scripted(say("Use read.csv(), then plot().")))
    at = _signed_in()
    _ask(at, MULTI)
    assert team_fakes == [] and not any(e.label.startswith("Behind the scenes") for e in at.expander)


def test_product_chat_uses_logo_avatar(db):
    at = _signed_in()
    _ask(at, "What is a vector in R?")
    tutor = [m for m in at.chat_message if m.name == "assistant"]
    assert tutor and all(m.avatar.startswith("/") and "media" in m.avatar for m in tutor)


class FakeUpload:
    def __init__(self, data, name):
        self._data, self.name = data, name

    def getvalue(self):
        return self._data


@pytest.fixture()
def media_inputs(monkeypatch):
    import io

    from PIL import Image

    real = media_mod().split_submission
    png = io.BytesIO()
    Image.new("RGB", (40, 30), (255, 255, 255)).save(png, format="PNG")

    def fake_split(value):
        text, audio, files = real(value)
        if text == "__voice__":
            import wave
            out = io.BytesIO()
            with wave.open(out, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(8000)
                w.writeframes(b"\x00\x00" * 8000)
            return "", FakeUpload(out.getvalue(), "question.wav"), []
        if text.startswith("__image__"):
            return text[len("__image__"):].strip(), None, [FakeUpload(png.getvalue(), "error.png")]
        return text, audio, files

    monkeypatch.setattr(media_mod(), "split_submission", fake_split)


def media_mod():
    from data360 import media

    return media


def test_voice_transcript_goes_into_the_box(db, tools_on, media_inputs, monkeypatch):
    calls = []

    class Client:
        audio = SimpleNamespace(transcriptions=SimpleNamespace(
            create=lambda **kw: calls.append(kw) or SimpleNamespace(text="how do I filter rows")))

    monkeypatch.setattr(media_mod(), "_openai_client", lambda: Client())
    at = _signed_in()
    _ask(at, "__voice__")
    assert calls and calls[0]["model"] == "gpt-transcribe"
    assert at.chat_input[0].value == "how do I filter rows"
    assert any("Your words are in the message box" in c.value for c in at.caption)
    assert db.tables["messages"] == [] and db.tables["usage"][0]["messages"] == 1


def test_image_question_reads_once_and_keeps_memory_text_only(db, tools_on, media_inputs, monkeypatch):
    from agent_fakes import say, scripted

    from data360.media import ImageReading

    reads, memory_calls = [], []

    class Vision:
        def invoke(self, messages):
            reads.append(messages)
            return ImageReading(kind="error", text_in_image='Error: could not find function "%>%"\nC:\\Users\\jane\\a.R',
                                description="An R console error.")

    monkeypatch.setattr(media_mod(), "_vision_model", lambda: Vision())
    monkeypatch.setattr(memory_writer, "_call_memory_model", lambda system, user: memory_calls.append(user) or
                        '{"actions": []}')
    explainer = scripted(say("Load dplyr first with library(dplyr), then the pipe works."))
    tools_on.append(explainer)
    at = _signed_in()
    _ask(at, "__image__ Why do I get this?")
    assert len(reads) == 1
    user_msg = db.tables["messages"][0]
    assert user_msg["content"] == "Why do I get this?"
    image = user_msg["metadata"]["image"]
    assert image["label"] == "R error" and "C:\\Users\\[user]" in image["text"] and "jane" not in image["text"]
    prompt = explainer.seen[0][-1].content
    assert "<<IMAGE the learner attached" in prompt and 'could not find function "%>%"' in prompt
    assert db.tables["usage"][0]["messages"] == 2
    assert "What I read from your image" in [e.label for e in at.expander]
    assert memory_calls and "IMAGE" not in memory_calls[0] and "Users" not in memory_calls[0]


def test_image_needs_two_messages_left(db, tools_on, media_inputs, monkeypatch):
    reads = []
    monkeypatch.setattr(media_mod(), "_vision_model", lambda: reads.append(1))
    day = datetime.now(timezone.utc).date().isoformat()
    db.tables["usage"].append({"user_id": "user-1", "day": day, "messages": cloud.DAILY_LIMIT - 1,
                               "input_tokens": 0, "output_tokens": 0})
    at = _signed_in()
    _ask(at, "__image__ What is this?")
    assert reads == [] and db.tables["messages"] == []
    assert any("uses 2 of your daily messages" in w.value for w in at.warning)


def test_read_aloud_button_only_when_turned_on(db, tools_on):
    from agent_fakes import say, scripted

    tools_on.extend([scripted(say("A vector holds values.")), scripted(say("Still a vector."))])
    at = _signed_in()
    _ask(at, "What is a vector in R?")
    assert not at.get("iframe")
    at.session_state["read_aloud"] = True
    at.run()
    frames = at.get("iframe")
    assert frames and "speechSynthesis" in frames[0].proto.srcdoc


def test_product_chat_box_has_mic_and_image_upload(db):
    import inspect

    import streamlit as st

    major, minor = (int(x) for x in st.__version__.split(".")[:2])
    assert (major, minor) >= (1, 67) and "accept_audio" in inspect.signature(st.chat_input).parameters
    at = _signed_in()
    box = at.chat_input[0].proto
    assert box.accept_audio and box.accept_file and set(box.file_type) >= {".png", ".jpg", ".jpeg"}
    assert box.max_upload_size_mb == 5
