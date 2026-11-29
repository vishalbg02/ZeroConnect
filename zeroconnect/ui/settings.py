"""Configuration and diagnostics page."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import streamlit as st

from zeroconnect.version import __version__

from .common import call, html_text, page_header, panel_header, section_header


def render(runtime: Any) -> None:
    page_header("Configuration", "Settings", "Keep the local identity, network surface, storage, and transfer limits under your control.", "settings")
    config = call(runtime, ("get_config", "config_snapshot"), default={}) or {}
    left, right = st.columns([1.1, .9], gap="large")
    with left:
        panel_header("Device identity", "The display name is visible to participating peers.", "shield")
        with st.form("settings_identity"):
            name = st.text_input("Device name", value=str(config.get("display_name", config.get("device_name", "ZeroConnect device"))))
            download = st.text_input("Download directory", value=str(config.get("download_dir", Path.home() / "Downloads")))
            save_identity = st.form_submit_button("Save identity and storage", type="primary", use_container_width=True)
        if save_identity:
            result = call(runtime, ("update_settings", "save_settings"), display_name=name.strip(), download_dir=str(Path(download).expanduser()), default=None)
            st.success("Identity and storage settings saved.") if result is not False else st.error("Settings could not be saved.")
        st.divider()
        panel_header("Network and discovery", "Changes to the listening port apply after the next application restart.", "pulse")
        with st.form("settings_network"):
            port = st.number_input("Network port", min_value=1, max_value=65535, value=int(config.get("port", 8765)), step=1)
            discovery = st.checkbox("Enable local peer discovery", value=bool(config.get("discovery_enabled", True)))
            save_network = st.form_submit_button("Save network settings", use_container_width=True)
        if save_network:
            result = call(runtime, ("update_settings", "save_settings"), port=int(port), discovery_enabled=discovery, default=None)
            st.success("Network settings saved.") if result is not False else st.error("Network settings could not be saved.")

    with right:
        panel_header("Transfer policy", "Limit the size of files accepted by this device.", "file")
        with st.form("settings_transfer"):
            max_size = st.number_input("Maximum file size (MB)", min_value=1, max_value=4096, value=int(config.get("max_file_size_mb", 100)), step=1)
            save_transfer = st.form_submit_button("Save transfer policy", use_container_width=True)
        if save_transfer:
            result = call(runtime, ("update_settings", "save_settings"), max_file_size_mb=int(max_size), default=None)
            st.success("Transfer policy saved.") if result is not False else st.error("Transfer policy could not be saved.")
        st.divider()
        panel_header("Application information", "Runtime details for support and troubleshooting.", "pulse")
        diagnostics = call(runtime, ("diagnostics", "get_diagnostics"), default={}) or {}
        info = {"Version": __version__, "Database": diagnostics.get("database", config.get("db_path", "Local SQLite")), "Runtime": "Operational" if getattr(runtime, "is_healthy", lambda: False)() else "Stopped", "Identity": diagnostics.get("peer_id", "Generated locally")}
        for label, value in info.items():
            st.markdown(f'<div class="zc-row"><div class="zc-row-title">{html_text(label)}</div><div class="zc-row-value">{html_text(value)}</div></div>', unsafe_allow_html=True)
        st.divider()
        panel_header("Diagnostics", "Current network and storage observations.", "chart")
        if diagnostics:
            for label, value in diagnostics.items():
                st.markdown(f'<div class="zc-row"><div class="zc-row-title">{html_text(label.replace("_", " ").title())}</div><div class="zc-row-value">{html_text(value)}</div></div>', unsafe_allow_html=True)
        else:
            st.caption("Diagnostics will appear after the runtime starts.")
