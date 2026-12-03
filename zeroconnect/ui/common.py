"""Shared presentation and formatting helpers for host pages."""

from html import escape
from typing import Any

import streamlit as st


def fmt_bytes(value: float | int | None) -> str:
    amount = float(value or 0)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(amount) < 1024 or unit == "TiB":
            return f"{amount:.0f} B" if unit == "B" else f"{amount:.1f} {unit}"
        amount /= 1024
    raise AssertionError("missing byte unit")


def text(value: Any) -> str:
    return escape(str(value)) if value is not None else ""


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


def table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> None:
    head = "".join(f'<th scope="col">{text(label)}</th>' for label in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    st.html(f'<div class="zc-table-wrap"><table class="zc-table">'
            f'<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')
