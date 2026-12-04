"""Local host dashboard for the shared browser workspace."""

from __future__ import annotations

import atexit
import sqlite3
from functools import partial
from typing import TYPE_CHECKING

import streamlit as st

from zeroconnect.ui import analytics, diagnostics, guest, overview, settings
from zeroconnect.ui.common import status_html, text
from zeroconnect.ui.theme import apply_theme, brand

if TYPE_CHECKING:
    from zeroconnect.runtime import Runtime


PAGES = {
    "Workspace": (
        ("workspace", "Shared Workspace", "space_dashboard", guest.render),
        ("overview", "Overview", "dashboard", overview.render),
        ("analytics", "Analytics", "monitoring", analytics.render),
    ),
    "Host": (
        ("settings", "Settings", "settings", settings.render),
        ("diagnostics", "Diagnostics", "network_check", diagnostics.render),
    ),
}


@st.cache_resource(show_spinner="Opening the local workspace…")
def get_runtime() -> Runtime:
    from zeroconnect.runtime import create_runtime

    runtime = create_runtime(guest_only=True)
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
        return

    @st.fragment(run_every="4s")
    def sidebar_status() -> None:
        session = runtime.guest.session
        name = session.host if session else runtime.get_config().display_name
        st.html(f'<div class="zc-sidebar-device">{text(name)}</div>')
        if not session:
            st.html(status_html("Workspace closed"))
        elif not runtime.guest.address_status()[1]:
            st.html(status_html("Network change needed", "warning"))
        else:
            st.html(status_html("Workspace open", "success"))

    groups = {}
    routes = {}
    for group, entries in PAGES.items():
        groups[group] = []
        for slug, title, icon, render in entries:
            item = st.Page(partial(render, runtime), title=title, icon=f":material/{icon}:",
                           url_path=slug, default=slug == "workspace")
            groups[group].append(item)
            routes[slug] = item
    # Existing local bookmarks should lead into the current workspace.
    aliases = [
        st.Page(partial(st.switch_page, routes[target]), title=old_path, url_path=old_path, visibility="hidden")
        for old_path, target in (("guest", "workspace"), ("activity", "analytics"))
    ]
    page = st.navigation({**groups, "Bookmarks": aliases}, position="hidden")
    st.session_state["zc_routes"] = routes
    with st.sidebar:
        brand()
        for group, pages in groups.items():
            st.html(f'<div class="zc-nav-title">{group}</div>')
            for item in pages:
                st.page_link(item, width="stretch")
        with st.container(key="zc_sidebar_status"):
            sidebar_status()
    try:
        page.run()
    except sqlite3.Error:
        st.error("Local records are temporarily unavailable. Check Diagnostics and try again.")


if __name__ == "__main__":
    main()
