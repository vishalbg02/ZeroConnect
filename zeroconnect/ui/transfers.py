"""Direct file transfer workspace."""

from __future__ import annotations

from typing import Any

import streamlit as st

from zeroconnect.services.transfers import FileTransferService

from .common import as_rows, call, empty_state, fmt_bytes, fmt_time, html_text, page_header, panel_header, section_header, status_html


def _status_tone(status: str) -> str:
    if status in {"completed", "success", "succeeded"}:
        return "success"
    if status in {"failed", "error", "verification_failed"}:
        return "danger"
    return "warning"


def render(runtime: Any) -> None:
    page_header("Exchange", "File transfers", "Move files directly between trusted peers with explicit acceptance and SHA-256 verification.", "file")
    peers = as_rows(call(runtime, ("list_peers", "get_peers"), default=[]))
    connected = [peer for peer in peers if str(peer.get("status", "")).lower() in {"online", "connected", "reachable"}]
    history = as_rows(call(runtime, ("list_transfers", "get_transfers"), limit=200, default=[]))
    pending = as_rows(call(runtime, ("pending_transfers", "list_pending_transfers"), default=[]))
    completed = [row for row in history if str(row.get("status", "")).lower() == "completed"]
    failed = [row for row in history if str(row.get("status", "")).lower() in {"failed", "error"}]
    total_bytes = sum(int(row.get("size", 0) or 0) for row in history)
    summary = st.columns(4)
    summary[0].metric("All transfers", len(history))
    summary[1].metric("Awaiting action", len(pending))
    summary[2].metric("Verified", len(completed))
    summary[3].metric("Data moved", fmt_bytes(total_bytes))

    left, right = st.columns([.9, 1.35], gap="large")
    service = FileTransferService(runtime, int(call(runtime, ("max_file_size",), default=100 * 1024 * 1024) or 100 * 1024 * 1024))
    with left:
        panel_header("Send a file", "The recipient must accept before bytes are sent.", "file")
        if not connected:
            empty_state("No connected peers", "Open the Peers page and establish a trusted session first.")
        else:
            options = {str(peer.get("display_name", peer.get("name", peer.get("peer_id")))): peer for peer in connected}
            selected = st.selectbox("Recipient", list(options))
            uploaded = st.file_uploader("Choose a file", label_visibility="visible")
            if uploaded is not None:
                st.markdown(f'<div class="zc-row"><div><div class="zc-row-title">{html_text(uploaded.name)}</div><div class="zc-row-meta">Ready to send</div></div><div class="zc-row-value">{fmt_bytes(uploaded.size)}</div></div>', unsafe_allow_html=True)
            if uploaded is not None and st.button("Send securely", type="primary", use_container_width=True):
                from pathlib import Path
                import tempfile
                temp_dir = call(runtime, ("temp_directory",), default=None)
                target = Path(temp_dir or tempfile.gettempdir()) / uploaded.name
                target.write_bytes(uploaded.getbuffer())
                peer_id = str(options[selected].get("peer_id", options[selected].get("id")))
                ok, message, _ = service.send(peer_id, target)
                st.success(message) if ok else st.error(message)

    with right:
        panel_header("Incoming requests", "Review before accepting files into the configured download directory.", "shield")
        if not pending:
            empty_state("No pending requests", "Incoming transfer offers will appear here before any file is written.")
        else:
            for transfer in pending:
                transfer_id = str(transfer.get("transfer_id", transfer.get("id")))
                st.markdown(f'<div class="zc-row"><div><div class="zc-row-title">{html_text(transfer.get("filename", "Incoming file"))}</div><div class="zc-row-meta">{fmt_bytes(transfer.get("size", 0))} · from {html_text(transfer.get("peer_id", "peer"))}</div></div><div class="zc-row-value">Pending</div></div>', unsafe_allow_html=True)
                accept, reject = st.columns(2)
                with accept:
                    if st.button("Accept", key=f"accept_{transfer_id}", use_container_width=True):
                        ok, message = service.accept(transfer_id)
                        st.success(message) if ok else st.error(message)
                with reject:
                    if st.button("Reject", key=f"reject_{transfer_id}", use_container_width=True):
                        ok, message = service.reject(transfer_id)
                        st.info(message) if ok else st.error(message)

    section_header("Transfer history", "Integrity and throughput data recorded locally")
    if not history:
        empty_state("No transfer history", "Completed and failed transfers will appear here after the first exchange.")
    else:
        for transfer in history:
            status = str(transfer.get("status", "unknown")).lower()
            status_label = status.replace("_", " ").title()
            st.markdown(f'<div class="zc-row"><div style="display:flex;gap:.7rem;align-items:center"><span class="zc-link">{status_html(status_label, _status_tone(status))}</span><div><div class="zc-row-title">{html_text(transfer.get("filename", "File"))}</div><div class="zc-row-meta">{html_text(transfer.get("direction", "transfer").title())} · {fmt_bytes(transfer.get("size", 0))} · {html_text(fmt_time(transfer.get("completed_at", transfer.get("created_at"))))}</div></div></div><div class="zc-row-value"><span class="zc-mono">{html_text(str(transfer.get("sha256", "—"))[:16])}</span></div></div>', unsafe_allow_html=True)
