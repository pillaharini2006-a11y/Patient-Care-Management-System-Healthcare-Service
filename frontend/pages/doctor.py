"""Doctor-role pages: Dashboard, My Profile, Today's/Upcoming Appointments
(Module 11), and My Patients + medical records (Module 12).

There's no separate "Appointment Details" page: Streamlit's static per-role
page list doesn't take an id parameter naturally, so each appointment's
full detail renders inline as an expandable card. "My Patients" is derived
client-side from the doctor's own appointment list (deduped by patient) —
no dedicated "doctor's patient roster" backend endpoint exists yet, and
building one wasn't necessary just to let a doctor pick which of their own
patients to view/add records for.
"""

from __future__ import annotations

from datetime import date, datetime

import streamlit as st

from components.cards import appointment_status_label, stat_card
from components.calendar import render_appointment_calendar
from utils.api import BASE_URL, delete_req, download_bytes, get, patch, post, put, try_request

# The status this doctor is currently in -> the transitions they may make
# next, matching `AppointmentService`'s `_DOCTOR_ALLOWED_TRANSITIONS`
# exactly so a button offered here can never be rejected by the backend.
_NEXT_ACTIONS: dict[str, list[tuple[str, str]]] = {
    "scheduled": [("confirmed", "Confirm"), ("no_show", "Mark No-Show"), ("cancelled", "Cancel")],
    "confirmed": [("checked_in", "Check In"), ("no_show", "Mark No-Show"), ("cancelled", "Cancel")],
    "checked_in": [("completed", "Complete"), ("no_show", "Mark No-Show")],
    "rescheduled": [
        ("confirmed", "Confirm"),
        ("checked_in", "Check In"),
        ("no_show", "Mark No-Show"),
        ("cancelled", "Cancel"),
    ],
}

def _rx_item_payload(data: dict) -> dict:
    dur = data.get("duration_days")
    return {
        "medicine_name": data["medicine_name"],
        "dosage": data["dosage"],
        "frequency": data["frequency"],
        "duration_days": int(dur) if dur is not None and int(dur) > 0 else None,
        "timing": data.get("timing") or None,
        "instructions": data.get("instructions") or None,
    }


def _render_appointment(appt: dict) -> None:
    when = datetime.fromisoformat(appt["scheduled_at"]).strftime("%b %d, %Y at %H:%M")
    with st.container(border=True):
        st.write(f"**{appt['patient_name']}**")
        st.caption(f"{when} · {appointment_status_label(appt['status'])} · {appt['duration_minutes']} min")
        if appt.get("reason"):
            st.write(f"Reason: {appt['reason']}")

        actions = _NEXT_ACTIONS.get(appt["status"], [])
        if actions:
            cols = st.columns(len(actions))
            for col, (target_status, label) in zip(cols, actions):
                with col:
                    if st.button(label, key=f"status_{target_status}_{appt['id']}", use_container_width=True):
                        _, error = try_request(patch, f"/appointments/{appt['id']}/status", {"status": target_status})
                        if error:
                            st.error(error)
                        else:
                            st.rerun()

        with st.expander("Consultation notes"):
            with st.form(f"notes_form_{appt['id']}"):
                notes = st.text_area(
                    "Notes", value=appt.get("consultation_notes") or "", key=f"notes_{appt['id']}", label_visibility="collapsed"
                )
                notes_submitted = st.form_submit_button("Save notes")
            if notes_submitted:
                _, error = try_request(patch, f"/appointments/{appt['id']}/notes", {"consultation_notes": notes})
                if error:
                    st.error(error)
                else:
                    st.success("Notes saved.")
                    st.rerun()


def dashboard() -> None:
    st.header("Doctor Dashboard")
    summary, error = try_request(get, "/dashboard/summary")
    if error:
        st.error(error)
        return

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        stat_card("Today's Appointments", str(summary["today_appointment_count"]))
    with col2:
        stat_card("Pending Confirmations", str(summary["pending_confirmation_count"]))
    with col3:
        fee = summary["consultation_fee"]
        stat_card("Consultation Fee", f"${fee:,.2f}" if fee is not None else "—")
    with col4:
        stat_card("Unread Notifications", str(summary["unread_notifications"]))

    st.divider()
    st.subheader("Upcoming Appointments")
    if not summary["upcoming_appointments"]:
        st.info("Nothing scheduled.")
        return
    for appt in summary["upcoming_appointments"]:
        when = datetime.fromisoformat(appt["scheduled_at"]).strftime("%b %d, %H:%M")
        with st.container(border=True):
            st.write(f"**{appt['patient_name']}** — {when} — {appointment_status_label(appt['status'])}")
            if appt["reason"]:
                st.caption(appt["reason"])


def todays_appointments() -> None:
    st.header("Today's Appointments")
    page, error = try_request(get, "/appointments/assigned", {"limit": 100})
    if error:
        st.error(error)
        return

    today = date.today()
    todays = sorted(
        (a for a in page["items"] if datetime.fromisoformat(a["scheduled_at"]).date() == today),
        key=lambda a: a["scheduled_at"],
    )
    if not todays:
        st.info("No appointments scheduled for today.")
        return
    for appt in todays:
        _render_appointment(appt)


def upcoming_appointments() -> None:
    st.header("Upcoming Appointments")
    page, error = try_request(get, "/appointments/assigned", {"limit": 100})
    if error:
        st.error(error)
        return

    today = date.today()
    upcoming = sorted(
        (
            a
            for a in page["items"]
            if datetime.fromisoformat(a["scheduled_at"]).date() > today
            and a["status"] not in ("cancelled", "no_show", "completed")
        ),
        key=lambda a: a["scheduled_at"],
    )
    if not upcoming:
        st.info("No upcoming appointments.")
        return
    for appt in upcoming:
        _render_appointment(appt)


def appointment_calendar() -> None:
    st.header("Appointment Calendar")
    st.caption("View your assigned patient appointments in a monthly calendar with highlighted dates.")

    page, error = try_request(get, "/appointments/assigned", {"limit": 200})
    if error:
        st.error(error)
        return

    appointments = page["items"] if page else []
    render_appointment_calendar(appointments, role="doctor", key_prefix="doctor_cal")


def my_profile() -> None:
    st.header("My Profile")
    profile, error = try_request(get, "/doctors/me")
    if error:
        st.error(error)
        return

    st.caption(f"{profile['full_name']} — {profile['email']} — License #{profile['license_number']}")

    with st.form("doctor_profile_form"):
        specialization = st.text_input("Specialization", value=profile["specialization"])
        years_of_experience = st.number_input(
            "Years of experience", min_value=0, step=1, value=profile["years_of_experience"] or 0
        )
        consultation_fee = st.number_input(
            "Consultation fee", min_value=0.0, step=1.0, value=float(profile["consultation_fee"] or 0.0)
        )
        phone = st.text_input("Phone", value=profile["phone"] or "")
        qualification = st.text_input("Qualification", value=profile["qualification"] or "")
        bio = st.text_area("Bio", value=profile["bio"] or "")
        submitted = st.form_submit_button("Save changes")

    if submitted:
        payload = {
            "specialization": specialization,
            "years_of_experience": int(years_of_experience),
            "consultation_fee": float(consultation_fee),
            "phone": phone or None,
            "qualification": qualification or None,
            "bio": bio or None,
        }
        _, error = try_request(patch, "/doctors/me", payload)
        if error:
            st.error(error)
        else:
            st.success("Profile updated.")
            st.rerun()


def _my_patients() -> list[dict]:
    """Distinct patients from the doctor's own appointment list, deduped by id."""
    page, error = try_request(get, "/appointments/assigned", {"limit": 100})
    if error:
        return []
    seen: dict[str, dict] = {}
    for appt in page["items"]:
        seen.setdefault(appt["patient_id"], {"id": appt["patient_id"], "name": appt["patient_name"]})
    return list(seen.values())


def my_patients() -> None:
    st.header("My Patients")
    patients = _my_patients()
    if not patients:
        st.info("No patients yet — patients appear here once you have an appointment with them.")
        return

    labels = [p["name"] for p in patients]
    selected_label = st.selectbox("Select a patient", labels)
    selected = patients[labels.index(selected_label)]

    with st.expander("Add a medical record"):
        with st.form("add_record_form"):
            visit_date = st.date_input("Visit date", value=date.today())
            chief_complaint = st.text_input("Chief complaint")
            notes = st.text_area("Clinical notes")
            submitted = st.form_submit_button("Save record")
        if submitted:
            payload = {
                "patient_id": selected["id"],
                "visit_date": visit_date.isoformat(),
                "chief_complaint": chief_complaint or None,
                "notes": notes or None,
            }
            _, error = try_request(post, "/medical-records", payload)
            if error:
                st.error(error)
            else:
                st.success("Medical record created.")
                st.rerun()

    st.subheader(f"Records for {selected['name']}")
    page, error = try_request(get, f"/medical-records/patient/{selected['id']}", {"limit": 50})
    if error:
        st.error(error)
        return
    if not page["items"]:
        st.info("No records yet.")
        return

    for record in page["items"]:
        with st.container(border=True):
            visit = datetime.fromisoformat(record["visit_date"]).strftime("%b %d, %Y")
            st.write(f"**{visit}** — {record['chief_complaint'] or 'No chief complaint'}")
            if record.get("notes"):
                st.caption(record["notes"])
            if record["diagnoses"]:
                st.write("Diagnoses: " + ", ".join(d["diagnosis_name"] for d in record["diagnoses"]))

            with st.expander("Add diagnosis"):
                with st.form(f"diagnosis_form_{record['id']}"):
                    diagnosis_name = st.text_input("Diagnosis name", key=f"dx_name_{record['id']}")
                    diagnosis_code = st.text_input("ICD-10 code (optional)", key=f"dx_code_{record['id']}")
                    severity = st.selectbox(
                        "Severity", ["", "mild", "moderate", "severe", "critical"], key=f"dx_sev_{record['id']}"
                    )
                    diagnosed_date = st.date_input(
                        "Diagnosed date", value=date.today(), key=f"dx_date_{record['id']}"
                    )
                    dx_submitted = st.form_submit_button("Add diagnosis")
                if dx_submitted:
                    if not diagnosis_name:
                        st.error("Diagnosis name is required.")
                    else:
                        dx_payload = {
                            "diagnosis_name": diagnosis_name,
                            "diagnosis_code": diagnosis_code or None,
                            "severity": severity or None,
                            "diagnosed_date": diagnosed_date.isoformat(),
                        }
                        _, error = try_request(post, f"/medical-records/{record['id']}/diagnoses", dx_payload)
                        if error:
                            st.error(error)
                        else:
                            st.success("Diagnosis added.")
                            st.rerun()


import textwrap

def _render_issued_rx_card(rx: dict) -> None:
    """Render an official digital prescription slip card visual layout."""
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

    card_html = f"""<div style="font-family: 'Segoe UI', Arial, sans-serif; background: #ffffff; color: #212529; border-radius: 12px; border-top: 6px solid #1e88e5; padding: 24px; box-shadow: 0 4px 18px rgba(0,0,0,0.06); margin: 15px 0;"><div style="display: flex; justify-content: space-between; border-bottom: 2px solid #1e88e5; padding-bottom: 12px; margin-bottom: 16px;"><div><h3 style="margin: 0; color: #1e88e5; font-size: 22px;">SmartCare Medical Center</h3><p style="margin: 3px 0 0 0; color: #444444; font-size: 13px;"><strong style="color: #212529;">Dr. {doc_name}</strong> | Prescribing Physician</p></div><div style="font-size: 38px; color: #1e88e5; font-weight: bold; font-style: italic;">Rx</div></div><div style="display: flex; justify-content: space-between; background: #f8f9fa; color: #212529; padding: 12px; border-radius: 8px; margin-bottom: 16px; font-size: 13px;"><div><strong style="color: #212529;">Patient:</strong> {pat_name}<br><strong style="color: #212529;">Date:</strong> {rx_date}</div><div style="text-align: right;"><strong style="color: #212529;">Rx Ref:</strong> #{rx_id_short}<br><span style="color: #2e7d32; font-weight: bold;">🟢 Official Digital Prescription</span></div></div><h4 style="margin: 0 0 10px 0; color: #212529;">Prescribed Medications</h4><table style="width: 100%; border-collapse: collapse; font-size: 13px; text-align: left; color: #212529;"><thead><tr style="background: #f1f3f5; color: #495057;"><th style="padding: 8px; color: #495057;">#</th><th style="padding: 8px; color: #495057;">Medicine</th><th style="padding: 8px; color: #495057;">Dosage</th><th style="padding: 8px; color: #495057;">Frequency</th><th style="padding: 8px; color: #495057;">Timing / Usage</th><th style="padding: 8px; color: #495057;">Duration</th></tr></thead><tbody>{items_html}</tbody></table>{notes_section}<div style="display: flex; justify-content: space-between; align-items: flex-end; margin-top: 25px; padding-top: 15px; border-top: 1px dashed #ccc;"><div style="font-size: 11px; color: #888888;">Verified Digital Signature | SmartCare Portal</div><div style="text-align: center; min-width: 180px;"><div style="border-bottom: 1px solid #333333; height: 30px; margin-bottom: 4px;"></div><strong style="font-size: 12px; color: #212529;">Dr. {doc_name}</strong></div></div></div>"""
    if hasattr(st, "html"):
        st.html(card_html)
    else:
        st.markdown(card_html, unsafe_allow_html=True)





def prescriptions() -> None:
    st.header("Prescriptions (Doctor Management)")
    patients = _my_patients()
    if not patients:
        st.info("No patients yet — patients appear here once you have an appointment with them.")
        return

    labels = [p["name"] for p in patients]
    selected_label = st.selectbox("Select Patient", labels, key="rx_patient")
    selected = patients[labels.index(selected_label)]

    doctor_profile, _ = try_request(get, "/doctors/me")
    doc_id = doctor_profile.get("id") if doctor_profile else None

    records_page, error = try_request(get, f"/medical-records/patient/{selected['id']}", {"limit": 50})
    records = records_page["items"] if (not error and records_page) else []
    record_id_to_use = next((r["id"] for r in records if doc_id and r.get("doctor_id") == doc_id), None)

    with st.expander("📝 Write a Prescription", expanded=True):
        with st.form("prescription_form"):
            prescribed_date = st.date_input("Date", value=date.today())
            notes = st.text_area("Prescription Notes / Doctor Remarks (optional)")

            st.markdown("##### Medicine Details & Timing Instructions")
            col_m1, col_m2 = st.columns(2)
            with col_m1:
                medicine_name = st.text_input("Medicine name (e.g. Paracetamol)")
                dosage = st.text_input("Dosage (e.g. 500mg)")
            with col_m2:
                frequency = st.text_input("Frequency (e.g. 2x daily)")
                duration_days = st.number_input("Duration (days)", min_value=0, step=1, value=5)

            st.write("**Usage Timing Options:**")
            col_t1, col_t2, col_t3, col_t4 = st.columns(4)
            with col_t1:
                t_morning = st.checkbox("🌅 Morning")
                t_night = st.checkbox("🌌 Night")
            with col_t2:
                t_afternoon = st.checkbox("☀️ Afternoon")
                t_before_food = st.checkbox("🍽️ Before Food")
            with col_t3:
                t_evening = st.checkbox("🌙 Evening")
                t_after_food = st.checkbox("🍲 After Food")
            with col_t4:
                t_with_food = st.checkbox("🍛 With Food")

            instructions = st.text_input("Additional Instructions (optional, e.g., take with warm water)")
            submitted = st.form_submit_button("💊 Save & Issue Prescription", use_container_width=True)

        if submitted:
            if not (medicine_name and dosage and frequency):
                st.error("Medicine name, dosage, and frequency are required.")
            else:
                timing_selected = []
                if t_morning: timing_selected.append("Morning")
                if t_afternoon: timing_selected.append("Afternoon")
                if t_evening: timing_selected.append("Evening")
                if t_night: timing_selected.append("Night")
                if t_before_food: timing_selected.append("Before food")
                if t_after_food: timing_selected.append("After food")
                if t_with_food: timing_selected.append("With food")
                timing_str = ", ".join(timing_selected) if timing_selected else None

                payload = {
                    "prescribed_date": prescribed_date.isoformat(),
                    "notes": notes or None,
                    "items": [
                        _rx_item_payload({
                            "medicine_name": medicine_name,
                            "dosage": dosage,
                            "frequency": frequency,
                            "duration_days": duration_days,
                            "timing": timing_str,
                            "instructions": instructions,
                        })
                    ],
                }
                if record_id_to_use:
                    payload["medical_record_id"] = record_id_to_use
                else:
                    payload["patient_id"] = selected["id"]

                _, error = try_request(post, "/prescriptions", payload)
                if error:
                    st.error(error)
                else:
                    st.success("Prescription created and issued successfully.")
                    st.rerun()

    st.divider()
    st.subheader(f"Prescription History & CRUD for {selected['name']}")
    page, error = try_request(get, f"/prescriptions/patient/{selected['id']}", {"limit": 50})
    if error:
        st.error(error)
        return
    if not page or not page.get("items"):
        st.info("No prescriptions found for this patient.")
        return

    for rx in page["items"]:
        with st.container(border=True):
            col_h1, col_h2 = st.columns([3, 1])
            with col_h1:
                st.write(f"**Prescribed Date:** {rx['prescribed_date']} | **Prescription ID:** #{str(rx['id'])[:8].upper()}")
                if rx.get("notes"):
                    st.caption(f"Notes: {rx['notes']}")
            with col_h2:
                # Download button
                file_bytes, err = try_request(download_bytes, f"/prescriptions/{rx['id']}/download")
                if not err and file_bytes:
                    st.download_button(
                        label="📥 Download Rx",
                        data=file_bytes,
                        file_name=f"prescription_{selected['name'].replace(' ', '_')}_{rx['prescribed_date']}.html",
                        mime="text/html",
                        key=f"dl_btn_{rx['id']}",
                        use_container_width=True,
                    )

            st.write("**Prescribed Medicines:**")
            for item in rx["items"]:
                timing_str = f" | Timing: `{item['timing']}`" if item.get("timing") else ""
                dur_str = f" | Duration: {item['duration_days']} days" if item.get("duration_days") else ""
                st.markdown(f"- **{item['medicine_name']}** — {item['dosage']}, {item['frequency']}{timing_str}{dur_str}")
                if item.get("instructions"):
                    st.caption(f"  Instructions: {item['instructions']}")

            with st.expander("🖼️ View Issued Prescription Slip"):
                _render_issued_rx_card(rx)

            col_u1, col_u2 = st.columns(2)
            with col_u1:
                with st.expander(f"✏️ Edit Prescription (#{str(rx['id'])[:8].upper()})"):
                    first_item = rx["items"][0] if rx["items"] else {}
                    with st.form(f"edit_rx_form_{rx['id']}"):
                        edit_date = st.date_input(
                            "Prescribed Date",
                            value=date.fromisoformat(rx["prescribed_date"])
                            if isinstance(rx["prescribed_date"], str)
                            else rx["prescribed_date"],
                            key=f"ed_date_{rx['id']}",
                        )
                        edit_notes = st.text_area("Notes", value=rx.get("notes") or "", key=f"ed_notes_{rx['id']}")

                        st.caption("Update Primary Medicine")
                        e_med_name = st.text_input("Medicine name", value=first_item.get("medicine_name") or "", key=f"em_name_{rx['id']}")
                        e_dosage = st.text_input("Dosage", value=first_item.get("dosage") or "", key=f"em_dos_{rx['id']}")
                        e_freq = st.text_input("Frequency", value=first_item.get("frequency") or "", key=f"em_freq_{rx['id']}")
                        e_dur = st.number_input("Duration (days)", min_value=0, value=int(first_item.get("duration_days") or 0), key=f"em_dur_{rx['id']}")

                        existing_timing = first_item.get("timing") or ""
                        st.write("Timing Options:")
                        et_morning = st.checkbox("Morning", value="Morning" in existing_timing, key=f"et_m_{rx['id']}")
                        et_afternoon = st.checkbox("Afternoon", value="Afternoon" in existing_timing, key=f"et_a_{rx['id']}")
                        et_evening = st.checkbox("Evening", value="Evening" in existing_timing, key=f"et_e_{rx['id']}")
                        et_night = st.checkbox("Night", value="Night" in existing_timing, key=f"et_n_{rx['id']}")
                        et_before = st.checkbox("Before food", value="Before food" in existing_timing, key=f"et_bf_{rx['id']}")
                        et_after = st.checkbox("After food", value="After food" in existing_timing, key=f"et_af_{rx['id']}")

                        e_instr = st.text_input("Instructions", value=first_item.get("instructions") or "", key=f"em_ins_{rx['id']}")

                        e_submitted = st.form_submit_button("Update Prescription")

                    if e_submitted:
                        if not (e_med_name and e_dosage and e_freq):
                            st.error("Medicine name, dosage, and frequency are required.")
                        else:
                            e_timing_list = []
                            if et_morning: e_timing_list.append("Morning")
                            if et_afternoon: e_timing_list.append("Afternoon")
                            if et_evening: e_timing_list.append("Evening")
                            if et_night: e_timing_list.append("Night")
                            if et_before: e_timing_list.append("Before food")
                            if et_after: e_timing_list.append("After food")
                            e_timing_str = ", ".join(e_timing_list) if e_timing_list else None

                            u_payload = {
                                "prescribed_date": edit_date.isoformat(),
                                "notes": edit_notes or None,
                                "items": [
                                    {
                                        "medicine_name": e_med_name,
                                        "dosage": e_dosage,
                                        "frequency": e_freq,
                                        "duration_days": int(e_dur) if e_dur > 0 else None,
                                        "timing": e_timing_str,
                                        "instructions": e_instr or None,
                                    }
                                ],
                            }
                            _, u_err = try_request(put, f"/prescriptions/{rx['id']}", u_payload)
                            if u_err:
                                st.error(u_err)
                            else:
                                st.success("Prescription updated successfully.")
                                st.rerun()

            with col_u2:
                if st.button("🗑️ Delete Prescription", key=f"del_rx_{rx['id']}", type="secondary", use_container_width=True):
                    _, del_err = try_request(delete_req, f"/prescriptions/{rx['id']}")
                    if del_err:
                        st.error(del_err)
                    else:
                        st.success("Prescription deleted.")
                        st.rerun()


def clinical_data() -> None:
    """Vitals, medical reports, and surgery history for a selected patient."""
    st.header("Clinical Data")
    patients = _my_patients()
    if not patients:
        st.info("No patients yet — patients appear here once you have an appointment with them.")
        return

    labels = [p["name"] for p in patients]
    selected_label = st.selectbox("Patient", labels, key="clinical_patient")
    selected = patients[labels.index(selected_label)]

    vitals_tab, reports_tab, surgery_tab = st.tabs(["Vitals", "Medical Reports", "Surgery History"])

    with vitals_tab:
        with st.form("vitals_form"):
            metric_type = st.selectbox(
                "Metric",
                ["blood_pressure_systolic", "blood_pressure_diastolic", "heart_rate", "respiratory_rate",
                 "body_temperature", "spo2", "weight", "height", "bmi", "blood_glucose"],
            )
            value = st.number_input("Value", min_value=0.0, step=0.1)
            unit = st.text_input("Unit", value="")
            notes = st.text_input("Notes (optional)", key="vitals_notes")
            submitted = st.form_submit_button("Record vital")
        if submitted:
            payload = {"metric_type": metric_type, "value": value, "unit": unit or "unit", "notes": notes or None}
            _, error = try_request(post, f"/health-metrics/patient/{selected['id']}", payload)
            if error:
                st.error(error)
            else:
                st.success("Vital recorded.")
                st.rerun()

        page, error = try_request(get, f"/health-metrics/patient/{selected['id']}", {"limit": 50})
        if not error and page["items"]:
            st.dataframe(
                [{"Date": m["recorded_at"][:16].replace("T", " "), "Metric": m["metric_type"], "Value": m["value"], "Unit": m["unit"]} for m in page["items"]],
                use_container_width=True,
            )

    with reports_tab:
        with st.form("report_form"):
            report_type = st.selectbox("Report type", ["lab", "radiology", "pathology", "cardiology", "other"])
            report_name = st.text_input("Report name")
            report_date = st.date_input("Report date", value=date.today())
            summary = st.text_area("Summary (optional)")
            submitted = st.form_submit_button("Save report")
        if submitted:
            if not report_name:
                st.error("Report name is required.")
            else:
                payload = {
                    "patient_id": selected["id"], "report_type": report_type, "report_name": report_name,
                    "report_date": report_date.isoformat(), "summary": summary or None,
                }
                _, error = try_request(post, "/medical-reports", payload)
                if error:
                    st.error(error)
                else:
                    st.success("Report saved.")
                    st.rerun()

        page, error = try_request(get, f"/medical-reports/patient/{selected['id']}", {"limit": 50})
        if not error and page["items"]:
            for r in page["items"]:
                with st.container(border=True):
                    st.write(f"**{r['report_date']}** — {r['report_name']} ({r['report_type']})")
                    if r.get("summary"):
                        st.caption(r["summary"])

                    with st.expander(f"Edit Report ({r['report_name']})"):
                        with st.form(f"edit_report_form_{r['id']}"):
                            er_type = st.selectbox(
                                "Report type",
                                ["lab", "radiology", "pathology", "cardiology", "other"],
                                index=["lab", "radiology", "pathology", "cardiology", "other"].index(r["report_type"])
                                if r["report_type"] in ["lab", "radiology", "pathology", "cardiology", "other"]
                                else 0,
                                key=f"er_type_{r['id']}",
                            )
                            er_name = st.text_input("Report name", value=r["report_name"], key=f"er_name_{r['id']}")
                            er_date = st.date_input(
                                "Report date",
                                value=datetime.strptime(r["report_date"], "%Y-%m-%d").date()
                                if isinstance(r["report_date"], str)
                                else r["report_date"],
                                key=f"er_date_{r['id']}",
                            )
                            er_summary = st.text_area("Summary", value=r.get("summary") or "", key=f"er_summary_{r['id']}")
                            er_submitted = st.form_submit_button("Update Report")
                        if er_submitted:
                            if not er_name:
                                st.error("Report name is required.")
                            else:
                                update_payload = {
                                    "report_type": er_type,
                                    "report_name": er_name,
                                    "report_date": er_date.isoformat(),
                                    "summary": er_summary or None,
                                }
                                _, update_err = try_request(put, f"/medical-reports/{r['id']}", update_payload)
                                if update_err:
                                    st.error(update_err)
                                else:
                                    st.success("Report updated.")
                                    st.rerun()

                    if st.button("Delete Report", key=f"del_rep_{r['id']}", type="secondary"):
                        _, del_err = try_request(delete_req, f"/medical-reports/{r['id']}")
                        if del_err:
                            st.error(del_err)
                        else:
                            st.success("Report deleted.")
                            st.rerun()

    with surgery_tab:
        with st.form("surgery_form"):
            surgery_name = st.text_input("Surgery name")
            surgery_date = st.date_input("Surgery date", value=date.today(), key="surgery_date")
            hospital_name = st.text_input("Hospital (optional)")
            surgeon_notes = st.text_area("Surgeon notes (optional)")
            complications = st.text_area("Complications (optional)")
            submitted = st.form_submit_button("Save surgery record")
        if submitted:
            if not surgery_name:
                st.error("Surgery name is required.")
            else:
                payload = {
                    "patient_id": selected["id"],
                    "surgery_name": surgery_name,
                    "surgery_date": surgery_date.isoformat(),
                    "hospital_name": hospital_name or None,
                    "surgeon_notes": surgeon_notes or None,
                    "complications": complications or None,
                }
                _, error = try_request(post, "/surgery-history", payload)
                if error:
                    st.error(error)
                else:
                    st.success("Surgery record saved.")
                    st.rerun()

        page, error = try_request(get, f"/surgery-history/patient/{selected['id']}", {"limit": 50})
        if not error and page["items"]:
            for s in page["items"]:
                with st.container(border=True):
                    st.write(f"**{s['surgery_date']}** — {s['surgery_name']}")
                    if s.get("hospital_name"):
                        st.caption(f"Hospital: {s['hospital_name']}")
                    if s.get("surgeon_notes"):
                        st.caption(f"Notes: {s['surgeon_notes']}")

                    with st.expander(f"Edit Surgery ({s['surgery_name']})"):
                        with st.form(f"edit_surgery_form_{s['id']}"):
                            es_name = st.text_input("Surgery name", value=s["surgery_name"], key=f"es_name_{s['id']}")
                            es_date = st.date_input(
                                "Surgery date",
                                value=datetime.strptime(s["surgery_date"], "%Y-%m-%d").date()
                                if isinstance(s["surgery_date"], str)
                                else s["surgery_date"],
                                key=f"es_date_{s['id']}",
                            )
                            es_hosp = st.text_input("Hospital", value=s.get("hospital_name") or "", key=f"es_hosp_{s['id']}")
                            es_notes = st.text_area("Surgeon notes", value=s.get("surgeon_notes") or "", key=f"es_notes_{s['id']}")
                            es_comp = st.text_area("Complications", value=s.get("complications") or "", key=f"es_comp_{s['id']}")
                            es_submitted = st.form_submit_button("Update Surgery Record")
                        if es_submitted:
                            if not es_name:
                                st.error("Surgery name is required.")
                            else:
                                s_update_payload = {
                                    "surgery_name": es_name,
                                    "surgery_date": es_date.isoformat(),
                                    "hospital_name": es_hosp or None,
                                    "surgeon_notes": es_notes or None,
                                    "complications": es_comp or None,
                                }
                                _, s_update_err = try_request(put, f"/surgery-history/{s['id']}", s_update_payload)
                                if s_update_err:
                                    st.error(s_update_err)
                                else:
                                    st.success("Surgery record updated.")
                                    st.rerun()

                    if st.button("Delete Surgery Record", key=f"del_surg_{s['id']}", type="secondary"):
                        _, del_err = try_request(delete_req, f"/surgery-history/{s['id']}")
                        if del_err:
                            st.error(del_err)
                        else:
                            st.success("Surgery record deleted.")
                            st.rerun()


def medical_shop() -> None:
    st.header("Medical Shop (Pharmacy Catalog)")
    st.caption("Browse available medicines and inventory (Read-Only for Doctor).")

    col_s1, col_s2 = st.columns([2, 1])
    with col_s1:
        search = st.text_input("Search medicine by name, category, or manufacturer", key="doc_med_search")
    with col_s2:
        cat_filter = st.selectbox(
            "Filter Category",
            ["All", "General", "Tablet", "Capsule", "Syrup", "Injection", "Ointment", "Equipment", "Supplements"],
            key="doc_med_cat",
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
                st.write(f"**Category**: {med['category']} | **Dosage Strength**: {med.get('dosage_strength') or 'N/A'}")
                st.write(f"**Price**: `${float(med['price']):,.2f}` | **Stock**: `{med['stock_quantity']}` units")
                if med.get("manufacturer"):
                    st.caption(f"Manufacturer: {med['manufacturer']}")
                if med.get("description"):
                    st.write(f"_{med['description']}_")
                status_str = "🟢 In Stock" if med["is_available"] and med["stock_quantity"] > 0 else "🔴 Out of Stock / Unavailable"
                st.caption(f"Status: {status_str}")
