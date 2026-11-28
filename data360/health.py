from __future__ import annotations

import time

import streamlit as st

from .auth import SUPABASE, backend
from .config import setting
from .paths import logo

REQUIRED_FOR_ACCOUNTS = ["SUPABASE_URL", "SUPABASE_ANON_KEY"]
RECOMMENDED = {"OPENAI_API_KEY": "AI answers, memory, quizzes, voice and images",
               "TAVILY_API_KEY": "web search"}


def missing_required() -> list[str]:
    if backend() != SUPABASE:
        return []
    return [name for name in REQUIRED_FOR_ACCOUNTS if not setting(name)]


def missing_recommended() -> list[str]:
    return [name for name in RECOMMENDED if not setting(name)]


def setup_page() -> None:
    st.set_page_config(page_title="Data360 R Tutor", page_icon=logo(), layout="centered")
    st.title("🧠 Data360 R Tutor")
    st.error("The tutor isn't set up yet: some settings are not configured, so accounts are switched off.")
    st.markdown("Missing settings (add them in the app's secrets): " +
                ", ".join(f"`{name}`" for name in missing_required()))
    st.caption("You can still look around with the demo.")
    if st.button("Try the demo"):
        st.session_state["demo_mode"] = True
        st.session_state["_demo_seen"] = time.time()
        st.rerun()
    st.page_link("product/about.py", label="About & privacy", icon="🔒")
