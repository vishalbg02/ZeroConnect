"""Versioned Ed25519 identity proof bound to an established TLS 1.3 channel."""
from __future__ import annotations

import base64
import binascii
import json
import secrets
import ssl
from dataclasses import dataclass

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .framing import recv_json, send_json
from .identity import PeerIdentity, certificate_fingerprint, peer_id_for_fingerprint, public_key_fingerprint

PROTOCOL_VERSION = 2
ALPN_PROTOCOL = "zeroconnect/2"
_MAX_HELLO_SIZE = 8 * 1024


class HandshakeError(ConnectionError):
    pass


class TrustRequired(HandshakeError):
    def __init__(self, peer_id: str, fingerprint: str):
        super().__init__(f"Peer {peer_id} requires fingerprint confirmation")
        self.peer_id = peer_id
        self.fingerprint = fingerprint


class FingerprintMismatch(HandshakeError):
    def __init__(self, peer_id: str, fingerprint: str):
        super().__init__("Peer fingerprint changed or differs from the supplied fingerprint")
        self.peer_id = peer_id
        self.fingerprint = fingerprint


@dataclass(frozen=True)
class PeerHello:
    peer_id: str
    display_name: str
    fingerprint: str
    public_key: bytes
    certificate_pem: bytes
    certificate_fingerprint: str
    listen_port: int | None


def _encode(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _decode(value: object, field: str, size: int | None = None) -> bytes:
    if not isinstance(value, str):
        raise HandshakeError(f"Invalid {field}")
    try:
        data = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise HandshakeError(f"Invalid {field}") from exc
    if size is not None and len(data) != size:
        raise HandshakeError(f"Invalid {field}")
    return data


def _channel_binding(sock: ssl.SSLSocket) -> bytes:
    if (not isinstance(sock, ssl.SSLSocket) or sock.version() != "TLSv1.3"
            or sock.selected_alpn_protocol() != ALPN_PROTOCOL):
        raise HandshakeError("Expected a ZeroConnect v2 TLS 1.3 connection")
    binding = sock.get_channel_binding("tls-unique")
    if not binding:
        raise HandshakeError("TLS channel binding is unavailable")
    return binding


def _transcript(role: str, binding: bytes, server_nonce: bytes, client_nonce: bytes, payload: dict) -> bytes:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return b"\0".join((b"zeroconnect/2", role.encode("ascii"), _encode(binding).encode("ascii"),
                      _encode(server_nonce).encode("ascii"), _encode(client_nonce).encode("ascii"), canonical))


def _hello(kind: str, identity: PeerIdentity, listen_port: int | None) -> dict:
    return {"type": kind, "protocol": PROTOCOL_VERSION, "peer_id": identity.peer_id,
            "display_name": identity.display_name, "fingerprint": identity.fingerprint,
            "certificate": _encode(identity.certificate_pem), "listen_port": listen_port}


def _check_hello(message: dict, kind: str) -> tuple[PeerHello, bytes]:
    if message.get("type") != kind or type(message.get("protocol")) is not int or message["protocol"] != PROTOCOL_VERSION:
        raise HandshakeError("Unsupported handshake message")
    name, port = message.get("display_name"), message.get("listen_port")
    if not isinstance(name, str) or not name.strip() or len(name) > 128 or not name.isprintable():
        raise HandshakeError("Invalid peer display name")
    if port is not None and (type(port) is not int or not 1 <= port <= 65535):
        raise HandshakeError("Invalid advertised TCP port")
    certificate_pem = _decode(message.get("certificate"), "peer certificate")
    try:
        certificate = x509.load_pem_x509_certificate(certificate_pem)
    except ValueError as exc:
        raise HandshakeError("Invalid peer certificate") from exc
    key = certificate.public_key()
    if not isinstance(key, Ed25519PublicKey):
        raise HandshakeError("Peer certificate must contain an Ed25519 key")
    der = certificate.public_bytes(serialization.Encoding.DER)
    public_key = key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    fingerprint = public_key_fingerprint(public_key)
    peer_id = peer_id_for_fingerprint(fingerprint)
    if message.get("fingerprint") != fingerprint or message.get("peer_id") != peer_id:
        raise HandshakeError("Peer identity does not match its certificate key")
    return PeerHello(peer_id, name, fingerprint, public_key, certificate_pem, certificate_fingerprint(der), port), der


def _authenticate(peer: PeerHello, message: dict, role: str, binding: bytes, server_nonce: bytes, client_nonce: bytes) -> None:
    signature = _decode(message.get("signature"), "peer signature", 64)
    payload = {key: value for key, value in message.items() if key != "signature"}
    try:
        Ed25519PublicKey.from_public_bytes(peer.public_key).verify(
            signature, _transcript(role, binding, server_nonce, client_nonce, payload)
        )
    except InvalidSignature as exc:
        raise HandshakeError("TLS channel identity proof failed") from exc


def _check_expectations(peer: PeerHello, expected_peer_id: str | None, expected_fingerprint: str | None, allow_unknown: bool) -> None:
    if expected_fingerprint and not secrets.compare_digest(peer.fingerprint, expected_fingerprint.lower()):
        raise FingerprintMismatch(peer.peer_id, peer.fingerprint)
    if expected_peer_id and peer.peer_id != expected_peer_id:
        raise HandshakeError("Peer ID does not match the connection request")
    if not allow_unknown and not expected_fingerprint:
        raise TrustRequired(peer.peer_id, peer.fingerprint)


def perform_client_handshake(sock: ssl.SSLSocket, identity: PeerIdentity, expected_peer_id: str | None = None, expected_fingerprint: str | None = None, allow_unknown: bool = False, timeout: float = 10.0, *, listen_port: int | None = None) -> PeerHello:
    binding = _channel_binding(sock)
    sock.settimeout(timeout)
    challenge = recv_json(sock, _MAX_HELLO_SIZE)
    if challenge.get("type") != "challenge" or type(challenge.get("protocol")) is not int or challenge["protocol"] != PROTOCOL_VERSION:
        raise HandshakeError("Invalid server challenge")
    server_nonce = _decode(challenge.get("nonce"), "server nonce", 32)
    client_nonce = secrets.token_bytes(32)
    hello = _hello("hello", identity, listen_port)
    hello["nonce"] = _encode(client_nonce)
    hello["signature"] = _encode(identity.sign(_transcript("client", binding, server_nonce, client_nonce, hello)))
    send_json(sock, hello, _MAX_HELLO_SIZE)
    response = recv_json(sock, _MAX_HELLO_SIZE)
    peer, der = _check_hello(response, "hello_ack")
    if der != sock.getpeercert(binary_form=True):
        raise HandshakeError("Peer identity certificate differs from the connected TLS certificate")
    _authenticate(peer, response, "server", binding, server_nonce, client_nonce)
    _check_expectations(peer, expected_peer_id, expected_fingerprint, allow_unknown)
    return peer


def perform_server_handshake(sock: ssl.SSLSocket, identity: PeerIdentity, expected_fingerprint: str | None = None, allow_unknown: bool = False, timeout: float = 10.0, *, listen_port: int | None = None) -> PeerHello:
    binding = _channel_binding(sock)
    sock.settimeout(timeout)
    server_nonce = secrets.token_bytes(32)
    send_json(sock, {"type": "challenge", "protocol": PROTOCOL_VERSION, "nonce": _encode(server_nonce)}, _MAX_HELLO_SIZE)
    hello = recv_json(sock, _MAX_HELLO_SIZE)
    client_nonce = _decode(hello.get("nonce"), "client nonce", 32)
    peer, _ = _check_hello(hello, "hello")
    _authenticate(peer, hello, "client", binding, server_nonce, client_nonce)
    _check_expectations(peer, None, expected_fingerprint, allow_unknown)
    response = _hello("hello_ack", identity, listen_port)
    response["signature"] = _encode(identity.sign(_transcript("server", binding, server_nonce, client_nonce, response)))
    send_json(sock, response, _MAX_HELLO_SIZE)
    return peer
