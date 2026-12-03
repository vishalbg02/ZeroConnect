"""An at-a-glance view of the active workspace and locally saved rooms."""

from datetime import datetime

import streamlit as st

from .common import empty_state, metrics, page_header, page_link, panel_header, table, text


def render(runtime) -> None:
    page_header("Overview", "Check the current workspace and the rooms you’ve saved on this computer.")
    _live_workspace(runtime)
    with st.container(border=True):
        panel_header("Saved rooms")
        try:
            rooms = runtime.room_archive.list()
        except OSError:
            st.warning("Saved rooms could not be read from local storage.")
            return
        if rooms:
            table(("Room", "Saved on this device", "Files"), [
                (text(room.name), datetime.fromtimestamp(room.saved_at).strftime("%d %b %Y, %H:%M"),
                 "Unreadable" if room.damaged else str(room.files)) for room in rooms
            ])
            st.caption("Choose a saved room when you start your next workspace.")
        else:
            st.caption("Save a snapshot from People & invite to reopen notes, tasks, and shared files later.")


@st.fragment(run_every="5s")
def _live_workspace(runtime) -> None:
    session = runtime.guest.session
    with st.container(border=True):
        if session is None:
            panel_header("Your workspace is closed", "Start a workspace, then share its invite with the people you want to join.")
            page_link("workspace", "Set up workspace")
            return
        snapshot = session.host_snapshot()
        panel_header("Current workspace", f"Hosted by {session.host}")
        approved = [row for row in snapshot["members"] if row["id"] != "host" and row["status"] == "active"]
        pending = sum(row["status"] == "waiting" for row in snapshot["members"])
        counts = snapshot["metrics"]["counts"]
        metrics([
            ("People online", sum(row["online"] for row in approved), f"{len(approved)} approved participants"),
            ("Invitations", len(snapshot["invites"]), f"{pending} waiting for approval"),
            ("Messages sent", counts.get("messages", 0), "Since this workspace opened"),
            ("File offers", counts.get("file_offers", 0), "Since this workspace opened"),
        ])
        if approved:
            table(("Participant", "Presence"), [
                (text(member["name"]), "Online" if member["online"] else "Away") for member in approved
            ])
        else:
            empty_state("Waiting for the first participant", "Share an invite, then approve their request in Shared Workspace.")
        page_link("workspace", "Open workspace")
