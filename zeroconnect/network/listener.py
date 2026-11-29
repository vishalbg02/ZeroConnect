"""Threaded TLS listener for inbound ZeroConnect connections."""
from __future__ import annotations

import socket
import threading
from typing import Callable, Optional

from ..security.identity import PeerIdentity


class PeerListener:
    def __init__(self, identity: PeerIdentity, host: str = "0.0.0.0", port: int = 9999, on_connection: Optional[Callable[[socket.socket, tuple, bool], None]] = None, backlog: int = 20, timeout: float = 10.0):
        self.identity = identity
        self.host = host
        self.port = port
        self.on_connection = on_connection
        self.backlog = backlog
        self.timeout = timeout
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._socket: Optional[socket.socket] = None
        self.last_error: Optional[str] = None

    def start(self) -> int:
        if self._thread and self._thread.is_alive():
            return self.port
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.listen(self.backlog)
        sock.settimeout(0.5)
        self.port = int(sock.getsockname()[1])
        self._socket = sock
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="zeroconnect-listener", daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        self._stop.set()
        if self._socket:
            try:
                self._socket.close()
            except OSError:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)
        self._thread = None
        self._socket = None

    def _run(self) -> None:
        context = self.identity.build_server_context()
        while not self._stop.is_set() and self._socket:
            try:
                raw, address = self._socket.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            worker = threading.Thread(target=self._handle, args=(raw, address, context), name="zeroconnect-peer", daemon=True)
            worker.start()

    def _handle(self, raw: socket.socket, address: tuple, context) -> None:
        raw.settimeout(self.timeout)
        try:
            secure = context.wrap_socket(raw, server_side=True)
            secure.settimeout(self.timeout)
            if self.on_connection:
                self.on_connection(secure, address, False)
            else:
                secure.close()
        except Exception as exc:
            self.last_error = f"inbound connection failed: {exc}"
            try:
                raw.close()
            except OSError:
                pass
