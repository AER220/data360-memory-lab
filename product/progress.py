"""Progress page.

Saved quizzes and memories become a short picture: how many answers were right, which topics are
weak, and up to three things to practise next. A new learner gets an empty state with a way in.
"""
import altair as alt
import pandas as pd
import streamlit as st

from data360 import cloud
from data360 import progress as prog
from data360.auth import current_user, get_client
from data360.product_ui import CHART_BLUE, CHAT_PAGE, MEMORY_PAGE, request_quiz, setup_page, tag_chips
from data360.ui import manager

setup_page("progress")
uid, client = current_user()["id"], get_client()
mm = manager()

attempts = cloud.quiz_attempts(client, uid)
records = mm.store.list(uid)
current = [m for m in records if mm.is_valid(m)]
used = cloud.messages_today(client, uid)

summary = prog.quiz_summary(attempts)
accuracy = prog.topic_accuracy(attempts)
studied = prog.studied_topics(current, attempts)
mistake_groups = prog.mistakes(records)
profile = prog.profile_card(current)
suggestions = prog.practise_next(accuracy, mistake_groups, studied)


def _chart(chart) -> alt.Chart:
    return chart.configure_view(strokeWidth=0).configure_axis(grid=True, gridColor="#E6E1D8", domain=False,
                                                              labelColor="#4A5260", titleColor="#4A5260",
                                                              tickColor="#E6E1D8")


st.title("Your progress")

if not attempts and not current:
    with st.container(border=True):
        st.markdown("#### Your progress shows up here as you chat and take quizzes")
        st.write("Ask the tutor anything about R, or try a short quiz to see where you stand.")
        c1, c2 = st.columns(2)
        c1.page_link(CHAT_PAGE, label="Start chatting", icon=":material/chat:")
        if c2.button("Take a quick quiz", key="empty_quiz", type="primary"):
            request_quiz("R basics")
    st.progress(min(used / cloud.DAILY_LIMIT, 1.0), text=f"{used} of {cloud.DAILY_LIMIT} messages today")
    st.stop()

m1, m2, m3, m4 = st.columns(4)
m1.metric("Quiz answers", summary["answered"])
m2.metric("Correct", f"{summary['percent']}%" if summary["answered"] else "–")
m3.metric("Topics studied", len(studied))
with m4:
    st.caption("Today")
    st.progress(min(used / cloud.DAILY_LIMIT, 1.0), text=f"{used} of {cloud.DAILY_LIMIT} messages")

st.subheader("Practise next")
if suggestions:
    cols = st.columns(len(suggestions))
    for i, (col, s) in enumerate(zip(cols, suggestions)):
        with col.container(border=True):
            st.markdown(f"**{s['label']}**")
            st.caption(s["reason"])
            if st.button("Quiz me", key=f"practise_{i}", type="primary", width="stretch"):
                request_quiz(s["label"])
else:
    st.caption("Take a few quizzes and keep chatting; suggestions appear here once there is enough to go on.")

st.subheader("Quiz results")
if attempts:
    # A few quizzes are clearer one by one. After ten we plot by day, so the line does not turn into a comb.
    mode, points = prog.trend(attempts)
    if mode == "session":
        df = pd.DataFrame([{"Quiz": p["number"], "Correct (%)": p["percent"], "Topic": p["label"],
                            "Score": f"{p['correct']} of {p['answered']}", "Date": p["start"].strftime("%b %d")}
                           for p in points])
        x = alt.X("Quiz:O", title="Quiz", axis=alt.Axis(labelAngle=0))
        title, tip = "% correct per quiz", ["Quiz", "Topic", "Score", "Date"]
    else:
        df = pd.DataFrame([{"Day": pd.Timestamp(p["day"]), "Correct (%)": p["percent"],
                            "Score": f"{p['correct']} of {p['answered']}"} for p in points])
        x = alt.X("Day:T", title=None, axis=alt.Axis(format="%b %d"))
        title, tip = "% correct per day (last 30 days)", [alt.Tooltip("Day:T", format="%b %d"), "Score"]
    y = alt.Y("Correct (%):Q", scale=alt.Scale(domain=[0, 100]), title="% correct",
              axis=alt.Axis(values=[0, 25, 50, 75, 100]))
    base = alt.Chart(df).encode(x=x, y=y, tooltip=tip + ["Correct (%)"])
    line = base.mark_line(color=CHART_BLUE, strokeWidth=2)
    dots = base.mark_point(color=CHART_BLUE, filled=True, size=80)
    st.markdown(f"**{title}**")
    st.altair_chart(_chart((line + dots).properties(height=220)), width="stretch")
    last = points[-1]
    st.caption(f"{len(points)} {'quizzes' if mode == 'session' else 'days'} shown. Most recent: "
               f"{last['percent']}% correct ({last['correct']} of {last['answered']}).")

    shown = accuracy[:5]
    bars = pd.DataFrame([{"Topic": t["label"], "Correct (%)": t["percent"],
                          "Score": f"{t['correct']} of {t['answered']}"} for t in shown])
    st.markdown("**Weakest topics**")
    chart = alt.Chart(bars).mark_bar(color=CHART_BLUE, cornerRadiusEnd=4, height=18).encode(
        x=alt.X("Correct (%):Q", scale=alt.Scale(domain=[0, 100]), title="% correct",
                axis=alt.Axis(values=[0, 25, 50, 75, 100])),
        y=alt.Y("Topic:N", sort=None, title=None),
        tooltip=["Topic", "Score", "Correct (%)"]).properties(height=max(60, 34 * len(shown)))
    st.altair_chart(_chart(chart), width="stretch")
    st.caption("; ".join(f"{t['label']}: {t['percent']}% ({t['correct']} of {t['answered']})" for t in shown)
               + f". Topics under {prog.WEAK_PERCENT}% with at least {prog.WEAK_MIN_ANSWERS} answers are suggested above.")
else:
    st.caption("Take a quiz to see your results here.")

st.subheader("Topics and mistakes")
t1, t2 = st.columns(2)
with t1:
    st.markdown("**Topics studied**")
    if studied:
        st.markdown(tag_chips([f"{t['label']} · {t['last'].strftime('%b %d')}" for t in studied[:12]]),
                    unsafe_allow_html=True)
    else:
        st.caption("Topics you work on in chat appear here.")
with t2:
    st.markdown("**Recurring mistakes**")
    if mistake_groups:
        for g in mistake_groups[:4]:
            st.markdown(f"{g['label']} (×{g['count']})")
            st.caption(g["examples"][0])
    else:
        st.caption("No mistakes recorded. Errors you ask about appear here.")

head, link = st.columns([3, 1], vertical_alignment="bottom")
head.subheader("What your tutor knows about you")
link.page_link(MEMORY_PAGE, label="Manage in My memory", icon=":material/bookmark:")
rows = [("Level", profile["level"]), ("Goal", profile["goal"]),
        ("Preferences", " · ".join(profile["preferences"])), ("Setup", profile["setup"])]
with st.container(border=True):
    if any(value for _, value in rows):
        for name, value in rows:
            if value:
                a, b = st.columns([1, 4])
                a.markdown(f"**{name}**")
                b.write(value)
    else:
        st.caption("Nothing yet. Tell the tutor about your level, goals or how you like answers, and it will "
                   "remember.")
