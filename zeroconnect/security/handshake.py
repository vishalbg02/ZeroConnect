"""Authenticated application handshake performed inside a TLS channel."""
from __future__ import annotations

import base64
import secrets
import socket
from dataclasses import dataclass
from typing import Optional

from cryptography.exceptions import InvalidSignature
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .framing import FrameProtocolError, recv_json, send_json
from .identity import PeerIdentity, public_key_fingerprint

PROTOCOL_VERSION = 1


class HandshakeError(ConnectionError):
    pass


class TrustRequired(HandshakeError):
    def __init__(self, peer_id: str, fingerprint: str):
        super().__init__(f"peer {peer_id} requires fingerprint confirmation: {fingerprint}")
        self.peer_id = peer_id
        self.fingerprint = fingerprint


@dataclass(frozen=True)
class PeerHello:
    peer_id: str
    display_name: str
    fingerprint: str
    public_key: bytes
    certificate_pem: bytes


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _unb64(value: object, field: str) -> bytes:
    if not isinstance(value, str):
        raise HandshakeError(f"missing {field}")
    try:
        return base64.b64decode(value.encode("ascii"), validate=True)
    except Exception as exc:
        raise HandshakeError(f"invalid {field}") from exc


def _public_key_from_cert(certificate_pem: bytes) -> bytes:
    try:
        cert = x509.load_pem_x509_certificate(certificate_pem)
        public = cert.public_key()
        if not isinstance(public, Ed25519PublicKey):
            raise HandshakeError("peer certificate does not contain Ed25519 key")
        return public.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    except HandshakeError:
        raise
    except Exception as exc:
        raise HandshakeError("invalid peer certificate") from exc


def _check_hello(message: dict, expected_peer_id: Optional[str], expected_fingerprint: Optional[str], allow_unknown: bool) -> PeerHello:
    if message.get("type") != "hello" or message.get("protocol") != PROTOCOL_VERSION:
        raise HandshakeError("unsupported handshake message")
    peer_id = message.get("peer_id")
    display_name = message.get("display_name")
    if not isinstance(peer_id, str) or len(peer_id) > 128 or not peer_id:
        raise HandshakeError("invalid peer id")
    if not isinstance(display_name, str) or len(display_name) > 128:
        raise HandshakeError("invalid display name")
    certificate_pem = _unb64(message.get("certificate"), "certificate")
    public_key = _public_key_from_cert(certificate_pem)
    fingerprint = public_key_fingerprint(public_key)
    if message.get("fingerprint") != fingerprint:
        raise HandshakeError("peer fingerprint does not match certificate")
    if expected_peer_id and peer_id != expected_peer_id:
        raise HandshakeError("unexpected peer id")
    if expected_fingerprint and fingerprint != expected_fingerprint.lower():
        raise HandshakeError("unexpected peer fingerprint")
    if not allow_unknown and not expected_fingerprint:
        raise TrustRequired(peer_id, fingerprint)
    return PeerHello(peer_id, display_name, fingerprint, public_key, certificate_pem)


def perform_client_handshake(sock: socket.socket, identity: PeerIdentity, expected_peer_id: Optional[str] = None, expected_fingerprint: Optional[str] = None, allow_unknown: bool = False, timeout: float = 10.0) -> PeerHello:
    sock.settimeout(timeout)
    challenge = recv_json(sock)
    if challenge.get("type") != "challenge" or challenge.get("protocol") != PROTOCOL_VERSION:
        raise HandshakeError("invalid server challenge")
    challenge_bytes = _unb64(challenge.get("nonce"), "challenge nonce")
    client_nonce = secrets.token_bytes(32)
    signed = b"ZC1-client|" + challenge_bytes + b"|" + client_nonce + b"|" + identity.peer_id.encode("utf-8")
    hello = {
        "type": "hello", "protocol": PROTOCOL_VERSION, "peer_id": identity.peer_id,
        "display_name": identity.display_name, "fingerprint": identity.fingerprint,
        "certificate": _b64(identity.certificate_pem), "nonce": _b64(client_nonce),
        "signature": _b64(identity.sign(signed)),
    }
    send_json(sock, hello)
    response = recv_json(sock)
    if response.get("type") != "hello_ack":
        raise HandshakeError("invalid server response")
    server_hello = _check_hello({**response, "type": "hello", "certificate": response.get("certificate")}, expected_peer_id, expected_fingerprint, allow_unknown or expected_fingerprint is not None)
    signature = _unb64(response.get("signature"), "server signature")
    server_signed = b"ZC1-server|" + challenge_bytes + b"|" + client_nonce + b"|" + identity.peer_id.encode("utf-8") + b"|" + server_hello.peer_id.encode("utf-8")
    try:
        Ed25519PublicKey.from_public_bytes(server_hello.public_key).verify(signature, server_signed)
    except InvalidSignature as exc:
        raise HandshakeError("server signature verification failed") from exc
    return server_hello


def perform_server_handshake(sock: socket.socket, identity: PeerIdentity, expected_fingerprint: Optional[str] = None, allow_unknown: bool = False, timeout: float = 10.0) -> PeerHello:
    sock.settimeout(timeout)
    challenge = secrets.token_bytes(32)
    send_json(sock, {"type": "challenge", "protocol": PROTOCOL_VERSION, "nonce": _b64(challenge)})
    hello = recv_json(sock)
    client_nonce = _unb64(hello.get("nonce"), "client nonce")
    peer = _check_hello(hello, None, expected_fingerprint, allow_unknown or expected_fingerprint is not None)
    signature = _unb64(hello.get("signature"), "client signature")
    client_signed = b"ZC1-client|" + challenge + b"|" + client_nonce + b"|" + peer.peer_id.encode("utf-8")
    try:
        Ed25519PublicKey.from_public_bytes(peer.public_key).verify(signature, client_signed)
    except InvalidSignature as exc:
        raise HandshakeError("client signature verification failed") from exc
    server_signed = b"ZC1-server|" + challenge + b"|" + client_nonce + b"|" + peer.peer_id.encode("utf-8") + b"|" + identity.peer_id.encode("utf-8")
    send_json(sock, {
        "type": "hello_ack", "protocol": PROTOCOL_VERSION, "peer_id": identity.peer_id,
        "display_name": identity.display_name, "fingerprint": identity.fingerprint,
        "certificate": _b64(identity.certificate_pem), "signature": _b64(identity.sign(server_signed)),
    })
    return peer
