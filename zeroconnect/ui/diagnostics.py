"""Inspectable listener, discovery, identity, storage, and error information."""

import ipaddress

import streamlit as st

from .common import (
    empty_state, event_rows, fmt_bytes, id_labels, metrics, page_header,
    panel_header, status_html, table, text,
)


def render(runtime) -> None:
    snapshot = runtime.status_snapshot()
    diagnostics = runtime.diagnostics()
    database = diagnostics.get("database_health", {})
    healthy = bool(snapshot.get("healthy"))
    enabled = bool(snapshot.get("discovery_enabled"))
    discovery_error = diagnostics.get("discovery_error")
    discovery_state = "Disabled" if not enabled else "Check network" if discovery_error else "Enabled"
    page_header("Diagnostics", "Inspect this device’s listener, discovery service, and local storage.")
    metrics([
        ("Peer listener", "Ready" if healthy else "Unavailable", f"TCP {snapshot.get('listen_port') or snapshot.get('tcp_port') or '—'}"),
        ("Discovery", discovery_state, f"UDP {snapshot.get('discovery_port') or '—'}"),
        ("SQLite", database.get("status", "Unavailable"), f"Journal {database.get('journal_mode', '—')}"),
        ("Free download space", fmt_bytes(diagnostics["storage_free_bytes"])
         if diagnostics.get("storage_free_bytes") is not None else "—", "On this device"),
    ])
    left, right = st.columns([1.15, 1], vertical_alignment="top")
    with left:
        _network(snapshot, diagnostics, enabled, discovery_error)
    with right:
        with st.container(border=True):
            panel_header("Runtime")
            table(("Item", "Value"), [
                ("Application version", text(diagnostics.get("app_version", "—"))),
                ("Python", text(diagnostics.get("python_version", "—"))),
                ("Operating system", text(diagnostics.get("platform", "—"))),
                ("Peer transport", text(diagnostics.get("tls", "—"))),
                ("Database schema", text(database.get("schema_version", "—"))),
            ])
            with st.expander("Local paths"):
                st.caption("Database")
                st.code(diagnostics.get("database", "Unavailable"), language=None, wrap_lines=True)
                st.caption("Downloads")
                st.code(diagnostics.get("download_directory", "Unavailable"), language=None, wrap_lines=True)
    with st.container(border=True):
        panel_header("Recent errors")
        events = diagnostics.get("recent_errors", [])
        if events:
            event_rows(events, id_labels(runtime.list_peers()))
            for index, event in enumerate(events):
                payload = event.get("payload") or {}
                detail = payload.get("error") or payload.get("reason")
                if detail:
                    st.caption(f"{index + 1}. {str(detail)[:240]}")
        else:
            empty_state("No recent errors", "Connection, discovery, and transfer failures appear here when recorded.")
        if logs := diagnostics.get("logs"):
            with st.expander("Runtime log"):
                st.code("\n".join(logs), language=None, wrap_lines=True)


def _network(snapshot: dict, data: dict, enabled: bool, error: str | None) -> None:
    with st.container(border=True):
        panel_header("Connect to this device")
        code = data.get("connection_code")
        port = snapshot.get("listen_port") or snapshot.get("tcp_port")
        peer_id = data.get("peer_id") or snapshot.get("peer_id")
        bind_host = snapshot.get("host", "0.0.0.0")
        address_options = data.get("local_addresses", [])
        if bind_host != "0.0.0.0":
            address_options = [bind_host]
        addresses = [address for address in address_options if _is_lan_address(address)]
        if not code and addresses and port and peer_id:
            code = f"{peer_id}@{addresses[0]}:{port}"
        if code:
            st.code(code, language=None, wrap_lines=True)
            st.caption("Enter this code in Peers on the other device.")
        else:
            st.caption(f"Use this device’s IPv4 address and TCP port {port or '—'} in Peers on the other device.")
        if peer_id:
            with st.expander("Identity fingerprints", expanded=False):
                st.caption("Compare this identity fingerprint with the one on the other device.")
                st.code(data.get("fingerprint") or snapshot.get("identity_fingerprint") or "Unavailable",
                        language=None, wrap_lines=True)
                if data.get("certificate_fingerprint"):
                    st.caption("TLS certificate fingerprint")
                    st.code(data["certificate_fingerprint"], language=None, wrap_lines=True)
        if error and enabled:
            st.warning(str(error)[:240])
        status = data.get("discovery_status")
        if status:
            st.html(status_html(str(status), "danger" if error else "neutral"))


def _is_lan_address(address: str) -> bool:
    try:
        parsed = ipaddress.IPv4Address(address)
        return not (parsed.is_loopback or parsed.is_unspecified or parsed.is_multicast)
    except ValueError:
        return False
