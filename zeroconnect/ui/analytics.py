"""Visualize observed transfers, sessions, and messages."""

from datetime import datetime

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from .common import (
    empty_state, fmt_bytes, fmt_speed, fmt_time, id_labels, metrics, page_header,
    panel_header, record_status, table, text, title_case,
)


_PERIODS = {"7 days": 7, "30 days": 30, "90 days": 90, "All time": None}
_COLORS = ["#79ddf7", "#a8b9ff", "#75d5a7", "#efc57c", "#ff929f", "#9aaec2"]
_OUTCOMES = {"Completed": "#75d5a7", "Failed": "#ff929f", "Rejected": "#efc57c"}


def render(runtime) -> None:
    page_header("Analytics", "Review the performance and outcomes recorded by this device. Daily charts use UTC.")
    session = runtime.guest.session
    if session:
        from .room_analytics import render as render_room
        peer, room = st.tabs(["Direct peers", "Live browser room"], key="analytics-source", on_change="rerun")
        if room.open:
            with room:
                render_room(session.host_snapshot())
        if peer.open:
            with peer:
                _render_peers(runtime)
    else:
        _render_peers(runtime)


def _render_peers(runtime) -> None:
    period = st.segmented_control("Date range", tuple(_PERIODS), default="30 days", key="zc-analytics-period")
    data = runtime.analytics_snapshot(_PERIODS[period or "30 days"])
    summary = data["summary"]
    success = summary["successful_transfers"]
    failures = summary["failed_transfers"]
    rejected = summary["rejected_transfers"]
    finished = success + failures
    metrics([
        ("File traffic", fmt_bytes(summary["bytes_transferred"]), f"{summary['total_transfers']} transfers recorded"),
        ("Success rate", f"{success / finished:.0%}" if finished else "—", f"{success} verified · {failures} failed"),
        ("Average throughput", fmt_speed(summary["average_bps"]), "Verified transfers"),
        ("Sessions", summary["total_sessions"], f"{summary['total_messages']} messages"),
    ])
    if not (summary["total_transfers"] or summary["total_sessions"] or summary["total_messages"]):
        empty_state("No telemetry in this range", "Connect to another device or send a file to populate these charts.")
        return

    left, right = st.columns([1.6, 1], vertical_alignment="top")
    with left:
        with st.container(border=True):
            panel_header("Transfer volume by day", "Actual bytes transferred")
            _transfer_volume(data["transfer_days"])
    with right:
        with st.container(border=True):
            panel_header("Transfer outcomes")
            _outcomes(success, failures, rejected)

    a, b = st.columns(2, vertical_alignment="top")
    with a:
        with st.container(border=True):
            panel_header("Throughput by day", "Mean across verified transfers")
            _throughput(data["transfer_days"])
        with st.container(border=True):
            panel_header("Connection activity")
            _count_chart(data["connection_days"], "state", "Sessions", "No sessions in this range.")
    with b:
        with st.container(border=True):
            panel_header("Verified file sizes")
            if data["transfer_sizes"]:
                chart = px.bar(data["transfer_sizes"], x="bucket", y="count", labels={
                    "bucket": "File size", "count": "Files",
                }, color_discrete_sequence=_COLORS)
                _show(chart, "Verified file size distribution")
            else:
                st.caption("No verified files in this range.")
        with st.container(border=True):
            panel_header("Message activity")
            _count_chart(data["message_days"], "direction", "Messages", "No messages in this range.")
    if data["recent_sessions"]:
        _connection_timing(data["connection_timing"])
        _sessions(data["recent_sessions"], id_labels(runtime.list_peers()))


def _connection_timing(rows: list[dict]) -> None:
    with st.container(border=True):
        panel_header("Session timing", "Daily averages from recorded connection and disconnect timestamps")
        if not any(row["connection_samples"] for row in rows):
            st.caption("Connected sessions will appear here.")
            return
        left, right = st.columns(2)
        for col, field, samples, label in (
            (left, "connect_seconds", "connection_samples", "Time to connect"),
            (right, "session_seconds", "session_samples", "Connected session length"),
        ):
            with col:
                data = [{"Date (UTC)": row["day"], "Seconds": row[field], "Samples": row[samples]}
                        for row in rows if row[samples]]
                st.caption(label)
                if data:
                    figure = px.line(data, x="Date (UTC)", y="Seconds", hover_data=["Samples"], markers=True,
                                     color_discrete_sequence=_COLORS)
                    _show(figure, label)
                else:
                    st.caption("No completed sessions in this range.")
        st.download_button("Export session timing", data=pd.DataFrame(rows).to_csv(index=False),
                           file_name="zeroconnect-session-timing.csv", mime="text/csv", on_click="ignore")


def _show(figure: go.Figure, description: str) -> None:
    figure.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font={"color": "#b6c5d5", "size": 11}, height=225,
        margin={"l": 5, "r": 5, "b": 10, "t": 12},
        legend={"orientation": "h", "font": {"size": 10}, "title_text": ""},
        xaxis={"gridcolor": "#273746"}, yaxis={"gridcolor": "#273746", "rangemode": "tozero"},
    )
    st.plotly_chart(figure, theme=None, width="stretch", config={"displayModeBar": False}, alt=description)


def _transfer_volume(rows: list[dict]) -> None:
    if not rows:
        st.caption("No transfers in this range.")
        return
    frame = pd.DataFrame(rows)
    frame["Status"] = frame["status"].map(title_case)
    frame["MiB"] = frame["bytes"].fillna(0) / 1024 ** 2
    figure = px.bar(frame, x="day", y="MiB", color="Status", labels={"day": "Date (UTC)"},
                    color_discrete_map=_OUTCOMES, color_discrete_sequence=_COLORS)
    _show(figure, "File transfer volume by date and outcome")


def _outcomes(success: int, failed: int, rejected: int) -> None:
    counts = {"Completed": success, "Failed": failed, "Rejected": rejected}
    observed = {status: count for status, count in counts.items() if count}
    if not observed:
        st.caption("No completed, failed, or declined transfers in this range.")
        return
    figure = go.Figure(go.Pie(labels=list(observed), values=list(observed.values()), hole=.66,
                              textinfo="none", marker={"colors": [_OUTCOMES[name] for name in observed]}))
    figure.update_layout(annotations=[{"text": str(sum(observed.values())), "showarrow": False, "font": {"size": 22}}])
    _show(figure, "Completed, failed, and declined transfer counts")
    if failed:
        st.caption(f"{failed} failed. Review Diagnostics and individual transfer details for errors.")


def _throughput(rows: list[dict]) -> None:
    completed = [item for item in rows if item["status"] == "completed" and item["average_bps"] is not None]
    if not completed:
        st.caption("No recorded throughput in this range.")
        return
    points = [{"Date (UTC)": item["day"], "MiB/s": item["average_bps"] / 1024 ** 2} for item in completed]
    figure = px.line(points, x="Date (UTC)", y="MiB/s", markers=True, color_discrete_sequence=_COLORS)
    _show(figure, "Average verified transfer throughput by date")


def _count_chart(rows: list[dict], series: str, label: str, empty: str) -> None:
    if not rows:
        st.caption(empty)
        return
    frame = pd.DataFrame(rows)
    frame[series] = frame[series].map(title_case)
    figure = px.bar(frame, x="day", y="count", color=series, color_discrete_sequence=_COLORS,
                    labels={"day": "Date (UTC)", "count": label})
    _show(figure, f"{label} by date")


def _sessions(rows: list[dict], labels: dict[str, str]) -> None:
    with st.container(border=True):
        panel_header("Recent sessions", "Latest 12 in this date range")
        table(("Peer", "Opened", "Setup", "Connected for", "State"), [
            (text(labels.get(row.get("peer_id"), row.get("peer_id"))),
             text(fmt_time(row.get("started_at"), compact=True)),
             text(_duration(row.get("started_at"), row.get("connected_at"))),
             text(_duration(row.get("connected_at"), row.get("ended_at"))),
             record_status(row.get("state", "")))
            for row in rows[:12]
        ])


def _duration(start: str | None, end: str | None) -> str:
    if not start or not end:
        return "—"
    try:
        seconds = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()
    except ValueError:
        return "—"
    return f"{seconds / 60:.1f} min" if seconds >= 60 else f"{max(seconds, 0):.1f} s"
