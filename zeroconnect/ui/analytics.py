"""Live activity from the shared workspace."""

import plotly.graph_objects as go
import streamlit as st

from .common import empty_state, page_header, page_link


def render(runtime) -> None:
    page_header("Analytics", "Follow participation, file sharing, and calls in the active workspace.")
    _live(runtime)


@st.fragment(run_every="5s")
def _live(runtime) -> None:
    session = runtime.guest.session
    if session is None:
        empty_state("No active workspace", "Open a workspace to collect activity. Counts start with each new workspace.")
        page_link("workspace", "Set up workspace")
        return
    from .room_analytics import render as render_activity
    render_activity(session.host_snapshot())


def _show(figure: go.Figure, description: str) -> None:
    figure.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font={"color": "#b6c5d5", "size": 11}, height=225,
        margin={"l": 5, "r": 5, "b": 10, "t": 12},
        legend={"orientation": "h", "font": {"size": 10}, "title_text": ""},
        xaxis={"gridcolor": "#273746"}, yaxis={"gridcolor": "#273746", "rangemode": "tozero"},
    )
    st.plotly_chart(figure, theme=None, width="stretch", config={"displayModeBar": False}, alt=description)
