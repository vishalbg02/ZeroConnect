"""Formatting, components, and browser-session command tracking."""

from __future__ import annotations

from concurrent.futures import Future
from dataclasses import dataclass
from datetime import datetime
from html import escape
from typing import Any, Callable

import streamlit as st

from zeroconnect.security.handshake import HandshakeError


_STATUS = {
    "connected": ("Connected", "success"),
    "pending_trust": ("Review fingerprint", "warning"),
    "waiting_for_peer": ("Waiting for peer", "warning"),
    "discovered": ("Discovered", "info"),
    "offline": ("Offline", "neutral"),
    "rejected": ("Rejected", "neutral"),
    "trust_error": ("Fingerprint changed", "danger"),
    "pending": ("Awaiting your approval", "warning"),
    "awaiting_acceptance": ("Awaiting approval", "warning"),
    "transferring": ("Transferring", "info"),
    "verifying": ("Verifying", "info"),
    "awaiting_verification": ("Awaiting verification", "info"),
    "completed": ("Verified", "success"),
    "failed": ("Failed", "danger"),
    "interrupted": ("Interrupted", "danger"),
}

_EVENT_TITLES = {
    "runtime.started": "Listener started",
    "runtime.stopped": "Listener stopped",
    "peer.discovered": "Peer discovered",
    "peer.connected": "Peer connected",
    "peer.trusted": "Fingerprint confirmed",
    "peer.disconnected": "Peer disconnected",
    "peer.trust_required": "Fingerprint awaiting review",
    "peer.awaiting_trust": "Fingerprint awaiting confirmation",
    "connection.requested": "Connection requested",
    "connection.failed": "Connection failed",
    "peer.trust_error": "Peer fingerprint changed",
    "peer.rejected": "Peer rejected",
    "message.sent": "Message sent",
    "message.received": "Message received",
    "transfer.offered": "File offered",
    "transfer.requested": "Incoming file request",
    "transfer.accepted": "File offer accepted",
    "transfer.completed": "File verified",
    "transfer.rejected": "File declined",
    "transfer.failed": "Transfer failed",
    "network.error": "Network error",
}


@dataclass
class Job:
    future: Future
    working: str
    success: str
    on_success: Callable[[Any], None] | None
    on_failure: Callable[[], None] | None


def _jobs() -> dict[str, Job]:
    return st.session_state.setdefault("zc_jobs", {})


def is_pending(key: str) -> bool:
    return key in _jobs()


def submit_job(runtime, key: str, method: str, *args, working: str, success: str,
               on_success: Callable[[Any], None] | None = None,
               on_failure: Callable[[], None] | None = None, **kwargs) -> None:
    if is_pending(key):
        return
    try:
        future = runtime.submit(method, *args, **kwargs)
    except (RuntimeError, ValueError, OSError) as error:
        if on_failure:
            on_failure()
        st.error(_job_error(error))
        return
    st.session_state.pop("zc_command_error", None)
    _jobs()[key] = Job(future, working, success, on_success, on_failure)
    st.caption(working)


def monitor_jobs(runtime) -> None:
    for key, job in list(_jobs().items()):
        if not job.future.done():
            st.caption(job.working)
            continue
        del _jobs()[key]
        try:
            result = job.future.result()
            if result is False:
                raise RuntimeError("The operation could not be completed. Refresh the page and try again.")
            if job.on_success:
                job.on_success(result)
        except Exception as error:
            if job.on_failure:
                job.on_failure()
            st.session_state["zc_command_error"] = _job_error(error)
        else:
            st.toast(job.success, icon=":material/check_circle:")
    if message := st.session_state.get("zc_command_error"):
        notice, action = st.columns([4, 1], vertical_alignment="center")
        notice.error(message)
        action.button("Dismiss", key="zc-dismiss-error", on_click=_clear_error)
    if runtime.get_config().notify_transfers:
        current = {item["transfer_id"] for item in runtime.pending_transfers()
                   if item.get("direction") in {"incoming", "inbound"}}
        previous = st.session_state.get("zc_notified_offers", set())
        new = current - previous
        if new:
            count = len(new)
            st.toast(f"{count} incoming file {'request' if count == 1 else 'requests'}.",
                     icon=":material/inbox:")
        st.session_state["zc_notified_offers"] = current
    else:
        st.session_state.pop("zc_notified_offers", None)


def _clear_error() -> None:
    st.session_state.pop("zc_command_error", None)


def _job_error(error: Exception) -> str:
    if isinstance(error, TimeoutError):
        return "The peer did not respond in time. Check its address, port, and firewall."
    if isinstance(error, ConnectionRefusedError):
        return "The peer refused the connection. Verify that its listener is running."
    if isinstance(error, (ValueError, RuntimeError, PermissionError, HandshakeError)):
        return str(error)[:240] or "The operation could not be completed."
    if isinstance(error, ConnectionError):
        return "The peer connection closed. Reconnect and try again."
    if isinstance(error, OSError):
        return error.strerror or "A network or storage operation failed."
    return "The operation failed. Review recent events in Diagnostics."


def fmt_bytes(value: float | int | None) -> str:
    amount = float(value or 0)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(amount) < 1024 or unit == "TiB":
            return f"{amount:.0f} B" if unit == "B" else f"{amount:.1f} {unit}"
        amount /= 1024
    raise AssertionError("missing byte unit")


def fmt_speed(value: float | int | None) -> str:
    return f"{fmt_bytes(value)}/s" if value is not None else "—"


def fmt_time(value: Any, *, compact: bool = False) -> str:
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone()
        return parsed.strftime("%d %b, %H:%M" if compact else "%d %b %Y, %H:%M:%S")
    except (TypeError, ValueError):
        return str(value)


def text(value: Any) -> str:
    return escape(str(value)) if value is not None else ""


def title_case(value: Any) -> str:
    return str(value).replace("_", " ").replace(".", " ").strip().capitalize()


def page_header(title: str, description: str) -> None:
    st.html(f'<header class="zc-page-header"><h1 class="zc-heading">{text(title)}</h1>'
            f'<p class="zc-copy">{text(description)}</p></header>')


def page_link(slug: str, label: str) -> None:
    st.page_link(st.session_state["zc_routes"][slug], label=label, icon=":material/arrow_forward:")


def panel_header(title: str, detail: str | None = None) -> None:
    subtitle = f'<p class="zc-panel-meta">{text(detail)}</p>' if detail else ""
    st.html(f'<div class="zc-panel-head"><h2 class="zc-panel-title">{text(title)}</h2>{subtitle}</div>')


def metrics(items: list[tuple[str, Any, str]]) -> None:
    cards = "".join(
        f'<div class="zc-metric"><div class="zc-metric-label">{text(label)}</div>'
        f'<div class="zc-metric-value">{text(value)}</div>'
        f'<div class="zc-metric-detail">{text(detail)}</div></div>'
        for label, value, detail in items
    )
    st.html(f'<div class="zc-metric-grid" style="--count:{len(items)}">{cards}</div>')


def empty_state(title: str, detail: str) -> None:
    st.html(f'<div class="zc-empty"><strong>{text(title)}</strong><p>{text(detail)}</p></div>')


def status_html(label: str, tone: str = "neutral") -> str:
    safe_tone = tone if tone in {"success", "warning", "danger", "info"} else "neutral"
    return f'<span class="zc-status {safe_tone}"><span class="zc-dot" aria-hidden="true"></span>{text(label)}</span>'


def record_status(value: str) -> str:
    label, tone = _STATUS.get(value, (title_case(value), "neutral"))
    return status_html(label, tone)


def peer_label(peer: dict) -> str:
    return str(peer.get("display_name") or peer.get("peer_id") or "Peer")


def id_labels(peers: list[dict]) -> dict[str, str]:
    return {str(peer["peer_id"]): peer_label(peer) for peer in peers if peer.get("peer_id")}


def table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> None:
    head = "".join(f'<th scope="col">{text(label)}</th>' for label in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    st.html(f'<div class="zc-table-wrap"><table class="zc-table">'
            f'<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')


def event_title(event: dict) -> str:
    event_type = str(event.get("event_type") or "")
    return _EVENT_TITLES.get(event_type, title_case(event_type) or "Event")


def event_detail(event: dict, labels: dict[str, str]) -> str:
    peer = event.get("peer_id")
    payload = event.get("payload")
    payload = payload if isinstance(payload, dict) else {}
    detail = labels.get(peer, peer) if peer else None
    if str(event.get("event_type", "")).startswith("transfer.") and payload.get("filename"):
        return " · ".join(str(value) for value in (detail, payload["filename"]) if value)
    return str(detail or title_case(payload.get("component", "")) or "This device")


def event_rows(events: list[dict], labels: dict[str, str]) -> None:
    items = "".join(
        f'<li class="zc-row"><div><strong>{text(event_title(event))}</strong>'
        f'<small>{text(event_detail(event, labels))}</small></div>'
        f'<span>{text(fmt_time(event.get("created_at"), compact=True))}</span></li>'
        for event in events
    )
    st.html(f'<ul class="zc-rows">{items}</ul>')
