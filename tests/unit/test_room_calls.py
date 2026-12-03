"""Authorization, lifecycle and counters for direct WebRTC signaling."""

import pytest

from zeroconnect.guest.calls import RoomCalls


ACTORS = {"a", "b", "c", "d", "e"}


def test_call_counters_require_both_browser_reports_and_keep_media_private():
    calls = RoomCalls()
    calls.command("a", {"operation": "ring", "peer": "b", "mode": "video"}, ACTORS)
    call = calls.events("b", 0)[0]["id"]

    def signal(actor, operation, **extra):
        calls.command(actor, {"operation": operation, "id": call, **extra}, ACTORS)

    with pytest.raises(ValueError):
        signal("c", "accept")
    signal("b", "accept")
    with pytest.raises(ValueError):
        signal("a", "ready")
    signal("a", "offer", sdp="private offer")
    signal("b", "answer", sdp="private answer")
    signal("a", "ready")
    assert calls.summary()["connected"] == 0
    signal("b", "ready")
    signal("b", "ready")
    signal("a", "present", sharing=True)
    assert calls.events("b", 0)[-1]["sharing"]
    assert calls.events("c", 0) == []
    assert calls.summary()["connected"] == calls.summary()["active"] == 1
    signal("b", "hangup")
    assert [event["kind"] for event in calls.events("b", 0)] == ["ended"]
    assert calls.summary()["completed"] == 1
    assert calls.summary()["active"] == 0


def test_group_links_require_acceptance_and_one_member_can_leave():
    calls = RoomCalls()
    with pytest.raises(ValueError):
        calls.command("a", {"operation": "group_ring", "peers": ["b", "c", "d", "e"]}, ACTORS)
    calls.command("a", {"operation": "group_ring", "peers": ["b", "c"]}, ACTORS)
    call = calls.events("b", 0)[0]["id"]

    def signal(actor, operation, **extra):
        calls.command(actor, {"operation": operation, "id": call, **extra}, ACTORS)

    assert calls.events("d", 0) == []
    with pytest.raises(ValueError):
        signal("d", "group_accept")
    with pytest.raises(ValueError):
        signal("a", "group_offer", peer="b", sdp="not authorized")
    signal("b", "group_accept")
    assert calls.events("b", 0)[-1]["offer"] is False
    signal("a", "group_offer", peer="b", sdp="private group offer")
    signal("b", "group_answer", peer="a", sdp="private group answer")
    signal("a", "group_ready", peer="b")
    signal("b", "group_ready", peer="a")
    assert calls.summary()["group_connected"] == 1
    assert [event["kind"] for event in calls.events("c", 0)] == ["group_ringing"]

    signal("c", "group_accept")
    b_events = calls.events("b", 0)
    assert b_events[-1]["peer"] == "c" and b_events[-1]["kind"] == "group_connect"
    signal("a", "group_leave")
    assert [event["kind"] for event in calls.events("a", 0)] == ["group_ended"]
    assert calls.events("b", 0)[-1]["kind"] == "group_departed"
    assert calls.summary()["active"] == 1
    calls.disconnect("b")
    assert calls.events("c", 0)[-1]["kind"] == "group_ended"
    assert calls.summary()["active"] == 0
    assert calls.summary()["completed"] == 1
