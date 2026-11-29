"""Secure conversation view."""

from __future__ import annotations

from typing import Any

import streamlit as st

from zeroconnect.services.messaging import MessageService

from .common import as_rows, call, empty_state, fmt_time, html_text, page_header, panel_header, status_html


def render(runtime: Any) -> None:
    page_header("Communication", "Messages", "A focused conversation space for short authenticated messages between trusted peers.", "message")
    peers = as_rows(call(runtime, ("list_peers", "get_peers"), default=[]))
    connected = [peer for peer in peers if str(peer.get("status", "")).lower() in {"online", "connected", "reachable"}]
    if not connected:
        empty_state("No connected peers", "Connect to a trusted peer from the Peers page before opening a conversation.")
        return

    options = {str(peer.get("display_name", peer.get("name", peer.get("peer_id")))): peer for peer in connected}
    left, right = st.columns([.72, 1.8], gap="large")
    with left:
        panel_header("Conversations", f"{len(connected)} connected peer(s)", "users")
        selected = st.selectbox("Choose a peer", list(options), label_visibility="collapsed")
        for label, peer in options.items():
            active = label == selected
            st.markdown(f'<div class="zc-row" style="padding:.7rem .1rem"><div><div class="zc-row-title">{html_text(label)}</div><div class="zc-row-meta">{html_text(peer.get("peer_id", ""))}</div></div><div>{status_html("Active" if active else "Connected", "success")}</div></div>', unsafe_allow_html=True)

    peer = options[selected]
    peer_id = str(peer.get("peer_id", peer.get("id")))
    service = MessageService(runtime)
    history = service.history(peer_id)
    with right:
        panel_header(selected, "Messages are stored locally on this device", "shield")
        st.markdown(status_html("Secure session", "success"), unsafe_allow_html=True)
        st.markdown('<div style="height:.7rem"></div>', unsafe_allow_html=True)
        if not history:
            empty_state("No messages yet", "Start the conversation below. Messages are sent only over the established peer session.")
        else:
            for message in history:
                direction = str(message.get("direction", "incoming")).lower()
                outgoing = direction in {"outgoing", "sent"}
                align = "right" if outgoing else "left"
                bubble = "var(--zc-accent-soft)" if outgoing else "var(--zc-surface)"
                border = "rgba(102,199,242,.28)" if outgoing else "var(--zc-border-soft)"
                sender = "You" if outgoing else selected
                st.markdown(f'<div style="display:flex;justify-content:{align};margin:.65rem 0"><div style="max-width:78%;background:{bubble};border:1px solid {border};border-radius:11px;padding:.7rem .85rem"><div class="zc-row-meta">{html_text(sender)} · {html_text(fmt_time(message.get("timestamp", message.get("created_at"))))}</div><div style="color:var(--zc-text);font-size:.82rem;line-height:1.5;margin-top:.25rem;white-space:pre-wrap">{html_text(message.get("body", message.get("content", "")))}</div></div></div>', unsafe_allow_html=True)

        with st.form("send_message", clear_on_submit=True):
            body = st.text_area("Message", placeholder="Write a message…", height=95, label_visibility="visible")
            send = st.form_submit_button("Send message", type="primary", use_container_width=True)
        if send:
            result = service.send(peer_id, body)
            if result.accepted:
                st.success(result.message)
                st.rerun()
            else:
                st.error(result.message)
