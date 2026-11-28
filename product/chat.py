import uuid

import streamlit as st

from data360 import cloud
from data360.answer import ReplyStream, default_model, default_provider
from data360.auth import current_user, get_client
from data360.extract import propose
from data360.product_ui import EXAMPLES, GREETING, LOGO, render_sources, setup_page, source_list
from data360.sources import strip_model_sources
from data360.timeutil import iso, now
from data360.turn import prepare_turn
from data360.ui import manager

setup_page("chat")
ss = st.session_state
user, client = current_user(), get_client()
uid = user["id"]
mm = manager()
ss.setdefault("pending", {})
ss.setdefault("last", {})
chat = ss["cloud_chat"]
messages = chat["messages"]
memory_on = ss.get("memory_on", True)


def _forget_card(cid):
    ss["pending"][uid] = [c for c in ss["pending"].get(uid, []) if c["cid"] != cid]


def _remember(cand, text):
    ev = {k: v for k, v in cand.items() if k != "cid"}
    ev.update(text=text, learner_id=uid, session_id=chat["id"] or "chat", timestamp=iso(now()), synthetic=False)
    try:
        mm.write(ev)
    except Exception:
        st.error("Could not save this right now. Please try again.")
        return
    _forget_card(cand["cid"])
    st.toast("Saved to your memory.")
    st.rerun()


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
            render_sources(msg.get("sources"), key=f"{chat['id']}_{i}")

for cand in list(ss["pending"].get(uid) or []):
    cid = cand["cid"]
    with st.container(border=True, key=f"remember_{cid}"):
        st.markdown(f'<span class="d360-remember">💡 <b>Remember this?</b></span>', unsafe_allow_html=True)
        st.markdown(f"> {cand['text']}")
        b1, b2, b3 = st.columns(3)
        if b1.button("Remember", key=f"ok_{cid}", type="primary", width="stretch"):
            _remember(cand, cand["text"])
        with b2.popover("Edit", key=f"edit_{cid}", width="stretch"):
            edited = st.text_area("What should I remember?", cand["text"], key=f"edit_text_{cid}")
            if st.button("Save memory", key=f"save_mem_{cid}", type="primary"):
                _remember(cand, edited)
        if b3.button("Not now", key=f"no_{cid}", width="stretch"):
            _forget_card(cid)
            st.rerun()

question = st.chat_input("Message Data360 R Tutor…") or clicked
if question:
    if cloud.messages_today(client, uid) >= cloud.DAILY_LIMIT:
        st.warning(cloud.LIMIT_MESSAGE)
    else:
        with st.chat_message("user"):
            st.markdown(question)
        turn = prepare_turn(mm, uid, question, messages, memory_on, use_refs=True, learner_label="me")
        provider = default_provider()
        with st.chat_message("assistant", avatar=LOGO):
            stream = ReplyStream(question, turn.prompt, turn.ctx, turn.refs, memory_on, provider, default_model(provider))
            st.write_stream(stream)
        ans = stream.result
        text = strip_model_sources(ans.text)
        warning = " ".join(w for w in [ans.warning, "Personal memory was unavailable for this answer."
                                       if turn.memory_error else ""] if w)
        reply_msg = {"role": "assistant", "content": text, "answered_by": ans.label, "warning": warning,
                     "memory_on": memory_on, "sources": source_list(text, turn.refs)}
        if chat["id"] is None:
            chat["id"] = cloud.create_chat(client, uid, question)
        cloud.add_message(client, uid, chat["id"], "user", question)
        cloud.add_message(client, uid, chat["id"], "assistant", text,
                          {k: v for k, v in reply_msg.items() if k not in ("role", "content")})
        cloud.touch_chat(client, chat["id"])
        cloud.record_usage(client)
        messages.extend([{"role": "user", "content": question}, reply_msg])
        ss["last"][uid] = {"ctx": turn.ctx, "prompt": turn.prompt, "refs": turn.refs, "answered_by": ans.label,
                           "warning": warning, "memory_on": memory_on}
        if memory_on:
            ss["pending"].setdefault(uid, [])
            ss["pending"][uid] += [dict(c, cid=uuid.uuid4().hex[:8]) for c in propose(question)]
        st.rerun()
