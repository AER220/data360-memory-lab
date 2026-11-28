import streamlit as st

from data360 import agent, cloud, memory_writer
from data360.answer import OFFLINE, ReplyStream, default_model, default_provider
from data360.auth import current_user, get_client
from data360.product_ui import (EXAMPLES, GREETING, LOGO, NOT_CONFIGURED, render_memory_note, render_quiz,
                                render_sources, render_used, setup_page, source_list)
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
chat = ss["cloud_chat"]
messages = chat["messages"]
memory_on = ss.get("memory_on", True)
provider = default_provider()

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
            if msg.get("memory_updated"):
                render_memory_note()
            elif msg.get("id") in ss["memory_jobs"]:
                _memory_watch(msg)

question = st.chat_input("Message Data360 R Tutor…") or clicked
if question:
    remaining = cloud.DAILY_LIMIT - cloud.messages_today(client, uid)
    if remaining <= 0:
        st.warning(cloud.LIMIT_MESSAGE)
    else:
        with st.chat_message("user"):
            st.markdown(question)
        turn = prepare_turn(mm, uid, question, messages, memory_on, use_refs=True, learner_label="me", tutor=True)
        budget = agent.tool_budget(remaining)
        with st.chat_message("assistant", avatar=LOGO):
            if agent.tools_available(provider) and budget > 0:
                stream = agent.AgentStream(question, turn.prompt, turn.ctx, turn.refs, memory_on,
                                           default_model(provider), budget)
            else:
                stream = ReplyStream(question, turn.prompt, turn.ctx, turn.refs, memory_on, provider,
                                     default_model(provider))
            st.write_stream(stream)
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
        if chat["id"] is None:
            chat["id"] = cloud.create_chat(client, uid, question)
        user_id_msg = cloud.add_message(client, uid, chat["id"], "user", question)
        reply_msg["id"] = cloud.add_message(client, uid, chat["id"], "assistant", text,
                                            {k: v for k, v in reply_msg.items() if k not in ("role", "content")})
        cloud.touch_chat(client, chat["id"])
        cloud.record_usage(client, 1 + len(tool_log))
        messages.extend([{"id": user_id_msg, "role": "user", "content": question}, reply_msg])
        ss["last"][uid] = {"ctx": turn.ctx, "prompt": turn.prompt, "refs": turn.refs, "answered_by": ans.label,
                           "warning": warning, "memory_on": memory_on, "tools": tool_log}
        if memory_on:
            ss["memory_jobs"][reply_msg["id"]] = memory_writer.submit(
                memory_writer.update_memory, mm, uid, chat["id"], question, text)
        st.rerun()
