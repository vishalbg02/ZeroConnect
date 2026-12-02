"""Save local device, networking, and display preferences."""

import streamlit as st

from .common import page_header, page_link, panel_header


def render(runtime) -> None:
    page_header("Settings", "Manage this installation’s identity, network listener, and transfer preferences.")
    config = runtime.get_config()
    if runtime.restart_required():
        st.warning("Restart the application to apply saved device or listener changes.")
    with st.form("zc-settings-form", border=False):
        left, right = st.columns(2, vertical_alignment="top")
        with left:
            with st.container(border=True):
                panel_header("Device and storage")
                name = st.text_input("Device name", config.display_name, max_chars=80)
                downloads = st.text_input("Download directory", str(config.download_dir))
                max_size = st.number_input("File size limit (MiB)", 1, 4096, config.max_file_size_mb, step=1)
            with st.container(border=True):
                panel_header("Display")
                activity = st.checkbox("Show recent activity on Overview", config.show_activity_on_overview)
                alerts = st.checkbox("Notify me about incoming file requests", config.notify_transfers)
        with right:
            with st.container(border=True):
                panel_header("Network listener", "Changes take effect when the app restarts.")
                host = st.text_input("Bind address", config.host, max_chars=15,
                                     help="Use 0.0.0.0 to listen on all IPv4 interfaces, or a specific local address.")
                tcp = st.number_input("Peer TCP port", 1, 65535, config.tcp_port, step=1)
                udp = st.number_input("Discovery UDP port", 1, 65535, config.discovery_port, step=1)
                discovery = st.checkbox("Enable LAN discovery", config.discovery_enabled)
        submitted = st.form_submit_button("Save settings", type="primary")
    if submitted:
        try:
            runtime.update_settings(
                display_name=name, download_dir=downloads, max_file_size_mb=int(max_size),
                host=host, tcp_port=int(tcp), discovery_port=int(udp), discovery_enabled=discovery,
                show_activity_on_overview=activity, notify_transfers=alerts,
            )
        except (ValueError, OSError) as error:
            st.error(str(error))
        else:
            st.toast("Settings saved.", icon=":material/check_circle:")
            st.rerun()
    page_link("diagnostics", "Open Diagnostics")
