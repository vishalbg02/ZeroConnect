"""Reusable UI helpers and runtime adapters."""

from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Any, Callable

import streamlit as st


def call(runtime: Any, names: tuple[str, ...], *args: Any, default: Any = None, **kwargs: Any) -> Any:
    for name in names:
        fn = getattr(runtime, name, None)
        if callable(fn):
            try:
                return fn(*args, **kwargs)
            except TypeError:
                try:
                    return fn(*args)
                except Exception:
                    return default
            except Exception:
                return default
    return default


def as_rows(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if isinstance(value, dict):
        return [dict(value)]
    try:
        return [dict(row) for row in value]
    except (TypeError, ValueError):
        return []


def fmt_bytes(value: Any) -> str:
    try:
        amount = float(value or 0)
    except (TypeError, ValueError):
        amount = 0
    for unit in ("B", "KB", "MB", "GB"):
        if amount < 1024 or unit == "GB":
            return f"{amount:.1f} {unit}" if unit != "B" else f"{amount:.0f} B"
        amount /= 1024
    return "0 B"


def fmt_time(value: Any) -> str:
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.astimezone().strftime("%d %b %Y, %H:%M")
    except (TypeError, ValueError):
        return str(value)


def html_text(value: Any) -> str:
    return escape(str(value if value is not None else ""))


def icon(name: str, size: int = 18) -> str:
    paths = {
        "pulse": '<path d="M3 12h4l2-7 4 14 2-7h6"/>',
        "users": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
        "message": '<path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7A8.4 8.4 0 0 1 4 11.5a8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8v.5Z"/>',
        "file": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M8 13h8M8 17h6"/>',
        "chart": '<path d="M3 3v18h18"/><path d="m7 16 4-5 3 3 5-7"/>',
        "settings": '<path d="M12 15.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7Z"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-1.7 1.7-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6v.2h-2.4v-.2a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1-1.7-1.7.1-.1A1.7 1.7 0 0 0 8.4 15a1.7 1.7 0 0 0-1.6-1H6.6v-2.4h.2a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9L8 8.6l1.7-1.7.1.1a1.7 1.7 0 0 0 1.9.3 1.7 1.7 0 0 0 1 1.6v.2h2.4v-.2a1.7 1.7 0 0 0 1-1.6 1.7 1.7 0 0 0 1.9.3l.1-.1 1.7 1.7-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.6 1h.2V14h-.2a1.7 1.7 0 0 0-1.6 1Z"/>',
        "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/><path d="m9 12 2 2 4-4"/>',
        "arrow": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    }
    path = paths.get(name, paths["pulse"])
    return f'<svg aria-hidden="true" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{path}</svg>'


def page_header(eyebrow: str, title: str, copy: str, icon_name: str = "pulse") -> None:
    st.markdown(f'<div class="zc-page-header"><div class="zc-page-header-copy"><div class="zc-eyebrow">{icon(icon_name, 14)}&nbsp;&nbsp;{html_text(eyebrow)}</div><h1 class="zc-heading">{html_text(title)}</h1><p class="zc-copy">{html_text(copy)}</p></div></div>', unsafe_allow_html=True)


def section_header(title: str, subtitle: str | None = None) -> None:
    subtitle_html = f'<div class="zc-section-subtitle">{html_text(subtitle)}</div>' if subtitle else ""
    st.markdown(f'<div class="zc-section-head"><div><div class="zc-section-title">{html_text(title)}</div>{subtitle_html}</div></div>', unsafe_allow_html=True)


def panel_header(title: str, subtitle: str | None = None, icon_name: str | None = None) -> None:
    icon_html = f'<span class="zc-link">{icon(icon_name, 16)}</span>' if icon_name else ""
    subtitle_html = f'<div class="zc-panel-meta">{html_text(subtitle)}</div>' if subtitle else ""
    st.markdown(f'<div class="zc-panel-head"><div><div class="zc-panel-title">{icon_html}&nbsp;{html_text(title)}</div>{subtitle_html}</div></div>', unsafe_allow_html=True)


def metric_card(label: str, value: Any, detail: str, accent: bool = False) -> None:
    accent_class = " zc-metric-accent" if accent else ""
    st.markdown(f'<div class="zc-metric{accent_class}"><div class="zc-metric-label">{html_text(label)}</div><div class="zc-metric-value">{html_text(value)}</div><div class="zc-metric-detail">{html_text(detail)}</div></div>', unsafe_allow_html=True)


def empty_state(title: str, copy: str, action_label: str | None = None, action: Callable[[], Any] | None = None) -> None:
    st.markdown(f'<div class="zc-empty"><div class="zc-empty-mark">{icon("arrow", 14)}</div><div><div class="zc-empty-title">{html_text(title)}</div><div class="zc-empty-copy">{html_text(copy)}</div></div></div>', unsafe_allow_html=True)
    if action_label and action and st.button(action_label):
        action()


def status_pill(label: str, tone: str = "success") -> None:
    st.markdown(status_html(label, tone), unsafe_allow_html=True)


def status_html(label: str, tone: str = "success") -> str:
    safe_tone = tone if tone in {"success", "warning", "danger"} else "success"
    return f'<span class="zc-status"><span class="zc-dot {safe_tone}"></span>{html_text(label)}</span>'
