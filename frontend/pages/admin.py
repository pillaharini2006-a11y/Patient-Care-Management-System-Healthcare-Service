"""Admin-role pages: Dashboard, Manage Doctors, Manage Patients, Appointment
Management, and Appointment Calendar (Module 11).

`manage_patients` (Module 10) is search/list only, no creation form —
patients self-register via `/auth/register` (Module 6); there is no
"admin creates a patient" flow, mirroring `PatientService`'s scope on the
backend. `appointment_calendar` is a native date-grouped agenda rather
than the `streamlit-calendar` component named in `docs/FRONTEND_DESIGN.md`
§5.7/§6 — that component isn't installed in this environment and can't be
visually verified here; the grouped-by-day view gives the same "what's on
the schedule, by date" answer without an unverified new dependency. Swap
it for the JS calendar component later if/when that's set up and checked
in a browser.
"""

from __future__ import annotations

from datetime import date, datetime

import streamlit as st

from components.cards import APPOINTMENT_STATUS_FILTER_OPTIONS, appointment_status_label, stat_card
from components.calendar import render_appointment_calendar
from utils.api import BASE_URL, delete_req, get, patch, post, put, try_request
from utils.email import is_valid_email, send_doctor_credentials_email



def dashboard() -> None:
    st.header("Admin Dashboard")
    summary, error = try_request(get, "/dashboard/summary")
    if error:
        st.error(error)
        return

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        stat_card("Total Users", str(summary["total_users"]))
    with col2:
        stat_card("Doctors", str(summary["total_doctors"]))
    with col3:
        stat_card("Patients", str(summary["total_patients"]))
    with col4:
        stat_card("Unread Notifications", str(summary["unread_notifications"]))

    import plotly.express as px

    col5, col6 = st.columns(2)
    with col5:
        if summary["appointments_by_status"]:
            fig = px.pie(summary["appointments_by_status"], names="label", values="count", title="Appointments by Status")
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No appointment data yet.")
    with col6:
        if summary["appointments_last_7_days"]:
            fig = px.line(
                summary["appointments_last_7_days"], x="date", y="count", markers=True, title="Appointments (last 7 days)"
            )
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No recent appointment activity.")

    st.caption("See **Insights → Analytics** for the full breakdown, and **People** to browse users.")


def manage_doctors() -> None:
    st.header("Manage Doctors")

    if "doc_create_flash" in st.session_state:
        flash_type, flash_msg = st.session_state.pop("doc_create_flash")
        if flash_type == "success":
            st.success(flash_msg)
        elif flash_type == "warning":
            st.warning(flash_msg)

    with st.expander("Onboard a new doctor"):
        with st.form("add_doctor_form"):
            full_name = st.text_input("Full name")
            username = st.text_input("Username")
            email = st.text_input("Doctor Email Address *")
            password = st.text_input("Password", type="password")
            specialization = st.text_input("Specialization")
            license_number = st.text_input("License number")
            years_of_experience = st.number_input("Years of experience", min_value=0, step=1, value=0)
            consultation_fee = st.number_input("Consultation fee", min_value=0.0, step=1.0, value=0.0)
            phone = st.text_input("Phone (optional)")
            qualification = st.text_input("Qualification (optional)")
            bio = st.text_area("Bio (optional)")
            submitted = st.form_submit_button("Create doctor account")

        if submitted:
            if not email or not is_valid_email(email):
                st.error("Please provide a valid Doctor Email Address.")
            elif not username or not password:
                st.error("Username and Password are required.")
            else:
                payload = {
                    "full_name": full_name,
                    "username": username,
                    "email": email,
                    "password": password,
                    "specialization": specialization,
                    "license_number": license_number,
                    "years_of_experience": int(years_of_experience) or None,
                    "consultation_fee": float(consultation_fee) or None,
                    "phone": phone or None,
                    "qualification": qualification or None,
                    "bio": bio or None,
                }
                _, error = try_request(post, "/doctors", payload)
                if error:
                    st.error(error)
                else:
                    email_sent, email_msg = send_doctor_credentials_email(
                        to_email=email,
                        doctor_name=full_name,
                        username=username,
                        password=password,
                        specialization=specialization,
                    )
                    if email_sent:
                        st.session_state["doc_create_flash"] = (
                            "success",
                            "Doctor account created successfully and login credentials have been sent to the doctor's email.",
                        )
                    else:
                        st.session_state["doc_create_flash"] = (
                            "warning",
                            f"Doctor account created successfully, but credentials email could not be delivered: {email_msg}",
                        )
                    st.rerun()


    page, error = try_request(get, "/doctors", {"limit": 100})
    if error:
        st.error(error)
        return

    st.subheader("Existing doctors")
    if not page["items"]:
        st.info("No doctors yet.")
        return
    for doc in page["items"]:
        doc_email = doc.get("email") or "N/A"
        with st.container(border=True):
            st.write(f"**Dr. {doc['full_name']}** — {doc['specialization']}")
            st.caption(f"Email: **{doc_email}** · License #: {doc.get('license_number', 'N/A')} · Phone: {doc.get('phone') or 'N/A'}")
            st.caption(f"Experience: {doc.get('years_of_experience') or 0} yrs · Fee: ${doc.get('consultation_fee') or 0.0:.2f} · Qualification: {doc.get('qualification') or 'N/A'}")
            if doc.get("bio"):
                st.caption(f"Bio: {doc['bio']}")
            
            with st.expander(f"✉️ Send / Resend Login Credentials to Dr. {doc['full_name']}"):
                with st.form(key=f"resend_email_form_{doc['id']}"):
                    send_to = st.text_input("Doctor Email Address", value=doc.get("email", ""), key=f"resend_to_{doc['id']}")
                    send_uname = st.text_input("Username", value=doc.get("username", ""), key=f"resend_uname_{doc['id']}")
                    send_pwd = st.text_input("Password (assigned / temp)", value="", type="password", key=f"resend_pwd_{doc['id']}")
                    send_spec = st.text_input("Specialization", value=doc["specialization"], key=f"resend_spec_{doc['id']}")
                    resend_sub = st.form_submit_button("Send Credentials Email")

                
                if resend_sub:
                    if not send_to or not is_valid_email(send_to):
                        st.error("Please provide a valid Doctor Email Address.")
                    elif not send_pwd:
                        st.error("Please enter the password to include in the credentials email.")
                    else:
                        with st.spinner("Sending credentials email..."):
                            sent_ok, sent_msg = send_doctor_credentials_email(
                                to_email=send_to,
                                doctor_name=doc['full_name'],
                                username=send_uname or doc.get('username', ''),
                                password=send_pwd,
                                specialization=send_spec,
                            )
                        if sent_ok:
                            st.success(sent_msg)
                        else:
                            st.error(sent_msg)



def manage_patients() -> None:
    st.header("Manage Patients")

    search = st.text_input("Search by name, username, or email")
    page, error = try_request(get, "/patients", {"search": search or None, "limit": 100})
    if error:
        st.error(error)
        return

    if not page["items"]:
        st.info("No patients match your search." if search else "No patients yet.")
        return

    st.caption(f"{page['total']} patient(s) total.")
    for patient in page["items"]:
        with st.container(border=True):
            status = "Active" if patient["is_active"] else "Inactive"
            st.write(f"**{patient['full_name']}** — {patient['email']} — {status}")
            st.caption(
                f"DOB: {patient['date_of_birth']} · Gender: {patient['gender']} · "
                f"Blood group: {patient['blood_group']} · Phone: {patient['phone'] or 'N/A'}"
            )


def _resolve_single_match(search: str, *, list_path: str, label_field: str) -> tuple[str, str] | None:
    """Resolve a free-text search to one public id, for the appointment filter bar.

    Args:
        search: The admin's typed search text.
        list_path: `/doctors` or `/patients`.
        label_field: `full_name` for both directories.

    Returns:
        A `(public_id, display_label)` tuple for the first match, or None
        if there's no match (the caller shows an inline hint either way).
    """
    result, error = try_request(get, list_path, {"search": search, "limit": 5})
    if error or not result["items"]:
        return None
    match = result["items"][0]
    return match["id"], match[label_field]


def manage_appointments() -> None:
    st.header("Appointment Management")

    col1, col2, col3 = st.columns(3)
    with col1:
        status_label = st.selectbox("Status", list(APPOINTMENT_STATUS_FILTER_OPTIONS.keys()), key="admin_appt_status")
    with col2:
        doctor_search = st.text_input("Filter by doctor name", key="admin_appt_doctor_search")
    with col3:
        patient_search = st.text_input("Filter by patient name/email", key="admin_appt_patient_search")

    params: dict[str, object] = {"limit": 100}
    status_value = APPOINTMENT_STATUS_FILTER_OPTIONS[status_label]
    if status_value:
        params["appointment_status"] = status_value
    if doctor_search:
        match = _resolve_single_match(doctor_search, list_path="/doctors", label_field="full_name")
        if match is None:
            st.info(f"No doctor matches '{doctor_search}'.")
        else:
            params["doctor_id"] = match[0]
    if patient_search:
        match = _resolve_single_match(patient_search, list_path="/patients", label_field="full_name")
        if match is None:
            st.info(f"No patient matches '{patient_search}'.")
        else:
            params["patient_id"] = match[0]

    page, error = try_request(get, "/appointments", params)
    if error:
        st.error(error)
        return

    appointments = page["items"]
    st.caption(f"{page['total']} appointment(s) match these filters.")
    if not appointments:
        st.info("No appointments found.")
        return

    doctors_page, doctors_error = try_request(get, "/doctors", {"limit": 100})
    all_doctors = doctors_page["items"] if not doctors_error else []

    for appt in appointments:
        when = datetime.fromisoformat(appt["scheduled_at"]).strftime("%b %d, %Y at %H:%M")
        with st.container(border=True):
            st.write(f"**{appt['patient_name']}** with **Dr. {appt['doctor_name']}** ({appt['specialization']})")
            st.caption(f"{when} · {appointment_status_label(appt['status'])} · {appt['duration_minutes']} min")
            if appt.get("reason"):
                st.write(f"Reason: {appt['reason']}")

            cancel_tab, reschedule_tab, assign_tab = st.tabs(["Cancel", "Reschedule", "Assign Doctor"])

            with cancel_tab:
                with st.form(f"admin_cancel_{appt['id']}"):
                    reason = st.text_input("Cancellation reason (optional)", key=f"admin_cancel_reason_{appt['id']}")
                    cancel_submitted = st.form_submit_button("Cancel appointment")
                if cancel_submitted:
                    _, cancel_error = try_request(
                        post, f"/appointments/{appt['id']}/cancel", {"cancellation_reason": reason or None}
                    )
                    if cancel_error:
                        st.error(cancel_error)
                    else:
                        st.success("Appointment cancelled.")
                        st.rerun()

            with reschedule_tab:
                with st.form(f"admin_reschedule_{appt['id']}"):
                    rcol1, rcol2 = st.columns(2)
                    with rcol1:
                        new_date = st.date_input("New date", min_value=date.today(), key=f"reschedule_date_{appt['id']}")
                    with rcol2:
                        new_time = st.time_input("New time", key=f"reschedule_time_{appt['id']}")
                    reschedule_submitted = st.form_submit_button("Reschedule")
                if reschedule_submitted:
                    new_scheduled_at = datetime.combine(new_date, new_time)
                    _, reschedule_error = try_request(
                        patch, f"/appointments/{appt['id']}/reschedule", {"scheduled_at": new_scheduled_at.isoformat()}
                    )
                    if reschedule_error:
                        st.error(reschedule_error)
                    else:
                        st.success("Appointment rescheduled.")
                        st.rerun()

            with assign_tab:
                doctor_labels = [f"Dr. {d['full_name']} — {d['specialization']}" for d in all_doctors]
                if not doctor_labels:
                    st.caption("No doctors available to assign.")
                else:
                    with st.form(f"admin_assign_{appt['id']}"):
                        new_doctor_label = st.selectbox("New doctor", doctor_labels, key=f"assign_doctor_{appt['id']}")
                        assign_submitted = st.form_submit_button("Assign doctor")
                    if assign_submitted:
                        new_doctor = all_doctors[doctor_labels.index(new_doctor_label)]
                        _, assign_error = try_request(
                            patch, f"/appointments/{appt['id']}/assign-doctor", {"doctor_id": new_doctor["id"]}
                        )
                        if assign_error:
                            st.error(assign_error)
                        else:
                            st.success("Doctor reassigned.")
                            st.rerun()


def appointment_calendar() -> None:
    st.header("Appointment Calendar")
    st.caption("Interactive calendar of all system appointments with marked days, filter options, and management tools.")

    col1, col2, col3 = st.columns(3)
    with col1:
        status_label = st.selectbox("Status Filter", list(APPOINTMENT_STATUS_FILTER_OPTIONS.keys()), key="calendar_status")
    with col2:
        doctor_search = st.text_input("Filter by doctor name", key="cal_admin_doctor_search")
    with col3:
        patient_search = st.text_input("Filter by patient name", key="cal_admin_patient_search")

    params: dict[str, object] = {"limit": 200}
    status_value = APPOINTMENT_STATUS_FILTER_OPTIONS[status_label]
    if status_value:
        params["appointment_status"] = status_value
    if doctor_search:
        match = _resolve_single_match(doctor_search, list_path="/doctors", label_field="full_name")
        if match is None:
            st.info(f"No doctor matches '{doctor_search}'.")
        else:
            params["doctor_id"] = match[0]
    if patient_search:
        match = _resolve_single_match(patient_search, list_path="/patients", label_field="full_name")
        if match is None:
            st.info(f"No patient matches '{patient_search}'.")
        else:
            params["patient_id"] = match[0]

    page, error = try_request(get, "/appointments", params)
    if error:
        st.error(error)
        return

    appointments = page["items"] if page else []
    doctors_page, doctors_error = try_request(get, "/doctors", {"limit": 100})
    all_doctors = doctors_page["items"] if not doctors_error else []

    render_appointment_calendar(
        appointments,
        role="admin",
        all_doctors=all_doctors,
        key_prefix="admin_cal",
    )


def analytics() -> None:
    st.header("Analytics")
    summary, error = try_request(get, "/analytics/summary", {"days": 30})
    if error:
        st.error(error)
        return

    import plotly.express as px

    col1, col2 = st.columns(2)
    with col1:
        if summary["appointments_by_status"]:
            fig = px.pie(
                summary["appointments_by_status"], names="label", values="count", title="Appointments by Status"
            )
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No appointment data yet.")
    with col2:
        if summary["patients_by_gender"]:
            fig = px.pie(summary["patients_by_gender"], names="label", values="count", title="Patients by Gender")
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No patient data yet.")

    if summary["appointments_by_day"]:
        fig = px.line(
            summary["appointments_by_day"], x="date", y="count", markers=True, title="Appointment Volume (last 30 days)"
        )
        st.plotly_chart(fig, use_container_width=True)

    col3, col4 = st.columns(2)
    with col3:
        if summary["patients_by_blood_group"]:
            fig = px.bar(
                summary["patients_by_blood_group"], x="label", y="count", title="Patients by Blood Group"
            )
            st.plotly_chart(fig, use_container_width=True)
    with col4:
        if summary["doctors_by_specialization"]:
            fig = px.bar(
                summary["doctors_by_specialization"], x="label", y="count", title="Doctors by Specialization"
            )
            st.plotly_chart(fig, use_container_width=True)


def manage_medical_shop() -> None:
    st.header("Medical Shop Management")
    st.caption("Add, view, update, and manage medicines in the shop catalog (Admin Only).")

    with st.expander("➕ Add New Medicine to Shop", expanded=False):
        with st.form("add_medicine_form", clear_on_submit=True):
            col1, col2 = st.columns(2)
            with col1:
                name = st.text_input("Medicine Name*")
                category = st.selectbox(
                    "Category",
                    ["General", "Tablet", "Capsule", "Syrup", "Injection", "Ointment", "Equipment", "Supplements"],
                )
                price = st.number_input("Price ($)*", min_value=0.01, step=0.50, value=10.00)
                stock_quantity = st.number_input("Stock Quantity*", min_value=0, step=1, value=50)
            with col2:
                manufacturer = st.text_input("Manufacturer / Brand (optional)")
                dosage_strength = st.text_input("Dosage / Strength (e.g. 500mg, 10ml)")
                is_available = st.checkbox("Available in Stock", value=True)
                uploaded_image = st.file_uploader("Upload Medicine Image", type=["jpg", "jpeg", "png"])

            description = st.text_area("Description (optional)")
            submitted = st.form_submit_button("Add Medicine to Catalog")

        if submitted:
            if not name:
                st.error("Medicine name is required.")
            else:
                data = {
                    "name": name,
                    "category": category,
                    "price": str(price),
                    "stock_quantity": str(int(stock_quantity)),
                    "manufacturer": manufacturer or "",
                    "dosage_strength": dosage_strength or "",
                    "description": description or "",
                    "is_available": "true" if is_available else "false",
                }
                files = {}
                if uploaded_image is not None:
                    files["image"] = (uploaded_image.name, uploaded_image.getvalue(), uploaded_image.type)

                _, error = try_request(post, "/medicines", data=data, files=files if files else None)
                if error:
                    st.error(error)
                else:
                    st.success(f"Medicine '{name}' added successfully!")
                    st.rerun()

    st.subheader("Medicine Inventory")
    col_s1, col_s2 = st.columns([2, 1])
    with col_s1:
        search = st.text_input("Search medicine by name, category, or manufacturer", key="admin_med_search")
    with col_s2:
        cat_filter = st.selectbox(
            "Filter Category",
            ["All", "General", "Tablet", "Capsule", "Syrup", "Injection", "Ointment", "Equipment", "Supplements"],
            key="admin_med_cat",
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
            col_img, col_info, col_actions = st.columns([1.5, 3, 2.5])
            with col_img:
                if med.get("image_url"):
                    st.image(f"{BASE_URL}/uploads/{med['image_url']}", use_column_width=True)
                else:
                    st.caption("💊 No Image Available")
            with col_info:
                st.subheader(f"{med['name']}")
                st.write(f"**Category**: {med['category']} | **Dosage**: {med.get('dosage_strength') or 'N/A'}")
                st.write(f"**Price**: `${float(med['price']):,.2f}` | **Stock**: `{med['stock_quantity']}` units")
                if med.get("manufacturer"):
                    st.caption(f"Manufacturer: {med['manufacturer']}")
                if med.get("description"):
                    st.write(f"_{med['description']}_")
                status_str = "🟢 In Stock" if med["is_available"] and med["stock_quantity"] > 0 else "🔴 Out of Stock / Disabled"
                st.caption(f"Status: {status_str}")
            with col_actions:
                edit_tab, del_tab = st.tabs(["Edit Data", "Delete"])
                with edit_tab:
                    with st.form(f"edit_med_form_{med['id']}"):
                        e_name = st.text_input("Name", value=med["name"], key=f"e_name_{med['id']}")
                        e_category = st.text_input("Category", value=med["category"], key=f"e_cat_{med['id']}")
                        e_price = st.number_input("Price ($)", min_value=0.01, value=float(med["price"]), step=0.50, key=f"e_price_{med['id']}")
                        e_stock = st.number_input("Stock Quantity", min_value=0, value=int(med["stock_quantity"]), step=1, key=f"e_stock_{med['id']}")
                        e_manufacturer = st.text_input("Manufacturer", value=med.get("manufacturer") or "", key=f"e_mfg_{med['id']}")
                        e_dosage = st.text_input("Dosage Strength", value=med.get("dosage_strength") or "", key=f"e_dose_{med['id']}")
                        e_desc = st.text_area("Description", value=med.get("description") or "", key=f"e_desc_{med['id']}")
                        e_avail = st.checkbox("Available", value=bool(med["is_available"]), key=f"e_avail_{med['id']}")
                        e_img = st.file_uploader("Update Image (optional)", type=["jpg", "jpeg", "png"], key=f"e_img_{med['id']}")
                        e_submitted = st.form_submit_button("Update Medicine")
                    if e_submitted:
                        u_data = {
                            "name": e_name,
                            "category": e_category,
                            "price": str(e_price),
                            "stock_quantity": str(int(e_stock)),
                            "manufacturer": e_manufacturer or "",
                            "dosage_strength": e_dosage or "",
                            "description": e_desc or "",
                            "is_available": "true" if e_avail else "false",
                        }
                        u_files = {}
                        if e_img is not None:
                            u_files["image"] = (e_img.name, e_img.getvalue(), e_img.type)
                        _, u_error = try_request(put, f"/medicines/{med['id']}", data=u_data, files=u_files if u_files else None)
                        if u_error:
                            st.error(u_error)
                        else:
                            st.success("Medicine updated!")
                            st.rerun()
                with del_tab:
                    st.warning("Delete this medicine item?")
                    if st.button("Confirm Delete", key=f"del_med_{med['id']}", type="primary"):
                        _, d_error = try_request(delete_req, f"/medicines/{med['id']}")
                        if d_error:
                            st.error(d_error)
                        else:
                            st.success("Medicine deleted.")
                            st.rerun()
