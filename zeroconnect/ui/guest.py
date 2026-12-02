"""Local host control panels for browser rooms."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import BytesIO
from urllib.parse import urlencode

import qrcode
import streamlit as st

from zeroconnect.guest.server import DEFAULT_GUEST_PORT, suggested_address
from zeroconnect.guest.session import GuestAccessError

from . import guest_ai
from .common import empty_state, fmt_bytes, page_header, panel_header, status_html, text


def render(runtime) -> None:
    page_header("Guest Session", "Host a browser room for people on this Wi-Fi.")
    guest = runtime.guest
    session = guest.session
    if session is None:
        st.session_state.pop("room_ai_state", None)
        _start(runtime)
        return

    snapshot = session.host_snapshot()
    members = snapshot["members"]
    pending = [member for member in members if member["status"] == "waiting"]
    active = [member for member in members if member["status"] == "active"]
    st.html("<style>.st-key-room-call-entry a { color: #0b1a22; }</style>")
    overview, calls, end = st.columns([3, 2, 1.4], vertical_alignment="center")
    overview.html(status_html(f"Room open · {sum(member['id'] != 'host' for member in active)} approved", "success"))
    host_calls = urlencode({"host": session.browser_host_token, "view": "calls"})
    with calls.container(key="room-call-entry"):
        st.link_button("Open voice & video", f"{guest.url}/#{host_calls}", type="primary", width="stretch",
                       icon=":material/video_call:",
                       help="Opens your private host call screen. Share only the guest invite.")
    with end:
        with st.popover("End session", width="stretch"):
            st.write("End guest access and clear the room’s temporary data.")
            if st.button("End room now", type="primary"):
                guest.stop()
                st.session_state.pop("room_ai_state", None)
                st.rerun()

    for member in pending:
        _review_join(session, member)

    room, chat, notes, files, ai = st.tabs(
        ["People & invite", "Chat", "Notes & tasks", "Files", "Local AI"],
        key="guest-room-tab", on_change="rerun",
    )
    if room.open:
        with room:
            _invite(guest, session, snapshot["invites"])
            _people(session, members)
            _search(snapshot)
            with st.expander("Export a session pack"):
                st.caption("Includes notes, tasks, and a file manifest. Download the files separately.")
                transcript = st.checkbox("Include the recent transcript", key="guest-export-chat")
                st.download_button("Download ZIP", data=session.export(transcript), file_name="zeroconnect-room.zip",
                                   mime="application/zip", on_click="ignore")
    if chat.open:
        with chat:
            _chat(session, snapshot["messages"])
    if notes.open:
        with notes:
            _notes(session, snapshot)
    if files.open:
        with files:
            _files(guest, session, snapshot)
    if ai.open:
        with ai:
            guest_ai.render(session, snapshot)


def _start(runtime) -> None:
    with st.container(border=True):
        panel_header("Host on your network", "Guests join from a browser on the same Wi-Fi or hotspot.")
        st.caption("After starting the room, share the invite QR and use Open voice & video to take calls.")
        with st.form("guest-start", border=False):
            address = st.text_input("This computer’s LAN IPv4 address", value=suggested_address(),
                                    placeholder="192.168.1.42", max_chars=15,
                                    help="Check the IPv4 address in this device’s Wi-Fi settings if you are unsure.")
            with st.expander("Network options"):
                port = st.number_input("Guest HTTPS port", min_value=1024, max_value=65535, value=DEFAULT_GUEST_PORT)
            started = st.form_submit_button("Host a session", type="primary")
        if started:
            try:
                runtime.guest.start(address, int(port), runtime.config.display_name, runtime.max_file_size())
            except ValueError as error:
                st.error(str(error))
            except OSError:
                st.error("Check that the IPv4 address belongs to this computer and that the guest HTTPS port is free.")
            except RuntimeError as error:
                st.error(str(error))
            else:
                st.rerun()
    with st.expander("Connection check"):
        detected = suggested_address()
        st.write(f"Routed IPv4 address is **{detected}**." if detected else "No routed private IPv4 address was detected.")
        st.write("Use the host’s Wi-Fi address, allow the guest HTTPS port on your private firewall profile, and check whether the Wi-Fi isolates devices. If it does, switch both devices to a hotspot that allows device-to-device traffic.")


def _invite(guest, session, invites: list[dict]) -> None:
    with st.container(border=True):
        panel_header("Invite a guest", "Share one QR or link privately with each guest.")
        code = None
        if invites:
            remaining = {invite["code"]: invite["seconds"] for invite in reversed(invites)}
            preferred = st.session_state.pop("guest-new-invite", None)
            if preferred in remaining:
                st.session_state["guest-share-invite"] = preferred
            elif st.session_state.get("guest-share-invite") not in remaining:
                st.session_state.pop("guest-share-invite", None)
            code = (
                st.selectbox("Choose an active invite", list(remaining), key="guest-share-invite")
                if len(remaining) > 1 else next(iter(remaining))
            )
            link = f"{guest.url}/#{urlencode({'invite': code})}"
            qr_col, share_col = st.columns([1, 3], vertical_alignment="center")
            with qr_col:
                image = BytesIO()
                qrcode.make(link).save(image, format="PNG")
                st.image(image.getvalue(), width=176, caption="Scan to join")
            with share_col:
                st.caption("Invite link · opens with the code filled in")
                st.code(link, language=None, wrap_lines=True)
                st.caption(f"One use · expires in {max(1, (remaining[code] + 59) // 60)} min")
        else:
            st.caption("Create a new invite when you’re ready to add another guest.")
        with st.form("room-invite", border=False, clear_on_submit=True):
            prefix = st.text_input("Custom code prefix (optional)", max_chars=20, placeholder="e.g. STUDY-GROUP",
                                   help="A random ending keeps the code hard to guess. Leave blank for a fully random code.")
            if st.form_submit_button("Create invite"):
                try:
                    new_code = session.issue_invite(prefix)
                except ValueError as error:
                    st.error(str(error))
                else:
                    st.session_state["guest-new-invite"] = new_code
                    st.rerun()
        if code:
            with st.expander("Join manually"):
                st.caption("Guest address")
                st.code(guest.url, language=None, wrap_lines=True)
                st.caption("Manual invite code")
                st.code(code, language=None, wrap_lines=True)
        with st.expander("Verify the local HTTPS certificate"):
            st.write("Verify this fingerprint before entering the invite code. Calls need a browser-trusted HTTPS certificate for camera and microphone access.")
            st.code(guest.fingerprint, language=None, wrap_lines=True)
            st.download_button("Download public certificate", guest.certificate, "guest-room.crt",
                               mime="application/x-x509-ca-cert", on_click="ignore")


def _review_join(session, member: dict) -> None:
    with st.container(border=True):
        panel_header("Join request")
        st.text(member["name"])
        left, right = st.columns(2)
        if left.button("Approve guest", type="primary", key=f"room-approve-{member['id']}"):
            _action(session.approve, True, member["id"])
        if right.button("Decline guest", key=f"room-decline-{member['id']}"):
            _action(session.approve, False, member["id"])


def _people(session, members: list[dict]) -> None:
    with st.container(border=True):
        panel_header("People")
        guests = [member for member in members if member["id"] != "host" and member["status"] == "active"]
        if not guests:
            st.caption("Approved guests will appear here.")
        for person in guests:
            name, remove = st.columns([2, 1], vertical_alignment="center")
            name.text(f"{person['name']} · {'Online' if person['online'] else 'Away'}")
            if remove.button("Remove", key=f"room-remove-{person['id']}"):
                _action(session.remove_member, person["id"])


def _chat(session, messages: list[dict]) -> None:
    with st.container(border=True):
        panel_header("Conversation")
        with st.container(height=330, border=False, autoscroll=True):
            if not messages:
                empty_state("Start the conversation", "Messages in this room appear here.")
            else:
                chat = "".join(
                    f'<li class="{"zc-outgoing" if row["actor"] == "host" else ""}"><small>{text(row["author"])}</small><p>{text(row["text"])}</p></li>'
                    for row in messages
                )
                st.html(f'<ol class="zc-chat">{chat}</ol>')
        with st.form("guest-compose", clear_on_submit=True, border=False):
            message = st.text_input("Message", max_chars=2000, placeholder="Write a message…")
            if st.form_submit_button("Send message", type="primary"):
                _action(session.send_message, "host", message)


def _notes(session, snapshot: dict) -> None:
    people = {person["id"]: person["name"] for person in snapshot["members"] if person["status"] == "active"}
    people["host"] = snapshot["host"]
    with st.container(border=True):
        panel_header("Notes & tasks", "Pin decisions and assign follow-up work.")
        with st.form("room-note", clear_on_submit=True, border=False):
            kind = st.radio("Type", ("Note", "Task"), horizontal=True)
            title = st.text_input("Title", max_chars=100)
            body = st.text_area("Details", max_chars=6000)
            assignee = st.selectbox("Task assignee", ["", *people], format_func=lambda key: people.get(key, "Unassigned"))
            if st.form_submit_button("Add to room", type="primary"):
                _action(session.add_note, "host", title, body, kind.lower(), assignee if kind == "Task" else "")
        for note in snapshot["notes"]:
            st.divider()
            st.html(f"<strong>{text(note['title'])}</strong>")
            state = "Completed" if note["done"] else note["kind"].capitalize()
            st.caption(f"{'Pinned · ' if note['pinned'] else ''}{state} · {note['assigned_to'] or note['author']}")
            st.text(note["body"])
            first, second, third = st.columns(3)
            if first.button("Unpin" if note["pinned"] else "Pin", key=f"pin-{note['id']}"):
                _action(session.change_note, "host", note["id"], "pin")
            if note["kind"] == "task" and second.button("Reopen" if note["done"] else "Mark done", key=f"task-{note['id']}"):
                _action(session.change_note, "host", note["id"], "done")
            if third.button("Remove note", key=f"note-remove-{note['id']}"):
                _action(session.change_note, "host", note["id"], "remove")


def _files(guest, session, snapshot: dict) -> None:
    with st.container(border=True):
        panel_header("Shared files", f"Up to {fmt_bytes(snapshot['file_limit'])} per file")
        with st.form("guest-offer", clear_on_submit=True, border=False):
            upload = st.file_uploader("Choose a file", max_upload_size=max(1, snapshot["file_limit"] // 1048576))
            if st.form_submit_button("Offer file", type="primary"):
                if upload is None:
                    st.error("Choose a file first.")
                else:
                    _action(session.offer_file, "host", upload.name, upload.getbuffer())
        if not snapshot["files"]:
            st.caption("File offers will appear here.")
        for item in snapshot["files"]:
            _file(guest, session, item)


def _file(guest, session, item: dict) -> None:
    file_id = item["id"]
    st.html(f"<strong>{text(item['name'])}</strong>")
    st.caption(f"{item['author']} · {fmt_bytes(item['size'])} · {item['status'].capitalize()} · {item['download_count']} downloads served")
    if item["status"] == "offered":
        left, right = st.columns(2)
        if left.button("Accept", key=f"guest-accept-{file_id}"):
            _action(session.review_file, "host", file_id, True)
        if right.button("Decline", key=f"guest-decline-{file_id}"):
            _action(session.review_file, "host", file_id, False)
    if item["status"] in {"accepted", "downloaded"}:
        if item["size"] <= 10 * 1024 * 1024:
            try:
                offer, data = session.download("host", file_id)
            except (GuestAccessError, ValueError, RuntimeError, OSError):
                st.warning("This file is unavailable or failed its integrity check.")
            else:
                st.download_button("Download", data=data, file_name=offer.name, mime="application/octet-stream",
                                   key=f"guest-download-{file_id}", on_click=lambda: session.mark_downloaded("host", file_id))
        elif st.button("Prepare download link", key=f"guest-ticket-{file_id}"):
            try:
                ticket = session.issue_download("host", file_id)
            except (GuestAccessError, ValueError) as error:
                st.error(str(error))
            else:
                st.link_button("Download file", f"{guest.url}/file/{ticket}")
    with st.expander("SHA-256 digest"):
        st.code(item["sha256"], language=None, wrap_lines=True)
    if st.button("Remove offer", key=f"guest-remove-{file_id}"):
        _action(session.remove_file, "host", file_id)


def _search(snapshot: dict) -> None:
    with st.expander("Search the room"):
        query = st.text_input("Keyword", key="room-search", max_chars=100).strip().casefold()
        records = [("Message", row["text"], row["author"], row["time"]) for row in snapshot["messages"]]
        records += [("Note or task", f"{row['title']} · {row['body']}", row["author"], row["created"]) for row in snapshot["notes"]]
        records += [("File", row["name"], row["author"], row["created"]) for row in snapshot["files"]]
        author = st.selectbox("Author", ["Anyone", *sorted({row[2] for row in records})])
        after = st.date_input("On or after", value=None, max_value=datetime.now(timezone.utc).date() + timedelta(days=1))
        hits = [row for row in records if query in row[1].casefold()
                and (author == "Anyone" or row[2] == author)
                and (after is None or datetime.fromtimestamp(row[3]).date() >= after)]
        st.caption(f"{len(hits)} matching items")
        for kind, content, by, _ in reversed(hits[-30:]):
            st.caption(f"{kind} · {by}")
            st.text(content[:340])


def _action(method, *args) -> None:
    try:
        method(*args)
    except (GuestAccessError, ValueError, OSError) as error:
        st.error(str(error) if not isinstance(error, OSError) else "The room could not save this change.")
    else:
        st.rerun()
