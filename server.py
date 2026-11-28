import os

import streamlit as st

from data360.cookie_routes import ROUTES

os.environ.setdefault("DATA360_SERVER_ROUTES", "1")

app = st.App("app.py", routes=ROUTES)
