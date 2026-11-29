from __future__ import annotations

import socket
import threading
import time

import pytest

from zeroconnect.network.discovery import DiscoveryAnnouncement
from zeroconnect.network.protocol import ProtocolValidationError, validate_message
from zeroconnect.security.framing import FrameProtocolError, recv_frame, send_frame
from zeroconnect.security.handshake import TrustRequired, perform_client_handshake, perform_server_handshake
from zeroconnect.security.identity import IdentityStore


def test_frame_round_trip():
    left, right = socket.socketpair()
    try:
        send_frame(left, b"hello")
        assert recv_frame(right) == b"hello"
    finally:
        left.close(); right.close()


def test_frame_limit():
    left, right = socket.socketpair()
    try:
        with pytest.raises(FrameProtocolError):
            send_frame(left, b"x" * 10, max_size=4)
    finally:
        left.close(); right.close()


def test_discovery_signature_round_trip(tmp_path):
    identity = IdentityStore(tmp_path / "a", "Alice").load_or_create()
    packet = DiscoveryAnnouncement(identity.peer_id, identity.display_name, "127.0.0.1", 9999, identity.fingerprint, identity.public_key_bytes, time.time()).to_message(identity)
    parsed = DiscoveryAnnouncement.from_message(packet, "127.0.0.1")
    assert parsed.peer_id == identity.peer_id
    assert parsed.fingerprint == identity.fingerprint


def test_protocol_validation():
    validate_message("chat", {"text": "hello"})
    with pytest.raises(ProtocolValidationError):
        validate_message("chat", {"text": ""})


def test_authenticated_handshake(tmp_path):
    server_identity = IdentityStore(tmp_path / "server", "Server").load_or_create()
    client_identity = IdentityStore(tmp_path / "client", "Client").load_or_create()
    left, right = socket.socketpair()
    server_result = {}

    def server():
        try:
            server_result["peer"] = perform_server_handshake(left, server_identity, expected_fingerprint=client_identity.fingerprint, allow_unknown=False)
        except Exception as exc:
            server_result["error"] = exc

    thread = threading.Thread(target=server)
    thread.start()
    with pytest.raises(TrustRequired):
        perform_client_handshake(right, client_identity, allow_unknown=False)
    thread.join(timeout=2)
    left.close(); right.close()


def test_handshake_with_explicit_trust(tmp_path):
    server_identity = IdentityStore(tmp_path / "server", "Server").load_or_create()
    client_identity = IdentityStore(tmp_path / "client", "Client").load_or_create()
    left, right = socket.socketpair()
    server_result = {}

    def server():
        server_result["peer"] = perform_server_handshake(left, server_identity, expected_fingerprint=client_identity.fingerprint)

    thread = threading.Thread(target=server)
    thread.start()
    client_peer = perform_client_handshake(right, client_identity, expected_peer_id=server_identity.peer_id, expected_fingerprint=server_identity.fingerprint)
    thread.join(timeout=2)
    assert client_peer.peer_id == server_identity.peer_id
    assert server_result["peer"].peer_id == client_identity.peer_id
    left.close(); right.close()
