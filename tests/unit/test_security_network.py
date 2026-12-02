from __future__ import annotations

import socket
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from zeroconnect.network.discovery import DiscoveryAnnouncement
from zeroconnect.network.peer_manager import parse_connection_code
from zeroconnect.network.protocol import ProtocolValidationError, validate_message
from zeroconnect.security.framing import FrameProtocolError, recv_frame, send_frame
from zeroconnect.security.handshake import (
    ALPN_PROTOCOL,
    FingerprintMismatch,
    HandshakeError,
    TrustRequired,
    perform_client_handshake,
    perform_server_handshake,
)
from zeroconnect.security.identity import IdentityStore, certificate_fingerprint


def test_frame_round_trip():
    left, right = socket.socketpair()
    with left, right:
        send_frame(left, b"hello")
        assert recv_frame(right) == b"hello"


def test_frame_limit():
    left, right = socket.socketpair()
    with left, right, pytest.raises(FrameProtocolError):
        send_frame(left, b"x" * 10, max_size=4)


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
    with pytest.raises(ProtocolValidationError):
        validate_message("chat", {"text": "hello"}, 1)
    with pytest.raises(ProtocolValidationError):
        validate_message("file_chunk", {"transfer_id": "a" * 32, "offset": True}, 1)


def test_connection_code_validation():
    assert parse_connection_code("zc-bbbbbbbbbbbb@[::1]:8765") == ("zc-bbbbbbbbbbbb", "::1", 8765)
    with pytest.raises(ValueError):
        parse_connection_code("not-a-peer@127.0.0.1:8765")
    with pytest.raises(ValueError):
        parse_connection_code("0.0.0.0:8765")


def test_plain_socket_is_not_accepted_for_handshake(tmp_path):
    identity = IdentityStore(tmp_path / "a", "Alice").load_or_create()
    left, right = socket.socketpair()
    with left, right, pytest.raises(HandshakeError, match="TLS 1.3"):
        perform_client_handshake(right, identity)


@pytest.mark.parametrize("pin", ["trusted", "unknown", "different"])
def test_authenticated_tls_handshake(tmp_path, pin):
    server_identity = IdentityStore(tmp_path / "server", "Server", "test-passphrase").load_or_create()
    client_identity = IdentityStore(tmp_path / "client", "Client").load_or_create()
    left, right = socket.socketpair()
    left.settimeout(2)
    right.settimeout(2)

    def run_server():
        with server_identity.build_server_context().wrap_socket(left, server_side=True) as secure:
            return perform_server_handshake(secure, server_identity, expected_fingerprint=client_identity.fingerprint, timeout=2)

    with left, right, ThreadPoolExecutor(max_workers=1) as executor:
        result = executor.submit(run_server)
        with client_identity.build_client_context().wrap_socket(right) as secure:
            assert secure.version() == "TLSv1.3"
            assert secure.selected_alpn_protocol() == ALPN_PROTOCOL
            if pin == "trusted":
                peer = perform_client_handshake(secure, client_identity, expected_peer_id=server_identity.peer_id, expected_fingerprint=server_identity.fingerprint, timeout=2)
                assert peer.certificate_fingerprint == certificate_fingerprint(secure.getpeercert(binary_form=True))
                assert peer.fingerprint == server_identity.fingerprint
            elif pin == "unknown":
                with pytest.raises(TrustRequired):
                    perform_client_handshake(secure, client_identity, timeout=2)
            else:
                with pytest.raises(FingerprintMismatch):
                    perform_client_handshake(secure, client_identity, expected_fingerprint="0" * 64, timeout=2)
        assert result.result(timeout=2).peer_id == client_identity.peer_id


def test_identity_persists_and_uses_configured_display_name(tmp_path):
    first = IdentityStore(tmp_path, "Alice").load_or_create()
    second = IdentityStore(tmp_path, "Updated name").load_or_create()
    assert (first.peer_id, first.fingerprint, first.certificate_fingerprint) == (
        second.peer_id, second.fingerprint, second.certificate_fingerprint
    )
    assert second.display_name == "Updated name"
