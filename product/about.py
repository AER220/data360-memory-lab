"""About and privacy, readable before anyone signs in.

We say what is stored, what a guest session keeps (nothing they type), and how to delete data or the account.
"""
import streamlit as st

from data360.auth import current_user, in_guest_mode
from data360.cloud import DAILY_LIMIT
from data360.paths import logo
from data360.product_ui import ensure_profile_loaded, guest_sidebar, inject_css, product_sidebar

st.set_page_config(page_title="About & privacy · Data360 R Tutor", page_icon=logo(), layout="centered")
inject_css()
if current_user():
    ensure_profile_loaded()
    product_sidebar("about")
elif in_guest_mode():
    guest_sidebar()

st.title("About & privacy")
st.markdown("""
**Data360 R Tutor** is an R study companion for IST 688 at Syracuse University. It answers R and data
questions, cites our verified course notes where it can, and remembers what helps you learn, so you don't
have to repeat yourself every time.

### What we store
- **Your account:** your email address. Your password is handled by our sign-in provider (Supabase); we never see it.
- **Your chats:** the questions you ask and the tutor's answers, so you can reopen past chats.
- **Your memory:** short notes about you that the tutor saves, such as your level, goals, preferences and
  recurring mistakes, with a history of changes. You can see, edit and delete every one in **My memory**.
- **Your quiz answers:** so the Progress page can show how you're doing.
- **Usage counts:** how many messages you send each day (the limit is {limit} a day, so the service stays free).
- **Settings:** whether memory is on, and the name you'd like the tutor to use, if you give one (it is only
  shown in the greeting and never sent to the AI).
- **A sign-in cookie, only if you tick "Keep me signed in":** it keeps you signed in on that browser for up to
  7 days and is removed when you sign out.

### Guests
"Try it as a guest" uses a fictional sample learner, Sam. Nothing a guest types is saved, and guests get a few
messages per visit.

### What we never store
- **Images and voice recordings.** We keep only the text the tutor read from an image, with personal details
  such as email addresses and user names hidden. Recordings are turned into text and then discarded.
- **Passwords, API keys, grades, health details or other people's names** in your memory. These are filtered
  out before anything is saved.
- **Your account id in AI prompts.** The AI only ever sees you as "me".

### What is sent to AI services
To answer you, your question, the relevant notes from your memory, matching course notes and the recent part of
the chat are sent to **OpenAI**. Images are sent to OpenAI to be read, and voice recordings to be transcribed.
If web search is used, the search words are sent to **Tavily**. See
[OpenAI's API data policy](https://openai.com/enterprise-privacy/) for how OpenAI handles API data.

### How to delete your data
Go to **Settings → Privacy**:
- **Delete all my data** removes your chats, messages, memories, memory log and quiz answers. Your account stays.
- **Delete my account** removes your account and everything in it.
You can also turn memory off at any time in **Settings**.

### About the AI
Answers are written by an AI model. They can be wrong, so check anything important with your instructor or R's
own help (for example `?mean`). When an answer uses our course notes it cites them, like **[N004]**, and answers
that don't come from the notes are labelled **General knowledge, not from course notes**.

### Contact
Edouard Agbor, eagbor@syr.edu
""".format(limit=DAILY_LIMIT))
