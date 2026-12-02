"""Browse persisted, privacy-filtered application events."""

import streamlit as st

from .common import empty_state, event_rows, id_labels, page_header, panel_header


_CATEGORIES = {
    "All events": None,
    "Peers": "peer",
    "Messages": "message",
    "File transfers": "transfer",
    "Connections": "connection",
    "Network": "network",
    "Runtime": "runtime",
}
_PAGE_SIZE = 30


def render(runtime) -> None:
    page_header("Activity", "Review the local record of connections, messages, and file exchanges.")
    category = st.selectbox("Event category", list(_CATEGORIES), key="zc-activity-category",
                            on_change=_reset_page)
    page = st.session_state.setdefault("zc-activity-page", 0)
    events = runtime.list_events(limit=_PAGE_SIZE + 1, offset=page * _PAGE_SIZE,
                                 category=_CATEGORIES[category])
    with st.container(border=True):
        panel_header("Event log")
        if events:
            event_rows(events[:_PAGE_SIZE], id_labels(runtime.list_peers()))
        else:
            empty_state("No matching events", "Choose another category or connect to a peer to generate activity.")
    if page or len(events) > _PAGE_SIZE:
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
            st.button("Previous", on_click=_set_page, args=(page - 1,), disabled=page == 0)
            st.caption(f"Page {page + 1}")
            st.button("Next", on_click=_set_page, args=(page + 1,), disabled=len(events) <= _PAGE_SIZE)


def _reset_page() -> None:
    _set_page(0)


def _set_page(page: int) -> None:
    st.session_state["zc-activity-page"] = max(0, page)
