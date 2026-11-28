import streamlit as st

from data360 import cloud
from data360.auth import current_user, get_client
from data360.product_ui import setup_page
from data360.ui import manager

setup_page("progress")
uid, client = current_user()["id"], get_client()
mm = manager()

st.title("Your progress")
c1, c2, c3 = st.columns(3)
c1.metric("Chats", len(cloud.list_chats(client)))
c2.metric("Memories", len([m for m in mm.store.list(uid) if mm.is_valid(m)]))
c3.metric("Messages today", f"{cloud.messages_today(client, uid)} of {cloud.DAILY_LIMIT}")
st.info("Quizzes and progress by topic are coming soon.")
