"""Shared visual tokens and stable Streamlit styling."""

from __future__ import annotations

import streamlit as st


TOKENS = {
    "background": "#0A101A",
    "surface": "#101A28",
    "surface_elevated": "#142235",
    "surface_soft": "#18283D",
    "border": "#23354B",
    "border_soft": "rgba(160, 190, 220, 0.12)",
    "text": "#F4F8FC",
    "muted": "#9BAEC2",
    "subtle": "#71859C",
    "accent": "#66C7F2",
    "accent_strong": "#2D9BD0",
    "accent_soft": "rgba(102, 199, 242, 0.12)",
    "success": "#63D39B",
    "warning": "#E7B66A",
    "danger": "#F0808C",
}


def apply_theme() -> None:
    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
        :root {{
          --zc-bg: {TOKENS['background']}; --zc-surface: {TOKENS['surface']}; --zc-surface-elevated: {TOKENS['surface_elevated']};
          --zc-surface-soft: {TOKENS['surface_soft']}; --zc-border: {TOKENS['border']}; --zc-border-soft: {TOKENS['border_soft']};
          --zc-text: {TOKENS['text']}; --zc-muted: {TOKENS['muted']}; --zc-subtle: {TOKENS['subtle']};
          --zc-accent: {TOKENS['accent']}; --zc-accent-strong: {TOKENS['accent_strong']}; --zc-accent-soft: {TOKENS['accent_soft']};
          --zc-success: {TOKENS['success']}; --zc-warning: {TOKENS['warning']}; --zc-danger: {TOKENS['danger']};
        }}
        html, body, [class*="css"] {{ font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }}
        .stApp {{ background: var(--zc-bg); color: var(--zc-text); }} header[data-testid="stHeader"] {{ background: transparent; }}
        [data-testid="stSidebar"] {{ background: #0C141F; border-right: 1px solid var(--zc-border-soft); }}
        [data-testid="stSidebar"] > div:first-child {{ padding: 1.65rem 1rem 1rem; }}
        .block-container {{ max-width: 1480px; padding: 3.15rem 3.6rem 4.5rem; }}
        .zc-brand {{ display:flex; align-items:center; gap:.75rem; margin: .15rem .35rem 2.1rem; }}
        .zc-mark {{ width:2.25rem; height:2.25rem; border:1px solid #3E7696; border-radius:10px; display:grid; place-items:center; color:var(--zc-accent); font-size:.86rem; font-weight:700; letter-spacing:-.04em; background:rgba(102,199,242,.06); }}
        .zc-title {{ color:var(--zc-text); font-size:1.02rem; font-weight:700; letter-spacing:-.025em; }} .zc-subtitle {{ color:var(--zc-subtle); font-size:.69rem; margin-top:.18rem; }}
        .zc-sidebar-label {{ color:var(--zc-subtle); font-size:.66rem; font-weight:600; letter-spacing:.12em; text-transform:uppercase; margin: 0 .45rem .6rem; }}
        .zc-sidebar-foot {{ color:var(--zc-subtle); font-size:.68rem; line-height:1.45; margin: 1.4rem .45rem 0; }}
        div[role="radiogroup"] {{ gap: .22rem; }} div[role="radiogroup"] input[type="radio"] {{ opacity:0; width:0; height:0; position:absolute; }} [data-testid="stRadioOption"] > div > div:first-child {{ display:none; }} [data-testid="stRadioOption"] > div {{ padding-left:0; }} div[role="radiogroup"] label {{ border: 1px solid transparent; border-radius: 9px; padding: .46rem .55rem; color: var(--zc-muted); transition: background .18s ease, border-color .18s ease, color .18s ease; }}
        div[role="radiogroup"] label:hover {{ background: rgba(102,199,242,.06); border-color: var(--zc-border-soft); color: var(--zc-text); }}
        div[role="radiogroup"] label:has(input:checked) {{ background: var(--zc-accent-soft); border-color: rgba(102,199,242,.3); color: var(--zc-text); }} div[role="radiogroup"] label p {{ font-size: .78rem; font-weight: 500; }}
        .zc-page-header {{ display:flex; justify-content:space-between; align-items:flex-start; gap:2rem; margin-bottom:2.1rem; }} .zc-page-header-copy {{ max-width: 700px; }}
        .zc-eyebrow {{ color:var(--zc-accent); font-size:.68rem; font-weight:700; letter-spacing:.14em; text-transform:uppercase; margin-bottom:.65rem; }}
        .zc-heading {{ color:var(--zc-text); font-size:2.35rem; line-height:1.08; font-weight:700; letter-spacing:-.055em; margin:0; }} .zc-copy {{ color:var(--zc-muted); font-size:.87rem; line-height:1.6; margin:.6rem 0 0; }}
        .zc-section-head {{ display:flex; justify-content:space-between; align-items:flex-end; gap:1rem; margin: 2.2rem 0 .8rem; }} .zc-section-title {{ color:var(--zc-text); font-size:.97rem; font-weight:600; letter-spacing:-.015em; margin:0; }} .zc-section-subtitle {{ color:var(--zc-subtle); font-size:.74rem; margin:.25rem 0 0; }}
        .zc-panel {{ background:var(--zc-surface); border:1px solid var(--zc-border-soft); border-radius:14px; padding:1.15rem 1.2rem; }} .zc-panel-elevated {{ background:var(--zc-surface-elevated); border:1px solid var(--zc-border); border-radius:14px; padding:1.25rem; }}
        .zc-panel-head {{ display:flex; justify-content:space-between; align-items:flex-start; gap:1rem; margin-bottom:1rem; }} .zc-panel-title {{ color:var(--zc-text); font-size:.9rem; font-weight:600; }} .zc-panel-meta {{ color:var(--zc-subtle); font-size:.72rem; line-height:1.45; margin-top:.24rem; }}
        .zc-metric {{ min-height:112px; background:var(--zc-surface); border:1px solid var(--zc-border-soft); border-radius:12px; padding:1rem 1.05rem; }} .zc-metric-accent {{ border-top:2px solid var(--zc-accent); }} .zc-metric-label {{ color:var(--zc-muted); font-size:.7rem; font-weight:500; }} .zc-metric-value {{ color:var(--zc-text); font-size:1.5rem; font-weight:700; letter-spacing:-.04em; margin-top:.5rem; }} .zc-metric-detail {{ color:var(--zc-subtle); font-size:.69rem; line-height:1.35; margin-top:.3rem; }}
        .zc-status {{ display:inline-flex; align-items:center; gap:.42rem; padding:.33rem .58rem; border:1px solid var(--zc-border); border-radius:999px; color:var(--zc-muted); font-size:.7rem; font-weight:500; }} .zc-dot {{ width:.42rem; height:.42rem; border-radius:50%; background:var(--zc-accent); box-shadow:0 0 0 3px rgba(102,199,242,.09); }} .zc-dot.success {{ background:var(--zc-success); box-shadow:0 0 0 3px rgba(99,211,155,.09); }} .zc-dot.warning {{ background:var(--zc-warning); box-shadow:0 0 0 3px rgba(231,182,106,.09); }} .zc-dot.danger {{ background:var(--zc-danger); box-shadow:0 0 0 3px rgba(240,128,140,.09); }}
        .zc-empty {{ display:flex; align-items:flex-start; gap:.8rem; background:rgba(102,199,242,.035); border:1px dashed rgba(155,174,194,.26); border-radius:12px; padding:1rem 1.05rem; }} .zc-empty-mark {{ width:1.8rem; height:1.8rem; flex:0 0 auto; display:grid; place-items:center; border:1px solid rgba(102,199,242,.3); border-radius:8px; color:var(--zc-accent); font-size:.85rem; }} .zc-empty-title {{ color:var(--zc-text); font-size:.8rem; font-weight:600; }} .zc-empty-copy {{ color:var(--zc-muted); font-size:.75rem; line-height:1.5; margin-top:.18rem; }}
        .zc-row {{ display:flex; justify-content:space-between; align-items:center; gap:1rem; padding:.75rem 0; border-bottom:1px solid var(--zc-border-soft); }} .zc-row:last-child {{ border-bottom:0; }} .zc-row-title {{ color:var(--zc-text); font-size:.8rem; font-weight:600; }} .zc-row-meta {{ color:var(--zc-subtle); font-size:.71rem; line-height:1.4; margin-top:.18rem; }} .zc-row-value {{ color:var(--zc-muted); font-size:.74rem; text-align:right; }} .zc-mono {{ font-family:"SFMono-Regular", Consolas, monospace; font-size:.69rem; letter-spacing:.01em; }} .zc-copy {{ color:var(--zc-muted); font-size:.78rem; line-height:1.5; }} .zc-muted {{ color:var(--zc-subtle); }} .zc-link {{ color:var(--zc-accent); }}
        div[data-testid="stMetric"] {{ background:var(--zc-surface); border:1px solid var(--zc-border-soft); padding:.95rem 1rem; border-radius:12px; }} div[data-testid="stMetricLabel"] {{ color:var(--zc-muted); }} div[data-testid="stMetricValue"] {{ color:var(--zc-text); }}
        div[data-testid="stButton"] button, div[data-testid="stFormSubmitButton"] button {{ min-height:2.45rem; border-radius:8px; border:1px solid var(--zc-border); background:var(--zc-surface); color:var(--zc-text); font-size:.76rem; font-weight:600; transition:border-color .18s ease, background .18s ease, transform .18s ease; }} div[data-testid="stButton"] button:hover, div[data-testid="stFormSubmitButton"] button:hover {{ border-color:rgba(102,199,242,.55); transform:translateY(-1px); }} button[kind="primary"], [data-testid="stBaseButton-primary"] {{ background:var(--zc-accent-strong) !important; border-color:var(--zc-accent-strong) !important; color:#06131C !important; }} button[kind="secondary"], [data-testid="stBaseButton-secondary"] {{ background:var(--zc-surface) !important; border-color:var(--zc-border) !important; color:var(--zc-text) !important; }}
        div[data-baseweb="input"], div[data-baseweb="textarea"], div[data-baseweb="select"] {{ background:var(--zc-surface); border-radius:8px; }} div[data-baseweb="input"] input, div[data-baseweb="textarea"] textarea {{ color:var(--zc-text); }} label {{ color:var(--zc-muted) !important; font-size:.75rem !important; }} .stAlert {{ border-radius:9px; }} hr {{ border-color:var(--zc-border-soft); }} [data-testid="stDataFrame"] {{ border:1px solid var(--zc-border-soft); border-radius:12px; overflow:hidden; }}
        @media (max-width:1100px) {{ .block-container {{ padding:2.4rem 1.5rem 3.5rem; }} .zc-heading {{ font-size:2rem; }} .zc-page-header {{ margin-bottom:1.5rem; }} }} @media (max-width:700px) {{ .block-container {{ padding:1.8rem 1rem 3rem; }} .zc-page-header {{ display:block; }} .zc-heading {{ font-size:1.75rem; }} .zc-panel, .zc-panel-elevated {{ padding:.95rem; }} }} @media (prefers-reduced-motion:reduce) {{ *, *::before, *::after {{ animation-duration:.01ms !important; transition-duration:.01ms !important; scroll-behavior:auto !important; }} }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def brand() -> None:
    st.markdown(
        '<div class="zc-brand"><div class="zc-mark">ZC</div><div><div class="zc-title">ZeroConnect</div><div class="zc-subtitle">Private peer collaboration</div></div></div><div class="zc-sidebar-label">Workspace</div>',
        unsafe_allow_html=True,
    )
