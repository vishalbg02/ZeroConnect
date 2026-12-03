"""Host defaults used when opening a workspace."""

import sqlite3

import streamlit as st

from zeroconnect.guest.session import FILE_LIMIT

from .common import page_header, panel_header


def render(runtime) -> None:
    page_header("Settings", "Choose the host name and file limit for your next workspace.")
    config = runtime.get_config()
    max_mib = FILE_LIMIT // 1024**2
    with st.container(border=True):
        panel_header("Workspace defaults")
        with st.form("zc-settings-form", border=False):
            name = st.text_input("Host display name", config.display_name, max_chars=80,
                                 help="Other participants see this name in chat and calls.")
            size = st.number_input("File size limit (MiB)", 1, max_mib,
                                   min(config.max_file_size_mb, max_mib), step=1,
                                   help=f"Each shared file can be up to {max_mib} MiB.")
            save = st.form_submit_button("Save settings", type="primary")
        if save:
            try:
                runtime.update_settings(display_name=name, max_file_size_mb=int(size))
            except (ValueError, OSError, sqlite3.Error) as error:
                st.error("Could not save settings to local storage." if isinstance(error, sqlite3.Error) else str(error))
            else:
                st.success("Settings saved. They apply the next time you start a workspace.")
