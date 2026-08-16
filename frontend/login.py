"""Login and patient self-registration (docs/FRONTEND_DESIGN.md).

Field shapes here must match `backend/app/schemas/auth.py`'s
`LoginRequest`/`PatientRegisterRequest` exactly — enum values in
particular (`gender`, `blood_group`) are the backend's lowercase/symbol
values, not the human-readable labels shown in the widgets.
"""

from __future__ import annotations

from datetime import date

import streamlit as st

from utils.api import get_current_user_profile, login, register_patient, try_request
from utils.theme import apply_theme

GENDER_OPTIONS = {
    "Male": "male",
    "Female": "female",
    "Other": "other",
    "Prefer not to say": "prefer_not_to_say",
}
BLOOD_GROUP_OPTIONS = ["unknown", "A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]

_SESSION_KEYS = ("access_token", "refresh_token", "role", "full_name", "username", "user_id")


def _complete_login(username: str, password: str, *, remember_me: bool) -> str | None:
    """Log in, fetch the profile, and populate session state.

    Args:
        username: Submitted username.
        password: Submitted password.
        remember_me: Whether to request a longer-lived refresh token.

    Returns:
        An error message, or None on success.
    """
    tokens, error = try_request(login, username, password, remember_me=remember_me)
    if error:
        return error

    profile, error = try_request(get_current_user_profile, tokens["access_token"])
    if error:
        return error

    st.session_state["access_token"] = tokens["access_token"]
    st.session_state["refresh_token"] = tokens["refresh_token"]
    st.session_state["role"] = profile["role"]
    st.session_state["full_name"] = profile["full_name"]
    st.session_state["username"] = profile["username"]
    st.session_state["user_id"] = profile["id"]
    return None


def render_login() -> None:
    apply_theme()
    st.markdown("<h1 style='text-align: center; margin-bottom: 2px;'>🏥 SmartCare</h1>", unsafe_allow_html=True)
    st.markdown(
        "<p style='text-align: center; color: #94a3b8; margin-bottom: 1.75rem; font-weight: 500; font-size: 1.05rem;'>"
        "Healthcare Management & Patient Information System</p>",
        unsafe_allow_html=True,
    )
    
    col_left, col_center, col_right = st.columns([1, 2, 1])
    with col_center:
        login_tab, signup_tab = st.tabs(["Log in", "Register as Patient"])

        with login_tab:
            with st.form("login_form"):
                username = st.text_input("Username")
                password = st.text_input("Password", type="password")
                remember_me = st.checkbox("Remember me")
                submitted = st.form_submit_button("Log in", use_container_width=True)

            if submitted:
                error = _complete_login(username, password, remember_me=remember_me)
                if error:
                    st.error(error)
                else:
                    st.rerun()

        with signup_tab:
            with st.form("signup_form"):
                full_name = st.text_input("Full name")
                username_s = st.text_input("Choose a username")
                email = st.text_input("Email")
                password_s = st.text_input("Choose a password", type="password")
                col1, col2 = st.columns(2)
                with col1:
                    date_of_birth = st.date_input(
                        "Date of birth", min_value=date(1900, 1, 1), max_value=date.today(), value=None
                    )
                    phone = st.text_input("Phone (optional)")
                with col2:
                    gender_label = st.selectbox("Gender", list(GENDER_OPTIONS.keys()))
                    blood_group = st.selectbox("Blood group", BLOOD_GROUP_OPTIONS)
                address = st.text_area("Address (optional)")
                signup_submitted = st.form_submit_button("Create account", use_container_width=True)

            if signup_submitted:
                if date_of_birth is None:
                    st.error("Date of birth is required.")
                else:
                    payload = {
                        "full_name": full_name,
                        "username": username_s,
                        "email": email,
                        "password": password_s,
                        "date_of_birth": date_of_birth.isoformat(),
                        "gender": GENDER_OPTIONS[gender_label],
                        "phone": phone or None,
                        "address": address or None,
                        "blood_group": blood_group,
                    }
                    _, error = try_request(register_patient, payload)
                    if error:
                        st.error(error)
                    else:
                        st.success("Account created! You can now log in from the 'Log in' tab.")
