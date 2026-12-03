"""Loopback Streamlit workspace for the local peer runtime."""

from __future__ import annotations

import atexit
import sqlite3
from functools import partial
from typing import TYPE_CHECKING

import streamlit as st

from zeroconnect.ui import activity, analytics, diagnostics, guest, messages, overview, peers, settings, transfers
from zeroconnect.ui.common import monitor_jobs, status_html, text
from zeroconnect.ui.theme import apply_theme, brand

if TYPE_CHECKING:
    from zeroconnect.runtime import Runtime


PAGES = {
    "Workspace": (
        ("overview", "Overview", "dashboard", overview.render),
        ("peers", "Peers", "devices", peers.render),
        ("messages", "Messages", "chat_bubble", messages.render),
        ("transfers", "File Transfers", "swap_vert", transfers.render),
        ("guest", "Guest Session", "person_add", guest.render),
    ),
    "Operations": (
        ("analytics", "Analytics", "monitoring", analytics.render),
        ("activity", "Activity", "history", activity.render),
        ("diagnostics", "Diagnostics", "network_check", diagnostics.render),
        ("settings", "Settings", "settings", settings.render),
    ),
}


@st.cache_resource(show_spinner="Starting peer services…")
def get_runtime() -> Runtime:
    """Reuse one peer runtime across browser sessions and reruns."""
    from zeroconnect.runtime import create_runtime

    runtime = create_runtime()
    runtime.start()
    atexit.register(runtime.stop)
    return runtime


def main() -> None:
    st.set_page_config(page_title="ZeroConnect", layout="wide", initial_sidebar_state="auto")
    apply_theme()
    try:
        runtime = get_runtime()
    except (OSError, ValueError, RuntimeError, TypeError, sqlite3.Error) as error:
        st.title("ZeroConnect could not start")
        st.error("Local storage is unavailable." if isinstance(error, sqlite3.Error) else str(error))
        st.info("Check the peer port and local storage settings before restarting Streamlit.")
        return

    @st.fragment(run_every="2s")
    def live_page(render) -> None:
        try:
            monitor_jobs(runtime)
            render(runtime)
        except sqlite3.Error:
            st.error("Local records are temporarily unavailable. Check Diagnostics if this persists.")

    @st.fragment(run_every="4s")
    def sidebar_status() -> None:
        snapshot = runtime.status_snapshot()
        state = "Listener ready" if snapshot.get("healthy") else "Listener unavailable"
        st.html(f'<div class="zc-sidebar-device">{text(snapshot.get("display_name", "This device"))}</div>')
        st.html(status_html(state, "success" if snapshot.get("healthy") else "danger"))

    def page_renderer(slug, render):
        if slug == "guest":
            return partial(render, runtime)
        return partial(live_page, render)

    groups = {
        group: [
            st.Page(
                page_renderer(slug, render),
                title=title,
                icon=f":material/{icon}:",
                url_path=slug,
                default=slug == "overview",
            )
            for slug, title, icon, render in routes
        ]
        for group, routes in PAGES.items()
    }
    page = st.navigation(groups, position="hidden")
    st.session_state["zc_routes"] = {
        slug: item
        for group, routes in PAGES.items()
        for (slug, *_), item in zip(routes, groups[group])
    }
    with st.sidebar:
        brand()
        for group, pages in groups.items():
            st.html(f'<div class="zc-nav-title">{group}</div>')
            for item in pages:
                st.page_link(item, width="stretch")
        with st.container(key="zc_sidebar_status"):
            sidebar_status()
    page.run()


if __name__ == "__main__":
    main()
