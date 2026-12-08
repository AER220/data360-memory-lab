"""Shared Streamlit helpers (sidebar, cached manager)."""
# Shared Streamlit pieces used by every page: the cached memory manager and the sidebar, including
# the model switch.
from __future__ import annotations

import hmac
import re

import streamlit as st

from . import datasets
from .answer import (DEFAULT_MODELS, KEY_NAMES, LABELS, MEMORY_NOTE, OFFLINE, STRONGER_MODELS, available_providers,
                     default_model, default_provider, describe)
from .auth import account_sidebar, current_user, get_client
from .config import load_dotenv, setting
from .embeddings import OpenAIEmbedder
from .memory import MemoryManager, Policy
from .paths import db_path
from .store import MemoryStore
from .supabase_store import MIN_SIMILARITY, SupabaseStore

# Read .env once when any page imports this module.
load_dotenv()

# Shown on every page: all learners are fictional and real student data must not be typed in.
DISCLAIMER = ("All learners in this app are fictional (synthetic). Reference material is real public documentation "
              "and public Stack Overflow questions. Do not type real names, grades, NetIDs or classmates' work.")


# The dropdown entry that opens the "new user" name box on the Chat page.
NEW_USER = "+ new learner"
# Demo learners from the shipped synthetic datasets: syn_L01 to syn_L03 and syn_G001 onward.
DEMO_ID = re.compile(r"^syn_(L|G)\d+$")


# A user id is a short pseudonym: letters, numbers, _ and -, at most 30 characters. Anything else is
# dropped, so a name can never break the page or the database query.
def clean_user_id(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", (raw or "").strip().replace(" ", "_"))[:30]


# The learners shown in the dropdowns: the demo learners in the store plus the users created in this
# browser session. Other classmates' users stay out of the list.
def visible_learners(mm: MemoryManager, my_users: list[str] | None = None) -> list[str]:
    user = current_user()
    if user:
        return [user["id"]]
    demo = [lid for lid in mm.store.learners() if DEMO_ID.match(lid)]
    mine = [u for u in (my_users or []) if u and u not in demo]
    return demo + mine


# Destructive lab buttons stay off until this browser session has matched the admin password.
def is_admin() -> bool:
    if not setting("DATA360_ADMIN_KEY"):
        return False
    return bool(st.session_state.get("admin_ok"))


def admin_login() -> bool:
    key = setting("DATA360_ADMIN_KEY")
    if not key:
        return False
    if not st.session_state.get("admin_ok"):
        typed = st.sidebar.text_input("Admin password", type="password", key="_admin_pw")
        # compare_digest so a wrong password does not leak the key through timing.
        if typed and hmac.compare_digest(typed.encode("utf-8"), key.encode("utf-8")):
            st.session_state["admin_ok"] = True
    if st.session_state.get("admin_ok"):
        st.sidebar.caption("Admin mode on.")
    return is_admin()


# cache_resource keeps one MemoryManager per database file for the whole server, so the embedder is
# fitted once, not on every rerun.
@st.cache_resource(show_spinner="Opening the memory store and fitting local embeddings ...")
def get_manager(path: str) -> MemoryManager:
    return MemoryManager(MemoryStore(path))


# Pages call this to get the shared manager for the configured database.
# A signed-in learner gets their own Supabase store. The lab pages share one SQLite file.
def manager() -> MemoryManager:
    user = current_user()
    if user is None:
        return get_manager(str(db_path()))
    ss = st.session_state
    if ss.get("sb_manager") is None:
        ss["sb_manager"] = MemoryManager(SupabaseStore(get_client(), user["id"]), OpenAIEmbedder(),
                                         Policy(min_rel=MIN_SIMILARITY))
    return ss["sb_manager"]


# Loads a synthetic dataset; we delete those learners first so loading twice does not duplicate
# memories.
def load_dataset_into_store(mm: MemoryManager, name: str, replace: bool = True) -> dict:
    events, _ = datasets.load_dataset(name)
    if replace:
        for lid in sorted({e["learner_id"] for e in events}):
            mm.store.delete_learner(lid)
    return mm.load_events(events)


# The sidebar is the same on every page: store size, dataset buttons, reset, embedder and the model
# switch.
def sidebar(mm: MemoryManager) -> None:
    account_sidebar()
    st.sidebar.markdown("### Data360-Memory")
    st.sidebar.caption("Building Human-Centered AI Applications, Syracuse University. Long-term memory lab.")
    n = mm.store.count()
    st.sidebar.metric("Memories in store", n, help=f"SQLite file: {mm.store.path}")
    admin = current_user() is None and admin_login()
    if admin and st.sidebar.button("Load course set (3 learners)", width="stretch", help="3 hand-written learners, 28 events (from the proposal)"):
        r = load_dataset_into_store(mm, "canonical")
        # We keep the message in session state because st.rerun() would otherwise wipe it.
        st.session_state["load_msg"] = f"Course set: saved {r['saved']}, skipped {r['skipped']} distractors."
        st.rerun()
    if admin and st.sidebar.button("Load generated learners", width="stretch", help="Seeded synthetic learners (data/synthetic/generated_events.jsonl)"):
        r = load_dataset_into_store(mm, "generated")
        st.session_state["load_msg"] = f"Generated set: saved {r['saved']}, skipped {r['skipped']} distractors."
        st.rerun()
    if st.session_state.get("load_msg"):
        st.sidebar.success(st.session_state["load_msg"])
    # Reset also clears the chat, so no reply refers to memories that no longer exist.
    if admin and st.sidebar.button("Reset all memories", type="secondary", width="stretch"):
        mm.store.clear()
        st.session_state.pop("load_msg", None)
        st.session_state.pop("chat", None)
        st.rerun()
    st.sidebar.divider()
    st.sidebar.caption(f"Embeddings: **{mm.embedder.name}** (local, no key)")
    llm_selector()


# Returns the provider and model picked in the sidebar. The Chat page calls this right before
# replying.
def llm_choice() -> tuple[str, str]:
    """(provider, model) currently picked in the sidebar; shared by every page through session state."""
    ss = st.session_state
    avail = available_providers()
    # If the saved choice is no longer available (for example a key was removed), go back to the
    # default.
    if ss.get("llm_provider") not in avail:
        ss["llm_provider"] = default_provider()
    p = ss["llm_provider"]
    model = (ss.get("llm_models", {}).get(p) or "").strip() or default_model(p)
    return p, model


# The live model switch. Streamlit forgets widget values when you change page, so we copy each choice
# into our own session keys and rebuild the widget from them.
def llm_selector() -> None:
    """Sidebar model switch. Values live in plain session keys (not widget keys) so they survive page changes."""
    ss = st.session_state
    ss.setdefault("llm_models", {})
    avail = available_providers()
    p, _ = llm_choice()

    # Called when the learner picks a provider; stores it under a key Streamlit will not clean up.
    def _set_provider():
        ss["llm_provider"] = ss["_llm_provider_widget"]

    st.sidebar.markdown("**Reply model**")
    st.sidebar.selectbox("Provider", avail, index=avail.index(p), format_func=lambda k: LABELS.get(k, k),
                         key="_llm_provider_widget", on_change=_set_provider,
                         help="Only providers whose API key is configured are listed. Keys are never shown.")
    p = ss["llm_provider"]
    # Tell the user which providers are hidden and which key would enable them, without ever showing a
    # key.
    missing = [LABELS[k] for k, name in KEY_NAMES.items() if k not in avail]
    if missing:
        st.sidebar.caption("Not configured: " + ", ".join(
            f"{LABELS[k]} (add {KEY_NAMES[k]})" for k in KEY_NAMES if k not in avail) + ".")
    if p != OFFLINE:
        # One model box per provider, so switching back and forth keeps each provider's model name.
        wkey = f"_llm_model_widget_{p}"

        def _set_model():
            ss["llm_models"][p] = ss[wkey].strip()

        st.sidebar.text_input("Model name (optional)", value=ss["llm_models"].get(p, ""), key=wkey,
                              placeholder=default_model(p) or DEFAULT_MODELS.get(p, ""), on_change=_set_model,
                              help=f"Leave empty for the default ({default_model(p)})."
                              + (f" For stronger but pricier answers try {STRONGER_MODELS[p]}." if p in STRONGER_MODELS else ""))
        _, model = llm_choice()
        # Privacy notice: with a cloud model, the question, memories and excerpts leave the app.
        st.sidebar.warning(f"LLM: {describe(p, model)}. Questions, memories and reference excerpts "
                           "are sent to this provider.")
    else:
        st.sidebar.info("LLM: off. Replies use the offline template; nothing leaves the app.")
    st.sidebar.caption(MEMORY_NOTE)
