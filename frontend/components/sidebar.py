"""Sidebar identity header, notification badge, and logout (docs/FRONTEND_DESIGN.md §3).

The theme toggle (§4) is still deferred — no module needs it yet. The
notification bell arrives here in Module 17: a plain unread-count caption
rather than a dropdown (Streamlit has no native dropdown-on-hover
primitive); clicking through to the full list is the dedicated
"Notifications" nav page (`pages/common.py`) every role gets.
"""

from __future__ import annotations

import streamlit as st

from utils.api import get, try_request

_SESSION_KEYS = (
    "access_token",
    "refresh_token",
    "role",
    "full_name",
    "username",
    "user_id",
    # Chat state must be cleared on logout too — without this, a second
    # user logging in on the same browser tab (no hard refresh) would see
    # the previous user's conversation messages still in session_state,
    # since `ask_assistant()` only re-initializes chat state when
    # `chat_loaded` is absent.
    "chat_loaded",
    "chat_messages",
)


def _initials(full_name: str) -> str:
    parts = [p for p in full_name.split() if p]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][0].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def render_account_panel() -> None:
    """Render the sidebar identity header and log-out control."""
    full_name = st.session_state.get("full_name", "")
    role = st.session_state.get("role", "")

    with st.sidebar:
        st.markdown(
            "<div style='text-align: center; padding-bottom: 0.75rem; margin-bottom: 0.75rem; border-bottom: 1px solid rgba(255,255,255,0.08);'>"
            "<h3 style='margin:0; font-size: 1.25rem; color: #38bdf8;'>🏥 SmartCare</h3>"
            "</div>",
            unsafe_allow_html=True,
        )
        avatar_col, label_col = st.columns([1, 3])
        with avatar_col:
            st.markdown(
                "<div style='width:42px;height:42px;border-radius:50%;background:linear-gradient(135deg, #3b82f6 0%, #1d4ed8 100%);"
                "color:#ffffff;display:flex;align-items:center;justify-content:center;"
                f"font-weight:700;box-shadow: 0 0 12px rgba(59, 130, 246, 0.4);'>{_initials(full_name)}</div>",
                unsafe_allow_html=True,
            )
        with label_col:
            st.markdown(f"**{full_name}**")
            st.markdown(
                f"<span class='status-badge'>{role.capitalize()}</span>",
                unsafe_allow_html=True,
            )

        result, error = try_request(get, "/notifications/unread-count")
        if not error and result["unread_count"] > 0:
            st.caption(f"🔔 {result['unread_count']} unread notification(s)")

        st.markdown("<div style='margin-top: 0.75rem;'></div>", unsafe_allow_html=True)
        if st.button("Log out", use_container_width=True):
            for key in _SESSION_KEYS:
                st.session_state.pop(key, None)
            st.rerun()
        st.divider()
