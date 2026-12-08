"""My memory.

Current memories are grouped so a learner can read, edit or delete each one. An edit keeps history.
The developer view, only for emails we list, shows the last prompt and what was retrieved.
"""
import pandas as pd
import streamlit as st

from data360 import session_cookie
from data360.auth import current_user
from data360.product_ui import is_developer, setup_page
from data360.timeutil import parse
from data360.ui import manager

GROUPS = [("semantic", "About you"), ("episodic", "Things you worked on"), ("procedural", "What helps you learn")]

setup_page("memory")
ss = st.session_state
uid = current_user()["id"]
mm = manager()

st.title("My memory")
st.caption("What your tutor remembers about you. Nothing is saved unless you choose Remember.")
if not ss.get("memory_on", True):
    st.info("Memory is off, so nothing new is remembered and nothing below is used in answers. "
            "You can turn it back on in Settings.")

try:
    records = mm.store.list(uid)
except Exception:
    st.error("Could not load your memory right now. Please try again.")
    st.stop()
current = [m for m in records if mm.is_valid(m)]

if not current:
    st.markdown("Your tutor doesn't remember anything yet. When you share something useful in a chat, "
                "it asks **Remember this?** first.")

for mtype, label in GROUPS:
    items = sorted((m for m in current if m.memory_type == mtype), key=lambda m: m.created_at, reverse=True)
    if not items:
        continue
    st.subheader(label)
    for m in items:
        mid = m.memory_id
        with st.container(border=True, key=f"mem_{mid}"):
            c1, c2, c3 = st.columns([8, 1, 1], vertical_alignment="center")
            c1.markdown(m.text)
            c1.caption(parse(m.created_at).strftime("%b %d, %Y"))
            # An edit keeps history: the store closes this version and writes a new current one.
            with c2.popover("✎", key=f"edit_{mid}", help="Edit"):
                new_text = st.text_area("Edit memory", m.text, key=f"text_{mid}")
                if st.button("Save", key=f"save_{mid}", type="primary"):
                    try:
                        mm.correct(mid, new_text)
                    except Exception:
                        st.error("Could not save this edit right now. Please try again.")
                    else:
                        st.rerun()
            if c3.button("🗑", key=f"del_{mid}", help="Delete"):
                ss["_confirm_mem_delete"] = mid
                st.rerun()
            if ss.get("_confirm_mem_delete") == mid:
                st.warning("Delete this memory? This cannot be undone.")
                a, b = st.columns(2)
                if a.button("Delete", key=f"confirm_{mid}", type="primary", width="stretch"):
                    mm.delete(mid)
                    ss.pop("_confirm_mem_delete", None)
                    st.rerun()
                if b.button("Cancel", key=f"cancel_{mid}", width="stretch"):
                    ss.pop("_confirm_mem_delete", None)
                    st.rerun()

# Hidden unless this email is listed. Useful in a demo, and not part of the learner's own page.
if is_developer():
    with st.expander("Developer view"):
        last = ss.get("last", {}).get(uid)
        if last:
            st.markdown(f"**Answered by:** {last.get('answered_by', '')}")
            ctx = last.get("ctx")
            if ctx is None:
                st.caption("Memory was off or unavailable for the last answer.")
            else:
                st.markdown("**Profile added to every prompt**")
                st.dataframe(pd.DataFrame([{"kind": "preference" if m in ctx.preferences else "fact", "id": m.memory_id,
                                            "text": m.text} for m in ctx.profile]), width="stretch", hide_index=True)
                st.markdown(f"**Retrieved memories** (max {mm.policy.k}; score = relevance + {mm.policy.w_rec} x recency + "
                            f"{mm.policy.w_imp} x importance)")
                st.dataframe(pd.DataFrame([r.row() for r in ctx.memories]), width="stretch", hide_index=True)
            if last.get("refs"):
                st.markdown("**Reference notes given to the model**")
                st.dataframe(pd.DataFrame([{"id": r["chunk_id"], "kind": r.get("kind"), "title": r.get("title", ""),
                                            "sim": r.get("similarity")} for r in last["refs"]]),
                             width="stretch", hide_index=True)
            st.markdown("**Tools used in the last answer**")
            if last.get("tools"):
                st.dataframe(pd.DataFrame([{"tool": t["tool"], "input": str(t["input"]), "result": t["result"],
                                            "ms": t["ms"]} for t in last["tools"]]), width="stretch", hide_index=True)
            else:
                st.caption("No tools were used.")
            if last.get("team"):
                st.markdown("**Tutor team steps in the last answer**")
                st.dataframe(pd.DataFrame(last["team"]["steps"]), width="stretch", hide_index=True)
            st.markdown("**Exact prompt**")
            st.code(str(last["prompt"]), language="text")
        else:
            st.caption("Ask something in Chat to see what was retrieved and the exact prompt.")
        st.markdown("**Sign-in session**")
        st.dataframe(pd.DataFrame([session_cookie.diagnostics()]), width="stretch", hide_index=True)
        st.markdown("**All records, including history**")
        st.dataframe(pd.DataFrame([{"id": m.memory_id, "state": "current" if mm.is_valid(m) else
                                    ("superseded" if m.valid_to else m.status), "type": m.memory_type, "text": m.text}
                                   for m in records]), width="stretch", hide_index=True)
        st.markdown("**Memory log**")
        st.dataframe(pd.DataFrame(mm.store.audit(uid)), width="stretch", hide_index=True)
