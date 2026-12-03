"""Local host control panels for browser rooms."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import BytesIO
from urllib.parse import urlencode

import qrcode
import streamlit as st

from zeroconnect.guest.server import DEFAULT_GUEST_PORT, suggested_address
from zeroconnect.guest.session import GuestAccessError

from . import guest_ai, room_analytics
from .common import empty_state, fmt_bytes, page_header, panel_header, status_html, text


def render(runtime) -> None:
    page_header("Guest Session", "Host a browser room for people on this Wi-Fi.")
    guest = runtime.guest
    session = guest.session
    if session is None:
        st.session_state.pop("room_ai_state", None)
        st.session_state.pop("guest-prepared-pack", None)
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
    st.caption(f"Temporary room · about {max(1, (snapshot['seconds_remaining'] + 59) // 60)} min remaining")
    _room_address(guest)
    with end:
        with st.popover("End session", width="stretch"):
            st.write("End guest access and clear the room’s temporary data.")
            if st.button("End room now", type="primary"):
                guest.stop()
                st.session_state.pop("room_ai_state", None)
                st.rerun()

    _live_join_requests(guest, session)

    room, inbox, chat, notes, files, ai, analytics = st.tabs(
        ["People & invite", "Inbox", "Chat", "Notes & tasks", "Files", "Local AI", "Room analytics"],
        key="guest-room-tab", on_change="rerun",
    )
    if room.open:
        with room:
            st.button("Refresh room", key="guest-refresh-room")
            _invite(guest, session, snapshot["invites"])
            _people(session, members)
            _search(snapshot)
            _save_and_export(runtime, session)
    if inbox.open:
        with inbox:
            _inbox(guest, session, snapshot, pending)
    if chat.open:
        with chat:
            _chat(session)
    if notes.open:
        with notes:
            _notes(session, snapshot)
    if files.open:
        with files:
            _files(guest, session, snapshot)
    if ai.open:
        with ai:
            guest_ai.render(session, snapshot)
    if analytics.open:
        with analytics:
            _live_analytics(session)


@st.fragment(run_every="5s")
def _room_network_alert(guest) -> None:
    current, assigned = guest.address_status()
    if not current:
        return
    detected = suggested_address()
    if assigned and current == "127.0.0.1":
        st.info("This room is on localhost. Other devices need an invite using this computer’s Wi-Fi address.")
    elif not assigned:
        st.warning(f"This computer no longer has {current}. The current QR and link cannot reach this room.")
    if (not assigned or current == "127.0.0.1") and detected and detected != current:
        if st.button(f"Move room to current network ({detected})", type="primary"):
            _move_room(guest, detected)


def _room_address(guest) -> None:
    _room_network_alert(guest)
    current, _ = guest.address_status()
    detected = suggested_address()
    with st.expander("Guest network and connection help"):
        st.caption(f"Room address · {current}")
        if detected and detected != current:
            st.caption(f"Default network address · {detected}")
        st.link_button("Test the guest page on this device", guest.url)
        st.markdown(
            "1. Open the current invite on a second device connected to the same Wi-Fi or Ethernet network.\n"
            "2. If the browser shows a certificate warning, it reached the room. Check the fingerprint under **Verify the local HTTPS certificate**.\n"
            "3. If the page times out on the guest device only, check the host firewall and ask the network administrator whether devices can reach each other."
        )
        with st.form("room-network-change", border=False):
            address = st.text_input("Use another local IPv4 address", max_chars=15, placeholder=detected or "192.168.1.42",
                                    help="Use the address of your Wi-Fi or Ethernet adapter when the default route uses another connection.")
            if st.form_submit_button("Change room address"):
                _move_room(guest, address)


def _move_room(guest, address: str) -> None:
    try:
        guest.move(address)
    except ValueError as error:
        st.error(str(error))
    except OSError:
        st.error("Check that this address belongs to your computer and that the guest port is free. The current room is still open.")
    else:
        st.toast("Share the updated QR or invite link with your guests.")
        st.rerun()


@st.fragment(run_every="2s")
def _live_join_requests(guest, session) -> None:
    if guest.session is not session:
        st.rerun()
    for member in session.host_snapshot()["members"]:
        if member["status"] == "waiting":
            _review_join(session, member)


@st.fragment(run_every="2s")
def _live_analytics(session) -> None:
    room_analytics.render(session.host_snapshot())


def _start(runtime) -> None:
    try:
        saved = {room.id: room for room in runtime.room_archive.list()}
    except OSError:
        st.warning("Saved rooms could not be read. You can still start a temporary room.")
        saved = {}
    with st.container(border=True):
        panel_header("Host on your network", "Connect everyone to the same Wi-Fi or hotspot before sharing your invite.")
        st.caption("Start the room, share the QR, and approve guests as they join.")
        detected = suggested_address()
        if not detected:
            st.warning("A private address could not be detected. Open Wi-Fi settings and enter this computer’s IPv4 address.")
        selected = ""
        if saved:
            choices = [key for key, room in saved.items() if not room.damaged]
            st.subheader("Saved rooms")
            selected = st.selectbox("Saved room (optional)", ["", *choices],
                                    format_func=lambda key: saved[key].name if key else "Start a new temporary room")
            if selected:
                st.caption(f"{saved[selected].files} files · reopening creates fresh guest invites.")
        with st.form("guest-start", border=False):
            address = st.text_input("This computer’s LAN IPv4 address", value=detected,
                                    placeholder="192.168.1.42", max_chars=15,
                                    help="Check the IPv4 address in this device’s Wi-Fi settings if you are unsure.")
            with st.expander("Network options"):
                port = st.number_input("Guest HTTPS port", min_value=1024, max_value=65535, value=DEFAULT_GUEST_PORT)
            started = st.form_submit_button("Host a session", type="primary")
        if started:
            try:
                restore = (lambda session: runtime.room_archive.restore(selected, session)) if selected else None
                runtime.guest.start(address, int(port), runtime.config.display_name, runtime.max_file_size(), restore=restore)
            except ValueError as error:
                st.error(str(error))
            except OSError:
                st.error("Check that the IPv4 address belongs to this computer and that the guest HTTPS port is free.")
            except RuntimeError as error:
                st.error(str(error))
            else:
                st.rerun()
    if saved:
        with st.expander("Manage saved rooms"):
            for room in saved.values():
                with st.popover(f"Delete {room.name} · {datetime.fromtimestamp(room.saved_at):%d %b %H:%M}"):
                    st.write("Permanently remove this saved copy from this device?")
                    if st.button("Delete saved room", key=f"delete-saved-{room.id}"):
                        _action(runtime.room_archive.delete, room.id)
    with st.expander("Connection check"):
        st.write(f"Routed IPv4 address is **{detected}**." if detected else "No routed private IPv4 address was detected.")
        st.markdown(
            f"1. Compare the detected address with your host’s Wi-Fi settings. A VPN may choose a different interface.\n"
            f"2. Start the room and open its link on a second device. If it does not load, allow TCP **{int(port)}** on the host’s private firewall profile.\n"
            "3. If campus Wi-Fi keeps devices apart, connect both devices to a private hotspot that allows device-to-device traffic."
        )


def _save_and_export(runtime, session) -> None:
    with st.expander("Save or export"):
        st.caption("Save a local copy to reopen later, or export a study pack to share.")
        with st.form("save-room", border=False):
            name = st.text_input("Saved room name", max_chars=80, placeholder="e.g. Database systems project")
            keep_chat = st.checkbox("Keep recent chat in saved room")
            if st.form_submit_button("Save room snapshot"):
                try:
                    record = runtime.room_archive.save(session, name, keep_chat)
                except (ValueError, OSError, GuestAccessError, RuntimeError) as error:
                    st.error(str(error) if not isinstance(error, OSError) else "The host could not write the saved room.")
                else:
                    st.success(f"Saved {record.name} · {record.files} shared files")
        transcript = st.checkbox("Include recent chat in study pack", key="guest-export-chat")
        attachments = st.checkbox("Include verified room files (up to 32 MiB)", key="guest-export-files")
        selection = (session.browser_host_token, transcript, attachments)
        if st.button("Prepare study pack"):
            st.session_state.pop("guest-prepared-pack", None)
            try:
                bundle = session.export(transcript, attachments=attachments)
            except (ValueError, OSError, GuestAccessError, RuntimeError) as error:
                st.error(str(error) if not isinstance(error, OSError) else "The host could not read one of the files.")
            else:
                st.session_state["guest-prepared-pack"] = (selection, bundle)
        prepared = st.session_state.get("guest-prepared-pack")
        if prepared and prepared[0] == selection:
            st.download_button("Download study pack", data=prepared[1], file_name="zeroconnect-study-pack.zip",
                               mime="application/zip", on_click="ignore")


def _inbox(guest, session, snapshot: dict, pending: list[dict]) -> None:
    panel_header("Room inbox", "Review join requests, incoming file offers, and tasks assigned to you.")
    offers = [item for item in snapshot["files"] if item["status"] == "offered"]
    tasks = [item for item in snapshot["notes"] if item["assignee"] == "host" and not item["done"]]
    messages = [item for item in snapshot["messages"] if item["actor"] != "host"][-4:]
    if pending:
        st.info(f"{len(pending)} join request(s) are ready to review above.")
    for item in offers:
        with st.container(border=True):
            _file(guest, session, item)
    for task in tasks:
        st.text(task["title"] + (f" · due {task['due_date']}" if task.get("due_date") else ""))
        if st.button("Mark task done", key=f"inbox-task-{task['id']}"):
            _action(session.change_note, "host", task["id"], "done")
    if messages:
        st.subheader("Recent guest messages")
        for message in reversed(messages):
            st.caption(message["author"])
            st.text(message["text"][:240])
    if not (pending or offers or tasks or messages):
        st.caption("You’re caught up.")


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
            st.caption("Configured certificate for this address" if guest.custom_certificate else "This room uses a temporary self-signed certificate")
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


def _chat(session) -> None:
    with st.container(border=True):
        panel_header("Conversation")
        _live_chat(session)
        with st.form("guest-compose", clear_on_submit=True, border=False):
            message = st.text_input("Message", max_chars=2000, placeholder="Write a message…")
            if st.form_submit_button("Send message", type="primary"):
                _action(session.send_message, "host", message)


@st.fragment(run_every="2s")
def _live_chat(session) -> None:
    messages = session.host_snapshot()["messages"]
    with st.container(height=330, border=False, autoscroll=True):
        if not messages:
            empty_state("Start the conversation", "Messages in this room appear here.")
        else:
            chat = "".join(
                f'<li class="{"zc-outgoing" if row["actor"] == "host" else ""}"><small>{text(row["author"])}</small><p>{text(row["text"])}</p></li>'
                for row in messages
            )
            st.html(f'<ol class="zc-chat">{chat}</ol>')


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
            due = st.date_input("Task due date (optional)", value=None)
            if st.form_submit_button("Add to room", type="primary"):
                _action(session.add_note, "host", title, body, kind.lower(), assignee if kind == "Task" else "",
                        due_date=due.isoformat() if due and kind == "Task" else "")
        for note in snapshot["notes"]:
            st.divider()
            st.html(f"<strong>{text(note['title'])}</strong>")
            state = "Completed" if note["done"] else note["kind"].capitalize()
            due_label = f" · Due {note['due_date']}" if note.get("due_date") else ""
            st.caption(f"{'Pinned · ' if note['pinned'] else ''}{state} · {note['assigned_to'] or note['author']}{due_label}")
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
        people = {row["id"]: row["name"] for row in snapshot["members"] if row["id"] != "host" and row["status"] == "active"}
        with st.form("guest-offer", clear_on_submit=True, border=False):
            upload = st.file_uploader("Choose a file", max_upload_size=max(1, snapshot["file_limit"] // 1048576))
            audience = st.radio("Share with", ["Everyone in the room", "Selected people"], horizontal=True)
            recipients = st.multiselect("Private recipients", people, format_func=people.__getitem__)
            if st.form_submit_button("Offer file", type="primary"):
                if upload is None:
                    st.error("Choose a file first.")
                else:
                    _action(session.offer_file, "host", upload.name, upload.getbuffer(),
                            recipients=recipients if audience == "Selected people" else None)
        _live_files(guest, session)


@st.fragment(run_every="2s")
def _live_files(guest, session) -> None:
    files = session.host_snapshot()["files"]
    if not files:
        st.caption("File offers will appear here.")
    for item in files:
        _file(guest, session, item)


def _file(guest, session, item: dict) -> None:
    file_id = item["id"]
    st.html(f"<strong>{text(item['name'])}</strong>")
    private = " · Private offer" if item["private"] else ""
    st.caption(f"{item['author']} · {fmt_bytes(item['size'])} · {item['status'].capitalize()} · {item['download_count']} downloads served{private}")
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


def _action(method, *args, **kwargs) -> None:
    try:
        method(*args, **kwargs)
    except (GuestAccessError, ValueError, OSError) as error:
        st.error(str(error) if not isinstance(error, OSError) else "The room could not save this change.")
    else:
        st.rerun()
