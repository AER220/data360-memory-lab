"""Data360-Memory. Run with:  streamlit run app.py

This is the Streamlit entry the pages hang off. We choose the sign-in screen, the setup
screen, the product or the academic lab before any page runs.
"""
# Entry point of the Streamlit app. Streamlit Community Cloud is set to run this file.
import streamlit as st

from data360.auth import account_page, ensure_fresh, restore_session
from data360.health import setup_page
from data360.navigation import ABOUT_PAGE, GUEST, PRODUCT, SETUP, SIGN_IN, nav_mode, page_specs
from data360.paths import LOGO_FILE, logo
from data360.session_cookie import sync

# Page settings are set once here, in the entry point, before any page runs.
st.set_page_config(page_title="Data360-Memory", page_icon=logo(), layout="wide")
if LOGO_FILE.exists():
    st.logo(str(LOGO_FILE), size="large")
restore_session()
ensure_fresh()
sync()
# We list the pages explicitly with st.navigation so their order, titles and icons are fixed, instead
# of depending on file names.
mode = nav_mode()
about = st.Page(ABOUT_PAGE[0], title=ABOUT_PAGE[1], icon=ABOUT_PAGE[2])
if mode == SIGN_IN:
    nav = st.navigation([st.Page(account_page, title="Sign in", icon=":material/login:", default=True), about])
elif mode == SETUP:
    nav = st.navigation([st.Page(setup_page, title="Setup", icon=":material/build:", default=True), about])
else:
    nav = st.navigation([st.Page(path, title=title, icon=icon, default=default)
                         for path, title, icon, default in page_specs(mode)],
                        position="hidden" if mode in (PRODUCT, GUEST) else "sidebar")
# Run whichever page the user selected. Every page draws the shared sidebar, including the model
# switch.
nav.run()
