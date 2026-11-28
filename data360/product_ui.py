from __future__ import annotations

import html
import json
import re
from datetime import datetime, timedelta, timezone

import streamlit as st

from . import cloud, quiz
from .auth import current_user, get_client, leave_guest, sign_out
from .avatar import avatar_png, initials
from .config import setting
from .paths import logo
from .sources import cited_ids
from .timeutil import parse

PRODUCT_NAME = "Data360 R Tutor"
TAGLINE = "Your R tutor that remembers you."
LOGO = logo()
CHAT_PAGE = "product/chat.py"
MEMORY_PAGE = "product/memory.py"
PROGRESS_PAGE = "product/progress.py"
SETTINGS_PAGE = "product/settings.py"
ABOUT_PAGE = "product/about.py"
GUEST_CHAT_PAGE = "product/guest_chat.py"
EXAMPLES = ["Explain a data frame", "Quiz me on dplyr", "Fix my R error", "Make a ggplot"]
PREFILL = {"Fix my R error": "Fix my R error: "}
GREETING = "Hi! What would you like to learn in R today?"
GENERAL_LABEL = "General knowledge, not from course notes"
WEB_LABEL = "From the web"
CHART_BLUE = "#2563C0"
TEAM_BUTTON = "Ask the tutor team"
TEAM_REVIEWED = "Reviewed by the tutor team"
TEAM_NOT_REVIEWED = "Answered by the tutor team (not reviewed)"
NOT_CONFIGURED = "The tutor's AI service isn't set up yet, so answers come from the course notes only."

CSS = """
<style>
#MainMenu, footer, [data-testid="stDecoration"] {visibility: hidden; height: 0;}
.block-container {max-width: 820px; padding-top: 2rem;}
.st-key-examples button {min-height: 4.2rem; text-align: left; justify-content: flex-start; white-space: normal;
    border-radius: 14px; border: 1px solid #D6E2F5; background: #FFFFFF;}
.st-key-examples button:hover {border-color: #2563C0; color: #2563C0;}
.st-key-examples button p {font-size: 0.95rem;}
.d360-welcome {text-align: center; margin: 2.5rem 0 1.2rem 0;}
.d360-greeting {text-align: center; font-size: 1.55rem; font-weight: 600; margin: 0.4rem 0 1.4rem 0;}
.d360-brand {font-size: 1.1rem; font-weight: 700; margin-bottom: 0;}
.d360-chips, .d360-tags {display: flex; flex-wrap: wrap; gap: 0.35rem; margin: 0.25rem 0 0.35rem 0;}
.d360-chip {display: inline-block; padding: 0.12rem 0.6rem; border-radius: 999px; font-size: 0.78rem;
    border: 1px solid #D6E2F5; background: #F3F7FD; color: #1C2430; text-decoration: none;}
.d360-chip:hover {border-color: #2563C0; color: #2563C0;}
.d360-tag {display: inline-block; padding: 0.05rem 0.55rem; border-radius: 999px; font-size: 0.72rem;
    line-height: 1.5; border: 1px solid #E3E6EB; background: #F6F7F9; color: #4A5260;}
.d360-tag.blue {border-color: #D6E2F5; background: #EEF3FB; color: #1F4E96;}
.d360-tag.green {border-color: #C9EBDD; background: #EAF7F1; color: #1E6B53;}
[data-testid="stChatMessage"] {padding: 0.6rem 0.4rem;}
[data-testid="stChatInput"] input[type="file"] {position: absolute !important; width: 1px !important;
    height: 1px !important; opacity: 0 !important; overflow: hidden !important; clip: rect(0 0 0 0) !important;}
section[data-testid="stSidebar"] .stButton button {justify-content: flex-start; text-align: left;}
@media (max-width: 640px) {
  .block-container {padding: 1rem 0.75rem 6rem 0.75rem;}
  .d360-welcome {margin-top: 1.2rem;}
  .d360-greeting {font-size: 1.25rem; margin-bottom: 1rem;}
  .st-key-examples button {min-height: 3rem;}
}
</style>
"""


def is_developer() -> bool:
    user = current_user()
    allowed = {e.strip().lower() for e in setting("DATA360_DEVELOPER_EMAILS").split(",") if e.strip()}
    return bool(user and str(user.get("email", "")).lower() in allowed)


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def group_chats(chats: list[dict], now: datetime | None = None) -> list[tuple[str, list[dict]]]:
    today = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).date()
    groups = {"Today": [], "Yesterday": [], "Earlier": []}
    for c in chats:
        day = parse(c.get("updated_at")).astimezone(timezone.utc).date()
        if day >= today:
            groups["Today"].append(c)
        elif day >= today - timedelta(days=1):
            groups["Yesterday"].append(c)
        else:
            groups["Earlier"].append(c)
    return [(label, items) for label, items in groups.items() if items]


def source_list(answer_text: str, references: list[dict]) -> list[dict]:
    cited = cited_ids(answer_text)
    return [{"id": r.get("chunk_id", ""), "title": r.get("title", ""), "url": r.get("source_url", ""),
             "kind": r.get("kind", ""), "cited": r.get("chunk_id") in cited} for r in references]


def _chip(s: dict) -> str:
    label = html.escape(f"{s.get('id', '')} · {(s.get('title') or '')[:48]}")
    url = s.get("url") or ""
    if url.startswith(("https://", "http://")):
        return f'<a class="d360-chip" href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">{label}</a>'
    return f'<span class="d360-chip">{label}</span>'


def _chips(sources: list[dict]) -> str:
    return '<div class="d360-chips">' + "".join(_chip(s) for s in sources) + "</div>"


def tag_chips(labels: list[str]) -> str:
    return '<div class="d360-chips">' + "".join(f'<span class="d360-chip">{html.escape(t)}</span>' for t in labels) + \
        "</div>"


def request_quiz(topic: str) -> None:
    st.session_state["_quiz_request"] = topic
    st.switch_page(CHAT_PAGE)


def render_web(web: list[dict] | None) -> None:
    if not web:
        return
    st.markdown(_chips([{"id": "web", "title": w.get("title", ""), "url": w.get("url", "")} for w in web]),
                unsafe_allow_html=True)


def label_tags(message: dict, general_label: bool = True) -> list[tuple[str, str]]:
    tags = []
    sources = message.get("sources")
    if message.get("web"):
        tags.append((WEB_LABEL, "blue"))
    elif sources is not None and general_label and not any(s.get("cited") for s in sources):
        tags.append((GENERAL_LABEL, ""))
    if message.get("tools_used"):
        tags.append(("Used: " + ", ".join(message["tools_used"]), ""))
    team = message.get("team")
    if team:
        tags.append((TEAM_REVIEWED if team.get("reviewed") else TEAM_NOT_REVIEWED, "green"))
    return tags


def render_labels(message: dict, general_label: bool = True) -> None:
    tags = label_tags(message, general_label)
    if tags:
        st.markdown('<div class="d360-tags">' + "".join(
            f'<span class="d360-tag {kind}">{html.escape(text)}</span>' for text, kind in tags) + "</div>",
            unsafe_allow_html=True)


def render_sources(sources: list[dict] | None, key: str, general_label: bool = True, web: list | None = None) -> None:
    if sources is None:
        return
    shown = [s for s in sources if str(s.get("id") or "").strip() or str(s.get("title") or "").strip()]
    cited = [s for s in shown if s.get("cited")]
    others = [s for s in shown if not s.get("cited")]
    render_web(web)
    if cited:
        with st.expander(f"Sources · {len(cited)}", expanded=False):
            st.markdown(_chips(cited), unsafe_allow_html=True)
            if others and st.toggle("Other notes checked", key=f"others_{key}"):
                st.markdown(_chips(others), unsafe_allow_html=True)
    elif others:
        with st.expander("Notes checked", expanded=False):
            st.markdown(_chips(others), unsafe_allow_html=True)


def render_quiz(message: dict, chat_id: str | None, save: bool = True) -> None:
    data, mid = message.get("quiz"), message.get("id", "new")
    if not data:
        return
    result = message.get("quiz_result")
    with st.container(border=True, key=f"quiz_{mid}"):
        st.markdown(f"**Quiz: {html.escape(data['topic'])}**")
        for i, q in enumerate(data["questions"]):
            if result:
                given, right = result["given"][i], q["answer_index"]
                mark = "✅" if given == right else "❌"
                st.markdown(f"{mark} **{i + 1}. {q['question']}**")
                st.caption(f"Your answer: {q['choices'][given]} · Correct: {q['choices'][right]}. {q['explanation']}")
            else:
                st.radio(f"{i + 1}. {q['question']}", q["choices"], index=None, key=f"quiz_{mid}_{i}")
        if result:
            st.markdown(f"**{result['score']} of {len(data['questions'])} correct**")
            return
        if st.button("Check answers", key=f"check_{mid}", type="primary"):
            picks = [st.session_state.get(f"quiz_{mid}_{i}") for i in range(len(data["questions"]))]
            if any(p is None for p in picks):
                st.warning("Answer every question first.")
                return
            given = [q["choices"].index(p) for q, p in zip(data["questions"], picks)]
            if not save:
                message["quiz_result"] = {"given": given, "score": sum(
                    g == q["answer_index"] for g, q in zip(given, data["questions"]))}
                st.rerun()
            client, uid = get_client(), current_user()["id"]
            rows = quiz.attempt_rows(data, given, uid, chat_id)
            try:
                cloud.save_quiz_attempts(client, rows)
            except Exception:
                st.error("Could not save your answers right now. Please try again.")
                return
            message["quiz_result"] = {"given": given, "score": sum(r["is_correct"] for r in rows)}
            if message.get("id"):
                try:
                    cloud.update_message_metadata(client, message["id"], {k: v for k, v in message.items()
                                                                          if k not in ("id", "role", "content")})
                except Exception:
                    pass
            st.rerun()


def render_team(team: dict | None) -> None:
    if not team:
        return
    with st.expander(f"Behind the scenes · tutor team · {team.get('total', 0)} s", expanded=False):
        for step in team.get("steps", []):
            st.markdown(f"**{step['role']}** ({step['seconds']} s) — {step['summary']}")


def speech_text(markdown_text: str) -> str:
    text = re.sub(r"```.*?```", " (code example shown on screen) ", markdown_text or "", flags=re.S)
    text = re.sub(r"\s?\[(N\d{2,4}|so\d+|[A-Za-z0-9_]+#\d+)\]", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[`*_#>|]", "", text)
    return " ".join(text.split())[:4000]


def read_aloud_button(text: str) -> None:
    import streamlit.components.v1 as components

    payload = json.dumps(speech_text(text)).replace("</", "<\\/")
    components.html(
        "<button id='speak' style='font:14px sans-serif;padding:4px 10px;border-radius:8px;"
        "border:1px solid rgba(28,36,48,.2);background:#FBF8F3;color:#1C2430;cursor:pointer'>🔊 Read aloud</button>"
        f"<script>const text = {payload}; const b = document.getElementById('speak');"
        "b.onclick = () => { const s = window.speechSynthesis;"
        " if (!s) { b.textContent = 'Read aloud is not supported in this browser'; return; }"
        " if (s.speaking) { s.cancel(); b.textContent = '🔊 Read aloud'; return; }"
        " const u = new SpeechSynthesisUtterance(text); u.lang = 'en-US';"
        " u.onend = () => { b.textContent = '🔊 Read aloud'; }; s.speak(u); b.textContent = '⏹ Stop'; };</script>",
        height=44)


def render_image_tag(info: dict | None) -> None:
    if not info:
        return
    st.caption(f"📎 {info.get('label', 'Image')} · {info.get('name', 'image')}")
    with st.expander("What I read from your image", expanded=False):
        if info.get("text"):
            st.code(info["text"], language="r" if info.get("kind") in ("error", "code") else "text")
        if info.get("description"):
            st.write(info["description"])
        if not info.get("text") and not info.get("description"):
            st.caption("Nothing readable was found in the image.")


def render_memory_note() -> None:
    st.page_link(MEMORY_PAGE, label="Memory updated · Manage", icon=":material/bookmark_added:")


def greeting(name: str | None = None) -> str:
    name = " ".join((name or "").split())[:30]
    return f"Hi {name}! What would you like to learn in R today?" if name else GREETING


def render_welcome(name: str | None = None) -> str | None:
    st.markdown('<div class="d360-welcome"></div>', unsafe_allow_html=True)
    if LOGO.endswith(".png"):
        left, mid, right = st.columns([5, 2, 5])
        mid.image(LOGO, width=72)
    st.markdown(f'<div class="d360-greeting">{html.escape(greeting(name))}</div>', unsafe_allow_html=True)
    clicked = None
    with st.container(key="examples"):
        cols = st.columns(2)
        for i, example in enumerate(EXAMPLES):
            if cols[i % 2].button(example, key=f"example_{i}", width="stretch"):
                clicked = example
    if clicked in PREFILL:
        st.session_state["_prefill_box"] = PREFILL[clicked]
        st.rerun()
    return clicked


def apply_prefill() -> None:
    if "_prefill_box" in st.session_state:
        st.session_state["chat_box"] = st.session_state.pop("_prefill_box")


def user_avatar() -> bytes:
    user = current_user()
    if not user:
        return avatar_png("G")
    return avatar_png(initials(st.session_state.get("display_name", ""), user.get("email", "")))


def ensure_profile_loaded() -> None:
    ss, user = st.session_state, current_user()
    if user and not ss.get("_profile_loaded"):
        ss["memory_on"] = cloud.memory_enabled(get_client(), user["id"])
        ss["display_name"] = cloud.display_name(get_client(), user["id"])
        ss["_profile_loaded"] = True


def open_chat(chat_id: str | None) -> None:
    ss, client = st.session_state, get_client()
    ss["cloud_chat"] = {"id": chat_id, "messages": cloud.load_messages(client, chat_id) if chat_id else []}
    uid = current_user()["id"]
    ss.setdefault("pending", {}).pop(uid, None)
    ss.setdefault("last", {}).pop(uid, None)
    ss.pop("_confirm_chat_delete", None)


def _go_to_chat(active: str) -> None:
    if active == "chat":
        st.rerun()
    st.switch_page(CHAT_PAGE)


def product_sidebar(active: str) -> None:
    ss, user, client = st.session_state, current_user(), get_client()
    ss.setdefault("cloud_chat", {"id": None, "messages": []})
    sb = st.sidebar
    sb.markdown(f'<p class="d360-brand">{PRODUCT_NAME}</p>', unsafe_allow_html=True)
    if sb.button("+ New chat", type="primary", width="stretch", key="new_chat"):
        open_chat(None)
        _go_to_chat(active)
    current_id = ss["cloud_chat"]["id"]
    for label, items in group_chats(cloud.list_chats(client)):
        sb.caption(label)
        for c in items:
            cid = c["id"]
            left, right = sb.columns([6, 1], vertical_alignment="center")
            if left.button(c["title"], key=f"chat_{cid}", width="stretch",
                           type="secondary" if cid != current_id else "primary"):
                open_chat(cid)
                _go_to_chat(active)
            with right.popover("⋯", key=f"menu_{cid}"):
                new_title = st.text_input("Rename", value=c["title"], key=f"rename_{cid}")
                if st.button("Save name", key=f"save_{cid}", width="stretch"):
                    cloud.rename_chat(client, cid, new_title)
                    st.rerun()
                if ss.get("_confirm_chat_delete") != cid:
                    if st.button("Delete chat", key=f"delete_{cid}", width="stretch"):
                        ss["_confirm_chat_delete"] = cid
                        st.rerun()
                else:
                    st.caption("Delete this chat and its messages? This cannot be undone.")
                    if st.button("Confirm delete", key=f"confirm_{cid}", type="primary", width="stretch"):
                        cloud.delete_chat(client, cid)
                        if cid == current_id:
                            open_chat(None)
                        ss.pop("_confirm_chat_delete", None)
                        st.rerun()
    sb.divider()
    sb.page_link(CHAT_PAGE, label="Chat", icon="💬")
    sb.page_link(MEMORY_PAGE, label="My memory", icon="🧠")
    sb.page_link(PROGRESS_PAGE, label="Progress", icon="📈")
    sb.page_link(SETTINGS_PAGE, label="Settings", icon="⚙️")
    sb.page_link(ABOUT_PAGE, label="About & privacy", icon="🔒")
    sb.divider()
    face, who = sb.columns([1, 5], vertical_alignment="center")
    face.image(user_avatar(), width=28)
    who.text(user["email"])
    if sb.button("Sign out", width="stretch", key="sign_out"):
        sign_out()
        st.rerun()


def guest_sidebar() -> None:
    from . import guest

    sb = st.sidebar
    sb.markdown(f'<p class="d360-brand">{PRODUCT_NAME}</p>', unsafe_allow_html=True)
    if sb.button("+ New chat", type="primary", width="stretch", key="guest_new_chat"):
        st.session_state["guest_chat"] = []
        st.rerun()
    sb.caption(f"Guest preview · {guest.session_left()} of {guest.SESSION_LIMIT} guest messages left")
    if sb.button("Create a free account", width="stretch", key="guest_sign_up"):
        leave_guest()
        st.rerun()
    sb.divider()
    sb.page_link(GUEST_CHAT_PAGE, label="Chat", icon="💬")
    sb.page_link(ABOUT_PAGE, label="About & privacy", icon="🔒")


def setup_page(active: str) -> None:
    st.set_page_config(page_title=PRODUCT_NAME, page_icon=LOGO, layout="centered")
    inject_css()
    if current_user() is None:
        st.info("You are signed out.")
        st.stop()
    ensure_profile_loaded()
    product_sidebar(active)
