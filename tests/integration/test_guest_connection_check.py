import http.client
import socket
import ssl
from datetime import datetime, timedelta
from urllib.parse import urlsplit

import pytest

from zeroconnect.guest import server as guest


@pytest.fixture
def room():
    service = guest.GuestServer()
    service.start("127.0.0.1", 0, "Host", 4096)
    try:
        yield service
    finally:
        service.stop()


def request(room, path, *, method="GET", headers=None, body=None):
    endpoint = urlsplit(room.url)
    context = ssl.create_default_context(cadata=room.certificate.decode())
    connection = http.client.HTTPSConnection(endpoint.hostname, endpoint.port, context=context, timeout=3)
    try:
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def test_changing_port_preserves_identity_session_and_unspent_invite(room):
    session = room.session
    invite = session.issue_invite()
    previous_url, fingerprint = room.url, room.fingerprint
    room.start_connection_check()
    old_port = urlsplit(previous_url).port
    room.move("127.0.0.1", old_port)
    assert room.connection_check() is not None
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen(1)
        with pytest.raises(OSError):
            room.move("127.0.0.1", occupied.getsockname()[1])
    for invalid in (-1, 1, True, 65536):
        with pytest.raises(ValueError):
            room.move("127.0.0.1", invalid)
    assert room.url == previous_url
    assert request(room, "/")[0] == 200
    assert room.connection_check() is not None
    room.move("127.0.0.1", 0)
    assert room.url != previous_url and room.session is session
    assert room.fingerprint == fingerprint
    assert room.connection_check() is None
    assert request(room, "/")[0] == 200
    assert session.join("Guest", invite)
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", old_port), timeout=1)


def test_https_check_requires_confirmation_and_excludes_host(room):
    assert room.connection_check() is None
    assert request(room, "/connection-check/unused")[0] == 404
    room.start_connection_check()
    path = urlsplit(room.connection_check()["url"]).path
    assert b"Confirm connection" in request(room, path)[1]
    assert room.connection_check()["state"] == "waiting"
    assert request(room, path, method="POST", headers={"Origin": "https://other.example"})[0] == 403
    assert request(room, path, method="POST", body=b"unexpected")[0] == 400
    assert request(room, "/api/state")[0] == 403
    status, page = request(room, path, method="POST", headers={"Origin": room.url, "X-Forwarded-For": "192.0.2.9"})
    assert status == 200 and b"Opened on the host" in page
    result = room.connection_check()
    assert result["state"] == "local" and 0 < result["seconds_left"] <= 300
    assert datetime.fromisoformat(result["started_at"]).utcoffset() == timedelta(0)
    assert not result["tcp_seen"] and not result["tls_seen"]
    room.start_connection_check()
    assert request(room, path, method="POST")[0] == 404
    assert room.connection_check()["state"] == "waiting"


def test_distinguishes_transport_from_confirmation_and_expires(monkeypatch):
    check = guest._ConnectionCheck()
    monkeypatch.setattr(guest, "_is_assigned", lambda ip: ip == "10.0.0.5")
    now = 2.0
    monkeypatch.setattr(guest.time, "monotonic", lambda: now)
    origin, remote = "https://10.0.0.5:8767", "10.0.0.6"
    check.start()
    path = urlsplit(check.snapshot(origin)["url"]).path
    check.observe("10.0.0.5", tls=False)
    assert not check.snapshot(origin)["tcp_seen"]
    check.observe(remote, tls=False)
    assert check.snapshot(origin)["tcp_seen"] and not check.snapshot(origin)["tls_seen"]
    check.observe(remote, tls=True)
    assert check.snapshot(origin)["tls_seen"]
    assert check.visit(path, remote, confirm=False) == "waiting"
    assert check.visit(path + "x", remote, confirm=True) is None
    now += guest._CHECK_SECONDS
    assert check.visit(path, remote, confirm=True) is None
    assert check.snapshot(origin)["state"] == "expired"
    check.start()
    assert not check.snapshot(origin)["tcp_seen"] and not check.snapshot(origin)["tls_seen"]
    path = urlsplit(check.snapshot(origin)["url"]).path
    assert check.visit(path, remote, confirm=True) == "reached"
    check.visit(path, "10.0.0.5", confirm=True)
    assert check.snapshot(origin)["state"] == "reached"
    assert remote not in str(check.snapshot(origin))


def test_workspace_starts_without_reverse_dns(monkeypatch):
    def unavailable_dns(*_args):
        raise AssertionError("Workspace attempted reverse DNS")

    monkeypatch.setattr(socket, "getfqdn", unavailable_dns)
    service = guest.GuestServer()
    try:
        service.start("127.0.0.1", 0, "Host", 4096)
        assert request(service, "/")[0] == 200
    finally:
        service.stop()
