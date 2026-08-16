"""HTTP client for the SmartCare backend (docs/FRONTEND_DESIGN.md).

Every call goes through `_request`, which attaches the bearer token,
parses the backend's shared error envelope (`{"error": {"code",
"message", "request_id"}}` — see `backend/app/core/exceptions.py`; this
backend never sends FastAPI's raw default `{"detail": ...}` shape, so
error parsing must match), and — on a 401 with a stored refresh token —
attempts exactly one silent refresh-and-retry before giving up, so a
Streamlit session survives an expired access token without forcing a
full re-login every `ACCESS_TOKEN_EXPIRE_MINUTES`.
"""

from __future__ import annotations

import os

import requests
import streamlit as st

BASE_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
API_PREFIX = "/api/v1"


def extract_error_message(payload: dict) -> str:
    """Pull a human-readable message out of the backend's error envelope or detail field.

    Pure function — no Streamlit/network dependency — so it's directly
    unit-testable (see `frontend/tests/test_api_helpers.py`).

    Args:
        payload: The parsed JSON body of an error response.

    Returns:
        The error message, or a generic fallback if the shape is unexpected.
    """
    if not isinstance(payload, dict):
        return str(payload)
    error = payload.get("error")
    if isinstance(error, dict) and "message" in error:
        return str(error["message"])
    if "detail" in payload:
        detail = payload["detail"]
        if isinstance(detail, str):
            return detail
        if isinstance(detail, list) and len(detail) > 0:
            first = detail[0]
            if isinstance(first, dict) and "msg" in first:
                return str(first["msg"])
            return str(detail)
        return str(detail)
    if "message" in payload:
        return str(payload["message"])
    return "An unexpected error occurred."


def _url(path: str) -> str:
    return f"{BASE_URL}{API_PREFIX}{path}"


def _auth_headers() -> dict:
    token = st.session_state.get("access_token")
    return {"Authorization": f"Bearer {token}"} if token else {}


def _refresh_access_token() -> bool:
    """Exchange the stored refresh token for a new access/refresh pair.

    Returns:
        True if a new access token was obtained and stored in session state.
    """
    refresh_token = st.session_state.get("refresh_token")
    if not refresh_token:
        return False
    response = requests.post(_url("/auth/refresh"), json={"refresh_token": refresh_token}, timeout=10)
    if response.status_code != 200:
        return False
    body = response.json()
    st.session_state["access_token"] = body["access_token"]
    st.session_state["refresh_token"] = body["refresh_token"]
    return True


def _request(
    method: str,
    path: str,
    *,
    json: dict | None = None,
    params: dict | None = None,
    files: dict | None = None,
    data: dict | None = None,
    _retried: bool = False,
):
    response = requests.request(
        method, _url(path), headers=_auth_headers(), json=json, params=params, files=files, data=data, timeout=30
    )
    if response.status_code == 401 and not _retried and st.session_state.get("refresh_token"):
        if _refresh_access_token():
            return _request(method, path, json=json, params=params, files=files, data=data, _retried=True)
    response.raise_for_status()
    return response.json()


def get(path: str, params: dict | None = None):
    return _request("GET", path, params=params)


def post(path: str, json: dict | None = None, data: dict | None = None, files: dict | None = None):
    return _request("POST", path, json=json, data=data, files=files)


def patch(path: str, json: dict | None = None):
    return _request("PATCH", path, json=json)


def put(path: str, json: dict | None = None, data: dict | None = None, files: dict | None = None):
    return _request("PUT", path, json=json, data=data, files=files)


def delete_req(path: str, params: dict | None = None):
    response = requests.request("DELETE", _url(path), headers=_auth_headers(), params=params, timeout=30)
    response.raise_for_status()
    if response.status_code == 204 or not response.content:
        return {"status": "success"}
    return response.json()


def download_bytes(path: str) -> bytes:
    """Authenticated binary GET — for file downloads, where `_request`'s
    `response.json()` return would fail (the body isn't JSON)."""
    response = requests.get(_url(path), headers=_auth_headers(), timeout=30)
    response.raise_for_status()
    return response.content


def login(username: str, password: str, *, remember_me: bool = False) -> dict:
    """Authenticate and return the raw token pair (access/refresh/expires_in).

    Unauthenticated call — does not go through `_request`'s bearer-header
    or 401-retry logic, since there's no session yet to attach or refresh.

    Args:
        username: Login username.
        password: Login password.
        remember_me: Requests a longer-lived refresh token.

    Returns:
        The backend's `TokenResponse` body.
    """
    response = requests.post(
        _url("/auth/login"),
        json={"username": username, "password": password, "remember_me": remember_me},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def get_current_user_profile(access_token: str) -> dict:
    """Fetch `/auth/me` using an explicit token.

    Used immediately after login, before `access_token` exists in session
    state for `_auth_headers()` to pick up automatically.

    Args:
        access_token: The just-issued access token.

    Returns:
        The backend's `UserPublic` body.
    """
    response = requests.get(_url("/auth/me"), headers={"Authorization": f"Bearer {access_token}"}, timeout=10)
    response.raise_for_status()
    return response.json()


def register_patient(payload: dict) -> dict:
    response = requests.post(_url("/auth/register"), json=payload, timeout=10)
    response.raise_for_status()
    return response.json()


def try_request(func, *args, **kwargs):
    """Run an API call and surface a friendly error message instead of raising."""
    try:
        return func(*args, **kwargs), None
    except requests.exceptions.HTTPError as exc:
        if exc.response is not None:
            try:
                return None, extract_error_message(exc.response.json())
            except ValueError:
                return None, str(exc)
        return None, str(exc)
    except requests.exceptions.RequestException as exc:
        return None, f"Could not reach the backend: {exc}"


def ocr_scan_image(file_bytes: bytes, filename: str = "document.jpg") -> dict:
    files = {"file": (filename, file_bytes, "image/jpeg")}
    return post("/ocr/scan", files=files)


def ocr_parse_prescription(file_bytes: bytes, filename: str = "prescription.jpg") -> dict:
    files = {"file": (filename, file_bytes, "image/jpeg")}
    return post("/ocr/parse-prescription", files=files)


def ocr_parse_lab_report(file_bytes: bytes, filename: str = "lab_report.jpg") -> dict:
    files = {"file": (filename, file_bytes, "image/jpeg")}
    return post("/ocr/parse-lab-report", files=files)


def ocr_get_status() -> dict:
    return get("/ocr/status")
