"""Discover devices and confirm the identity of direct peers."""

import streamlit as st

from .common import (
    empty_state, fmt_time, is_pending, page_header, page_link, panel_header, peer_label,
    record_status, submit_job, text,
)


def render(runtime) -> None:
    page_header("Peers", "Find devices on your network or enter an address. Verify a fingerprint before you connect.")
    peers = runtime.list_peers()
    left, right = st.columns([1.65, 1], vertical_alignment="top")
    with left:
        panel_header("Devices", f"{len(peers)} known")
        if not peers:
            empty_state("No peers found", "Start the app on another device on this network, or enter its address.")
        for peer in peers:
            _peer_card(runtime, peer)
    with right:
        _manual(runtime)
        with st.container(border=True):
            panel_header("Finding peers")
            data = runtime.diagnostics()
            if not runtime.get_config().get("discovery_enabled", True):
                st.caption("Discovery is turned off. Use a direct address or enable discovery in Settings.")
            elif data.get("discovery_error"):
                st.caption("Discovery reported an error. Try a direct address or open Diagnostics.")
            else:
                st.caption("UDP discovery finds participating devices on this local network. Some networks isolate connected devices.")
            page_link("diagnostics", "Open Diagnostics")


def _peer_card(runtime, peer: dict) -> None:
    peer_id = str(peer["peer_id"])
    status = peer.get("status", "offline")
    label = peer_label(peer)
    with st.container(border=True):
        st.html(f'<div class="zc-row"><div><strong>{text(label)}</strong>'
                f'<small>{text(peer.get("host"))}:{text(peer.get("port"))} · {text(peer_id)}</small></div>'
                f'{record_status(status)}</div>')
        if status in {"pending_trust", "trust_error", "waiting_for_peer"}:
            st.caption("Identity fingerprint")
            st.code(peer.get("fingerprint", "Unavailable"), language=None, wrap_lines=True)
            if status == "pending_trust":
                st.caption("Compare this fingerprint with the value on the other device before trusting it.")
        else:
            with st.expander("Identity details"):
                st.caption("Identity fingerprint")
                st.code(peer.get("fingerprint", "Unavailable"), language=None, wrap_lines=True)
                if peer.get("certificate_fingerprint"):
                    st.caption("TLS certificate fingerprint")
                    st.code(peer["certificate_fingerprint"], language=None, wrap_lines=True)
                st.caption(f"Last seen {fmt_time(peer.get('last_seen'), compact=True)}")
        if status == "pending_trust":
            accept, reject = st.columns(2)
            with accept:
                _action(runtime, peer_id, "Trust fingerprint", "trust_peer", "Checking fingerprint…",
                        "Fingerprint trusted. The other device may still need to confirm.", primary=True)
            with reject:
                _action(runtime, peer_id, "Reject", "reject_peer", "Rejecting peer…", "Peer rejected.")
        elif status in {"waiting_for_peer", "connected"}:
            if status == "waiting_for_peer":
                st.caption("Ask the other device to confirm your fingerprint to finish connecting.")
            _action(runtime, peer_id, "Disconnect", "disconnect_peer", "Disconnecting peer…", "Peer disconnected.")
        elif status == "trust_error":
            st.error("The saved identity does not match this peer. Confirm the device’s identity before proceeding.")
        else:
            _action(runtime, peer_id, "Connect", "connect_peer", "Connecting to peer…", "Connection opened. Check the peer’s trust status.", primary=True)


def _action(runtime, peer_id: str, label: str, method: str, working: str, success: str,
            primary: bool = False) -> None:
    key = f"peer-{method}-{peer_id}"
    pending = any(is_pending(f"peer-{action}-{peer_id}") for action in (
        "connect_peer", "disconnect_peer", "trust_peer", "reject_peer"
    ))
    if st.button(label, key=key, type="primary" if primary else "secondary", disabled=pending):
        submit_job(runtime, key, method, peer_id, working=working, success=success)


def _manual(runtime) -> None:
    with st.container(border=True):
        panel_header("Connect manually")
        with st.form("manual_peer", border=False):
            address = st.text_input("Peer address or connection code", placeholder="192.168.1.24:8765", max_chars=180)
            expected = st.text_input("Expected identity fingerprint", max_chars=96,
                                     help="Optional. Paste the full SHA-256 fingerprint from the other device to confirm it.")
            submitted = st.form_submit_button("Connect", type="primary", disabled=is_pending("manual-connect"),
                                              width="stretch")
        if submitted:
            fingerprint = expected.strip().lower().replace(":", "")
            if not address.strip():
                st.error("Enter the other device’s IP address or connection code.")
            elif fingerprint and (len(fingerprint) != 64 or any(char not in "0123456789abcdef" for char in fingerprint)):
                st.error("Enter a 64-character hexadecimal fingerprint.")
            else:
                submit_job(runtime, "manual-connect", "connect_manual", address.strip(), None, fingerprint or None,
                           working="Connecting to peer…", success="Connection opened. Check the peer’s trust status.")
