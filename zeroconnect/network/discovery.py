"""Opt-in UDP broadcast discovery for ZeroConnect peers."""
from __future__ import annotations

import base64
import binascii
import socket
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from ..security.framing import decode_json_object
from ..security.identity import PeerIdentity, peer_id_for_fingerprint, public_key_fingerprint
from .protocol import PROTOCOL_VERSION, canonical_json, validate_address

DISCOVERY_MAGIC = "ZEROConnect"
DISCOVERY_LIFETIME = 30.0
_MAX_ANNOUNCEMENT = 2048
_MAX_PEERS = 128


@dataclass(frozen=True)
class DiscoveryAnnouncement:
    peer_id: str
    display_name: str
    host: str
    port: int
    fingerprint: str
    public_key: bytes
    timestamp: float

    def to_message(self, identity: PeerIdentity) -> bytes:
        payload = {
            "magic": DISCOVERY_MAGIC, "protocol": PROTOCOL_VERSION, "peer_id": self.peer_id,
            "display_name": self.display_name, "host": self.host, "port": self.port,
            "fingerprint": self.fingerprint, "public_key": base64.b64encode(identity.public_key_bytes).decode("ascii"),
            "timestamp": int(self.timestamp),
        }
        signature = identity.sign(canonical_json(payload))
        payload["signature"] = base64.b64encode(signature).decode("ascii")
        return canonical_json(payload)

    @classmethod
    def from_message(cls, data: bytes, sender_host: str, max_age: float = DISCOVERY_LIFETIME) -> "DiscoveryAnnouncement":
        if not 0 < len(data) <= _MAX_ANNOUNCEMENT:
            raise ValueError("invalid discovery payload size")
        message = decode_json_object(data)
        if message.get("magic") != DISCOVERY_MAGIC or type(message.get("protocol")) is not int or message["protocol"] != PROTOCOL_VERSION:
            raise ValueError("unsupported discovery payload")
        peer_id, name, port, timestamp = message.get("peer_id"), message.get("display_name"), message.get("port"), message.get("timestamp")
        if not isinstance(peer_id, str) or not peer_id or len(peer_id) > 128:
            raise ValueError("invalid peer id")
        if not isinstance(name, str) or not name.strip() or len(name) > 128 or not name.isprintable():
            raise ValueError("invalid display name")
        host, port = validate_address(sender_host, port)
        if type(timestamp) is not int or not time.time() - max_age <= timestamp <= time.time() + max_age:
            raise ValueError("stale discovery announcement")
        try:
            public_key = base64.b64decode(message["public_key"], validate=True)
            signature = base64.b64decode(message["signature"], validate=True)
        except (KeyError, TypeError, ValueError, binascii.Error) as exc:
            raise ValueError("invalid discovery key or signature") from exc
        if len(public_key) != 32 or len(signature) != 64:
            raise ValueError("invalid discovery public key")
        expected_fp = public_key_fingerprint(public_key)
        if message.get("fingerprint") != expected_fp or peer_id != peer_id_for_fingerprint(expected_fp):
            raise ValueError("discovery fingerprint mismatch")
        unsigned = dict(message)
        unsigned.pop("signature", None)
        try:
            Ed25519PublicKey.from_public_bytes(public_key).verify(signature, canonical_json(unsigned))
        except InvalidSignature as exc:
            raise ValueError("invalid discovery signature") from exc
        return cls(peer_id, name, host, port, expected_fp, public_key, float(timestamp))


class PeerDiscovery:
    def __init__(self, identity: PeerIdentity, tcp_port: int, on_peer: Optional[Callable[[DiscoveryAnnouncement], None]] = None, discovery_port: int = 9998, interval: float = 3.0, broadcast_address: str = "255.255.255.255"):
        self.identity = identity
        self.tcp_port = tcp_port
        self.on_peer = on_peer
        self.discovery_port = discovery_port
        self.interval = interval
        self.broadcast_address = broadcast_address
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._peers: dict[str, DiscoveryAnnouncement] = {}
        self._lock = threading.RLock()
        self.last_error: Optional[str] = None

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and not self._stop.is_set())

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="zeroconnect-discovery", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)
        self._thread = None

    def peers(self) -> list[DiscoveryAnnouncement]:
        self.prune()
        with self._lock:
            return list(self._peers.values())

    def prune(self, max_age: float = DISCOVERY_LIFETIME) -> None:
        cutoff = time.time() - max_age
        with self._lock:
            self._peers = {key: value for key, value in self._peers.items() if value.timestamp >= cutoff}

    def _run(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            sock.settimeout(0.5)
            try:
                sock.bind(("", self.discovery_port))
            except OSError as exc:
                self.last_error = f"discovery bind failed: {exc}"
                return
            next_announcement = 0.0
            while not self._stop.is_set():
                now = time.time()
                if now >= next_announcement:
                    announcement = DiscoveryAnnouncement(self.identity.peer_id, self.identity.display_name, "", self.tcp_port, self.identity.fingerprint, self.identity.public_key_bytes, now)
                    try:
                        sock.sendto(announcement.to_message(self.identity), (self.broadcast_address, self.discovery_port))
                    except OSError as exc:
                        self.last_error = f"discovery broadcast failed: {exc}"
                    next_announcement = now + self.interval
                try:
                    data, address = sock.recvfrom(_MAX_ANNOUNCEMENT + 1)
                except socket.timeout:
                    continue
                except OSError:
                    break
                try:
                    peer = DiscoveryAnnouncement.from_message(data, address[0])
                except ValueError:
                    continue
                if peer.peer_id == self.identity.peer_id:
                    continue
                self.prune()
                with self._lock:
                    previous = self._peers.get(peer.peer_id)
                    if previous and previous.timestamp >= peer.timestamp:
                        continue
                    if previous is None and len(self._peers) >= _MAX_PEERS:
                        continue
                    self._peers[peer.peer_id] = peer
                if self.on_peer:
                    try:
                        self.on_peer(peer)
                    except Exception:
                        pass
        except OSError:
            if not self._stop.is_set():
                self.last_error = "Unable to open the UDP discovery socket"
        finally:
            sock.close()
