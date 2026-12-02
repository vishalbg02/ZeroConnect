"""In-room call invitations and private WebRTC signaling."""

from __future__ import annotations

import secrets
import time
from collections import deque
from dataclasses import dataclass


@dataclass
class Call:
    id: str
    caller: str
    recipient: str
    mode: str
    expires: float
    accepted: bool = False
    sent_offer: bool = False
    sent_answer: bool = False


class RoomCalls:
    def __init__(self):
        self._calls: dict[str, Call] = {}
        self._events: deque[tuple[str, dict]] = deque(maxlen=192)
        self._sequence = 0

    def _emit(self, target: str, kind: str, call: Call, **data) -> None:
        self._sequence += 1
        self._events.append((target, {"seq": self._sequence, "kind": kind, "id": call.id,
                                      "caller": call.caller, "recipient": call.recipient, "mode": call.mode, **data}))

    def _end(self, call: Call) -> None:
        self._calls.pop(call.id, None)
        for actor in (call.caller, call.recipient):
            self._emit(actor, "ended", call)

    def _prune(self) -> None:
        now = time.monotonic()
        for call in list(self._calls.values()):
            if call.expires <= now:
                self._end(call)

    def disconnect(self, actor: str) -> None:
        for call in list(self._calls.values()):
            if actor in {call.caller, call.recipient}:
                self._end(call)

    def remove_offline(self, active: set[str]) -> None:
        for call in list(self._calls.values()):
            if not {call.caller, call.recipient} <= active:
                self._end(call)

    def close(self) -> None:
        self._calls.clear()
        self._events.clear()

    def events(self, actor: str, after: int) -> list[dict]:
        self._prune()
        return [event for target, event in self._events if target == actor and event["seq"] > after]

    def command(self, actor: str, data: dict, active: set[str]) -> None:
        self._prune()
        operation = data.get("operation")
        if operation == "ring":
            recipient, mode = data.get("peer"), data.get("mode")
            if not isinstance(recipient, str) or recipient == actor or recipient not in active or mode not in ("voice", "video"):
                raise ValueError("Select another available participant.")
            if any({actor, recipient} & {call.caller, call.recipient} for call in self._calls.values()):
                raise ValueError("One of you already has a call in progress.")
            call = Call(secrets.token_hex(12), actor, recipient, mode, time.monotonic() + 50)
            self._calls[call.id] = call
            self._emit(recipient, "ringing", call)
            self._emit(actor, "outgoing", call)
            return
        key = data.get("id")
        call = self._calls.get(key) if isinstance(key, str) else None
        if call is None or actor not in {call.caller, call.recipient}:
            raise ValueError("This call has ended.")
        if operation == "hangup":
            self._end(call)
        elif operation == "accept" and actor == call.recipient and not call.accepted:
            call.accepted = True
            call.expires = time.monotonic() + 7200
            self._emit(call.caller, "accepted", call)
        elif operation in ("offer", "answer") and call.accepted:
            sdp = data.get("sdp")
            if not isinstance(sdp, str) or not 1 <= len(sdp) <= 48_000:
                raise ValueError("The browser sent invalid call information.")
            if operation == "offer" and actor == call.caller and not call.sent_offer:
                call.sent_offer = True
                self._emit(call.recipient, "offer", call, sdp=sdp)
            elif operation == "answer" and actor == call.recipient and call.sent_offer and not call.sent_answer:
                call.sent_answer = True
                self._emit(call.caller, "answer", call, sdp=sdp)
            else:
                raise ValueError("This call is already negotiating.")
        else:
            raise ValueError("This action is unavailable for the call.")
