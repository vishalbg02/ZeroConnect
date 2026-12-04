"""Separate, opt-in HTTPS listener that exposes only the guest session."""

from __future__ import annotations

import ipaddress
import json
import math
import os
import re
import secrets
import socket
import ssl
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
from tempfile import TemporaryDirectory
from urllib.parse import unquote

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from .addresses import is_lan_address, suggested_address
from .session import CHUNK_LIMIT, SESSION_SECONDS, GuestAccessError, GuestSession

DEFAULT_GUEST_PORT = 8767


def _tls_context(address: ipaddress.IPv4Address) -> tuple[ssl.SSLContext, str, bytes]:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.set_alpn_protocols(["http/1.1"])
    cert_path, key_path = os.getenv("ZEROCONNECT_GUEST_CERT"), os.getenv("ZEROCONNECT_GUEST_KEY")
    if cert_path or key_path:
        if not cert_path or not key_path:
            raise ValueError("Configure both the guest certificate and its private key.")
        pem = Path(cert_path).read_bytes()
        cert = x509.load_pem_x509_certificate(pem)
        try:
            names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        except x509.ExtensionNotFound:
            raise ValueError("The guest certificate needs a subject alternative name for this IPv4 address.") from None
        if address not in names.get_values_for_type(x509.IPAddress):
            raise ValueError("The guest certificate does not cover this IPv4 address.")
        context.load_cert_chain(cert_path, key_path)
        return context, cert.fingerprint(hashes.SHA256()).hex(":"), pem
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, str(address))])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject).issuer_name(subject).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(hours=3))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(address)]), critical=False)
        .sign(key, hashes.SHA256())
    )
    pem = cert.public_bytes(serialization.Encoding.PEM)
    with TemporaryDirectory(prefix="zc-guest-tls-") as temp:
        certificate = Path(temp) / "certificate"
        private_key = Path(temp) / "key"
        certificate.write_bytes(pem)
        private_key.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        context.load_cert_chain(certificate, private_key)
    return context, cert.fingerprint(hashes.SHA256()).hex(":"), pem


def _validate_address(host: str) -> ipaddress.IPv4Address:
    address = ipaddress.IPv4Address(host.strip())
    if address != ipaddress.IPv4Address("127.0.0.1") and not is_lan_address(address):
        raise ValueError("Choose this computer’s private LAN IPv4 address.")
    return address


def _is_assigned(host: str) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind((host, 0))
    except OSError:
        return False
    return True


def _validate_port(port: int) -> None:
    if type(port) is not int or (port != 0 and not 1024 <= port <= 65535):
        raise ValueError("Choose a workspace port between 1024 and 65535.")


_CHECK_PATH = "/connection-check/"
_CHECK_SECONDS = 300


class _ConnectionCheck:
    """One expiring observation window per listener. Retains no client addresses."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.path = ""
        self.deadline = 0.0
        self.started_at = ""
        self.state = "waiting"
        self.tcp_seen = self.tls_seen = False

    def start(self) -> None:
        with self.lock:
            self.path = _CHECK_PATH + secrets.token_urlsafe(24)
            self.deadline = time.monotonic() + _CHECK_SECONDS
            self.started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self.state = "waiting"
            self.tcp_seen = self.tls_seen = False

    def snapshot(self, origin: str) -> dict | None:
        with self.lock:
            if not self.path:
                return None
            remaining = max(0, math.ceil(self.deadline - time.monotonic()))
            state = self.state if remaining or self.state == "reached" else "expired"
            return {"url": origin + self.path, "state": state, "seconds_left": remaining, "started_at": self.started_at,
                    "tcp_seen": self.tcp_seen, "tls_seen": self.tls_seen}

    def observe(self, source: str, *, tls: bool) -> None:
        with self.lock:
            if self.deadline <= time.monotonic() or (self.tls_seen if tls else self.tcp_seen):
                return
            if not ipaddress.IPv4Address(source).is_loopback and not _is_assigned(source):
                if tls:
                    self.tls_seen = True
                else:
                    self.tcp_seen = True

    def visit(self, path: str, source: str, *, confirm: bool) -> str | None:
        with self.lock:
            if self.deadline <= time.monotonic() or self.path != path:
                return None
            if not confirm:
                return "waiting"
            local = ipaddress.IPv4Address(source).is_loopback or _is_assigned(source)
            if not local or self.state != "reached":
                self.state = "local" if local else "reached"
            return "local" if local else "reached"


class GuestServer:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._server: _Listener | None = None
        self._timer: threading.Timer | None = None
        self._thread: threading.Thread | None = None
        self.session: GuestSession | None = None
        self.url = ""
        self.fingerprint = ""
        self.certificate = b""
        self.custom_certificate = False

    def start(self, host: str, port: int, name: str, limit: int, *,
              restore: Callable[[GuestSession], None] | None = None) -> None:
        address = _validate_address(host)
        _validate_port(port)
        with self._lock:
            if self.session is not None:
                raise RuntimeError("Close the current workspace first.")
            tls, fingerprint, certificate = _tls_context(address)
            session = GuestSession(name, limit)
            try:
                if restore:
                    restore(session)
                server = _Listener((str(address), port), tls, session)
                try:
                    self._activate(server, fingerprint, certificate)
                except BaseException:
                    server.server_close()
                    raise
            except BaseException:
                session.close()
                raise
            self.session = session
            self._timer = threading.Timer(SESSION_SECONDS, self._expire, args=(session,))
            self._timer.daemon = True
            self._timer.start()

    def _activate(self, server: _Listener, fingerprint: str, certificate: bytes) -> None:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2},
                                  daemon=True, name="zeroconnect-guest")
        thread.start()
        self._server, self._thread = server, thread
        self.url, self.fingerprint, self.certificate = server.origin, fingerprint, certificate
        self.custom_certificate = bool(os.getenv("ZEROCONNECT_GUEST_CERT"))

    def address_status(self) -> tuple[str, bool]:
        with self._lock:
            address = self._server.server_address[0] if self._server else ""
        return address, bool(address and _is_assigned(address))

    def start_connection_check(self) -> None:
        with self._lock:
            if self._server is None:
                raise ValueError("Start a workspace before testing a connection.")
            self._server.check.start()

    def connection_check(self) -> dict | None:
        with self._lock:
            return self._server.check.snapshot(self.url) if self._server else None

    def move(self, host: str, port: int | None = None) -> None:
        """Replace the listener without clearing the room or extending its lifetime."""
        address = _validate_address(host)
        with self._lock:
            old, thread = self._server, self._thread
            if old is None or thread is None or self.session is None:
                raise ValueError("Start a room before changing its address.")
            port = old.server_port if port is None else port
            _validate_port(port)
            same_address = str(address) == old.server_address[0]
            if same_address and port == old.server_port:
                return
            if same_address:
                tls, fingerprint, certificate = old.tls, self.fingerprint, self.certificate
            else:
                tls, fingerprint, certificate = _tls_context(address)
            new = _Listener((str(address), port), tls, self.session)
            try:
                self._activate(new, fingerprint, certificate)
            except BaseException:
                new.server_close()
                raise
            self._close_listener(old, thread)

    @staticmethod
    def _close_listener(server: _Listener, thread: threading.Thread) -> None:
        server.shutdown()
        server.close_connections()
        server.server_close()
        thread.join(timeout=1)

    def _expire(self, session: GuestSession) -> None:
        with self._lock:
            if self.session is session:
                self.stop()

    def stop(self) -> None:
        with self._lock:
            if self.session is None:
                return
            self.session.close()
            self.session = None
            self.url = self.fingerprint = ""
            self.certificate = b""
            self.custom_certificate = False
            self._timer.cancel()
            self._close_listener(self._server, self._thread)
            self._server = self._timer = self._thread = None


class _Listener(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def __init__(self, address: tuple[str, int], tls: ssl.SSLContext, session: GuestSession):
        super().__init__(address, _Handler)
        self.authority = f"{address[0]}:{self.server_port}"
        self.origin = f"https://{self.authority}"
        self.tls = tls
        self.session = session
        self.check = _ConnectionCheck()
        self.connections = threading.BoundedSemaphore(12)
        self.upload = threading.Lock()
        self._clients_lock = threading.Lock()
        self._clients: set[socket.socket] = set()
        self._closing = False

    def server_bind(self) -> None:
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        # HTTPServer normally performs a reverse DNS lookup during bind. The
        # workspace uses a numeric origin and can start without a DNS server.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def process_request(self, request, address):
        if not self.connections.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except Exception:
            self.connections.release()
            raise

    def process_request_thread(self, request, address):
        client = request
        try:
            with self._clients_lock:
                if self._closing:
                    return
                request.settimeout(4)
                client = self.tls.wrap_socket(request, server_side=True, do_handshake_on_connect=False)
                self._clients.add(client)
            self.check.observe(address[0], tls=False)
            client.do_handshake()
            self.check.observe(address[0], tls=True)
            self.finish_request(client, address)
        except OSError:
            pass
        finally:
            with self._clients_lock:
                self._clients.discard(client)
            self.shutdown_request(client)
            self.connections.release()

    def close_connections(self) -> None:
        with self._clients_lock:
            self._closing = True
            for client in self._clients:
                self.shutdown_request(client)


_WEB = Path(__file__).with_name("web")
_STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/guest.css": ("guest.css", "text/css; charset=utf-8"),
    "/guest.js": ("guest.js", "text/javascript; charset=utf-8"),
    "/calls.js": ("calls.js", "text/javascript; charset=utf-8"),
    "/call-workspace.css": ("call-workspace.css", "text/css; charset=utf-8"),
}


class _Handler(BaseHTTPRequestHandler):
    # A single request per connection keeps the idle connection budget bounded.
    protocol_version = "HTTP/1.0"

    def log_message(self, format, *args):
        pass

    @property
    def session(self) -> GuestSession:
        return self.server.session

    def _token(self) -> str:
        scheme, _, token = self.headers.get("Authorization", "").partition(" ")
        return token if scheme == "Bearer" and len(token) <= 64 else ""

    def _headers(self, status: int, kind: str, length: int) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        check_page = self.path.startswith(_CHECK_PATH)
        self.send_header("Referrer-Policy", "same-origin" if check_page else "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Permissions-Policy", "camera=(self), microphone=(self)")
        form_action = "'self'" if check_page else "'none'"
        self.send_header("Content-Security-Policy", f"default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; media-src 'self' blob:; base-uri 'none'; frame-ancestors 'none'; form-action {form_action}")
        self.send_header("Connection", "close")

    def _reply(self, status: int, kind: str, body: bytes) -> None:
        self._headers(status, kind, len(body))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, body: dict, status: int = 200) -> None:
        self._reply(status, "application/json; charset=utf-8", json.dumps(body).encode())

    def _check_request(self) -> None:
        if self.headers.get("Host") != self.server.authority:
            raise GuestAccessError("Open the workspace link shared by the host.")
        origin = self.headers.get("Origin")
        if origin is not None and origin != self.server.origin:
            raise GuestAccessError("Open the workspace directly in your browser.")

    def _body(self, limit: int) -> bytes:
        lengths = self.headers.get_all("Content-Length", [])
        if (self.headers.get("Transfer-Encoding") or len(lengths) != 1 or len(lengths[0]) > 10
                or not lengths[0].isascii() or not lengths[0].isdecimal()):
            raise ValueError("Invalid request length.")
        length = int(lengths[0])
        if length > limit:
            raise ValueError("The request exceeds the session limit.")
        result = bytearray()
        deadline = time.monotonic() + 30
        while len(result) < length:
            if time.monotonic() >= deadline:
                raise ValueError("The upload took too long.")
            block = self.rfile.read1(min(64 * 1024, length - len(result)))
            if not block:
                raise ValueError("The request ended before all data arrived.")
            result.extend(block)
        return bytes(result)

    def _object(self, limit: int = 24 * 1024) -> dict:
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Expected a JSON request.")
        data = json.loads(self._body(limit))
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object.")
        return data

    def _dispatch(self, method) -> None:
        try:
            self._check_request()
            method()
        except GuestAccessError as error:
            self._json({"error": str(error)}, HTTPStatus.FORBIDDEN)
        except (ValueError, RecursionError) as error:
            detail = "Invalid request data." if isinstance(error, (json.JSONDecodeError, UnicodeError, RecursionError)) else str(error)
            self._json({"error": detail}, HTTPStatus.BAD_REQUEST)
        except RuntimeError:
            self._json({"error": "This file failed its integrity check."}, HTTPStatus.INTERNAL_SERVER_ERROR)
        except OSError as error:
            if not isinstance(error, (ConnectionError, TimeoutError)):
                self._json({"error": "The room could not access temporary storage."}, HTTPStatus.INSUFFICIENT_STORAGE)

    def do_GET(self) -> None:
        self._dispatch(self._get)

    def _connection_check_page(self, *, confirm: bool) -> None:
        if confirm:
            self._body(0)
        result = self.server.check.visit(self.path, self.client_address[0], confirm=confirm)
        action = ""
        if result is None:
            status, title = 404, "This check has ended"
            detail = "Ask the host for a new connection check link."
        elif result == "waiting":
            status, title = 200, "Can your browser reach the room?"
            detail = "Press the button to let the host know this page opened on your device."
            action = '<form method="post"><button type="submit">Confirm connection</button></form>'
        elif result == "local":
            status, title = 200, "Opened on the host"
            detail = "Open this link on the other device to test its connection."
        else:
            status, title = 200, "Connection confirmed"
            detail = "Ask the host for the room invitation to join."
        page = (f'<!doctype html><html lang="en"><meta charset="utf-8">'
                f'<meta name="viewport" content="width=device-width, initial-scale=1">'
                f'<title>{title} · ZeroConnect</title><link rel="stylesheet" href="/guest.css">'
                f'<main id="main"><section class="welcome"><div><h1>{title}</h1><p>{detail}</p>'
                f'{action}</div></section></main></html>')
        self._reply(status, "text/html; charset=utf-8", page.encode())

    def _get(self) -> None:
        if self.path.startswith(_CHECK_PATH):
            self._connection_check_page(confirm=False)
        elif self.path in _STATIC:
            filename, content_type = _STATIC[self.path]
            self._reply(200, content_type, (_WEB / filename).read_bytes())
        elif self.path == "/api/state":
            self._json(self.session.guest_snapshot(self._token()))
        elif self.path.startswith("/api/calls/"):
            sequence = self.path.removeprefix("/api/calls/")
            if not re.fullmatch(r"[0-9]{1,12}", sequence):
                raise ValueError("Invalid call cursor.")
            self._json({"events": self.session.call_events(self._token(), int(sequence))})
        elif self.path.startswith("/file/"):
            self._stream_file(self.path.removeprefix("/file/"))
        elif self.path.startswith("/api/download/"):
            file_id = self.path.removeprefix("/api/download/")
            self._stream_file(self.session.issue_download("guest", file_id, self._token()))
        else:
            self._json({"error": "Page not found."}, HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        self._dispatch(self._post)

    def _stream_file(self, ticket: str) -> None:
        actor, offer, handle = self.session.open_download(ticket)
        with handle:
            start, end, status = 0, offer.size - 1, 200
            requested = self.headers.get("Range")
            if requested:
                match = re.fullmatch(r"bytes=([0-9]{1,12})-([0-9]{0,12})", requested)
                if match:
                    start = int(match[1])
                    end = min(int(match[2]), end) if match[2] else end
                if not match or not start <= end:
                    self._headers(416, "application/octet-stream", 0)
                    self.send_header("Content-Range", f"bytes */{offer.size}")
                    self.end_headers()
                    return
                status = 206
            remaining = end - start + 1
            self._headers(status, "application/octet-stream", remaining)
            self.send_header("Content-Disposition", f'attachment; filename="{offer.name}"')
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("ETag", f'"{offer.sha256}"')
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{offer.size}")
            self.end_headers()
            handle.seek(start)
            while remaining:
                block = handle.read(min(65536, remaining))
                if not block:
                    return
                self.wfile.write(block)
                remaining -= len(block)
            if start == 0 and end == offer.size - 1:
                self.session.mark_downloaded(actor, offer.id)

    def _post(self) -> None:
        if self.path.startswith(_CHECK_PATH):
            self._connection_check_page(confirm=True)
            return
        token = self._token()
        if self.path.startswith("/api/chunk/"):
            self.session.authorize_upload(token)
            key, _, offset = self.path.removeprefix("/api/chunk/").partition("/")
            if not re.fullmatch(r"[0-9]{1,12}", offset) or self.headers.get_content_type() != "application/octet-stream":
                raise ValueError("Invalid file chunk.")
            self._json(self.session.upload_chunk(token, key, int(offset), self._body(CHUNK_LIMIT)))
            return
        if self.path == "/api/offer":
            self.session.authorize_upload(token)
            if self.headers.get_content_type() != "application/octet-stream":
                raise ValueError("Expected a file upload.")
            if not self.server.upload.acquire(blocking=False):
                raise ValueError("An upload is already in progress.")
            try:
                name = unquote(self.headers.get("X-File-Name", "download"))
                self.session.offer_file("guest", name, self._body(min(self.session.file_limit, 10 * CHUNK_LIMIT)), token)
            finally:
                self.server.upload.release()
        elif self.path in {"/api/join", "/api/message", "/api/review", "/api/remove", "/api/upload",
                            "/api/cancel-upload", "/api/download-link", "/api/note", "/api/change-note",
                            "/api/ai-request", "/api/call"}:
            data = self._object(64 * 1024 if self.path == "/api/call" else 24 * 1024)

            def string(key: str, default=None) -> str:
                value = data.get(key, default)
                if not isinstance(value, str):
                    raise ValueError("Required request fields are missing.")
                return value

            if self.path == "/api/join":
                name, invite = data.get("name"), data.get("invite")
                if not isinstance(name, str) or not isinstance(invite, str) or len(invite) > 64:
                    raise ValueError("Enter a valid name and invite code.")
                self._json({"token": self.session.join(name, invite)})
                return
            if self.path == "/api/message" and isinstance(data.get("text"), str):
                self.session.send_message("guest", data["text"], token)
            elif self.path == "/api/review" and isinstance(data.get("id"), str) and type(data.get("accept")) is bool:
                self.session.review_file("guest", data["id"], data["accept"], token)
            elif self.path == "/api/remove" and isinstance(data.get("id"), str):
                self.session.remove_file("guest", data["id"], token)
            elif self.path == "/api/upload":
                self._json(self.session.begin_upload(token, string("name"), data.get("size"), string("id", ""),
                                                     recipients=data.get("recipients")))
                return
            elif self.path == "/api/cancel-upload":
                self.session.cancel_upload(token, string("id"))
            elif self.path == "/api/download-link":
                self._json({"url": "/file/" + self.session.issue_download("guest", string("id"), token)})
                return
            elif self.path == "/api/note":
                self.session.add_note("guest", string("title"), string("body"), string("kind"),
                                      string("assignee", ""), token, due_date=string("due_date", ""))
            elif self.path == "/api/change-note":
                self.session.change_note("guest", string("id"), string("operation"), token)
            elif self.path == "/api/ai-request":
                self.session.request_ai(token, string("question"))
            elif self.path == "/api/call":
                self.session.call(token, data)
            else:
                raise ValueError("Required request fields are missing.")
        else:
            self._json({"error": "Page not found."}, HTTPStatus.NOT_FOUND)
            return
        self._json({"ok": True})
