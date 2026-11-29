from __future__ import annotations

import socket
import time
from pathlib import Path

from zeroconnect.config import load_config
from zeroconnect.runtime import create_runtime


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    return port


def _config(root: Path, name: str):
    return load_config(
        {
            "ZEROCONNECT_DATA_DIR": str(root),
            "ZEROCONNECT_DOWNLOAD_DIR": str(root / "downloads"),
            "ZEROCONNECT_DISPLAY_NAME": name,
            "ZEROCONNECT_HOST": "127.0.0.1",
            "ZEROCONNECT_TCP_PORT": str(_free_port()),
            "ZEROCONNECT_DISCOVERY_PORT": str(_free_port()),
            "ZEROCONNECT_DISCOVERY_ENABLED": "false",
        },
        load_dotenv_file=False,
    )


def _wait_for(predicate, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def test_two_runtimes_connect_and_exchange_messages(tmp_path: Path):
    runtime_a = create_runtime(_config(tmp_path / "a", "Alice"))
    runtime_b = create_runtime(_config(tmp_path / "b", "Bob"))
    try:
        runtime_a.start()
        runtime_b.start()
        service_a = runtime_a._components["network"]
        service_b = runtime_b._components["network"]
        service_a.connect_manual("127.0.0.1", service_b.peer_manager.port, service_b.identity.fingerprint)
        assert _wait_for(lambda: bool(service_a.list_peers()) and bool(service_b.list_peers()))

        peer_a = service_a.identity.peer_id
        peer_b = service_b.identity.peer_id
        assert service_b.trust_peer(peer_a)
        runtime_a.send_message(peer_b, "hello from Alice")
        assert _wait_for(lambda: len(runtime_b.list_messages(peer_a)) == 1)
        assert runtime_b.list_messages(peer_a)[0]["body"] == "hello from Alice"
        service_a.disconnect_peer(peer_b)
        assert _wait_for(lambda: not service_a.list_peers() or service_a.list_peers()[0].get("status") != "connected")
        service_a.connect_manual("127.0.0.1", service_b.peer_manager.port, service_b.identity.fingerprint)
        assert _wait_for(lambda: any(row.get("status") == "connected" for row in service_a.list_peers()))
    finally:
        runtime_a.stop()
        runtime_b.stop()
