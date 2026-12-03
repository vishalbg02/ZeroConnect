import socket
from types import SimpleNamespace

from zeroconnect.guest import addresses


def test_only_eligible_ipv4_addresses_on_active_interfaces(monkeypatch):
    def ipv4(address):
        return SimpleNamespace(family=socket.AF_INET, address=address)

    monkeypatch.setattr(addresses.psutil, "net_if_addrs", lambda: {
        "campus": [ipv4("100.68.10.20")],
        "ethernet": [ipv4("169.254.10.20")],
        "disconnected": [ipv4("192.168.1.2")],
        "public": [ipv4("8.8.8.8")],
        "loopback": [ipv4("127.0.0.1")],
    })
    monkeypatch.setattr(addresses.psutil, "net_if_stats", lambda: {
        "disconnected": SimpleNamespace(isup=False),
    })

    assert addresses.local_addresses() == {
        "100.68.10.20": "campus",
        "169.254.10.20": "ethernet",
    }


def test_without_default_route_uses_one_local_adapter_or_prompts_for_selection(monkeypatch):
    def no_default_route(*_args):
        raise OSError("No route")

    monkeypatch.setattr(addresses.socket, "socket", no_default_route)
    adapters = {"169.254.10.20": "ethernet"}
    monkeypatch.setattr(addresses, "local_addresses", lambda: adapters)
    assert addresses.suggested_address() == "169.254.10.20"
    adapters["192.168.1.2"] = "wifi"
    assert addresses.suggested_address() == ""
