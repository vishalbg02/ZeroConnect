"""Telemetry visualisations backed by persisted records."""

from __future__ import annotations

from typing import Any

import streamlit as st

from zeroconnect.analytics import insights

from .common import as_rows, call, empty_state, fmt_bytes, page_header, section_header


def _chart_layout(figure: Any) -> Any:
    figure.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"family": "Inter, sans-serif", "color": "#9BAEC2", "size": 12},
        margin={"l": 12, "r": 12, "t": 44, "b": 12},
        legend={"orientation": "h", "y": 1.08, "x": 0},
        hoverlabel={"bgcolor": "#142235", "font": {"color": "#F4F8FC"}},
    )
    figure.update_xaxes(showgrid=False, zeroline=False, linecolor="#23354B")
    figure.update_yaxes(showgrid=True, gridcolor="rgba(155,174,194,.12)", zeroline=False)
    return figure


def render(runtime: Any) -> None:
    page_header("Insights", "Analytics", "Transparent performance views calculated from recorded sessions and verified transfers.", "chart")
    transfers = as_rows(call(runtime, ("list_transfers", "get_transfers"), limit=500, default=[]))
    sessions = as_rows(call(runtime, ("list_sessions", "get_sessions"), limit=500, default=[]))
    if not transfers and not sessions:
        empty_state("Analytics will appear here", "Complete a connection or file transfer to start collecting operational telemetry.")
        return
    try:
        import pandas as pd
        import plotly.express as px
    except ImportError:
        st.error("Install Pandas and Plotly to view analytics.")
        return

    completed = [row for row in transfers if str(row.get("status", "")).lower() == "completed"]
    failed = [row for row in transfers if str(row.get("status", "")).lower() in {"failed", "error"}]
    speeds = [float(row.get("avg_bps", row.get("throughput_bps", 0)) or 0) for row in completed if row.get("avg_bps", row.get("throughput_bps"))]
    total_bytes = sum(int(row.get("size", 0) or 0) for row in transfers)
    summary = st.columns(4)
    summary[0].metric("Recorded transfers", len(transfers))
    summary[1].metric("Success rate", f"{(len(completed) / len(transfers) * 100):.0f}%" if transfers else "—")
    summary[2].metric("Average throughput", f"{fmt_bytes(sum(speeds) / len(speeds))}/s" if speeds else "—")
    summary[3].metric("Data moved", fmt_bytes(total_bytes))

    frame = pd.DataFrame(transfers)
    if not frame.empty:
        if "created_at" in frame:
            frame["timestamp"] = pd.to_datetime(frame["created_at"], errors="coerce")
        elif "started_at" in frame:
            frame["timestamp"] = pd.to_datetime(frame["started_at"], errors="coerce")
        left, right = st.columns(2, gap="large")
        with left:
            section_header("Transfer outcomes", "Successful and failed records")
            counts = frame["status"].value_counts().rename_axis("status").reset_index(name="count") if "status" in frame else pd.DataFrame()
            if not counts.empty:
                figure = px.bar(counts, x="status", y="count", color="status", color_discrete_sequence=["#63D39B", "#E7B66A", "#F0808C", "#66C7F2"], title=None)
                st.plotly_chart(_chart_layout(figure), use_container_width=True, config={"displayModeBar": False})
        with right:
            section_header("File sizes", "Recorded payload volume by transfer")
            if "size" in frame:
                figure = px.scatter(frame, x="timestamp" if "timestamp" in frame else frame.index, y="size", color="status" if "status" in frame else None, hover_name="filename" if "filename" in frame else None, color_discrete_sequence=["#66C7F2", "#63D39B", "#F0808C"], title=None)
                figure.update_yaxes(tickformat="~s")
                st.plotly_chart(_chart_layout(figure), use_container_width=True, config={"displayModeBar": False})

    section_header("Operational readout", "Rule-based observations from local records")
    try:
        readout = insights(runtime.db)
    except Exception:
        readout = []
    if readout:
        for message in readout:
            st.markdown(f'<div class="zc-row"><div class="zc-row-title">{message}</div></div>', unsafe_allow_html=True)
    else:
        empty_state("No additional observations", "More history will make performance patterns easier to interpret.")
    if sessions:
        st.caption(f"{len(sessions)} session record(s) available for connection analysis.")
