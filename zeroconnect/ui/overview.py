"""Local node, peer links, and recorded exchange totals."""

import streamlit as st

from .common import (
    empty_state, event_rows, fmt_bytes, fmt_speed, fmt_time, id_labels, metrics,
    page_header, page_link, panel_header, peer_label, record_status, status_html, table, text,
)


def render(runtime) -> None:
    snapshot = runtime.status_snapshot()
    saved = runtime.db.overview_metrics()
    peers = runtime.list_peers()
    connected = [peer for peer in peers if peer.get("status") == "connected"]
    active = snapshot.get("active_sessions", len(connected))
    page_header("Overview", "Check this device, connect to peers, and review file exchange.")
    with st.container(border=True):
        browser, peer = st.columns(2, vertical_alignment="top")
        with browser:
            panel_header("Host a room", "Share a QR for chat, calls, and files on your Wi-Fi.")
            page_link("guest", "Open room" if runtime.guest.session else "Host a room")
        with peer:
            panel_header("Connect two installations", "Discover a device and verify its fingerprint for a direct peer session.")
            page_link("peers", "Find peers")
    left, right = st.columns([1.65, 1], vertical_alignment="top")
    with left:
        settled = bool(snapshot.get("healthy"))
        node_name = snapshot.get("display_name") or "This device"
        port = snapshot.get("listen_port") or snapshot.get("tcp_port")
        peer_text = peer_label(connected[0]) if len(connected) == 1 else f"{len(connected)} connected peers"
        if not connected:
            peer_text = "No connected peers"
        peer_detail = "Authenticated session" if connected else "Connect on the local network"
        st.html(
            '<div class="zc-network">'
            '<div class="zc-node"><span class="zc-node-icon" aria-hidden="true">Z</span><div>'
            f'<strong>{text(node_name)}</strong><span>{text(f"TCP {port}" if port else "This device")}</span>'
            '</div></div>'
            '<div class="zc-node zc-node-peer"><span class="zc-node-icon" aria-hidden="true">↔</span><div>'
            f'<strong>{text(peer_text)}</strong><span>{text(peer_detail)}</span></div></div></div>'
        )
    with right:
        with st.container(border=True):
            panel_header("Peer listener")
            st.html(status_html("Ready" if settled else "Unavailable", "success" if settled else "danger"))
            page_link("peers", "Open Peers")
            if connected:
                page_link("transfers", "Send a file")
    metrics([
        ("Peers discovered", sum(p.get("source") == "discovery" for p in peers), f"{len(connected)} connected"),
        ("Active sessions", active, "Authenticated peer links"),
        ("Total transfers", saved["total_transfers"],
         f"{saved['successful_transfers']} verified · {saved['failed_transfers']} failed"),
        ("Data transferred", fmt_bytes(saved["bytes_transferred"]),
         f"{fmt_speed(saved['average_bps'] or None)} avg. completed"),
    ])
    left, right = st.columns([1.3, 1], vertical_alignment="top")
    with left, st.container(border=True):
        panel_header("Recent transfers")
        transfers = runtime.list_transfers(limit=4)
        if transfers:
            table(("File", "Size", "Status"), [
                (text(row["filename"]), fmt_bytes(row["size"]), record_status(row["status"]))
                for row in transfers
            ])
            page_link("transfers", "View transfers")
        else:
            empty_state("No files exchanged", "Send a file once both devices have confirmed each other.")
    with right, st.container(border=True):
        panel_header("Connection history")
        sessions = runtime.list_sessions(limit=4)
        if sessions:
            names = id_labels(peers)
            table(("Peer", "Started"), [
                (text(names.get(row["peer_id"], row["peer_id"])), fmt_time(row["started_at"], compact=True))
                for row in sessions
            ])
        else:
            empty_state("No sessions yet", "Open Peers to connect to another installation.")
    if runtime.get_config().get("show_activity_on_overview", True):
        with st.container(border=True):
            panel_header("Recent activity")
            events = runtime.list_events(limit=5)
            if events:
                event_rows(events, id_labels(peers))
            else:
                empty_state("Nothing recorded yet", "Connect to a peer to start recording activity.")
            page_link("activity", "View Activity")
