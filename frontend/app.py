"""Application shell (docs/FRONTEND_DESIGN.md §2).

`build_pages_for_role` is the single source of truth for each role's
navigation. Per the module-by-module frontend workflow (backend and
frontend now ship together, module by module, rather than a deferred
"Module 21" integration phase): each role's dict only lists pages backed
by an already-built module. New groups/pages are appended here — never
stubbed in early — as each owning backend module lands.
"""

import streamlit as st

from components.sidebar import render_account_panel
from login import render_login
from pages import admin, common, doctor, patient
from utils.theme import apply_theme

st.set_page_config(page_title="SmartCare", page_icon="🏥", layout="wide")

_NOTIFICATIONS_PAGE = st.Page(common.notifications, title="Notifications", icon="🔔")
_ASSISTANT_PAGE = st.Page(common.ask_assistant, title="Ask the Assistant", icon="💬")
_FILES_PAGE = st.Page(common.my_files, title="My Files", icon="📎")
_OCR_PAGE = st.Page(common.medical_ocr, title="Medical OCR Scanner", icon="📄")


def build_pages_for_role(role: str) -> dict[str, list[st.Page]]:
    """Grouped navigation per role — each dict key becomes a labeled sidebar section."""
    if role == "admin":
        return {
            "Overview": [st.Page(admin.dashboard, title="Dashboard", icon="📊")],
            "People": [
                st.Page(admin.manage_doctors, title="Manage Doctors", icon="🩺"),
                st.Page(admin.manage_patients, title="Manage Patients", icon="🧑‍⚕️"),
            ],
            "Operations": [
                st.Page(admin.manage_appointments, title="Appointment Management", icon="📅"),
                st.Page(admin.appointment_calendar, title="Appointment Calendar", icon="🗓️"),
                st.Page(admin.manage_medical_shop, title="Medical Shop", icon="💊"),
            ],
            "Insights": [st.Page(admin.analytics, title="Analytics", icon="📈")],
            "Alerts": [_NOTIFICATIONS_PAGE],
            "Assistant": [_ASSISTANT_PAGE],
            "Tools": [_OCR_PAGE, _FILES_PAGE],
        }
    if role == "doctor":
        return {
            "Today": [st.Page(doctor.dashboard, title="Dashboard", icon="📊")],
            "Schedule": [
                st.Page(doctor.todays_appointments, title="Today's Appointments", icon="📅"),
                st.Page(doctor.upcoming_appointments, title="Upcoming Appointments", icon="🗓️"),
                st.Page(doctor.appointment_calendar, title="Appointment Calendar", icon="📅"),
            ],
            "Patients": [
                st.Page(doctor.my_patients, title="My Patients", icon="🧑‍⚕️"),
                st.Page(doctor.prescriptions, title="Prescriptions", icon="💊"),
                st.Page(doctor.clinical_data, title="Clinical Data", icon="🩺"),
                st.Page(doctor.medical_shop, title="Medical Shop", icon="🏪"),
            ],
            "Account": [st.Page(doctor.my_profile, title="My Profile", icon="🙍")],
            "Alerts": [_NOTIFICATIONS_PAGE],
            "Assistant": [_ASSISTANT_PAGE],
            "Tools": [_OCR_PAGE, _FILES_PAGE],
        }
    if role == "patient":
        return {
            "Home": [st.Page(patient.dashboard, title="Dashboard", icon="📊")],
            "Care": [
                st.Page(patient.find_doctor, title="Find a Doctor", icon="🔎"),
                st.Page(patient.book_appointment, title="Book Appointment", icon="📅"),
                st.Page(patient.my_appointments, title="My Appointments", icon="📋"),
                st.Page(patient.appointment_calendar, title="Appointment Calendar", icon="🗓️"),
                st.Page(patient.medical_shop, title="Medical Shop", icon="🏪"),
            ],
            "My Health": [
                st.Page(patient.my_records, title="My Records", icon="📁"),
                st.Page(patient.my_prescriptions, title="My Prescriptions", icon="💊"),
                st.Page(patient.health_trends, title="Health Trends", icon="📈"),
                st.Page(patient.my_reports, title="Reports & Surgeries", icon="🗂️"),
            ],
            "Account": [st.Page(patient.my_profile, title="My Profile", icon="🙍")],
            "Alerts": [_NOTIFICATIONS_PAGE],
            "Assistant": [_ASSISTANT_PAGE],
            "Tools": [_OCR_PAGE, _FILES_PAGE],
        }
    return {}


def main() -> None:
    apply_theme()
    if not st.session_state.get("access_token"):
        render_login()
        return

    render_account_panel()
    pages = build_pages_for_role(st.session_state.get("role"))
    if not pages:
        st.error("Unknown role on this account. Please log out and contact an administrator.")
        return

    navigation = st.navigation(pages)
    navigation.run()


if __name__ == "__main__":
    main()
