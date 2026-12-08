"""The signed-in chat.

One question can be answered by the tutor team, by the tool-using agent, or by a plain model call.
Memory is written afterwards, in the background, so the answer appears first.
"""
import streamlit as st

from data360 import agent, cloud, knowledge, media, memory_writer, quiz, team
from data360.answer import OFFLINE, ReplyStream, default_model, default_provider
from data360.auth import current_user, get_client
from data360.product_ui import (LOGO, NOT_CONFIGURED, TEAM_BUTTON, apply_prefill, open_chat, read_aloud_button,
                                render_image_tag, render_labels, render_memory_note, render_quiz, render_sources,
                                render_team, render_welcome, setup_page, source_list, user_avatar)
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


# Progress and the welcome cards ask for a quiz. We open a new chat for it and count it as one message.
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


# Memory is written after the answer is on screen. This fragment looks once a second and refreshes when the job finishes.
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


clicked = render_welcome(ss.get("display_name")) if not messages else None

for i, msg in enumerate(messages):
    is_tutor = msg["role"] == "assistant"
    with st.chat_message(msg["role"], avatar=LOGO if is_tutor else user_avatar()):
        st.markdown(msg["content"])
        if not is_tutor:
            render_image_tag(msg.get("image"))
        if is_tutor:
            if msg.get("warning"):
                st.caption(f"⚠️ {msg['warning']}")
            render_quiz(msg, chat["id"])
            render_sources(msg.get("sources"), key=f"{chat['id']}_{i}",
                           general_label=msg.get("answered_by") != "offline template", web=msg.get("web"))
            render_labels(msg, general_label=msg.get("answered_by") != "offline template")
            render_team(msg.get("team"))
            if ss.get("read_aloud"):
                read_aloud_button(msg["content"])
            if msg.get("memory_updated"):
                render_memory_note()
            elif msg.get("id") in ss["memory_jobs"]:
                _memory_watch(msg)
            if (i == len(messages) - 1 and i > 0 and not msg.get("team") and agent.tools_available(provider)
                    and msg.get("answered_by") != "offline template"):
                if st.button(TEAM_BUTTON, key=f"team_{msg.get('id', i)}", type="tertiary"):
                    ss["_team_request"] = messages[i - 1]["content"]
                    ss["_team_image"] = messages[i - 1].get("image")
                    st.rerun()


# Transcription is a counted message, because the recording already went to the model. The text lands in the box so it can be edited before sending.
def _voice(audio, typed: str, had_image: bool) -> None:
    if not agent.tools_available(provider):
        st.warning("Voice questions need the tutor's AI service, which isn't set up yet.")
        return
    if cloud.DAILY_LIMIT - cloud.messages_today(client, uid) <= 0:
        st.warning(cloud.LIMIT_MESSAGE)
        return
    try:
        transcript = media.transcribe(audio.getvalue(), getattr(audio, "name", "question.wav"))
    except media.MediaError as exc:
        st.warning(str(exc))
        return
    except Exception:
        st.error("Sorry, I couldn't understand that recording. Please try again.")
        return
    if not transcript:
        st.warning("I didn't catch anything. Please try again.")
        return
    cloud.record_usage(client, 1)
    ss["_pending_transcript"] = f"{typed} {transcript}".strip()
    ss["_voice_note"] = "Attach the image again when you send." if had_image else ""
    st.rerun()


# Reading an image is its own model call, so we ask for two messages left: one to read, one to answer.
def _read_attachment(files: list, question: str, remaining: int) -> dict | None:
    if len(files) > 1:
        st.warning("Please attach one image per message.")
        return None
    if not agent.tools_available(provider):
        st.warning("Image questions need the tutor's AI service, which isn't set up yet.")
        return None
    if remaining < 2:
        st.warning("An image question uses 2 of your daily messages, and you have 1 left today.")
        return None
    upload = files[0]
    try:
        data, mime = media.prepare_image(upload.getvalue(), upload.name)
        with st.spinner("Reading your image…"):
            reading = media.read_image(data, mime, question)
    except media.MediaError as exc:
        st.warning(str(exc))
        return None
    except Exception:
        st.error("Sorry, I couldn't read that image. Please try again.")
        return None
    return media.image_info(reading, upload.name)


team_request = ss.pop("_team_request", None)
team_image = ss.pop("_team_image", None)
if "_pending_transcript" in ss:
    ss["chat_box"] = ss.pop("_pending_transcript")
apply_prefill()
if "_voice_note" in ss:
    st.caption(" ".join(["🎙️ Your words are in the message box. Edit them if you like, then send.",
                         ss.pop("_voice_note")]).strip())
submitted = st.chat_input("Message Data360 R Tutor…", key="chat_box", accept_file=True, file_type=media.IMAGE_TYPES,
                          accept_audio=True, max_upload_size=media.MAX_IMAGE_MB)
typed, audio, files = media.split_submission(submitted)
if audio is not None:
    _voice(audio, typed, bool(files))
    typed, files = "", []
question = typed or clicked or team_request or (media.DEFAULT_IMAGE_QUESTION if files else None)
image_info = team_image if question and question == team_request else None
image_cost = 0
if question:
    force_team = question == team_request and team_request is not None
    remaining = cloud.DAILY_LIMIT - cloud.messages_today(client, uid)
    if files and remaining > 0:
        image_info = _read_attachment(files, question, remaining)
        image_cost = 1 if image_info else 0
    if remaining <= 0:
        st.warning(cloud.LIMIT_MESSAGE)
    elif files and image_info is None:
        pass
    elif force_team and not team.can_use_team(remaining):
        st.warning("There aren't enough messages left today for the tutor team. It needs at least "
                   f"{team.TEAM_MIN_MESSAGES}.")
    else:
        if not force_team:
            with st.chat_message("user", avatar=user_avatar()):
                st.markdown(question)
                render_image_tag(image_info)
        attachment = media.image_block(image_info)
        history = [dict(m, content=media.history_text(m)) for m in messages]
        turn = prepare_turn(mm, uid, question, history, memory_on, use_refs=True, learner_label="me", tutor=True,
                            attachment=attachment, search_text=media.image_search_text(image_info))
        # The team is for harder questions, and only when enough of the daily allowance is left. Otherwise one model answers, with tools if we can afford them.
        budget = agent.tool_budget(remaining - image_cost)
        use_team = agent.tools_available(provider) and team.can_use_team(remaining - image_cost) and (
            force_team or team.needs_team(f"{question}\n{(image_info or {}).get('text', '')}"))
        with st.chat_message("assistant", avatar=LOGO):
            if use_team:
                status = st.status("Planning…", expanded=False)
                stream = team.TeamStream(question, turn.prompt, turn.ctx, turn.refs, memory_on,
                                         default_model(provider), remaining - image_cost,
                                         on_status=lambda text: status.update(label=text), attachment=attachment)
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
        user_id_msg = None if force_team else cloud.add_message(client, uid, chat["id"], "user", question,
                                                                 {"image": image_info} if image_info else None)
        reply_msg["id"] = cloud.add_message(client, uid, chat["id"], "assistant", text,
                                            {k: v for k, v in reply_msg.items() if k not in ("role", "content")})
        cloud.touch_chat(client, chat["id"])
        # The answer, each tool call, the planner and reviewer, and an image reading each count towards the daily 50.
        cloud.record_usage(client, 1 + len(tool_log) + getattr(stream, "extra_calls", 0) + image_cost)
        if not force_team:
            messages.append({"id": user_id_msg, "role": "user", "content": question, "image": image_info})
        messages.append(reply_msg)
        ss["last"][uid] = {"ctx": turn.ctx, "prompt": turn.prompt, "refs": turn.refs, "answered_by": ans.label,
                           "warning": warning, "memory_on": memory_on, "tools": tool_log, "team": team_info}
        if memory_on and not force_team:
            ss["memory_jobs"][reply_msg["id"]] = memory_writer.submit(
                memory_writer.update_memory, mm, uid, chat["id"], question, text)
        st.rerun()
