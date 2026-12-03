"""Local listener and storage checks for the workspace host."""

import platform
import shutil
import sqlite3
import ssl

import streamlit as st

from zeroconnect.version import __version__

from .common import fmt_bytes, metrics, page_header, page_link, panel_header, table, text


def render(runtime) -> None:
    page_header("Diagnostics", "Check the workspace address, HTTPS certificate, and storage on this computer.")
    _listener(runtime.guest)
    try:
        database = runtime.db.health()
    except sqlite3.Error:
        database = {"status": "Unavailable"}
    profile = runtime.get_config().data_dir
    try:
        free = fmt_bytes(shutil.disk_usage(profile).free)
    except OSError:
        free = "Unavailable"
    with st.container(border=True):
        panel_header("Local storage")
        metrics([
            ("Free space", free, "Volume containing your local profile"),
            ("Database", database.get("status", "Unavailable"), f"Journal mode: {database.get('journal_mode', 'unknown')}"),
        ])
        with st.expander("Host environment"):
            table(("Item", "Value"), [
                ("ZeroConnect", text(__version__)),
                ("Operating system", text(platform.system())),
                ("Python", text(platform.python_version())),
                ("TLS library", text(ssl.OPENSSL_VERSION)),
                ("Profile folder", text(profile)),
            ])


@st.fragment(run_every="5s")
def _listener(guest) -> None:
    with st.container(border=True):
        panel_header("Workspace connection")
        address, assigned = guest.address_status()
        if not address:
            st.caption("Start a workspace to inspect its local address and certificate.")
            page_link("workspace", "Set up workspace")
            return
        if not assigned:
            st.warning("The workspace address is no longer assigned to this computer. Move the workspace to the current network.")
        elif address == "127.0.0.1":
            st.info("This address is only reachable from this computer. Choose your Wi-Fi or Ethernet address to invite another device.")
        else:
            st.caption("This address is assigned to the host. A participant can confirm reachability using the connection test in Shared Workspace.")
        st.code(guest.url, language=None, wrap_lines=True)
        with st.expander("HTTPS certificate fingerprint"):
            st.caption("Compare this SHA-256 fingerprint with the one in the participant’s browser.")
            st.code(guest.fingerprint, language=None, wrap_lines=True)
        page_link("workspace", "Open workspace")
