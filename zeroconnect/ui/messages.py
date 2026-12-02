"""Read conversation history and send to mutually trusted peers."""

import streamlit as st

from .common import (
    empty_state, fmt_time, is_pending, page_header, page_link, panel_header, peer_label,
    record_status, submit_job, text,
)


def render(runtime) -> None:
    page_header("Messages", "Read local conversation history and send messages to connected peers.")
    peers = {str(item["peer_id"]): item for item in runtime.list_peers()}
    if not peers:
        empty_state("No conversations", "Connect and verify a peer before sending the first message.")
        page_link("peers", "Open Peers")
        return

    choices = sorted(peers, key=lambda key: (peers[key].get("status") != "connected", peer_label(peers[key]).casefold()))
    peer_id = st.selectbox("Conversation", choices,
                           format_func=lambda key: f"{peer_label(peers[key])} · {key[-8:]}")
    peer = peers[peer_id]
    status = peer.get("status", "offline")
    with st.container(border=True):
        panel_header(peer_label(peer))
        st.html(record_status(status))
        history = runtime.list_messages(peer_id, limit=80)
        if not history:
            empty_state("No messages yet", "Messages to and from this peer will appear here.")
        else:
            with st.container(height=350, border=False, autoscroll=True):
                st.html(_transcript(peer, history))
    if status != "connected":
        st.caption("Connect to this peer to send a message.")
        return
    key = f"message-{peer_id}"
    body = st.chat_input("Write a message", max_chars=4096, key=f"compose-{peer_id}", disabled=is_pending(key))
    if body is not None:
        if not body.strip():
            st.error("Enter a message before sending.")
        else:
            submit_job(runtime, key, "send_message", peer_id, body,
                       working="Sending message…", success="Message sent.")


def _transcript(peer: dict, history: list[dict]) -> str:
    messages = []
    for message in history:
        outgoing = message.get("direction") in {"outgoing", "outbound", "sent"}
        role = "You" if outgoing else peer_label(peer)
        delivery = message.get("status", "")
        details = " · ".join(
            part for part in (role, fmt_time(message.get("timestamp"), compact=True), delivery.title()) if part
        )
        style = ' class="zc-outgoing"' if outgoing else ""
        messages.append(f"<li{style}><small>{text(details)}</small><p>{text(message.get('body'))}</p></li>")
    return '<ol class="zc-chat" aria-label="Conversation history">' + "".join(messages) + "</ol>"
