"""Patient-role pages: Dashboard, My Profile, Find a Doctor, Book Appointment,
My Appointments, and My Records.

`ask_assistant` (the old prototype's page) remains removed — the AI
Assistant module (18) hasn't shipped yet. `find_doctor` reads Module 9's
real doctor directory. `book_appointment`/`my_appointments` (Module 11)
and `my_records` (Module 12) all read/write real endpoints —
`patient_id` is always server-derived from the caller's own profile,
never sent by this page.
"""

from __future__ import annotations

from datetime import date, datetime

import streamlit as st

from components.cards import APPOINTMENT_STATUS_FILTER_OPTIONS, appointment_status_label, stat_card
from components.calendar import render_appointment_calendar
from login import BLOOD_GROUP_OPTIONS, GENDER_OPTIONS
from utils.api import BASE_URL, download_bytes, get, patch, post, try_request

_GENDER_LABELS_BY_VALUE = {value: label for label, value in GENDER_OPTIONS.items()}
_CANCELLABLE_STATUSES = ("scheduled", "confirmed", "rescheduled")


def dashboard() -> None:
    st.header("Patient Dashboard")
    summary, error = try_request(get, "/dashboard/summary")
    if error:
        st.error(error)
        return

    col1, col2, col3 = st.columns(3)
    with col1:
        stat_card("Blood Group", summary["blood_group"])
    with col2:
        stat_card("Emergency Contact", "On file" if summary["has_emergency_contact"] else "Not set")
    with col3:
        upcoming = summary["next_appointment"]
        if upcoming:
            when = datetime.fromisoformat(upcoming["scheduled_at"]).strftime("%b %d, %H:%M")
            stat_card("Next Appointment", f"Dr. {upcoming['doctor_name']} · {when}")
        else:
            stat_card("Next Appointment", "None scheduled")

    st.divider()
    col4, col5 = st.columns(2)
    with col4:
        st.subheader("Recent Prescriptions")
        if not summary["recent_prescriptions"]:
            st.info("None yet.")
        for rx in summary["recent_prescriptions"]:
            with st.container(border=True):
                st.write(f"**{rx['prescribed_date']}** — Dr. {rx['doctor_name']}")
                for item in rx["items"]:
                    st.caption(f"{item['medicine_name']} — {item['dosage']}, {item['frequency']}")
    with col5:
        st.subheader("Recent Health Metrics")
        if not summary["recent_health_metrics"]:
            st.info("None yet.")
        for metric in summary["recent_health_metrics"]:
            with st.container(border=True):
                st.write(f"**{metric['metric_type']}**: {metric['value']} {metric['unit']}")
                st.caption(metric["recorded_at"][:16].replace("T", " "))


def my_profile() -> None:
    st.header("My Profile")
    profile, error = try_request(get, "/patients/me")
    if error:
        st.error(error)
        return

    st.markdown(
        f"<div style='background: rgba(30, 41, 59, 0.6); padding: 1rem; border-radius: 12px; margin-bottom: 1.25rem; border: 1px solid rgba(255, 255, 255, 0.08);'>"
        f"<strong>{profile['full_name']}</strong> &nbsp;·&nbsp; <span style='color:#38bdf8;'>{profile['email']}</span> &nbsp;·&nbsp; <span style='color: #94a3b8;'>DOB: {profile['date_of_birth']}</span>"
        "</div>",
        unsafe_allow_html=True,
    )

    with st.form("patient_profile_form"):
        gender_label = st.selectbox(
            "Gender",
            list(GENDER_OPTIONS.keys()),
            index=list(GENDER_OPTIONS.keys()).index(_GENDER_LABELS_BY_VALUE[profile["gender"]]),
        )
        blood_group = st.selectbox("Blood group", BLOOD_GROUP_OPTIONS, index=BLOOD_GROUP_OPTIONS.index(profile["blood_group"]))
        phone = st.text_input("Phone", value=profile["phone"] or "")
        address = st.text_area("Address", value=profile["address"] or "")
        emergency_contact_name = st.text_input("Emergency contact name", value=profile["emergency_contact_name"] or "")
        emergency_contact_phone = st.text_input(
            "Emergency contact phone", value=profile["emergency_contact_phone"] or ""
        )
        submitted = st.form_submit_button("Save changes")

    if submitted:
        payload = {
            "gender": GENDER_OPTIONS[gender_label],
            "blood_group": blood_group,
            "phone": phone or None,
            "address": address or None,
            "emergency_contact_name": emergency_contact_name or None,
            "emergency_contact_phone": emergency_contact_phone or None,
        }
        _, error = try_request(patch, "/patients/me", payload)
        if error:
            st.error(error)
        else:
            st.success("Profile updated.")
            st.rerun()


def find_doctor() -> None:
    st.header("Find a Doctor")
    search = st.text_input("Search by name or specialization")
    page, error = try_request(get, "/doctors", {"search": search or None, "limit": 50})
    if error:
        st.error(error)
        return

    if not page["items"]:
        st.info("No doctors match your search." if search else "No doctors available yet.")
        return

    for doc in page["items"]:
        with st.container(border=True):
            st.write(f"**Dr. {doc['full_name']}** — {doc['specialization']}")
            if doc.get("years_of_experience") is not None:
                st.caption(f"{doc['years_of_experience']} years of experience")
            if doc.get("consultation_fee") is not None:
                st.caption(f"Consultation fee: ${doc['consultation_fee']:,.2f}")
            if doc.get("bio"):
                st.write(doc["bio"])

    st.caption("Use 'Book Appointment' to schedule a visit with one of these doctors.")


def book_appointment() -> None:
    st.header("Book an Appointment")

    search = st.text_input("Search doctors by name or specialization", key="book_appt_search")
    page, error = try_request(get, "/doctors", {"search": search or None, "limit": 50})
    if error:
        st.error(error)
        return

    doctors = page["items"]
    if not doctors:
        st.info("No doctors match your search." if search else "No doctors available yet.")
        return

    doctor_labels = [f"Dr. {d['full_name']} — {d['specialization']}" for d in doctors]
    selected_label = st.selectbox("Doctor", doctor_labels)
    selected_doctor = doctors[doctor_labels.index(selected_label)]

    with st.form("book_appointment_form"):
        col1, col2 = st.columns(2)
        with col1:
            appt_date = st.date_input("Date", min_value=date.today())
        with col2:
            appt_time = st.time_input("Time")
        duration_minutes = st.selectbox("Duration (minutes)", [15, 30, 45, 60, 90], index=1)
        reason = st.text_area("Reason for visit (optional)")
        submitted = st.form_submit_button("Book appointment")

    if submitted:
        scheduled_at = datetime.combine(appt_date, appt_time)
        payload = {
            "doctor_id": selected_doctor["id"],
            "scheduled_at": scheduled_at.isoformat(),
            "duration_minutes": int(duration_minutes),
            "reason": reason or None,
        }
        _, error = try_request(post, "/appointments", payload)
        if error:
            st.error(error)
        else:
            st.success(f"Appointment booked with Dr. {selected_doctor['full_name']} on {scheduled_at:%b %d, %Y at %H:%M}.")
            st.rerun()


def my_appointments() -> None:
    st.header("My Appointments")

    status_label = st.selectbox("Status", list(APPOINTMENT_STATUS_FILTER_OPTIONS.keys()))
    params: dict[str, object] = {"limit": 100}
    status_value = APPOINTMENT_STATUS_FILTER_OPTIONS[status_label]
    if status_value:
        params["appointment_status"] = status_value

    page, error = try_request(get, "/appointments/mine", params)
    if error:
        st.error(error)
        return

    appointments = page["items"]
    if not appointments:
        st.info("No appointments found.")
        return

    for appt in appointments:
        when = datetime.fromisoformat(appt["scheduled_at"]).strftime("%b %d, %Y at %H:%M")
        with st.container(border=True):
            st.write(f"**Dr. {appt['doctor_name']}** — {appt['specialization']}")
            st.caption(f"{when} · {appointment_status_label(appt['status'])} · {appt['duration_minutes']} min")
            if appt.get("reason"):
                st.write(appt["reason"])
            if appt.get("cancellation_reason"):
                st.caption(f"Cancellation reason: {appt['cancellation_reason']}")

            if appt["status"] in _CANCELLABLE_STATUSES:
                with st.form(f"cancel_form_{appt['id']}"):
                    cancel_reason = st.text_input("Cancellation reason (optional)", key=f"cancel_reason_{appt['id']}")
                    cancel_submitted = st.form_submit_button("Cancel appointment")
                if cancel_submitted:
                    _, cancel_error = try_request(
                        post, f"/appointments/{appt['id']}/cancel", {"cancellation_reason": cancel_reason or None}
                    )
                    if cancel_error:
                        st.error(cancel_error)
                    else:
                        st.success("Appointment cancelled.")
                        st.rerun()


def appointment_calendar() -> None:
    st.header("Appointment Calendar")
    st.caption("View your appointments in a monthly calendar with highlighted dates.")

    page, error = try_request(get, "/appointments/mine", {"limit": 200})
    if error:
        st.error(error)
        return

    appointments = page["items"] if page else []
    render_appointment_calendar(appointments, role="patient", key_prefix="patient_cal")


def my_records() -> None:
    st.header("My Medical Records")
    page, error = try_request(get, "/medical-records/mine", {"limit": 50})
    if error:
        st.error(error)
        return
    if not page["items"]:
        st.info("No medical records yet.")
        return

    for record in page["items"]:
        visit = datetime.fromisoformat(record["visit_date"]).strftime("%b %d, %Y")
        with st.container(border=True):
            st.write(f"**{visit}** — Dr. {record['doctor_name']}")
            if record.get("chief_complaint"):
                st.write(f"Reason: {record['chief_complaint']}")
            if record["diagnoses"]:
                st.write("Diagnoses: " + ", ".join(d["diagnosis_name"] for d in record["diagnoses"]))


import textwrap

def _render_patient_rx_card(rx: dict) -> None:
    """Render official digital prescription card visual for patient."""
    rx_date = rx.get("prescribed_date", "N/A")
    rx_id_short = str(rx.get("id", ""))[:8].upper()
    doc_name = rx.get("doctor_name", "Doctor")
    pat_name = rx.get("patient_name", "Patient")

    items_html = ""
    for idx, item in enumerate(rx.get("items", []), 1):
        timing_badge = f"<span style='background: #e3f2fd; color: #0d47a1; padding: 3px 8px; border-radius: 4px; font-weight: 600; font-size: 12px;'>{item.get('timing') or 'As advised'}</span>"
        dur = f"{item.get('duration_days')} days" if item.get("duration_days") else "-"
        instr = f"<br><small style='color: #666666;'>Note: {item.get('instructions')}</small>" if item.get("instructions") else ""
        items_html += f"""<tr style="border-bottom: 1px solid #e0e0e0; color: #212529;"><td style="padding: 10px; font-weight: 500; color: #212529;">{idx}</td><td style="padding: 10px; color: #212529;"><strong style="color: #212529;">{item.get('medicine_name')}</strong>{instr}</td><td style="padding: 10px; color: #212529;">{item.get('dosage')}</td><td style="padding: 10px; color: #212529;">{item.get('frequency')}</td><td style="padding: 10px;">{timing_badge}</td><td style="padding: 10px; color: #212529;">{dur}</td></tr>"""

    notes_section = f"""<div style="background: #fff9db; border-left: 4px solid #f59f00; padding: 10px 14px; border-radius: 4px; margin-top: 15px; font-size: 13px; color: #212529;"><strong style="color: #212529;">Doctor Remarks / Notes:</strong><br><span style="color: #212529;">{rx.get('notes')}</span></div>""" if rx.get("notes") else ""

    card_html = f"""<div style="font-family: 'Segoe UI', Arial, sans-serif; background: #ffffff; color: #212529; border-radius: 12px; border-top: 6px solid #1e88e5; padding: 24px; box-shadow: 0 4px 18px rgba(0,0,0,0.06); margin: 15px 0;"><div style="display: flex; justify-content: space-between; border-bottom: 2px solid #1e88e5; padding-bottom: 12px; margin-bottom: 16px;"><div><h3 style="margin: 0; color: #1e88e5; font-size: 22px;">SmartCare Medical Center</h3><p style="margin: 3px 0 0 0; color: #444444; font-size: 13px;"><strong style="color: #212529;">Dr. {doc_name}</strong> | Prescribing Physician</p></div><div style="font-size: 38px; color: #1e88e5; font-weight: bold; font-style: italic;">Rx</div></div><div style="display: flex; justify-content: space-between; background: #f8f9fa; color: #212529; padding: 12px; border-radius: 8px; margin-bottom: 16px; font-size: 13px;"><div><strong style="color: #212529;">Patient:</strong> {pat_name}<br><strong style="color: #212529;">Date:</strong> {rx_date}</div><div style="text-align: right;"><strong style="color: #212529;">Rx Ref:</strong> #{rx_id_short}<br><span style="color: #2e7d32; font-weight: bold;">🟢 Verified Digital Prescription</span></div></div><h4 style="margin: 0 0 10px 0; color: #212529;">Prescribed Medications</h4><table style="width: 100%; border-collapse: collapse; font-size: 13px; text-align: left; color: #212529;"><thead><tr style="background: #f1f3f5; color: #495057;"><th style="padding: 8px; color: #495057;">#</th><th style="padding: 8px; color: #495057;">Medicine</th><th style="padding: 8px; color: #495057;">Dosage</th><th style="padding: 8px; color: #495057;">Frequency</th><th style="padding: 8px; color: #495057;">Timing / Usage</th><th style="padding: 8px; color: #495057;">Duration</th></tr></thead><tbody>{items_html}</tbody></table>{notes_section}<div style="display: flex; justify-content: space-between; align-items: flex-end; margin-top: 25px; padding-top: 15px; border-top: 1px dashed #ccc;"><div style="font-size: 11px; color: #888888;">Verified Digital Prescription | SmartCare Patient Portal</div><div style="text-align: center; min-width: 180px;"><div style="border-bottom: 1px solid #333333; height: 30px; margin-bottom: 4px;"></div><strong style="font-size: 12px; color: #212529;">Dr. {doc_name}</strong></div></div></div>"""
    if hasattr(st, "html"):
        st.html(card_html)
    else:
        st.markdown(card_html, unsafe_allow_html=True)





def my_prescriptions() -> None:
    st.header("My Prescriptions (Read-Only)")
    st.caption("View and download your digital prescriptions issued by your doctors.")

    page, error = try_request(get, "/prescriptions/mine", {"limit": 50})
    if error:
        st.error(error)
        return
    if not page or not page.get("items"):
        st.info("No prescriptions found.")
        return

    for rx in page["items"]:
        with st.container(border=True):
            col_p1, col_p2 = st.columns([3, 1])
            with col_p1:
                st.write(f"**Prescribed Date:** {rx['prescribed_date']} — **Dr. {rx['doctor_name']}**")
                if rx.get("notes"):
                    st.caption(f"Doctor Remarks: {rx['notes']}")
            with col_p2:
                file_bytes, err = try_request(download_bytes, f"/prescriptions/{rx['id']}/download")
                if not err and file_bytes:
                    st.download_button(
                        label="📥 Download Prescription",
                        data=file_bytes,
                        file_name=f"prescription_{rx['prescribed_date']}.html",
                        mime="text/html",
                        key=f"pat_dl_{rx['id']}",
                        use_container_width=True,
                    )

            st.write("**Prescribed Medicines:**")
            for item in rx["items"]:
                timing_badge = f" | Usage: `{item['timing']}`" if item.get("timing") else ""
                dur_str = f" | Duration: {item['duration_days']} days" if item.get("duration_days") else ""
                st.markdown(f"- **{item['medicine_name']}** — {item['dosage']}, {item['frequency']}{timing_badge}{dur_str}")
                if item.get("instructions"):
                    st.caption(f"  Instructions: {item['instructions']}")

            with st.expander("🖼️ View Issued Prescription Card"):
                _render_patient_rx_card(rx)


_METRIC_TYPE_UNITS = {
    "blood_pressure_systolic": "mmHg",
    "blood_pressure_diastolic": "mmHg",
    "heart_rate": "bpm",
    "respiratory_rate": "breaths/min",
    "body_temperature": "°C",
    "spo2": "%",
    "weight": "kg",
    "height": "cm",
    "bmi": "kg/m²",
    "blood_glucose": "mg/dL",
}


def health_trends() -> None:
    st.header("Health Trends")

    with st.expander("Log a new reading", expanded=True):
        with st.form("health_metric_form"):
            metric_type = st.selectbox("Metric", list(_METRIC_TYPE_UNITS.keys()))
            value = st.number_input("Value", min_value=0.0, step=0.1)
            notes = st.text_input("Notes (optional)")
            submitted = st.form_submit_button("Save reading")
        if submitted:
            payload = {
                "metric_type": metric_type,
                "value": value,
                "unit": _METRIC_TYPE_UNITS[metric_type],
                "notes": notes or None,
            }
            _, error = try_request(post, "/health-metrics/mine", payload)
            if error:
                st.error(error)
            else:
                st.success("Reading saved.")
                st.rerun()

    filter_type = st.selectbox("Filter by metric", ["All"] + list(_METRIC_TYPE_UNITS.keys()), key="metric_filter")
    params: dict[str, object] = {"limit": 100}
    if filter_type != "All":
        params["metric_type"] = filter_type

    page, error = try_request(get, "/health-metrics/mine", params)
    if error:
        st.error(error)
        return
    if not page["items"]:
        st.info("No readings logged yet.")
        return

    rows = [
        {"Date": m["recorded_at"][:16].replace("T", " "), "Metric": m["metric_type"], "Value": m["value"], "Unit": m["unit"]}
        for m in page["items"]
    ]
    st.dataframe(rows, use_container_width=True)

    if filter_type != "All" and len(page["items"]) > 1:
        import plotly.express as px

        chart_df = [{"Date": m["recorded_at"], "Value": m["value"]} for m in reversed(page["items"])]
        fig = px.line(chart_df, x="Date", y="Value", markers=True, title=f"{filter_type} trend")
        st.plotly_chart(fig, use_container_width=True)


def my_reports() -> None:
    st.header("My Reports & Surgery History")

    st.subheader("Medical Reports")
    page, error = try_request(get, "/medical-reports/mine", {"limit": 50})
    if error:
        st.error(error)
    elif not page["items"]:
        st.info("No reports yet.")
    else:
        for r in page["items"]:
            with st.container(border=True):
                st.write(f"**{r['report_date']}** — {r['report_name']} ({r['report_type']})")
                if r.get("summary"):
                    st.caption(r["summary"])

    st.subheader("Surgery History")
    page, error = try_request(get, "/surgery-history/mine", {"limit": 50})
    if error:
        st.error(error)
    elif not page["items"]:
        st.info("No surgery history recorded.")
    else:
        for s in page["items"]:
            with st.container(border=True):
                st.write(f"**{s['surgery_date']}** — {s['surgery_name']}")
                if s.get("hospital_name"):
                    st.caption(s["hospital_name"])
                if s.get("surgeon_notes"):
                    st.write(s["surgeon_notes"])


def medical_shop() -> None:
    st.header("Medical Shop (Pharmacy)")
    st.caption("Browse available medicines and prices (Read-Only for Patient).")

    col_s1, col_s2 = st.columns([2, 1])
    with col_s1:
        search = st.text_input("Search medicine by name, category, or manufacturer", key="pat_med_search")
    with col_s2:
        cat_filter = st.selectbox(
            "Filter Category",
            ["All", "General", "Tablet", "Capsule", "Syrup", "Injection", "Ointment", "Equipment", "Supplements"],
            key="pat_med_cat",
        )

    params = {"limit": 100}
    if search:
        params["search"] = search
    if cat_filter != "All":
        params["category"] = cat_filter

    page, error = try_request(get, "/medicines", params)
    if error:
        st.error(error)
        return

    medicines = page.get("items", []) if page else []
    if not medicines:
        st.info("No medicines found in the shop catalog.")
        return

    st.caption(f"Showing {len(medicines)} medicine(s).")
    for med in medicines:
        with st.container(border=True):
            col_img, col_info = st.columns([1.5, 4])
            with col_img:
                if med.get("image_url"):
                    st.image(f"{BASE_URL}/uploads/{med['image_url']}", use_column_width=True)
                else:
                    st.caption("💊 No Image Available")
            with col_info:
                st.subheader(f"{med['name']}")
                st.write(f"**Category**: {med['category']} | **Dosage**: {med.get('dosage_strength') or 'N/A'}")
                st.write(f"**Price**: `${float(med['price']):,.2f}`")
                if med.get("manufacturer"):
                    st.caption(f"Manufacturer: {med['manufacturer']}")
                if med.get("description"):
                    st.write(f"_{med['description']}_")
                status_str = "🟢 Available in Stock" if med["is_available"] and med["stock_quantity"] > 0 else "🔴 Out of Stock"
                st.caption(f"Stock Status: {status_str}")
