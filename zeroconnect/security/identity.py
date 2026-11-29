"""Persistent peer identity and TLS context management."""
from __future__ import annotations

import hashlib
import json
import os
import ssl
import secrets
from dataclasses import dataclass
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
        context.load_cert_chain(str(self.certificate_path), str(self.key_path))
        return context

    def build_client_context(self) -> ssl.SSLContext:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        _configure_tls_context(context)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        context.load_cert_chain(str(self.certificate_path), str(self.key_path))
        return context


def _configure_tls_context(context: ssl.SSLContext) -> None:
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    if hasattr(context, "maximum_version"):
        context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.set_alpn_protocols(["zeroconnect/1"])
    context.options |= ssl.OP_NO_COMPRESSION


class IdentityStore:
    """Create or load one stable identity per local application directory."""

    def __init__(self, directory: Path, display_name: str = "ZeroConnect device", passphrase: Optional[str] = None):
        self.directory = Path(directory).expanduser()
        self.display_name = display_name.strip() or "ZeroConnect device"
        self.passphrase = passphrase.encode("utf-8") if passphrase else None
        self.key_path = self.directory / "identity-key.pem"
        self.certificate_path = self.directory / "identity-cert.pem"
        self.metadata_path = self.directory / "identity.json"

    def load_or_create(self) -> PeerIdentity:
        self.directory.mkdir(parents=True, exist_ok=True)
        if self.key_path.exists() and self.certificate_path.exists() and self.metadata_path.exists():
            return self._load()
        return self._create()

    def _load(self) -> PeerIdentity:
        key = serialization.load_pem_private_key(
            self.key_path.read_bytes(), password=self.passphrase
        )
        if not isinstance(key, ed25519.Ed25519PrivateKey):
            raise ValueError("Stored identity key is not Ed25519")
        certificate_pem = self.certificate_path.read_bytes()
        certificate = x509.load_pem_x509_certificate(certificate_pem)
        certificate_der = certificate.public_bytes(serialization.Encoding.DER)
        public_raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        metadata = json.loads(self.metadata_path.read_text(encoding="utf-8"))
        peer_id = str(metadata.get("peer_id") or ("zc-" + public_key_fingerprint(public_raw)[:12]))
        display_name = str(metadata.get("display_name") or self.display_name)
        fingerprint = public_key_fingerprint(public_raw)
        return PeerIdentity(peer_id, display_name, fingerprint, key, certificate_pem, certificate_der, self.key_path, self.certificate_path)

    def _create(self) -> PeerIdentity:
        key = ed25519.Ed25519PrivateKey.generate()
        public_raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        fingerprint = public_key_fingerprint(public_raw)
        peer_id = "zc-" + fingerprint[:12]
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
        certificate_pem = certificate.public_bytes(serialization.Encoding.PEM)
        certificate_der = certificate.public_bytes(serialization.Encoding.DER)
        encryption = serialization.BestAvailableEncryption(self.passphrase) if self.passphrase else serialization.NoEncryption()
        self.key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, encryption))
        self.certificate_path.write_bytes(certificate_pem)
        self.metadata_path.write_text(json.dumps({"peer_id": peer_id, "display_name": self.display_name}, indent=2), encoding="utf-8")
        _restrict_file(self.key_path)
        _restrict_file(self.metadata_path)
        return PeerIdentity(peer_id, self.display_name, fingerprint, key, certificate_pem, certificate_der, self.key_path, self.certificate_path)


def _restrict_file(path: Path) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def verify_identity_fingerprint(public_key_bytes: bytes, expected: Optional[str]) -> bool:
    return expected is None or secrets.compare_digest(public_key_fingerprint(public_key_bytes), expected.lower())
