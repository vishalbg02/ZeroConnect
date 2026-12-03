"""Design tokens and scoped styles for the Streamlit workspace."""

from pathlib import Path

import streamlit as st


def apply_theme() -> None:
    st.html(Path(__file__).with_name("theme.css"))


def brand() -> None:
    st.html(
        '<div class="zc-brand"><span class="zc-brand-mark" aria-hidden="true">Z</span>'
        '<div><div class="zc-brand-name">ZeroConnect</div>'
        '<div class="zc-brand-context">Host dashboard</div></div></div>'
    )
