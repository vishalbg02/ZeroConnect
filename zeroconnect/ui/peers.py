"""Peer discovery, identity review, and connection controls."""

from __future__ import annotations

from typing import Any

import streamlit as st

from .common import as_rows, call, empty_state, fmt_time, html_text, icon, page_header, panel_header, section_header, status_html


def _tone(status: str) -> str:
    if status in {"connected", "online", "reachable"}:
        return "success"
    if status in {"trust_error", "failed"}:
        return "danger"
    return "warning"


def render(runtime: Any) -> None:
    page_header("Network", "Peers", "Discover participating devices, review their identity, and manage direct secure sessions.", "users")
    peers = as_rows(call(runtime, ("list_peers", "get_peers"), default=[]))
    connected = [peer for peer in peers if str(peer.get("status", "")).lower() in {"connected", "online", "reachable"}]
    trusted = [peer for peer in peers if peer.get("trusted")]
    cols = st.columns(3)
    cols[0].metric("Visible devices", len(peers))
    cols[1].metric("Connected", len(connected))
    cols[2].metric("Trusted identities", len(trusted))

    left, right = st.columns([1.35, .85], gap="large")
    with left:
        section_header("Device directory", "Only signed ZeroConnect announcements and known connections appear here")
        if not peers:
            empty_state("No peers discovered", "Discovery may be blocked by the network. Add a known device manually to continue.")
        else:
            for index, peer in enumerate(peers):
                peer_id = str(peer.get("peer_id", peer.get("id", "unknown")))
                label = str(peer.get("display_name", peer.get("name", peer_id)))
                status = str(peer.get("status", "offline")).lower()
                trusted_peer = bool(peer.get("trusted"))
                with st.container(border=True):
                    main, state, actions = st.columns([2.6, 1.1, 1.25])
                    with main:
                        st.markdown(f'<div style="display:flex;gap:.65rem;align-items:center"><span class="zc-link">{icon("shield", 18)}</span><div><div class="zc-row-title">{html_text(label)}</div><div class="zc-row-meta">{html_text(peer.get("host", peer.get("ip", "—")))}:{html_text(peer.get("port", "—"))} · <span class="zc-mono">{html_text(peer_id[:18])}</span></div></div></div>', unsafe_allow_html=True)
                        st.caption(f"Fingerprint · {peer.get('fingerprint', 'Pending verification')}")
                    with state:
                        st.markdown(status_html("Trusted" if trusted_peer else status.replace("_", " ").title(), "success" if trusted_peer else _tone(status)), unsafe_allow_html=True)
                    with actions:
                        if not trusted_peer and status in {"online", "connected", "reachable", "pending", "pending_trust"}:
                            if st.button("Trust", key=f"trust_{peer_id}_{index}", use_container_width=True):
                                if call(runtime, ("trust_peer",), peer_id, default=False):
                                    st.success("Fingerprint trusted.")
                                    st.rerun()
                            if st.button("Reject", key=f"reject_{peer_id}_{index}", use_container_width=True):
                                call(runtime, ("reject_peer",), peer_id, default=None)
                                st.info("Peer rejected.")
                        if status not in {"connected", "online", "reachable"}:
                            if st.button("Connect", key=f"connect_{peer_id}_{index}", use_container_width=True):
                                result = call(runtime, ("connect_peer", "connect"), peer_id, default=False)
                                st.success("Connection request started.") if result is not False else st.error("Connection could not be started.")
                        else:
                            if st.button("Disconnect", key=f"disconnect_{peer_id}_{index}", use_container_width=True):
                                call(runtime, ("disconnect_peer", "disconnect"), peer_id, default=None)
                                st.info("Disconnect requested.")
                    st.caption(f"Last seen {fmt_time(peer.get('last_seen'))}")

    with right:
        panel_header("Add a peer manually", "Use a private IPv4 address and the listening port shown on the other device.", "arrow")
        with st.form("manual_peer"):
            host = st.text_input("IP address or hostname", placeholder="192.168.1.42")
            port = st.number_input("Port", min_value=1, max_value=65535, value=8765, step=1)
            expected = st.text_input("Expected fingerprint", help="Providing the fingerprint trusts the identity during this connection.")
            submitted = st.form_submit_button("Connect securely", type="primary", use_container_width=True)
        if submitted:
            if not host.strip():
                st.error("Enter an IP address or hostname.")
            else:
                result = call(runtime, ("connect_manual", "connect_to_peer"), host.strip(), int(port), expected.strip() or None, default=None)
                st.success("Secure connection request started.") if result is not False else st.error("Connection failed. Check the address and firewall.")
        st.divider()
        panel_header("Discovery diagnostics", "Broadcast discovery remains optional on networks with client isolation.", "pulse")
        diagnostics = call(runtime, ("diagnostics", "get_diagnostics"), default={}) or {}
        for label, value in diagnostics.items():
            st.markdown(f'<div class="zc-row"><div class="zc-row-title">{html_text(label.replace("_", " ").title())}</div><div class="zc-row-value">{html_text(value)}</div></div>', unsafe_allow_html=True)
