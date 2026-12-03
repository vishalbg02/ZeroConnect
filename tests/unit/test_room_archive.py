import hashlib

import pytest

from zeroconnect.guest import archive
from zeroconnect.guest.archive import RoomArchive
from zeroconnect.guest.session import GuestAccessError, GuestSession


@pytest.fixture
def rooms():
    active = []

    def create(limit=1024):
        room = GuestSession("Host", limit)
        active.append(room)
        return room

    yield create

    for room in active:
        room.close()


def test_saved_room_restores_project_content_without_old_access(tmp_path, rooms):
    storage = tmp_path / "rooms"
    store = RoomArchive(storage)
    original = rooms()
    original_invite = original.invite
    original_host_token = original.browser_host_token
    old_token = original.join("Original guest", original_invite)
    original.approve(True)
    guest_id = original.guest_snapshot(old_token)["viewer"]
    original.send_message("guest", "Review on Friday.", old_token)
    original.add_note("host", "Review", "Read the draft", "task", guest_id, due_date="2027-01-08")
    original.offer_file("host", "draft.txt", b"shared draft")
    original.offer_file("host", "confidential.txt", b"private data", recipients=[guest_id])
    saved = store.save(original, "Study project", include_transcript=True)
    metadata = (storage / saved.id / "room.json").read_text()
    assert all(value not in metadata for value in (original_invite, original_host_token, old_token, "confidential.txt"))
    assert store.list() == (saved,)
    assert saved.name == "Study project" and saved.files == 1 and saved.has_transcript
    original.close()

    restored = rooms()
    reopened = RoomArchive(storage)
    reopened.restore(saved.id, restored)
    assert restored.browser_host_token != original_host_token
    assert restored.invite != original_invite
    assert not restored.host_snapshot()["members"]
    with pytest.raises(GuestAccessError):
        restored.join("New guest", original_invite)
    with pytest.raises(GuestAccessError):
        restored.guest_snapshot(old_token)
    new_token = restored.join("New guest", restored.invite)
    assert restored.guest_snapshot(new_token)["notes"] == []
    restored.approve(True)
    snapshot = restored.guest_snapshot(new_token)
    note = snapshot["notes"][0]
    assert note["due_date"] == "2027-01-08" and note["assigned_to"] == "Original guest" and note["assignee"] == ""
    assert [message["text"] for message in snapshot["messages"]] == ["Review on Friday."]
    assert [file["name"] for file in snapshot["files"]] == ["draft.txt"]
    file = snapshot["files"][0]
    assert file["sha256"] == hashlib.sha256(b"shared draft").hexdigest()
    restored.review_file("guest", file["id"], True, new_token)
    assert restored.download("guest", file["id"], new_token)[1] == b"shared draft"

    reopened.delete(saved.id)
    assert reopened.list() == ()
    assert restored.guest_snapshot(new_token)["files"]


def test_transcript_is_excluded_by_default_and_live_data_is_protected(tmp_path, rooms):
    store = RoomArchive(tmp_path / "rooms")
    original = rooms()
    original.send_message("host", "Leave this out")
    original.add_note("host", "Review", "Read the draft", "task", "host")
    saved = store.save(original, "Project")
    assert not saved.has_transcript
    restored = rooms()
    store.restore(saved.id, restored)
    snapshot = restored.host_snapshot()
    assert not snapshot["messages"] and snapshot["notes"][0]["assignee"] == "host"
    with pytest.raises(ValueError, match="new session"):
        store.restore(saved.id, restored)
    with pytest.raises(ValueError, match="Choose a saved room"):
        store.delete("../anything")


def test_failed_save_and_restore_keep_storage_consistent(tmp_path, rooms, monkeypatch):
    directory = tmp_path / "rooms"
    store = RoomArchive(directory)
    original = rooms()
    original.offer_file("host", "first.txt", b"first")
    original.offer_file("host", "second.txt", b"second")
    source = original._path(original.host_snapshot()["files"][1]["id"])
    source.write_bytes(b"broken")
    with pytest.raises(ValueError, match="integrity"):
        store.save(original, "Corrupt")
    assert list(directory.iterdir()) == []
    source.write_bytes(b"second")
    saved = store.save(original, "Good source")

    target = rooms()
    (directory / saved.id / "file-1").write_bytes(b"broken")
    with pytest.raises(ValueError, match="integrity"):
        store.restore(saved.id, target)
    assert not target.host_snapshot()["files"]
    assert list(target._path("").iterdir()) == []
    with pytest.raises(ValueError, match="transfer size"):
        store.restore(saved.id, rooms(limit=5))

    monkeypatch.setattr(archive, "MAX_SAVED_ROOMS", 1)
    with pytest.raises(ValueError, match="Limit"):
        store.save(original, "Room quota")
    monkeypatch.setattr(archive, "MAX_SAVED_ROOMS", 2)
    monkeypatch.setattr(archive, "MAX_SAVED_BYTES", 8)
    with pytest.raises(ValueError, match="storage limit"):
        store.save(original, "Byte quota")
    assert store.list() == (saved,)

    (directory / saved.id / "room.json").write_text("bad JSON")
    assert store.list()[0].damaged
    with pytest.raises(ValueError, match="damaged"):
        store.restore(saved.id, target)
    store.delete(saved.id)
    assert store.list() == ()
