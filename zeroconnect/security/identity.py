"""Persistent peer identity and TLS context management."""
from __future__ import annotations

import hashlib
import os
import ssl
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.x509.oid import NameOID


def public_key_fingerprint(public_key: bytes) -> str:
    """Return a stable SHA-256 fingerprint for a public key."""
    return hashlib.sha256(public_key).hexdigest()


def certificate_fingerprint(certificate_der: bytes) -> str:
    """Return a SHA-256 fingerprint for a DER certificate."""
    return hashlib.sha256(certificate_der).hexdigest()


def peer_id_for_fingerprint(fingerprint: str) -> str:
    return "zc-" + fingerprint[:12]


@dataclass(frozen=True)
class PeerIdentity:
    peer_id: str
    display_name: str
    fingerprint: str
    private_key: ed25519.Ed25519PrivateKey
    certificate_pem: bytes
    certificate_der: bytes
    key_path: Path
    certificate_path: Path
    key_password: bytes | None = field(default=None, repr=False, compare=False)

    @property
    def public_key_bytes(self) -> bytes:
        return self.private_key.public_key().public_bytes(
            serialization.Encoding.Raw,
            serialization.PublicFormat.Raw,
        )

    @property
    def certificate_fingerprint(self) -> str:
        return certificate_fingerprint(self.certificate_der)

    def sign(self, data: bytes) -> bytes:
        return self.private_key.sign(data)

    def build_server_context(self) -> ssl.SSLContext:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        _configure_tls_context(context)
        context.num_tickets = 0
        context.load_cert_chain(str(self.certificate_path), str(self.key_path), password=self.key_password)
        return context

    def build_client_context(self) -> ssl.SSLContext:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        _configure_tls_context(context)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        return context


def _configure_tls_context(context: ssl.SSLContext) -> None:
    from .handshake import ALPN_PROTOCOL

    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.set_alpn_protocols([ALPN_PROTOCOL])
    context.options |= ssl.OP_NO_COMPRESSION


class IdentityStore:
    """Create or load one stable identity per local application directory."""

    def __init__(self, directory: Path, display_name: str = "ZeroConnect device", passphrase: Optional[str] = None):
        self.directory = Path(directory).expanduser()
        self.display_name = display_name.strip() or "ZeroConnect device"
        self.passphrase = passphrase.encode("utf-8") if passphrase else None
        self.key_path = self.directory / "identity-key.pem"
        self.certificate_path = self.directory / "identity-cert.pem"

    def load_or_create(self) -> PeerIdentity:
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.key_path.exists():
            return self._load()
        if self.certificate_path.exists():
            raise ValueError("The private key for the existing identity certificate is missing")
        return self._create()

    def _load(self) -> PeerIdentity:
        if os.name != "nt":
            self.key_path.chmod(0o600)
        key = serialization.load_pem_private_key(
            self.key_path.read_bytes(), password=self.passphrase
        )
        if not isinstance(key, ed25519.Ed25519PrivateKey):
            raise ValueError("Stored identity key is not Ed25519")
        public_raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        fingerprint = public_key_fingerprint(public_raw)
        peer_id = peer_id_for_fingerprint(fingerprint)
        if not self.certificate_path.exists():
            self._write_certificate(key, peer_id)
        certificate_pem = self.certificate_path.read_bytes()
        certificate = x509.load_pem_x509_certificate(certificate_pem)
        if certificate.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo) != key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo):
            raise ValueError("Stored certificate does not match the identity key")
        certificate_der = certificate.public_bytes(serialization.Encoding.DER)
        return PeerIdentity(peer_id, self.display_name, fingerprint, key, certificate_pem, certificate_der,
                            self.key_path, self.certificate_path, self.passphrase)

    def _create(self) -> PeerIdentity:
        key = ed25519.Ed25519PrivateKey.generate()
        encryption = serialization.BestAvailableEncryption(self.passphrase) if self.passphrase else serialization.NoEncryption()
        key_bytes = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, encryption)
        self._write_once(self.key_path, key_bytes)
        return self._load()

    def _write_certificate(self, key: ed25519.Ed25519PrivateKey, peer_id: str) -> None:
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, peer_id)])
        now = datetime.now(timezone.utc)
        certificate = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=3650))
            # Ed25519 certificates use the algorithm-independent signature
            # mode required by modern versions of cryptography.
            .sign(key, algorithm=None)
        )
        self._write_once(self.certificate_path, certificate.public_bytes(serialization.Encoding.PEM))

    def _write_once(self, path: Path, content: bytes) -> None:
        descriptor, temporary = tempfile.mkstemp(prefix=".identity-", dir=self.directory)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.link(temporary, path)
            except FileExistsError:
                pass
        finally:
            Path(temporary).unlink(missing_ok=True)
