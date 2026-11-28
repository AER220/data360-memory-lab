import streamlit as st

from data360 import agent, cloud, knowledge, memory_writer, quiz, team
from data360.answer import OFFLINE, ReplyStream, default_model, default_provider
from data360.auth import current_user, get_client
from data360.product_ui import (EXAMPLES, GREETING, LOGO, NOT_CONFIGURED, TEAM_BUTTON, open_chat,
                                render_memory_note, render_quiz, render_sources, render_team, render_used, setup_page,
                                source_list)
from data360.sources import strip_model_sources
from data360.turn import prepare_turn
from data360.ui import manager

setup_page("chat")
ss = st.session_state
user, client = current_user(), get_client()
uid = user["id"]
mm = manager()
ss.setdefault("last", {})
ss.setdefault("memory_jobs", {})
provider = default_provider()


def _start_quiz(topic: str) -> None:
    if not agent.tools_available(provider):
        st.warning("Quizzes need the tutor's AI service, which isn't set up yet.")
        return
    if cloud.DAILY_LIMIT - cloud.messages_today(client, uid) <= 0:
        st.warning(cloud.LIMIT_MESSAGE)
        return
    try:
        made = quiz.generate_quiz(topic, knowledge.search_notes(topic))
    except Exception:
        st.error("Could not create a quiz right now. Please try again.")
        return
    open_chat(None)
    new_chat = ss["cloud_chat"]
    new_chat["id"] = cloud.create_chat(client, uid, f"Quiz: {made['topic']}")
    msg = {"role": "assistant", "content": f"Here's a quick quiz on **{made['topic']}**. Pick an answer for each "
                                          "question, then check your answers.",
           "answered_by": f"OpenAI {default_model(provider)}", "warning": "", "memory_on": ss.get("memory_on", True),
           "sources": None, "tools_used": ["make_quiz"], "tool_log": [], "web": [], "quiz": made}
    msg["id"] = cloud.add_message(client, uid, new_chat["id"], "assistant", msg["content"],
                                  {k: v for k, v in msg.items() if k not in ("role", "content")})
    cloud.touch_chat(client, new_chat["id"])
    cloud.record_usage(client, 1)
    new_chat["messages"].append(msg)


quiz_request = ss.pop("_quiz_request", None)
if quiz_request:
    _start_quiz(quiz_request)

chat = ss["cloud_chat"]
messages = chat["messages"]
memory_on = ss.get("memory_on", True)

if provider == OFFLINE:
    st.warning(NOT_CONFIGURED)


@st.fragment(run_every=1.0)
def _memory_watch(message: dict) -> None:
    job = ss["memory_jobs"].get(message["id"])
    if job is None or not job.done():
        return
    ss["memory_jobs"].pop(message["id"], None)
    result = job.result()
    if result.saved:
        message["memory_updated"] = True
        meta = {k: v for k, v in message.items() if k not in ("id", "role", "content")}
        try:
            cloud.update_message_metadata(client, message["id"], meta)
        except Exception:
            pass
        st.rerun(scope="app")


clicked = None
if not messages:
    st.markdown(f'<div class="d360-greeting">{GREETING}</div>', unsafe_allow_html=True)
    with st.container(key="examples"):
        cols = st.columns(2)
        for i, example in enumerate(EXAMPLES):
            if cols[i % 2].button(example, key=f"example_{i}", width="stretch"):
                clicked = example

for i, msg in enumerate(messages):
    is_tutor = msg["role"] == "assistant"
    with st.chat_message(msg["role"], avatar=LOGO if is_tutor else None):
        st.markdown(msg["content"])
        if is_tutor:
            if msg.get("warning"):
                st.caption(f"⚠️ {msg['warning']}")
            render_quiz(msg, chat["id"])
            render_sources(msg.get("sources"), key=f"{chat['id']}_{i}",
                           general_label=msg.get("answered_by") != "offline template", web=msg.get("web"))
            render_used(msg.get("tools_used"))
            render_team(msg.get("team"))
            if msg.get("memory_updated"):
                render_memory_note()
            elif msg.get("id") in ss["memory_jobs"]:
                _memory_watch(msg)
            if (i == len(messages) - 1 and i > 0 and not msg.get("team") and agent.tools_available(provider)
                    and msg.get("answered_by") != "offline template"):
                if st.button(TEAM_BUTTON, key=f"team_{msg.get('id', i)}", type="tertiary"):
                    ss["_team_request"] = messages[i - 1]["content"]
                    st.rerun()

team_request = ss.pop("_team_request", None)
question = st.chat_input("Message Data360 R Tutor…") or clicked or team_request
if question:
    force_team = question == team_request and team_request is not None
    remaining = cloud.DAILY_LIMIT - cloud.messages_today(client, uid)
    if remaining <= 0:
        st.warning(cloud.LIMIT_MESSAGE)
    elif force_team and not team.can_use_team(remaining):
        st.warning("There aren't enough messages left today for the tutor team. It needs at least "
                   f"{team.TEAM_MIN_MESSAGES}.")
    else:
        if not force_team:
            with st.chat_message("user"):
                st.markdown(question)
        turn = prepare_turn(mm, uid, question, messages, memory_on, use_refs=True, learner_label="me", tutor=True)
        budget = agent.tool_budget(remaining)
        use_team = agent.tools_available(provider) and team.can_use_team(remaining) and (
            force_team or team.needs_team(question))
        with st.chat_message("assistant", avatar=LOGO):
            if use_team:
                status = st.status("Planning…", expanded=False)
                stream = team.TeamStream(question, turn.prompt, turn.ctx, turn.refs, memory_on,
                                         default_model(provider), remaining,
                                         on_status=lambda text: status.update(label=text))
            elif agent.tools_available(provider) and budget > 0:
                stream = agent.AgentStream(question, turn.prompt, turn.ctx, turn.refs, memory_on,
                                           default_model(provider), budget)
            else:
                stream = ReplyStream(question, turn.prompt, turn.ctx, turn.refs, memory_on, provider,
                                     default_model(provider))
            st.write_stream(stream)
            if use_team:
                status.update(label="Tutor team finished" if stream.team_used else "Answered", state="complete")
        ans = stream.result
        run = getattr(stream, "run", None)
        tool_log = run.log if run else []
        text = strip_model_sources(ans.text)
        warning = " ".join(w for w in [ans.warning, "Personal memory was unavailable for this answer."
                                       if turn.memory_error else ""] if w)
        reply_msg = {"role": "assistant", "content": text, "answered_by": ans.label, "warning": warning,
                     "memory_on": memory_on, "sources": source_list(text, ans.references or turn.refs),
                     "tools_used": run.used if run else [], "tool_log": tool_log, "web": run.web if run else [],
                     "quiz": run.quiz if run else None}
        team_info = None
        if getattr(stream, "team_used", False):
            team_info = {"steps": stream.steps, "total": stream.total_seconds, "reviewed": stream.reviewed}
            reply_msg["team"] = team_info
        if chat["id"] is None:
            chat["id"] = cloud.create_chat(client, uid, question)
        user_id_msg = None if force_team else cloud.add_message(client, uid, chat["id"], "user", question)
        reply_msg["id"] = cloud.add_message(client, uid, chat["id"], "assistant", text,
                                            {k: v for k, v in reply_msg.items() if k not in ("role", "content")})
        cloud.touch_chat(client, chat["id"])
        cloud.record_usage(client, 1 + len(tool_log) + getattr(stream, "extra_calls", 0))
        if not force_team:
            messages.append({"id": user_id_msg, "role": "user", "content": question})
        messages.append(reply_msg)
        ss["last"][uid] = {"ctx": turn.ctx, "prompt": turn.prompt, "refs": turn.refs, "answered_by": ans.label,
                           "warning": warning, "memory_on": memory_on, "tools": tool_log, "team": team_info}
        if memory_on and not force_team:
            ss["memory_jobs"][reply_msg["id"]] = memory_writer.submit(
                memory_writer.update_memory, mm, uid, chat["id"], question, text)
        st.rerun()
