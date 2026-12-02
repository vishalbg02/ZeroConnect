"""Bounded threaded TLS listener for inbound connections."""
from __future__ import annotations

import socket
import ssl
import threading
import time
from collections.abc import Callable

from ..security.identity import PeerIdentity


def close_socket(connection: socket.socket) -> None:
    try:
        connection.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    connection.close()


class PeerListener:
    def __init__(self, identity: PeerIdentity, host: str = "0.0.0.0", port: int = 9999, on_connection: Callable[[ssl.SSLSocket, tuple, bool], None] | None = None, backlog: int = 16, timeout: float = 5.0):
        self.identity = identity
        self.host = host
        self.port = port
        self.on_connection = on_connection
        self.backlog = backlog
        self.timeout = timeout
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._socket: socket.socket | None = None
        self._workers: dict[threading.Thread, socket.socket] = {}
        self.last_error: str | None = None

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and not self._stop.is_set())

    def start(self) -> int:
        if self.running:
            return self.port
        context = self.identity.build_server_context()
        family = socket.AF_INET6 if ":" in self.host else socket.AF_INET
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((self.host, self.port))
            sock.listen(self.backlog)
            sock.settimeout(0.3)
        except OSError:
            sock.close()
            raise
        self.port = int(sock.getsockname()[1])
        self._socket = sock
        self._stop.clear()
        self.last_error = None
        self._thread = threading.Thread(target=self._run, args=(sock, context), name="zeroconnect-listener", daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        self._stop.set()
        if self._socket:
            close_socket(self._socket)
        if self._thread:
            self._thread.join(timeout=1)
        with self._lock:
            workers = list(self._workers.items())
        for _, connection in workers:
            close_socket(connection)
        deadline = time.monotonic() + 1
        for worker, _ in workers:
            if worker is not threading.current_thread():
                worker.join(timeout=max(0, deadline - time.monotonic()))
        self._thread = None
        self._socket = None

    def _run(self, sock: socket.socket, context: ssl.SSLContext) -> None:
        while not self._stop.is_set():
            try:
                raw, address = sock.accept()
            except TimeoutError:
                continue
            except OSError:
                if not self._stop.is_set():
                    self.last_error = "The TCP listener stopped accepting connections"
                return
            with self._lock:
                if len(self._workers) >= self.backlog or self._stop.is_set():
                    raw.close()
                    continue
                worker = threading.Thread(target=self._handle, args=(raw, address, context), name="zeroconnect-handshake", daemon=True)
                self._workers[worker] = raw
                worker.start()

    def _handle(self, raw: socket.socket, address: tuple, context: ssl.SSLContext) -> None:
        worker = threading.current_thread()
        connection = raw
        handed_off = False
        try:
            raw.settimeout(self.timeout)
            with self._lock:
                if self._stop.is_set():
                    return
                connection = context.wrap_socket(raw, server_side=True, do_handshake_on_connect=False)
                self._workers[worker] = connection
            connection.do_handshake()
            if self.on_connection and not self._stop.is_set():
                self.on_connection(connection, address, True)
                handed_off = True
        except (OSError, ValueError):
            if not self._stop.is_set():
                self.last_error = "An inbound TLS handshake failed or timed out"
        finally:
            if not handed_off:
                close_socket(connection)
            with self._lock:
                self._workers.pop(worker, None)
