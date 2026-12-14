"""Server entry for the public app.

Streamlit Community Cloud runs this file. We wrap app.py in st.App so the keep-me-signed-in
cookie can be set by our own routes, as an HttpOnly cookie the page script cannot read.
"""
import os

import streamlit as st

from data360.cookie_routes import ROUTES

os.environ.setdefault("DATA360_SERVER_ROUTES", "1")

app = st.App("app.py", routes=ROUTES)
