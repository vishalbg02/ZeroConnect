"""The guest listener is separate from the host and carries real HTTPS traffic."""

import hashlib
import http.client
import json
import socket
import ssl
from io import BytesIO
from urllib.parse import urlsplit
from zipfile import ZipFile

import pytest

from zeroconnect.guest.server import GuestServer, suggested_address
from zeroconnect.guest.session import INVITE_SECONDS, GuestAccessError, GuestSession


def test_guest_room_moves_without_losing_content_or_resetting_expiry():
    address = suggested_address()
    if not address or address == "127.0.0.1":
        pytest.skip("A second local IPv4 address is required to test listener migration.")
    server = GuestServer()
    server.start("127.0.0.1", 0, "Host", 1024)
    try:
        session = server.session
        assert session is not None
        session.send_message("host", "Keep this message")
        old_url = urlsplit(server.url)
        before = server.fingerprint
        created = session.created
        with socket.socket() as conflict:
            conflict.bind((address, old_url.port))
            conflict.listen()
            with pytest.raises(OSError):
                server.move(address)
        assert urlsplit(server.url) == old_url
        server.move(address)
        assert server.session is session and session.created == created
        assert server.address_status() == (address, True)
        assert server.fingerprint != before
        assert urlsplit(server.url).port == old_url.port
        connection = http.client.HTTPSConnection(address, old_url.port, timeout=3,
                                                 context=ssl._create_unverified_context())
        try:
            connection.request("GET", "/api/state", headers={"Authorization": f"Bearer {session.browser_host_token}"})
            response = connection.getresponse()
            assert response.status == 200
            assert json.loads(response.read())["messages"][0]["text"] == "Keep this message"
        finally:
            connection.close()
        with socket.socket() as old_listener:
            old_listener.settimeout(2)
            assert old_listener.connect_ex(("127.0.0.1", old_url.port)) != 0
    finally:
        server.stop()


def test_guest_approval_and_file_round_trip():
    server = GuestServer()
    server.start("127.0.0.1", 0, "Host", 1024)
    session = server.session

    def request(method, route, data=None, token="", content_type="application/json", **extras):
        # Trust this ephemeral certificate for the test and verify its fingerprint separately.
        connection = http.client.HTTPSConnection("127.0.0.1", urlsplit(server.url).port,
                                                context=ssl._create_unverified_context(), timeout=5)
        connection.connect()
        fingerprint = hashlib.sha256(connection.sock.getpeercert(binary_form=True)).hexdigest()
        assert fingerprint == server.fingerprint.replace(":", "")
        headers = {"Authorization": f"Bearer {token}", "Content-Type": content_type, **extras}
        try:
            connection.request(method, route, data, headers)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    try:
        status, html = request("GET", "/")
        assert status == 200 and b"Join a guest session" in html
        assert request("GET", "/settings")[0] == 404
        assert request("GET", "/api/state")[0] == 403
        invite = json.dumps({"name": "Guest", "invite": session.invite})
        assert request("POST", "/api/join", invite, Origin="https://elsewhere.invalid")[0] == 403
        status, result = request("POST", "/api/join", invite)
        assert status == 200
        token = json.loads(result)["token"]
        assert request("POST", "/api/join", invite)[0] == 403
        assert request("POST", "/api/message", '{"text":"Hello"}', token)[0] == 403
        assert request("POST", "/api/offer", b"text", token, "application/octet-stream")[0] == 403
        session.approve(True)

        session.send_message("host", "Welcome")
        assert request("POST", "/api/message", '{"text":"Hello"}', token)[0] == 200
        state = json.loads(request("GET", "/api/state", token=token)[1])
        assert [item["text"] for item in state["messages"]] == ["Welcome", "Hello"]

        session.offer_file("host", "notes.txt", b"real contents")
        file_id = session.host_snapshot()["files"][0]["id"]
        assert request("GET", f"/api/download/{file_id}", token=token)[0] == 403
        review = json.dumps({"id": file_id, "accept": True})
        assert request("POST", "/api/review", review, token)[0] == 200
        assert request("GET", f"/api/download/{file_id}", token=token) == (200, b"real contents")

        assert request("POST", "/api/offer", b"x" * 1025, token, "application/octet-stream")[0] == 400
        assert request("POST", "/api/offer", b"from browser", token, "application/octet-stream",
                       **{"X-File-Name": "guest.txt"})[0] == 200
        offer = session.host_snapshot()["files"][1]
        session.review_file("host", offer["id"], True)
        assert session.download("host", offer["id"])[1] == b"from browser"
        assert session.host_snapshot()["files"][1]["sha256"] == hashlib.sha256(b"from browser").hexdigest()
    finally:
        server.stop()
    assert session.host_snapshot()["status"] == "closed"
    assert not session.host_snapshot()["files"]


def test_custom_invites_are_unique_single_use_and_still_require_approval():
    session = GuestSession("Host", 1024)
    try:
        for invalid in ("a b", "group--a", "<study>", "a" * 21):
            with pytest.raises(ValueError):
                session.issue_invite(invalid)
        first = session.issue_invite(" study-group ")
        second = session.issue_invite("STUDY-GROUP")
        assert first != second
        assert all(code.startswith("STUDY-GROUP-") and len(code) == 44 for code in (first, second))
        with pytest.raises(GuestAccessError):
            session.join("Guest", "STUDY-GROUP")
        token = session.join("Guest", first)
        assert session.guest_snapshot(token)["status"] == "waiting"
        with pytest.raises(GuestAccessError):
            session.join("Second Guest", first)
        assert session.guest_snapshot(session.join("Second Guest", second))["status"] == "waiting"
    finally:
        session.close()


def test_expired_and_declined_invites_cannot_open_workspace():
    expired = GuestSession("Host", 1024)
    # Move beyond the deadline so this test is independent of clock resolution.
    expired.created -= INVITE_SECONDS + 1
    assert expired.host_snapshot()["status"] == "expired"
    with pytest.raises(GuestAccessError):
        expired.join("Guest", expired.invite)
    expired.close()

    session = GuestSession("Host", 1024)
    token = session.join("Guest", session.invite)
    session.approve(False)
    assert session.guest_snapshot(token)["status"] == "declined"
    with pytest.raises(GuestAccessError):
        session.send_message("guest", "Hello", token)
    session.close()


@pytest.fixture
def room_listener():
    server = GuestServer()
    server.start("127.0.0.1", 0, "Host", 2 * 1024 * 1024)

    def request(route, *, method="GET", token="", data=None, chunk=None, headers=None):
        connection = http.client.HTTPSConnection(
            "127.0.0.1", urlsplit(server.url).port, context=ssl._create_unverified_context(), timeout=5,
        )
        fields = {"Authorization": f"Bearer {token}", **(headers or {})}
        if data is not None:
            fields["Content-Type"] = "application/json"
        elif chunk is not None:
            fields["Content-Type"] = "application/octet-stream"
        body = json.dumps(data) if data is not None else chunk
        try:
            connection.request(method, route, body, fields)
            response = connection.getresponse()
            contents = response.read()
            if response.getheader("Content-Type", "").startswith("application/json"):
                contents = json.loads(contents)
            return response.status, contents
        finally:
            connection.close()

    try:
        yield server.session, request
    finally:
        server.stop()


def _join(room, request, name, *, accept=True):
    status, info = request("/api/join", method="POST", data={"name": name, "invite": room.issue_invite()})
    assert status == 200
    token = info["token"]
    waiting = next(member for member in room.host_snapshot()["members"] if member["name"] == name)
    assert waiting["status"] == "waiting"
    room.approve(accept, waiting["id"])
    return token, waiting["id"]


def test_room_member_approval_tasks_and_removal(room_listener):
    room, request = room_listener
    alice, alice_id = _join(room, request, "Alice")
    bob, bob_id = _join(room, request, "Bob")
    denied, _ = _join(room, request, "Denied", accept=False)
    assert request("/api/state", token=denied)[1]["notes"] == []

    note = {"title": "Read the rubric", "body": "Check the deadline.", "kind": "task", "assignee": bob_id}
    assert request("/api/note", method="POST", token=alice, data=note)[0] == 200
    assigned = request("/api/state", token=bob)[1]["notes"][0]
    assert assigned["author"] == "Alice"
    assert assigned["assigned_to"] == "Bob"
    edit = {"id": assigned["id"], "operation": "done"}
    assert request("/api/change-note", method="POST", token=bob, data=edit)[0] == 200
    room.change_note("host", assigned["id"], "pin")
    assert request("/api/message", method="POST", token=alice, data={"text": "Check the deadline"})[0] == 200

    with ZipFile(BytesIO(room.export(transcript=False))) as bundle:
        assert set(bundle.namelist()) == {"index.html", "notes-and-tasks.json", "file-manifest.json"}
        saved = json.loads(bundle.read("notes-and-tasks.json"))[0]
        assert saved["done"] and saved["pinned"]
    with ZipFile(BytesIO(room.export(transcript=True))) as bundle:
        assert json.loads(bundle.read("transcript.json"))[0]["text"] == "Check the deadline"

    room.remove_member(alice_id)
    assert request("/api/state", token=alice)[0] == 403
    assert request("/api/note", method="POST", token=alice, data=note)[0] == 403
    assert request("/api/state", token=bob)[1]["notes"][0]["done"]


def test_room_resume_upload_and_recipient_downloads(room_listener):
    room, request = room_listener
    alice, _ = _join(room, request, "Alice")
    bob, _ = _join(room, request, "Bob")
    charlie, charlie_id = _join(room, request, "Charlie")
    upload = {"name": "schedule.txt", "size": 11}
    status, item = request("/api/upload", method="POST", token=alice, data=upload)
    assert status == 200
    key = item["id"]

    assert request(f"/api/chunk/{key}/0", method="POST", token=alice, chunk=b"hello") == (
        200, {"offset": 5, "complete": False},
    )
    assert request("/api/upload", method="POST", token=bob, data={**upload, "id": key})[0] == 403
    assert request("/api/upload", method="POST", token=alice, data={**upload, "id": key}) == (
        200, {"id": key, "offset": 5},
    )
    assert request(f"/api/chunk/{key}/5", method="POST", token=alice, chunk=b" world") == (
        200, {"offset": 11, "complete": True},
    )
    assert request("/api/download-link", method="POST", token=bob, data={"id": key})[0] == 403
    for recipient in (bob, charlie):
        assert request("/api/review", method="POST", token=recipient, data={"id": key, "accept": True})[0] == 200
    status, link = request("/api/download-link", method="POST", token=bob, data={"id": key})
    assert status == 200
    assert request(link["url"], headers={"Range": "bytes=5-10"}) == (206, b" world")
    state = request("/api/state", token=bob)[1]
    assert state["files"][0]["sha256"] == hashlib.sha256(b"hello world").hexdigest()

    _, revoked = request("/api/download-link", method="POST", token=charlie, data={"id": key})
    room.remove_member(charlie_id)
    assert request(revoked["url"])[0] == 403
    assert request(link["url"]) == (200, b"hello world")


def test_room_signaling_is_private(room_listener):
    room, request = room_listener
    alice, _ = _join(room, request, "Alice")
    bob, bob_id = _join(room, request, "Bob")
    charlie, _ = _join(room, request, "Charlie")
    assert request("/api/call", method="POST", token=alice,
                   data={"operation": "ring", "peer": bob_id, "mode": "voice"})[0] == 200
    incoming, = request("/api/calls/0", token=bob)[1]["events"]
    assert incoming["kind"] == "ringing"
    assert request("/api/calls/0", token=charlie)[1]["events"] == []
    key = incoming["id"]
    assert request("/api/call", method="POST", token=bob, data={"operation": "accept", "id": key})[0] == 200
    assert request("/api/call", method="POST", token=alice,
                   data={"operation": "offer", "id": key, "sdp": "opaque test signal"})[0] == 200
    assert request("/api/calls/0", token=bob)[1]["events"][-1]["sdp"] == "opaque test signal"
    assert request("/api/calls/0", token=charlie)[1]["events"] == []
    assert request("/api/call", method="POST", token=bob, data={"operation": "hangup", "id": key})[0] == 200
    assert request("/api/calls/0", token=alice)[1]["events"][-1]["kind"] == "ended"
