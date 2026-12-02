"""Compose file offers, review incoming requests, and track integrity."""

import streamlit as st

from .common import (
    empty_state, fmt_bytes, fmt_speed, fmt_time, id_labels, is_pending,
    page_header, page_link, panel_header, peer_label, record_status, submit_job,
    table, text,
)

_ACTIVE = {"transferring", "verifying", "awaiting_verification", "awaiting_acceptance"}


def render(runtime) -> None:
    page_header("File Transfers", "Send files directly to trusted peers and review verified receipts.")
    peers = runtime.list_peers()
    labels = id_labels(peers)
    compose, inbox = st.columns([1, 1.25], vertical_alignment="top")
    with compose:
        _compose(runtime, peers)
    with inbox:
        _inbox(runtime, labels)

    records = runtime.list_transfers(limit=100)
    active = [record for record in records if record.get("status") in _ACTIVE]
    if active:
        with st.container(border=True):
            panel_header("In progress")
            for item in active:
                _progress(item, labels)

    with st.container(border=True):
        panel_header("Transfer history", "Latest 100 recorded offers")
        if not records:
            empty_state("No recorded transfers", "Once you send or receive a file, its status and integrity details appear here.")
            return
        mode = st.segmented_control("Filter transfers", ("All", "Verified", "Failed", "Declined"),
                                    default="All", key="zc-transfer-filter")
        filter_status = {"Verified": "completed", "Failed": "failed", "Declined": "rejected"}.get(mode)
        filtered = [record for record in records if not filter_status or record.get("status") == filter_status]
        if not filtered:
            st.caption("No transfers match this filter.")
            return
        table(("File", "Peer", "Size", "Speed", "Status"), [
            (text(item.get("filename")), text(labels.get(item.get("peer_id"), item.get("peer_id"))),
             text(fmt_bytes(item.get("size"))), text(fmt_speed(item.get("average_bps"))),
             record_status(item.get("status", "")))
            for item in filtered
        ])
        selection = st.selectbox(
            "Inspect transfer",
            options=filtered,
            index=None,
            format_func=lambda rec: f"{rec['filename']} · {fmt_time(rec.get('started_at'), compact=True)} · {rec['transfer_id'][-8:]}",
        )
        if selection is not None:
            _details(selection)


def _compose(runtime, peers: list[dict]) -> None:
    with st.container(border=True):
        panel_header("Send a file")
        recipients = {str(item["peer_id"]): item for item in peers if item.get("status") == "connected"}
        if not recipients:
            empty_state("No connected peers", "Confirm both devices' fingerprints before sending a file.")
            page_link("peers", "Open Peers")
            return
        pending = is_pending("offer-file")
        limits = runtime.max_file_size()
        recipient = st.selectbox("Recipient", list(recipients),
                                 format_func=lambda key: f"{peer_label(recipients[key])} · {key[-8:]}")
        upload = st.file_uploader("Choose a file", max_upload_size=limits // 1024 ** 2,
                                  disabled=pending, key="zc-transfer-upload")
        clicked = st.button("Send file", type="primary", width="stretch", disabled=pending or upload is None)
        if clicked and upload:
            if upload.size > limits:
                st.error(f"Choose a file of {fmt_bytes(limits)} or smaller.")
                return
            submit_job(runtime, "offer-file", "offer_upload", recipient, upload.name, upload.getbuffer(),
                       working="Preparing file offer…", success="File offered to the peer.")


def _inbox(runtime, labels: dict[str, str]) -> None:
    with st.container(border=True):
        panel_header("Incoming requests")
        requests = [item for item in runtime.pending_transfers()
                    if item.get("direction") in {"incoming", "inbound"}]
        if not requests:
            empty_state("Nothing to review", "Files offered by connected peers wait here for your approval.")
            return
        for item in requests:
            transfer_id = item["transfer_id"]
            peer_id = item.get("peer_id", "")
            st.html(
                f'<div class="zc-row"><div><strong>{text(item.get("filename"))}</strong>'
                f'<small>{text(labels.get(peer_id, peer_id))} · {text(fmt_bytes(item.get("size")))}</small></div>'
                f'{record_status("pending")}</div>'
            )
            pending = is_pending(f"decision-{transfer_id}")
            yes, no = st.columns(2)
            with yes:
                if st.button("Accept", key=f"accept-{transfer_id}", width="stretch",
                             type="primary", disabled=pending):
                    submit_job(runtime, f"decision-{transfer_id}", "accept_transfer", transfer_id,
                               working="Accepting file…", success="File accepted.")
            with no:
                if st.button("Reject", key=f"reject-{transfer_id}", width="stretch", disabled=pending):
                    submit_job(runtime, f"decision-{transfer_id}", "reject_transfer", transfer_id,
                               working="Rejecting file…", success="File rejected.")


def _progress(item: dict, labels: dict[str, str]) -> None:
    peer_id = item.get("peer_id")
    done = item.get("bytes_transferred") or 0
    size = item.get("size") or 0
    st.html(f'<div class="zc-row"><div><strong>{text(item.get("filename"))}</strong>'
            f'<small>{text(labels.get(peer_id, peer_id))} · {text(fmt_speed(item.get("average_bps")))}</small></div>'
            f'{record_status(item.get("status", ""))}</div>')
    st.progress(min(1.0, max(0.0, done / size)) if size else 0.0,
                text=f"{fmt_bytes(done)} / {fmt_bytes(size)}")


def _details(selection: dict) -> None:
    started = fmt_time(selection.get("started_at"))
    finished = fmt_time(selection.get("completed_at"))
    st.caption(f"Started {started} · Finished {finished}")
    if selection.get("sha256"):
        label = "Verified SHA-256" if selection.get("status") == "completed" else "Reported SHA-256"
        st.caption(label)
        st.code(selection["sha256"], language=None, wrap_lines=True)
    if selection.get("stored_path") and selection.get("status") == "completed":
        st.caption("Saved locally")
        st.code(selection["stored_path"], language=None, wrap_lines=True)
    if selection.get("error") and selection.get("status") == "failed":
        st.caption(str(selection["error"])[:240])
