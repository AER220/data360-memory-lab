"""Settings.

The display name is for the greeting only. Memory on or off is stored on the profile so it survives
a new browser. Deletes ask for a second click.
"""
import streamlit as st

from data360 import cloud
from data360.auth import current_user, get_client, reset_user_state, sign_out
from data360.product_ui import setup_page

setup_page("settings")
ss = st.session_state
user, client = current_user(), get_client()

st.title("Settings")


def _memory_changed():
    ss["memory_on"] = ss["_settings_memory"]
    cloud.set_memory_enabled(client, user["id"], ss["memory_on"])


# Saved for the greeting only. The name is not sent to the model.
def _name_changed():
    ss["display_name"] = cloud.set_display_name(client, user["id"], ss["_settings_name"])


st.subheader("Your name")
st.text_input("What should the tutor call you?", value=ss.get("display_name", ""), key="_settings_name",
              max_chars=30, on_change=_name_changed, help="Used in the greeting. It is never sent to the AI.")

st.subheader("Memory")
st.toggle("Remember things about me between chats", value=ss.get("memory_on", True), key="_settings_memory",
          on_change=_memory_changed)


def _read_aloud_changed():
    ss["read_aloud"] = ss["_read_aloud"]


st.subheader("Voice")
st.toggle("Read answers aloud", value=ss.get("read_aloud", False), key="_read_aloud", on_change=_read_aloud_changed)
st.caption("Adds a 🔊 button under each answer. It uses your browser's built-in voice, so it's free and nothing is "
           "sent anywhere. To ask by voice, tap the microphone in the chat box.")

st.subheader("Usage")
st.write(f"{cloud.messages_today(client, user['id'])} of {cloud.DAILY_LIMIT} messages today · resets at midnight UTC.")

st.subheader("Account")
st.text(user["email"])
if st.button("Sign out", key="settings_sign_out"):
    sign_out()
    st.rerun()

st.subheader("Privacy")
if ss.get("_privacy_msg"):
    st.success(ss.pop("_privacy_msg"))
p1, p2 = st.columns(2)
if p1.button("Delete all my data", width="stretch"):
    ss["_confirm_privacy"] = "data"
if p2.button("Delete my account", width="stretch"):
    ss["_confirm_privacy"] = "account"
confirm = ss.get("_confirm_privacy")
# Deleting is two steps, so a mis-click on the first button does not wipe the account.
if confirm == "data":
    st.warning("This deletes all your chats, messages, memories, memory log and quiz attempts. "
               "Your account stays. This cannot be undone.")
    if st.button("Yes, delete all my data", type="primary"):
        try:
            cloud.delete_my_data(client)
        except Exception:
            st.error("Could not delete your data. Please try again.")
        else:
            reset_user_state()
            ss["_privacy_msg"] = "All your data was deleted."
            st.rerun()
elif confirm == "account":
    st.warning("This deletes your account and everything in it. This cannot be undone.")
    if st.button("Yes, delete my account", type="primary"):
        try:
            cloud.delete_my_account(client)
        except Exception:
            st.error("Could not delete your account. Please try again.")
        else:
            sign_out()
            st.rerun()
if confirm and st.button("Cancel"):
    ss.pop("_confirm_privacy", None)
    st.rerun()
