"""The setup page we show when the public app is missing the settings accounts need.

We name only the missing setting names, never the values.
"""
from __future__ import annotations

import streamlit as st

from .auth import SUPABASE, backend, start_guest
from .config import setting
from .paths import logo

REQUIRED_FOR_ACCOUNTS = ["SUPABASE_URL", "SUPABASE_ANON_KEY"]
RECOMMENDED = {"OPENAI_API_KEY": "AI answers, memory, quizzes, voice and images",
               "TAVILY_API_KEY": "web search"}


# The lab on SQLite does not need these. On the public app, a missing name sends people to the setup page.
def missing_required() -> list[str]:
    if backend() != SUPABASE:
        return []
    return [name for name in REQUIRED_FOR_ACCOUNTS if not setting(name)]


def missing_recommended() -> list[str]:
    return [name for name in RECOMMENDED if not setting(name)]


# We name the missing settings and never their values.
def setup_page() -> None:
    st.set_page_config(page_title="Data360 R Tutor", page_icon=logo(), layout="centered")
    st.title("Data360 R Tutor")
    st.error("The tutor isn't set up yet: some settings are not configured, so accounts are switched off.")
    st.markdown("Missing settings (add them in the app's secrets): " +
                ", ".join(f"`{name}`" for name in missing_required()))
    st.caption("You can still try the tutor as a guest.")
    if st.button("Try it as a guest"):
        start_guest()
        st.rerun()
    st.page_link("product/about.py", label="About & privacy", icon=":material/lock:")
