"""Colours and CSS for the product look.

We hide Streamlit's own menu and footer, style the sign-in card and the starter cards, and tighten
the layout on a narrow screen.
"""
from __future__ import annotations

import streamlit as st

BLUE = "#2563C0"
GREEN = "#2CC69A"

# st-key- names come from the key= we pass to Streamlit containers. The narrow-screen rules kick in under 640px.
CSS = """
<style>
#MainMenu, footer, [data-testid="stDecoration"] {visibility: hidden; height: 0;}
.block-container {max-width: 820px; padding-top: 2rem;}
.d360-welcome {text-align: center; margin: 2rem 0 0.6rem 0;}
.d360-greeting {text-align: center; font-size: 1.55rem; font-weight: 600; margin: 0.4rem 0 1.4rem 0; color: #1C2430;}
.d360-brand {font-size: 1.1rem; font-weight: 700; margin-bottom: 0;}
.d360-tagline {text-align: center; color: #4A5260; margin: -0.4rem 0 1.4rem 0;}
.st-key-signin_head h1 {text-align: center; font-size: 2rem;}
.st-key-signin_card {background: #FFFFFF; border-radius: 18px !important; border: 1px solid #E2E8F2 !important;
    box-shadow: 0 6px 24px rgba(37, 99, 192, 0.10); padding: 0.6rem 0.8rem;}
.st-key-guest_area {text-align: center;}
[class*="st-key-starter_"] {background: #FFFFFF; border-radius: 16px !important; border: 1px solid #D6E2F5 !important;
    box-shadow: 0 2px 10px rgba(37, 99, 192, 0.07); transition: transform .12s ease, border-color .12s ease;}
[class*="st-key-starter_"]:hover {border-color: #2563C0 !important; transform: translateY(-1px);}
[class*="st-key-starter_"] button {border: none; background: transparent; padding: 0; justify-content: flex-start;
    font-weight: 600; color: #1C2430;}
[class*="st-key-starter_"] button:hover {color: #2563C0; background: transparent;}
[class*="st-key-starter_"] [data-testid="stCaptionContainer"] {margin-top: -0.4rem;}
.d360-chips, .d360-tags {display: flex; flex-wrap: wrap; gap: 0.35rem; margin: 0.25rem 0 0.35rem 0;}
.d360-chip {display: inline-block; padding: 0.12rem 0.6rem; border-radius: 999px; font-size: 0.78rem;
    border: 1px solid #D6E2F5; background: #F3F7FD; color: #1C2430; text-decoration: none;}
.d360-chip:hover {border-color: #2563C0; color: #2563C0;}
.d360-tag {display: inline-block; padding: 0.05rem 0.55rem; border-radius: 999px; font-size: 0.72rem;
    line-height: 1.5; border: 1px solid #E3E6EB; background: #F6F7F9; color: #4A5260;}
.d360-tag.blue {border-color: #D6E2F5; background: #EEF3FB; color: #1F4E96;}
.d360-tag.green {border-color: #C9EBDD; background: #EAF7F1; color: #1E6B53;}
[data-testid="stChatMessage"] {padding: 0.6rem 0.4rem;}
[data-testid="stChatInput"] {border-radius: 18px; box-shadow: 0 4px 16px rgba(28, 36, 48, 0.08);}
[data-testid="stChatInput"] input[type="file"] {position: absolute !important; width: 1px !important;
    height: 1px !important; opacity: 0 !important; overflow: hidden !important; clip: rect(0 0 0 0) !important;}
section[data-testid="stSidebar"] .stButton button {justify-content: flex-start; text-align: left;}
.st-key-account_area {position: sticky; bottom: 0; padding: 0.5rem 0 0.75rem 0; background: inherit;
    border-top: 1px solid #E2E8F2;}
@media (max-width: 640px) {
  .block-container {padding: 1rem 0.75rem 6rem 0.75rem;}
  .d360-welcome {margin-top: 1rem;}
  .d360-greeting {font-size: 1.25rem; margin-bottom: 1rem;}
  .st-key-signin_head h1 {font-size: 1.6rem;}
}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
