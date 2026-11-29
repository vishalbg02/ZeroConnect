"""Operational overview dashboard."""

from __future__ import annotations

from typing import Any

import streamlit as st

from .common import as_rows, call, empty_state, fmt_bytes, fmt_time, html_text, metric_card, page_header, panel_header, section_header, status_html


def render(runtime: Any) -> None:
    page_header("Operations", "Your collaboration space", "A calm, live view of peer connectivity, secure sessions, and file exchange from this device.", "pulse")
    if st.button("Refresh data", key="overview_refresh"):
        st.rerun()

    snapshot = call(runtime, ("status_snapshot", "health_snapshot"), default={}) or {}
    peers = as_rows(call(runtime, ("list_peers", "get_peers"), default=[]))
    sessions = as_rows(call(runtime, ("list_sessions", "get_sessions"), default=[]))
    transfers = as_rows(call(runtime, ("list_transfers", "get_transfers"), limit=100, default=[]))
    active = [row for row in sessions if str(row.get("state", row.get("status", ""))).lower() in {"active", "connected", "open"}]
    connected = [row for row in peers if str(row.get("status", "")).lower() in {"connected", "online", "reachable"}]
    successful = [row for row in transfers if str(row.get("status", "")).lower() in {"completed", "success", "succeeded"}]
    failed = [row for row in transfers if str(row.get("status", "")).lower() in {"failed", "error"}]
    total_bytes = sum(int(row.get("size", row.get("bytes_transferred", 0)) or 0) for row in transfers)

    status = str(snapshot.get("status", "Service ready"))
    health_tone = "success" if snapshot.get("healthy", True) else "warning"
    st.markdown(f'<div class="zc-panel-elevated"><div class="zc-panel-head"><div><div class="zc-panel-title">Runtime status</div><div class="zc-panel-meta">Background networking and local persistence</div></div>{status_html(status, health_tone)}</div><div class="zc-row"><div><div class="zc-row-title">Device</div><div class="zc-row-meta">{html_text(snapshot.get("display_name", "Local device"))}</div></div><div class="zc-row-value">{html_text(snapshot.get("host", "0.0.0.0"))}:{html_text(snapshot.get("listen_port", snapshot.get("tcp_port", "—")))}</div></div></div>', unsafe_allow_html=True)

    section_header("At a glance", "Live values from the local runtime and SQLite records")
    for row in ((
        ("Discovered peers", len(peers), "Visible on the local network", False),
        ("Connected peers", len(connected), "Trusted active connections", True),
        ("Active sessions", len(active), "Authenticated sessions", False),
    ), (
        ("Total transfers", len(transfers), f"{len(successful)} completed", False),
        ("Data moved", fmt_bytes(total_bytes), "Recorded transfer volume", False),
        ("Failed transfers", len(failed), "Requires attention" if failed else "No failures recorded", bool(failed)),
    )):
        cols = st.columns(3)
        for column, (label, value, detail, accent) in zip(cols, row):
            with column:
                metric_card(label, value, detail, accent)

    left, right = st.columns([1.25, .9], gap="large")
    with left:
        section_header("Recent activity", "Events recorded by the runtime")
        events = as_rows(call(runtime, ("recent_events", "list_events"), limit=8, default=[]))
        if not events:
            empty_state("No activity yet", "Connect to another device or complete a file exchange to begin building a local activity trail.")
        else:
            for event in events:
                payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
                title = event.get("event_type", event.get("kind", event.get("type", "Event")))
                detail = payload.get("filename") or payload.get("body") or payload.get("error") or "Operation recorded"
                st.markdown(f'<div class="zc-row"><div><div class="zc-row-title">{html_text(str(title).replace(".", " ").title())}</div><div class="zc-row-meta">{html_text(detail)}</div></div><div class="zc-row-value">{html_text(fmt_time(event.get("created_at", event.get("timestamp"))))}</div></div>', unsafe_allow_html=True)

    with right:
        section_header("Transfer performance", "Verified completed transfers")
        completed = [row for row in transfers if row in successful]
        if not completed:
            empty_state("No completed transfers", "Throughput and integrity metrics appear after the first successful file exchange.")
        else:
            speeds = [float(row.get("avg_bps", row.get("throughput_bps", 0)) or 0) for row in completed]
            avg_speed = sum(speeds) / len(speeds) if speeds else 0
            metric_card("Average throughput", f"{fmt_bytes(avg_speed)}/s", f"Across {len(completed)} verified file(s)", True)
            st.markdown(f'<div class="zc-panel" style="margin-top:.8rem"><div class="zc-row"><div class="zc-row-title">Verification coverage</div><div class="zc-row-value">{len(completed)}/{len(transfers)}</div></div><div class="zc-row"><div class="zc-row-title">Latest verified file</div><div class="zc-row-value">{html_text(completed[0].get("filename", "—"))}</div></div></div>', unsafe_allow_html=True)
