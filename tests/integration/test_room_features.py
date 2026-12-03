"""Verify collaboration policy across the real HTTPS guest boundary."""

import hashlib
import json
from io import BytesIO
from zipfile import ZipFile

import pytest

from test_browser_guest import _join, room_listener
from zeroconnect.guest.archive import RoomArchive


def test_private_offer_keeps_original_audience_across_resume(room_listener):
    room, request = room_listener
    sender, _ = _join(room, request, "Sender")
    target, target_id = _join(room, request, "Target")
    other, other_id = _join(room, request, "Other")
    host = room.browser_host_token

    def post(route, token, **data):
        return request(route, method="POST", token=token, data=data)

    upload = {"name": "private.txt", "size": 12, "recipients": [target_id]}
    status, started = post("/api/upload", sender, **upload)
    assert status == 200
    key = started["id"]
    assert request(f"/api/chunk/{key}/0", method="POST", token=sender, chunk=b"private") == (
        200, {"offset": 7, "complete": False},
    )
    assert post("/api/upload", other, **{**upload, "id": key})[0] == 403
    # A resume retains the original policy even if the client submits a new audience.
    assert post("/api/upload", sender, **{**upload, "id": key, "recipients": [other_id]}) == (
        200, {"id": key, "offset": 7},
    )
    assert request(f"/api/chunk/{key}/7", method="POST", token=sender, chunk=b" data") == (
        200, {"offset": 12, "complete": True},
    )
    assert [file["id"] for file in request("/api/state", token=sender)[1]["files"]] == [key]
    assert request("/api/state", token=target)[1]["files"][0]["private"]
    assert room.host_snapshot()["files"] == []
    for unauthorized in (other, host):
        assert request("/api/state", token=unauthorized)[1]["files"] == []
        assert post("/api/review", unauthorized, id=key, accept=True)[0] == 403
        assert post("/api/download-link", unauthorized, id=key)[0] == 403
        assert request(f"/api/download/{key}", token=unauthorized)[0] == 403
        assert post("/api/remove", unauthorized, id=key)[0] == 403

    assert post("/api/download-link", target, id=key)[0] == 403
    assert post("/api/review", target, id=key, accept=True)[0] == 200
    status, link = post("/api/download-link", target, id=key)
    assert status == 200
    assert request(link["url"]) == (200, b"private data")


def test_study_pack_has_safe_html_and_only_verified_room_wide_attachments(room_listener):
    room, request = room_listener
    token, guest_id = _join(room, request, "Research partner")
    task = {"title": "<draft>", "body": "Finish <review>", "kind": "task", "assignee": guest_id}
    for invalid in ("2027-02-30", "2027-1-08", "tomorrow"):
        assert request("/api/note", method="POST", token=token, data={**task, "due_date": invalid})[0] == 400
    assert request("/api/note", method="POST", token=token, data={**task, "due_date": "2027-01-08"})[0] == 200
    assert room.host_snapshot()["notes"][0]["due_date"] == "2027-01-08"
    room.send_message("guest", "A <question>", token)
    shared = b"draft body"
    room.offer_file("host", "../../draft.txt", shared)
    room.offer_file("host", "concealed.txt", b"private", recipients=[guest_id])

    with ZipFile(BytesIO(room.export(False))) as bundle:
        page = bundle.read("index.html").decode("utf-8")
        assert "&lt;draft&gt;" in page and "&lt;review&gt;" in page and "<draft>" not in page
        assert "2027-01-08" in page and "Research partner" in page
        assert "A &lt;question&gt;" not in page
        assert not any(name.startswith("files/") for name in bundle.namelist())
        assert "transcript.json" not in bundle.namelist()

    with ZipFile(BytesIO(room.export(True, attachments=True))) as bundle:
        manifest, = json.loads(bundle.read("file-manifest.json"))
        assert manifest["name"] == "draft.txt"
        assert manifest["sha256"] == hashlib.sha256(shared).hexdigest()
        assert bundle.read(manifest["attachment"]) == shared
        assert "A &lt;question&gt;" in bundle.read("index.html").decode("utf-8")
        assert b"concealed.txt" not in bundle.read("file-manifest.json")
        assert [entry for entry in bundle.namelist() if entry.startswith("files/")] == [manifest["attachment"]]

    file = next(file for file in room.host_snapshot()["files"] if not file["private"])
    room._path(file["id"]).write_bytes(b"wrong")
    with pytest.raises(RuntimeError, match="integrity"):
        room.export(False, attachments=True)


def test_active_room_analytics_count_observed_events_only(room_listener, tmp_path):
    room, request = room_listener
    first_metrics = room.host_snapshot()["metrics"]
    assert first_metrics["counts"] == {} and first_metrics["timeline"] == []
    target, target_id = _join(room, request, "Attendee")
    _join(room, request, "Declined", accept=False)
    assert "metrics" not in request("/api/state", token=target)[1]
    assert request("/api/message", method="POST", token=target, data={"text": " "})[0] == 400
    room.send_message("guest", "Study group question", target)
    room.add_note("host", "Review", "Read the draft", "task", target_id)
    task = room.host_snapshot()["notes"][0]
    room.change_note("guest", task["id"], "done", target)
    room.offer_file("host", "draft.txt", b"draft")
    file = room.host_snapshot()["files"][0]
    room.review_file("guest", file["id"], True, target)
    ticket = room.issue_download("guest", file["id"], target)
    assert request(f"/file/{ticket}", headers={"Range": "bytes=1-4"}) == (206, b"raft")
    assert room.host_snapshot()["metrics"]["counts"].get("first_downloads_served", 0) == 0
    assert request(f"/file/{ticket}") == (200, b"draft")
    assert request(f"/file/{ticket}") == (200, b"draft")
    room.remove_member(target_id)
    metrics = room.host_snapshot()["metrics"]
    assert metrics["peak_approved_guests"] == 1
    assert metrics["counts"] == {
        "join_requests": 2, "joins_approved": 1, "joins_declined": 1, "messages": 1, "tasks_created": 1,
        "tasks_completed": 1, "file_offers": 1, "offered_bytes": 5, "offers_accepted": 1,
        "first_downloads_served": 1, "first_download_bytes": 5, "guests_removed": 1,
    }
    assert metrics["timeline"] == [{"minute": 0, **metrics["counts"]}]
    assert "Study group question" not in json.dumps(metrics)

    library = RoomArchive(tmp_path / "saved-rooms")
    saved = library.save(room, "Saved project", include_transcript=True)
    from zeroconnect.guest.session import GuestSession

    reopened = GuestSession("Host", 1024)
    try:
        library.restore(saved.id, reopened)
        snapshot = reopened.host_snapshot()
        assert snapshot["messages"] and snapshot["files"]
        assert snapshot["metrics"]["counts"] == {}
    finally:
        reopened.close()
