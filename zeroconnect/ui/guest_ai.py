"""Host-controlled model selection, source selection, and draft review."""

from __future__ import annotations

import streamlit as st

from zeroconnect.guest import assistant
from zeroconnect.guest.session import GuestAccessError

from .common import panel_header


def render(session, snapshot: dict) -> None:
    panel_header("Local AI", "Generate a private draft from material you choose, then decide whether to share it.")
    state = st.session_state.get("room_ai_state")
    if state is None or state["room"] != session.browser_host_token:
        state = {"room": session.browser_host_token, "models": [], "draft": None}
        st.session_state["room_ai_state"] = state

    requests = {row["id"]: row for row in snapshot["requests"]}
    if requests:
        chosen = st.selectbox("Guest AI request", ["", *requests],
                              format_func=lambda key: f"{requests[key]['author']} · {requests[key]['text']}" if key else "No request selected")
        if chosen:
            st.text(requests[chosen]["text"])
            if st.button("Dismiss request"):
                session.dismiss_request(chosen)
                st.rerun()
    else:
        chosen = ""

    if st.button("Find installed models"):
        try:
            state["models"] = assistant.models()
        except ValueError as error:
            state["models"] = []
            st.warning(str(error))
    if not state["models"]:
        st.caption("Start Ollama on this computer with cloud disabled and a downloaded model, then find the installed models.")
        return

    with st.form("room-ai"):
        model = st.selectbox("Local model", state["models"])
        task = st.selectbox("Task", list(assistant.ACTIONS), index=3 if chosen else 0)
        question = st.text_input("Question for document Q&A", value=requests[chosen]["text"] if chosen else "", max_chars=600)
        notes = {row["id"]: row for row in snapshot["notes"]}
        files = {row["id"]: row for row in snapshot["files"] if row["mine"] or row["status"] in {"accepted", "downloaded"}}
        selected_notes = st.multiselect("Notes and tasks to include", list(notes), format_func=lambda key: notes[key]["title"], max_selections=8)
        selected_files = st.multiselect("Files to include", list(files), format_func=lambda key: files[key]["name"], max_selections=4)
        messages = snapshot["messages"][-30:]
        selected_messages = st.multiselect("Recent messages to include", range(len(messages)),
                                           format_func=lambda i: f"{messages[i]['author']} · {messages[i]['text'][:85]}", max_selections=15)
        submitted = st.form_submit_button("Generate local draft", type="primary")
    if submitted:
        state["draft"] = None
        try:
            with st.spinner("Running the local model…"):
                sources = [assistant.Source(notes[key]["title"], notes[key]["body"]) for key in selected_notes]
                sources += [assistant.Source(f"Chat · {messages[i]['author']}", messages[i]["text"]) for i in selected_messages]
                for key in selected_files:
                    sources.extend(assistant.document_sources(*session.document(key)))
                state["draft"] = assistant.generate(model, task, question, sources)
        except (ValueError, GuestAccessError, RuntimeError, OSError) as error:
            st.error(str(error))
        else:
            state["request"] = chosen
    draft = state["draft"]
    if draft is not None:
        st.subheader("Draft for review")
        st.text(draft.answer)
        if draft.sources:
            with st.expander("Cited source excerpts"):
                for source in draft.sources:
                    st.text(source.label)
                    st.caption(source.text[:380])
        if st.button("Share draft as room note"):
            references = "\n".join(dict.fromkeys(source.label for source in draft.sources))
            body = draft.answer + (f"\n\nSources\n{references}" if references else "")
            try:
                session.add_note("host", "Local AI notes", body[:6000], "note")
                if request := state.pop("request", ""):
                    session.dismiss_request(request)
            except (ValueError, GuestAccessError) as error:
                st.error(str(error))
            else:
                state["draft"] = None
                st.rerun()
