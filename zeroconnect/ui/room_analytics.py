"""Host-only analytics for an active browser room."""

import pandas as pd
import plotly.express as px
import streamlit as st

from .analytics import _show
from .common import fmt_bytes, metrics, panel_header

_TIMELINE = {
    "join_requests": "Join requests", "messages": "Messages", "file_offers": "File offers",
    "first_downloads_served": "Downloads served", "tasks_completed": "Task completions",
}


def render(snapshot: dict) -> None:
    stats = snapshot["metrics"]
    counts = stats["counts"]
    calls = stats["calls"]
    guests = [row for row in snapshot["members"] if row["id"] != "host" and row["status"] == "active"]
    tasks = [row for row in snapshot["notes"] if row["kind"] == "task"]
    completed = sum(row["done"] for row in tasks)
    panel_header("Room activity", "Live counts for this browser room. Restored material appears in the task board, while activity starts fresh.")
    metrics([
        ("Guests online", sum(row["online"] for row in guests), f"{stats['peak_approved_guests']} peak approved"),
        ("Messages sent", counts.get("messages", 0), "Since the room opened"),
        ("Tasks done", f"{completed} / {len(tasks)}", "Current task board"),
        ("Files served", counts.get("first_downloads_served", 0),
         f"{fmt_bytes(counts.get('first_download_bytes', 0))} in first full downloads"),
    ])
    if stats["timeline"]:
        rows = [
            {"Minute after start": row["minute"], "Event": label, "Count": row[key]}
            for row in stats["timeline"] for key, label in _TIMELINE.items() if row.get(key)
        ]
        if rows:
            with st.container(border=True):
                panel_header("Activity by five-minute window")
                figure = px.bar(pd.DataFrame(rows), x="Minute after start", y="Count", color="Event",
                                color_discrete_sequence=["#79ddf7", "#a8b9ff", "#75d5a7", "#efc57c", "#ff929f"])
                _show(figure, "Recorded room activity grouped by five-minute window")
    else:
        st.caption("Invite a guest, send a message, or share a file to populate the activity chart.")
    joins, files, voice = st.columns(3)
    joins.metric("Approved joins", counts.get("joins_approved", 0),
                 help=f"{counts.get('join_requests', 0)} requests · {counts.get('joins_declined', 0)} declined")
    files.metric("File offers created", counts.get("file_offers", 0),
                 help=f"{counts.get('offers_accepted', 0)} acceptances · {counts.get('offers_declined', 0)} declines")
    voice.metric("Calls connected", calls["connected"],
                 help=f"{calls['started']} started · {calls['unconnected']} ended before connecting")
    minutes = calls["total_connected_seconds"] / 60
    st.caption(f"{calls['active']} active calls · {minutes:.1f} min across ended connected calls · "
               f"{counts.get('ai_requests', 0)} AI requests")
    st.download_button("Export activity counts", data=pd.DataFrame(stats["timeline"], columns=["minute", *counts]).fillna(0).to_csv(index=False),
                       file_name="zero-connect-room-activity.csv", mime="text/csv", on_click="ignore",
                       disabled=not stats["timeline"], help="Exports event counts without names, messages, or filenames.")
