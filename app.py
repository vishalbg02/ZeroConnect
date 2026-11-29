"""ZeroConnect Streamlit entry point."""

from __future__ import annotations

import atexit

import streamlit as st

from zeroconnect.ui import analytics, messages, overview, peers, settings, transfers
from zeroconnect.ui.common import status_html
from zeroconnect.ui.theme import apply_theme, brand


st.set_page_config(
    page_title="ZeroConnect",
    page_icon="Z",
    layout="wide",
    initial_sidebar_state="expanded",
)
apply_theme()


@st.cache_resource(show_spinner=False)
def get_runtime():
    """Create exactly one background runtime per Streamlit process."""
    from zeroconnect.runtime import create_runtime

    runtime = create_runtime()
    runtime.start()
    atexit.register(_stop_runtime, runtime)
    return runtime


def _stop_runtime(runtime) -> None:
    for method in ("stop", "shutdown", "close"):
        callback = getattr(runtime, method, None)
        if callable(callback):
            try:
                callback()
            except Exception:
                pass
            return


def main() -> None:
    try:
        runtime = get_runtime()
    except Exception as exc:
        st.error("ZeroConnect could not start its local runtime.")
        st.code(str(exc))
        st.info("Install the dependencies from requirements.txt, then restart Streamlit.")
        return

    with st.sidebar:
        brand()
        navigation = {
            "⌂  Overview": "Overview",
            "◉  Peers": "Peers",
            "□  Messages": "Messages",
            "↕  File transfers": "File Transfers",
            "⌁  Analytics": "Analytics",
            "⚙  Settings": "Settings",
        }
        selected = st.radio(
            "Workspace",
            list(navigation),
            label_visibility="collapsed",
        )
        page = navigation[selected]
        st.divider()
        healthy = getattr(runtime, "is_healthy", lambda: True)()
        snapshot = getattr(runtime, "status_snapshot", lambda: {})() or {}
        st.markdown("<div class='zc-sidebar-label'>Runtime</div>", unsafe_allow_html=True)
        st.markdown(status_html("Operational" if healthy else "Attention required", "success" if healthy else "danger"), unsafe_allow_html=True)
        st.markdown(f"<div class='zc-sidebar-foot'>{snapshot.get('display_name', 'Local device')}<br>Port {snapshot.get('listen_port', snapshot.get('tcp_port', '—'))} · Local-first collaboration</div>", unsafe_allow_html=True)

    if page == "Overview":
        overview.render(runtime)
    elif page == "Peers":
        peers.render(runtime)
    elif page == "Messages":
        messages.render(runtime)
    elif page == "File Transfers":
        transfers.render(runtime)
    elif page == "Analytics":
        analytics.render(runtime)
    else:
        settings.render(runtime)


if __name__ == "__main__":
    main()
