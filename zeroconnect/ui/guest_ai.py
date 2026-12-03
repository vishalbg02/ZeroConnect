"""Host-controlled room library, local model selection, and draft review."""

from __future__ import annotations

from itertools import zip_longest
from pathlib import Path

import streamlit as st

from zeroconnect.guest import assistant, library
from zeroconnect.guest.session import GuestAccessError

from .common import panel_header


def render(session, snapshot: dict) -> None:
    panel_header("Local AI", "Search documents or ask a local model about material you choose.")
    state = st.session_state.get("room_ai_state")
    if state is None or state["room"] != session.browser_host_token:
        state = {"room": session.browser_host_token, "models": [], "draft": None, "library": {}}
        st.session_state["room_ai_state"] = state

    files = {
        row["id"]: row for row in snapshot["files"]
        if (row["mine"] or row["status"] in {"accepted", "downloaded"})
        and row["size"] <= library.DOCUMENT_BYTES
        and Path(row["name"]).suffix.lower() in library.DOCUMENT_SUFFIXES
    }
    indexed = state["library"]
    for key in indexed.keys() - files.keys():
        del indexed[key]
    if state.get("draft_file_ids", set()) - files.keys():
        state["draft"] = None
        state["draft_file_ids"] = set()

    _render_library(session, files, indexed)
    chosen = _request_choice(session, snapshot["requests"])
    if st.button("Find installed models"):
        try:
            state["models"] = assistant.models()
        except ValueError as error:
            state["models"] = []
            st.warning(str(error))
    if not state["models"]:
        st.caption("To generate drafts, start Ollama on this computer with cloud disabled and a downloaded model.")
        return

    _render_draft_form(session, snapshot, state, files, chosen)
    if state.pop("published", False):
        st.success("Shared as a room note.")
    if draft := state["draft"]:
        _render_draft(session, state, draft)


def _render_library(session, files: dict, indexed: dict[str, library.IndexedDocument]) -> None:
    with st.expander("Room document library", expanded=True):
        st.caption("Search what you explicitly index here. Extracted text stays on this host while the room is open.")
        if not files:
            st.info("Offer a PDF, TXT, Markdown, or CSV file up to 8 MiB in Files, or accept one from a guest.")
            return
        ocr_ready = library.ocr_available()
        with st.form("room-library-index", border=False):
            file_id = st.selectbox("Document to index", list(files), index=None,
                                   format_func=lambda key: files[key]["name"], placeholder="Choose a shared file")
            scan = st.checkbox("Read scanned PDF pages with local OCR", disabled=not ocr_ready)
            if not ocr_ready:
                st.caption("Scanned pages need Poppler and Tesseract with English language data on this host.")
            else:
                st.caption("English OCR reads up to six scanned pages per PDF.")
            if st.form_submit_button("Index document"):
                if file_id is None:
                    st.error("Choose a file to index.")
                elif file_id not in indexed and len(indexed) >= library.MAX_DOCUMENTS:
                    st.error(f"Remove a document before indexing more than {library.MAX_DOCUMENTS}.")
                else:
                    try:
                        with st.spinner("Reading the selected file locally…"):
                            document = library.index_document(*session.document(file_id), use_ocr=scan)
                    except (ValueError, GuestAccessError, OSError) as error:
                        st.error(str(error))
                    else:
                        indexed[file_id] = document

        if not indexed:
            return
        st.divider()
        browse, remove = st.columns([3, 1.1], vertical_alignment="bottom")
        document_id = browse.selectbox("Browse an indexed document", list(indexed),
                                       format_func=lambda key: indexed[key].name)
        document = indexed[document_id]
        excerpts = len(document.sources)
        count = f"{excerpts} searchable {'excerpt' if excerpts == 1 else 'excerpts'}"
        if document.recognized_pages:
            pages = document.recognized_pages
            count += f" · OCR read {pages} {'page' if pages == 1 else 'pages'}"
        st.caption(count)
        for warning in document.warnings:
            st.caption(warning)
        if remove.button("Remove from index", key="room-library-remove", width="stretch"):
            del indexed[document_id]
            st.rerun()
        if not document.sources:
            st.info("This document has no searchable text. Enable local OCR and index it again if it contains scanned pages.")

        query = st.text_input("Search indexed documents", placeholder="Find a term or phrase", max_chars=180).strip()
        if query:
            all_sources = [source for item in indexed.values() for source in item.sources]
            results = library.rank_sources(all_sources, query, include_labels=True, matches_only=True, limit=20)
            if not results:
                st.info("No matching excerpts. Try a different term or index another file.")
                return
        else:
            results = document.sources
        if results:
            _source_preview(results, "Open source preview", "room-library-preview")


def _source_preview(sources, label: str, key: str) -> None:
    choice = st.selectbox(label, range(len(sources)), key=key,
                          format_func=lambda i: sources[i].label)
    if choice is not None:
        st.text(sources[choice].text[:library.EXCERPT_CHARS])


def _request_choice(session, requests: list[dict]) -> dict | None:
    if not requests:
        return None
    by_id = {row["id"]: row for row in requests}
    request_id = st.selectbox("Guest AI request", list(by_id), index=None,
                              format_func=lambda key: f"{by_id[key]['author']} · {by_id[key]['text']}")
    if request_id is None:
        return None
    if st.button("Dismiss request"):
        session.dismiss_request(request_id)
        st.rerun()
    return by_id[request_id]


def _render_draft_form(session, snapshot: dict, state: dict, files: dict, chosen: dict | None) -> None:
    notes = {row["id"]: row for row in snapshot["notes"]}
    messages = {(row["actor"], row["time"]): row for row in snapshot["messages"][-30:]}
    request_id = chosen["id"] if chosen else ""
    with st.form("room-ai"):
        model = st.selectbox("Local model", state["models"])
        task = st.selectbox("Task", list(assistant.ACTIONS), index=3 if chosen else 0, key=f"room-ai-task-{request_id}")
        question = st.text_input("Question for document Q&A", value=chosen["text"] if chosen else "",
                                 max_chars=600, key=f"room-ai-question-{request_id}")
        selected_notes = st.multiselect("Notes and tasks to include", list(notes),
                                        format_func=lambda key: notes[key]["title"], max_selections=8)
        selected_files = st.multiselect("Files to include", list(files), max_selections=4,
                                        format_func=lambda key: files[key]["name"] + (" · indexed" if key in state["library"] else ""),
                                        help="Indexed files reuse the extracted text, including OCR. Other documents use their text layer.")
        selected_messages = st.multiselect("Recent messages to include", list(messages), max_selections=15,
                                           format_func=lambda key: f"{messages[key]['author']} · {messages[key]['text'][:85]}")
        submitted = st.form_submit_button("Generate local draft", type="primary")
    if not submitted:
        return
    state["draft"] = None
    try:
        with st.spinner("Running the local model…"):
            groups = [[assistant.Source(notes[key]["title"], notes[key]["body"])] for key in selected_notes]
            groups += [[assistant.Source(f"Chat · {messages[key]['author']}", messages[key]["text"])] for key in selected_messages]
            for key in selected_files:
                document = state["library"].get(key)
                excerpts = document.sources if document else assistant.document_sources(*session.document(key))
                if not excerpts:
                    raise ValueError(f"{files[key]['name']} has no searchable text. Index it with OCR or deselect it.")
                groups.append(excerpts)
            sources = [source for row in zip_longest(*groups) for source in row if source is not None]
            state["draft"] = assistant.generate(model, task, question, sources)
    except (ValueError, GuestAccessError, RuntimeError, OSError) as error:
        st.error(str(error))
    else:
        state["request"] = request_id
        state["draft_file_ids"] = set(selected_files)


def _render_draft(session, state: dict, draft: assistant.Draft) -> None:
    with st.container(border=True, key="room-ai-draft"):
        st.subheader("Draft for review")
        st.text(draft.answer)
        if draft.sources:
            _source_preview(draft.sources, "Open a cited excerpt", "room-ai-citation")
        if st.button("Share draft as room note"):
            references = "\n".join(dict.fromkeys(source.label for source in draft.sources))
            body = draft.answer + (f"\n\nSources\n{references}" if references else "")
            try:
                session.add_note("host", "Local AI notes", body[:6000], "note")
                if request := state.pop("request", ""):
                    session.dismiss_request(request)
            except (ValueError, GuestAccessError, OSError) as error:
                st.error(str(error))
            else:
                state["draft"] = None
                state["published"] = True
                st.rerun()
