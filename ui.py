from __future__ import annotations

import streamlit as st


_BASE_CSS = """
<style>
  /* Layout */
  .block-container { padding-top: 1.25rem; padding-bottom: 1.5rem; max-width: 1200px; }
  [data-testid="stSidebarContent"] { padding-top: 1.0rem; }

  /* Typography */
  h1, h2, h3 { letter-spacing: -0.01em; }
  .muted { color: rgba(15, 23, 42, 0.72); }

  /* Chat tweaks */
  [data-testid="stChatMessage"] { border-radius: 14px; }

  /* Buttons */
  .stButton > button { border-radius: 10px; }
  .stDownloadButton > button { border-radius: 10px; }

  /* Inputs */
  input, textarea { border-radius: 10px !important; }

  /* Reduce visual noise */
  [data-testid="stToolbar"] { visibility: hidden; height: 0px; }
</style>
"""


def apply_app_shell(*, title: str, icon: str, caption: str | None = None) -> None:
    st.set_page_config(page_title=title, page_icon=icon, layout="wide")
    st.markdown(_BASE_CSS, unsafe_allow_html=True)
    st.title(f"{icon} {title}")
    if caption:
        st.caption(caption)


def sidebar_brand(*, name: str, description: str | None = None) -> None:
    st.sidebar.markdown(f"### {name}")
    if description:
        st.sidebar.caption(description)

