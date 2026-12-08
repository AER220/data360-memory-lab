"""Guest chat.

Same tutor as the signed-in app, but the memory belongs to Sam and we do not save the visitor's
messages. Web search stays off.
"""
import streamlit as st

from data360 import agent, guest
from data360.answer import OFFLINE, ReplyStream, default_model, default_provider
from data360.paths import logo
from data360.product_ui import (LOGO, NOT_CONFIGURED, apply_prefill, guest_sidebar, inject_css, render_labels,
                                render_quiz, render_sources, render_welcome, source_list, user_avatar)
from data360.sources import strip_model_sources
from data360.turn import prepare_turn

st.set_page_config(page_title="Data360 R Tutor · Guest", page_icon=logo(), layout="centered")
inject_css()
guest_sidebar()
ss = st.session_state
ss.setdefault("guest_chat", [])
messages = ss["guest_chat"]
provider = default_provider()

st.info(guest.BANNER)
if provider == OFFLINE:
    st.warning(NOT_CONFIGURED)

clicked = render_welcome(None) if not messages else None

for i, msg in enumerate(messages):
    is_tutor = msg["role"] == "assistant"
    with st.chat_message(msg["role"], avatar=LOGO if is_tutor else user_avatar()):
        st.markdown(msg["content"])
        if is_tutor:
            if msg.get("warning"):
                st.caption(f"⚠️ {msg['warning']}")
            render_quiz(msg, None, save=False)
            render_sources(msg.get("sources"), key=f"guest_{i}",
                           general_label=msg.get("answered_by") != "offline template")
            render_labels(msg, general_label=msg.get("answered_by") != "offline template")

apply_prefill()
question = st.chat_input("Message Data360 R Tutor…", key="chat_box") or clicked
if question:
    allowed, reason = guest.can_ask()
    if not allowed:
        st.warning(reason)
    else:
        with st.chat_message("user", avatar=user_avatar()):
            st.markdown(question)
        # Sam's memories are read but not marked as used, and web search stays off for guests.
        mm = guest.sample_manager()
        turn = prepare_turn(mm, guest.SAMPLE_LEARNER, question, messages, True, use_refs=True,
                            learner_label=guest.SAMPLE_NAME, tutor=True, touch=False)
        budget = guest.tool_budget()
        with st.chat_message("assistant", avatar=LOGO):
            if agent.tools_available(provider) and budget > 0:
                stream = agent.AgentStream(question, turn.prompt, turn.ctx, turn.refs, True, default_model(provider),
                                           budget, with_web=False)
            else:
                stream = ReplyStream(question, turn.prompt, turn.ctx, turn.refs, True, provider,
                                     default_model(provider))
            st.write_stream(stream)
        ans = stream.result
        run = getattr(stream, "run", None)
        text = strip_model_sources(ans.text)
        messages.extend([
            {"role": "user", "content": question},
            {"role": "assistant", "content": text, "answered_by": ans.label, "warning": ans.warning,
             "sources": source_list(text, ans.references or turn.refs), "tools_used": run.used if run else [],
             "quiz": run.quiz if run else None, "id": f"guest-{len(messages)}"}])
        guest.record(1 + (len(run.log) if run else 0))
        st.rerun()
