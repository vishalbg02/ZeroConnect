"""Private, room-scoped WebRTC signaling. Media travels between browsers."""

from __future__ import annotations

import secrets
import time
from collections import deque
from dataclasses import dataclass, field

_GROUP_LIMIT = 4
_RING_SECONDS = 50
_MAX_CALL_SECONDS = 7200


@dataclass
class Link:
    """Negotiation state for one WebRTC connection."""

    caller: str
    recipient: str
    sent_offer: bool = False
    sent_answer: bool = False
    ready: set[str] = field(default_factory=set)

    def other(self, actor: str) -> str:
        return self.recipient if actor == self.caller else self.caller

    def sdp_target(self, actor: str, operation: str) -> str:
        if operation == "offer" and actor == self.caller and not self.sent_offer:
            self.sent_offer = True
        elif operation == "answer" and actor == self.recipient and self.sent_offer and not self.sent_answer:
            self.sent_answer = True
        else:
            raise ValueError("This connection is already negotiating.")
        return self.other(actor)

    def mark_ready(self, actor: str) -> bool:
        if not self.sent_answer:
            raise ValueError("Finish negotiating before confirming the connection.")
        self.ready.add(actor)
        return len(self.ready) == 2


@dataclass
class Call:
    id: str
    link: Link
    mode: str
    expires: float
    accepted: bool = False
    connected_at: float | None = None


@dataclass
class GroupCall:
    id: str
    leader: str
    invited: set[str]
    joined: set[str]
    invite_expires: float
    expires: float
    links: dict[tuple[str, str], Link] = field(default_factory=dict)
    connected_at: float | None = None

    @property
    def participants(self) -> set[str]:
        return self.invited | self.joined


class RoomCalls:
    def __init__(self) -> None:
        self._calls: dict[str, Call] = {}
        self._groups: dict[str, GroupCall] = {}
        self._events: deque[tuple[str, dict]] = deque(maxlen=512)
        self._sequence = 0
        self._started = 0
        self._connected = 0
        self._completed = 0
        self._unconnected = 0
        self._group_started = 0
        self._group_connected = 0
        self._total_seconds = 0.0

    def _event(self, target: str, kind: str, key: str, **data) -> None:
        self._sequence += 1
        self._events.append((target, {"seq": self._sequence, "kind": kind, "id": key, **data}))

    def _emit(self, target: str, kind: str, call: Call, **data) -> None:
        self._event(target, kind, call.id, caller=call.link.caller, recipient=call.link.recipient,
                    mode=call.mode, **data)

    def _forget_events(self, key: str, actor: str | None = None) -> None:
        self._events = deque(
            ((target, event) for target, event in self._events
             if event["id"] != key or (actor is not None and target != actor)),
            maxlen=self._events.maxlen,
        )

    def _connected_now(self, call: Call | GroupCall) -> None:
        if call.connected_at is not None:
            return
        call.connected_at = time.monotonic()
        self._connected += 1
        if isinstance(call, GroupCall):
            self._group_connected += 1

    def _record_end(self, connected_at: float | None) -> None:
        if connected_at is None:
            self._unconnected += 1
        else:
            self._completed += 1
            self._total_seconds += time.monotonic() - connected_at

    def _end(self, call: Call) -> None:
        self._calls.pop(call.id, None)
        self._record_end(call.connected_at)
        self._forget_events(call.id)
        for actor in (call.link.caller, call.link.recipient):
            self._emit(actor, "ended", call)

    def _end_group(self, group: GroupCall) -> None:
        self._groups.pop(group.id, None)
        self._record_end(group.connected_at)
        self._forget_events(group.id)
        for actor in group.participants:
            self._event(actor, "group_ended", group.id)

    def _leave_group(self, group: GroupCall, actor: str) -> None:
        was_joined = actor in group.joined
        group.joined.discard(actor)
        group.invited.discard(actor)
        self._forget_events(group.id, actor)
        self._event(actor, "group_ended", group.id)
        for key in tuple(group.links):
            if actor in key:
                del group.links[key]
        if not group.joined or (len(group.joined) < 2 and not group.invited):
            self._end_group(group)
        else:
            for participant in group.joined:
                self._event(participant, "group_departed", group.id, peer=actor, joined=was_joined,
                            waiting=len(group.invited))

    def _prune(self) -> None:
        now = time.monotonic()
        for call in list(self._calls.values()):
            if call.expires <= now:
                self._end(call)
        for group in list(self._groups.values()):
            if group.expires <= now:
                self._end_group(group)
            elif group.invite_expires <= now:
                for actor in tuple(group.invited):
                    self._leave_group(group, actor)

    def disconnect(self, actor: str) -> None:
        for call in list(self._calls.values()):
            if actor in {call.link.caller, call.link.recipient}:
                self._end(call)
        for group in list(self._groups.values()):
            if actor in group.participants:
                self._leave_group(group, actor)

    def remove_offline(self, active: set[str]) -> None:
        for call in list(self._calls.values()):
            if not {call.link.caller, call.link.recipient} <= active:
                self._end(call)
        for group in list(self._groups.values()):
            for actor in group.participants - active:
                if group.id in self._groups:
                    self._leave_group(group, actor)

    def close(self) -> None:
        self._calls.clear()
        self._groups.clear()
        self._events.clear()

    def events(self, actor: str, after: int) -> list[dict]:
        self._prune()
        return [event for target, event in self._events if target == actor and event["seq"] > after]

    def summary(self) -> dict[str, int | float]:
        """Summarize signaling outcomes without retaining media or participant details.

        A call connects when both ends of a WebRTC link report their connection.
        A group connects when its first pair connects. Durations use elapsed
        time after that confirmation and include ended, confirmed calls only.
        """
        self._prune()
        return {
            "started": self._started,
            "connected": self._connected,
            "completed": self._completed,
            "unconnected": self._unconnected,
            "group_started": self._group_started,
            "group_connected": self._group_connected,
            "active": sum(call.connected_at is not None for call in (*self._calls.values(), *self._groups.values())),
            "total_connected_seconds": round(self._total_seconds, 2),
        }

    def _check_available(self, actors: set[str], active: set[str]) -> None:
        if not actors <= active:
            raise ValueError("One of the selected participants is offline.")
        if (any(actors & {call.link.caller, call.link.recipient} for call in self._calls.values())
                or any(actors & group.participants for group in self._groups.values())):
            raise ValueError("One of the selected participants already has a call in progress.")

    @staticmethod
    def _sdp(data: dict) -> str:
        sdp = data.get("sdp")
        if not isinstance(sdp, str) or not 1 <= len(sdp) <= 48_000:
            raise ValueError("The browser sent invalid call information.")
        return sdp

    def _start_group(self, actor: str, data: dict, active: set[str]) -> None:
        peers = data.get("peers")
        if (not isinstance(peers, list) or not 2 <= len(peers) < _GROUP_LIMIT
                or any(not isinstance(peer, str) for peer in peers)
                or len(set(peers)) != len(peers) or actor in peers):
            raise ValueError("Choose two or three other participants.")
        invited = set(peers)
        self._check_available({actor, *invited}, active)
        now = time.monotonic()
        group = GroupCall(secrets.token_hex(12), actor, invited, {actor},
                          now + _RING_SECONDS, now + _MAX_CALL_SECONDS)
        self._groups[group.id] = group
        self._started += 1
        self._group_started += 1
        for peer in invited:
            self._event(peer, "group_ringing", group.id, leader=actor)
        self._event(actor, "group_outgoing", group.id, waiting=len(invited))

    def _accept_group(self, group: GroupCall, actor: str) -> None:
        if actor not in group.invited:
            raise ValueError("This group invitation has ended.")
        group.invited.remove(actor)
        existing = sorted(group.joined)
        group.joined.add(actor)
        self._event(actor, "group_joined", group.id, waiting=len(group.invited))
        for other in existing:
            key = tuple(sorted((actor, other)))
            group.links[key] = Link(*key)
            self._event(actor, "group_connect", group.id, peer=other, offer=actor == key[0],
                        waiting=len(group.invited))
            self._event(other, "group_connect", group.id, peer=actor, offer=other == key[0],
                        waiting=len(group.invited))

    def _group_command(self, actor: str, data: dict, operation: str, active: set[str]) -> None:
        if operation == "group_ring":
            self._start_group(actor, data, active)
            return
        key = data.get("id")
        group = self._groups.get(key) if isinstance(key, str) else None
        if group is None or actor not in group.participants:
            raise ValueError("This group call has ended.")
        if operation == "group_leave":
            self._leave_group(group, actor)
        elif operation == "group_accept":
            self._accept_group(group, actor)
        elif operation in {"group_offer", "group_answer", "group_ready", "group_failed"}:
            peer = data.get("peer")
            link = group.links.get(tuple(sorted((actor, peer)))) if isinstance(peer, str) else None
            if link is None:
                raise ValueError("This group connection is unavailable.")
            if operation == "group_ready":
                if link.mark_ready(actor):
                    self._connected_now(group)
            elif operation == "group_failed":
                del group.links[tuple(sorted((actor, peer)))]
                self._event(peer, "group_pair_failed", group.id, peer=actor)
            else:
                sdp = self._sdp(data)
                target = link.sdp_target(actor, operation.removeprefix("group_"))
                self._event(target, operation, group.id, peer=actor, sdp=sdp)
        else:
            raise ValueError("This action is unavailable for the group call.")

    def command(self, actor: str, data: dict, active: set[str]) -> None:
        self._prune()
        operation = data.get("operation")
        if not isinstance(operation, str):
            raise ValueError("Select a call action.")
        if operation.startswith("group_"):
            self._group_command(actor, data, operation, active)
            return
        if operation == "ring":
            recipient, mode = data.get("peer"), data.get("mode")
            if not isinstance(recipient, str) or recipient == actor or mode not in ("voice", "video"):
                raise ValueError("Select another available participant.")
            self._check_available({actor, recipient}, active)
            call = Call(secrets.token_hex(12), Link(actor, recipient), mode, time.monotonic() + _RING_SECONDS)
            self._calls[call.id] = call
            self._started += 1
            self._emit(recipient, "ringing", call)
            self._emit(actor, "outgoing", call)
            return
        key = data.get("id")
        call = self._calls.get(key) if isinstance(key, str) else None
        if call is None or actor not in {call.link.caller, call.link.recipient}:
            raise ValueError("This call has ended.")
        link = call.link
        if operation == "hangup":
            self._end(call)
        elif operation == "accept" and actor == link.recipient and not call.accepted:
            call.accepted = True
            call.expires = time.monotonic() + _MAX_CALL_SECONDS
            self._emit(link.caller, "accepted", call)
        elif operation in ("offer", "answer") and call.accepted:
            sdp = self._sdp(data)
            self._emit(link.sdp_target(actor, operation), operation, call, sdp=sdp)
        elif operation == "ready" and call.accepted:
            if link.mark_ready(actor):
                self._connected_now(call)
        elif operation == "present" and link.sent_answer:
            sharing = data.get("sharing")
            if type(sharing) is not bool:
                raise ValueError("The browser sent invalid presentation information.")
            self._emit(link.other(actor), "presentation", call, sharing=sharing)
        else:
            raise ValueError("This action is unavailable for the call.")
