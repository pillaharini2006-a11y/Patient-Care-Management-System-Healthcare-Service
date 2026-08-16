"""Reusable card components (docs/FRONTEND_DESIGN.md §5.1).

Kept minimal for now — the stat card was the only variant a real module
needed until Module 11. Medical record card and notification card are
added when their owning modules (Medical Records, Notifications) actually
need them, rather than stubbed out ahead of time.
"""

from __future__ import annotations

import streamlit as st

# Icon+label per docs/FRONTEND_DESIGN.md's "status is never color-alone"
# rule — every appointment status pairs a glyph with its text everywhere
# it's rendered (patient/doctor/admin pages all import this instead of
# each inventing their own mapping).
_APPOINTMENT_STATUS_LABELS: dict[str, str] = {
    "scheduled": "🕒 Scheduled",
    "confirmed": "✅ Confirmed",
    "checked_in": "📍 Checked In",
    "completed": "✔️ Completed",
    "cancelled": "❌ Cancelled",
    "no_show": "⚠️ No Show",
    "rescheduled": "🔁 Rescheduled",
}

# Shared status-filter dropdown options (label -> backend enum value, or
# None for "no filter") — one source of truth so patient/doctor/admin
# appointment pages can't drift from `app/models/enums.py`'s
# `AppointmentStatus` values.
APPOINTMENT_STATUS_FILTER_OPTIONS: dict[str, str | None] = {
    "All": None,
    "Scheduled": "scheduled",
    "Confirmed": "confirmed",
    "Checked In": "checked_in",
    "Completed": "completed",
    "Cancelled": "cancelled",
    "No Show": "no_show",
    "Rescheduled": "rescheduled",
}


def appointment_status_label(status: str) -> str:
    """Map a backend `appointment_status` value to its icon+label badge text."""
    return _APPOINTMENT_STATUS_LABELS.get(status, status.replace("_", " ").title())


def stat_card(label: str, value: str, *, help_text: str | None = None) -> None:
    """A single KPI tile — the shared shell every dashboard's top row uses.

    Args:
        label: The metric's name (e.g. "Total Patients").
        value: The metric's display value, already formatted as a string.
        help_text: Optional tooltip shown next to the value.
    """
    with st.container(border=True):
        st.metric(label, value, help=help_text)
