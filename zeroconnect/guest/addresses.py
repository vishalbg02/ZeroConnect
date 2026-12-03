"""Select a local IPv4 interface for a shared workspace, including offline LANs."""

import ipaddress
import socket

import psutil


_LAN_NETWORKS = tuple(map(ipaddress.ip_network, (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
    "100.64.0.0/10", "169.254.0.0/16",
)))


def is_lan_address(address: ipaddress.IPv4Address) -> bool:
    return any(address in network for network in _LAN_NETWORKS)


def local_addresses() -> dict[str, str]:
    """Return eligible addresses and OS adapter names without contacting other devices."""
    try:
        interfaces = psutil.net_if_addrs()
        stats = psutil.net_if_stats()
    except (OSError, psutil.Error):
        return {}
    addresses = {}
    for name, entries in interfaces.items():
        if name in stats and not stats[name].isup:
            continue
        for entry in entries:
            if entry.family == socket.AF_INET and is_lan_address(ipaddress.IPv4Address(entry.address)):
                addresses[entry.address] = name
    return addresses


def suggested_address() -> str:
    # A UDP connect to a numeric address selects a route without sending a packet.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
            route.connect(("192.0.2.1", 9))
            address = ipaddress.IPv4Address(route.getsockname()[0])
            if is_lan_address(address):
                return str(address)
    except OSError:
        pass
    # Isolated Ethernet and Wi-Fi often have no default gateway. Prefer asking
    # the host to choose when several adapters are plausible.
    addresses = local_addresses()
    return next(iter(addresses)) if len(addresses) == 1 else ""
