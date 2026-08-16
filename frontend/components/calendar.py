"""Reusable Interactive Appointment Calendar Component.

Renders a month-view visual grid with marked appointment days, status badges,
day selection, and detailed time-slot schedule cards tailored per role (patient, doctor, admin).
"""

from __future__ import annotations

import calendar
from datetime import date, datetime
from typing import Any

import streamlit as st

from components.cards import appointment_status_label
from utils.api import patch, post, try_request

# Doctor status transitions matching doctor.py
_DOCTOR_NEXT_ACTIONS: dict[str, list[tuple[str, str]]] = {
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

_STATUS_COLORS: dict[str, str] = {
    "scheduled": "#3b82f6",   # Blue
    "confirmed": "#10b981",   # Green
    "checked_in": "#8b5cf6",  # Purple
    "completed": "#059669",   # Dark Green
    "cancelled": "#ef4444",   # Red
    "no_show": "#f59e0b",     # Amber
    "rescheduled": "#ec4899", # Pink
}


def _get_status_dot(status: str) -> str:
    color = _STATUS_COLORS.get(status, "#9ca3af")
    return f"<span style='display:inline-block; width:8px; height:8px; border-radius:50%; background-color:{color}; margin-right:3px;'></span>"


def render_appointment_calendar(
    appointments: list[dict[str, Any]],
    role: str,
    *,
    all_doctors: list[dict[str, Any]] | None = None,
    key_prefix: str = "calendar",
) -> None:
    """Render an interactive visual appointment calendar with day markers and detailed agenda.

    Args:
        appointments: Raw appointment records from API.
        role: "patient", "doctor", or "admin".
        all_doctors: Doctor list (needed for Admin re-assigning doctor).
        key_prefix: Streamlit key prefix to avoid widget key collisions.
    """
    today = date.today()

    # Session state for selected month/year and selected date
    curr_month_key = f"{key_prefix}_year_month"
    selected_date_key = f"{key_prefix}_selected_date"

    if curr_month_key not in st.session_state:
        st.session_state[curr_month_key] = (today.year, today.month)

    if selected_date_key not in st.session_state:
        st.session_state[selected_date_key] = today.isoformat()

    cur_year, cur_month = st.session_state[curr_month_key]

    # Month navigation bar
    col_prev, col_title, col_next, col_today = st.columns([1, 4, 1, 1])

    with col_prev:
        if st.button("◀ Prev", key=f"{key_prefix}_prev_month", use_container_width=True):
            if cur_month == 1:
                st.session_state[curr_month_key] = (cur_year - 1, 12)
            else:
                st.session_state[curr_month_key] = (cur_year, cur_month - 1)
            st.rerun()

    with col_title:
        month_name = calendar.month_name[cur_month]
        st.markdown(
            f"<h3 style='text-align: center; margin: 0; padding-top: 4px; color: #f8fafc;'>"
            f"📅 {month_name} {cur_year}</h3>",
            unsafe_allow_html=True,
        )

    with col_next:
        if st.button("Next ▶", key=f"{key_prefix}_next_month", use_container_width=True):
            if cur_month == 12:
                st.session_state[curr_month_key] = (cur_year + 1, 1)
            else:
                st.session_state[curr_month_key] = (cur_year, cur_month + 1)
            st.rerun()

    with col_today:
        if st.button("Today", key=f"{key_prefix}_go_today", use_container_width=True):
            st.session_state[curr_month_key] = (today.year, today.month)
            st.session_state[selected_date_key] = today.isoformat()
            st.rerun()

    # Index appointments by date (YYYY-MM-DD)
    appts_by_date: dict[str, list[dict[str, Any]]] = {}
    for appt in appointments:
        if "scheduled_at" in appt and appt["scheduled_at"]:
            d_str = appt["scheduled_at"][:10]
            appts_by_date.setdefault(d_str, []).append(appt)

    # Summary metrics & Today's Live Schedule Banner
    month_appts = [
        a for a in appointments
        if "scheduled_at" in a and a["scheduled_at"] and a["scheduled_at"][:7] == f"{cur_year:04d}-{cur_month:02d}"
    ]
    total_month = len(month_appts)
    upcoming_month = sum(1 for a in month_appts if a.get("status") in ("scheduled", "confirmed", "rescheduled", "checked_in"))
    completed_month = sum(1 for a in month_appts if a.get("status") == "completed")

    mcol1, mcol2, mcol3 = st.columns(3)
    with mcol1:
        st.caption(f"**Total in {month_name}:** {total_month}")
    with mcol2:
        st.caption(f"**Upcoming / Active:** {upcoming_month}")
    with mcol3:
        st.caption(f"**Completed:** {completed_month}")

    # Today's Highlighted Live Schedule Box
    today_str = today.isoformat()
    todays_appts = appts_by_date.get(today_str, [])
    todays_appts.sort(key=lambda x: x.get("scheduled_at", ""))

    with st.expander(f"📍 TODAY'S LIVE SCHEDULE ({today.strftime('%B %d, %Y')}) — {len(todays_appts)} Appointment(s)", expanded=bool(todays_appts)):
        if not todays_appts:
            st.info("No appointments scheduled for today.")
        else:
            for ta in todays_appts:
                try:
                    t_str = datetime.fromisoformat(ta["scheduled_at"]).strftime("%I:%M %p")
                except Exception:
                    t_str = ta.get("scheduled_at", "")[11:16]
                p_name = ta.get("patient_name") or "Patient"
                d_name = ta.get("doctor_name") or "Doctor"
                st.markdown(
                    f"<div style='background: #1e293b; border-left: 4px solid #3b82f6; padding: 10px 14px; border-radius: 6px; margin-bottom: 6px; color: white; font-size: 14px;'>"
                    f"⏰ <b style='color: #60a5fa;'>{t_str}</b> — 🩺 <b>Dr. {d_name}</b> appointment with 👤 <b>{p_name}</b> &nbsp;|&nbsp; Status: <code>{appointment_status_label(ta.get('status', 'scheduled'))}</code>"
                    f"</div>",
                    unsafe_allow_html=True,
                )

    st.markdown("<div style='margin-bottom: 8px;'></div>", unsafe_allow_html=True)

    # Days Header (Mon, Tue, Wed, Thu, Fri, Sat, Sun)
    headers = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    cols = st.columns(7)
    for idx, header in enumerate(headers):
        cols[idx].markdown(
            f"<div style='text-align: center; font-weight: 600; color: #94a3b8; "
            f"border-bottom: 2px solid #334155; padding-bottom: 4px;'>{header}</div>",
            unsafe_allow_html=True,
        )

    # Generate Calendar Grid
    cal_matrix = calendar.monthcalendar(cur_year, cur_month)
    sel_date_str = st.session_state[selected_date_key]

    for week_idx, week in enumerate(cal_matrix):
        w_cols = st.columns(7)
        for day_idx, day_num in enumerate(week):
            with w_cols[day_idx]:
                if day_num == 0:
                    st.markdown("<div style='height: 48px;'></div>", unsafe_allow_html=True)
                else:
                    d_str = f"{cur_year:04d}-{cur_month:02d}-{day_num:02d}"
                    d_appts = appts_by_date.get(d_str, [])

                    is_sel = (d_str == sel_date_str)
                    is_tod = (d_str == today.isoformat())

                    count_badge = ""
                    if d_appts:
                        count_badge = f" ({len(d_appts)})"

                    # Day Button Label
                    btn_label = f"{day_num}{count_badge}"
                    if is_tod and is_sel:
                        btn_label = f"★ {day_num}{count_badge}"
                    elif is_tod:
                        btn_label = f"📍 {day_num}{count_badge}"
                    elif is_sel:
                        btn_label = f"▶ {day_num}{count_badge}"

                    btn_type = "primary" if (is_sel or (d_appts and is_tod)) else "secondary"

                    if st.button(
                        btn_label,
                        key=f"{key_prefix}_day_{cur_year}_{cur_month}_{day_num}",
                        use_container_width=True,
                        type=btn_type,
                    ):
                        st.session_state[selected_date_key] = d_str
                        st.rerun()

                    # Previews & dot indicators below day button
                    if d_appts:
                        dots_html = "".join([_get_status_dot(a.get("status", "")) for a in d_appts[:4]])
                        first_appt = d_appts[0]
                        try:
                            f_time = datetime.fromisoformat(first_appt["scheduled_at"]).strftime("%I:%M%p").lstrip("0")
                        except Exception:
                            f_time = "Appt"
                        f_doc = first_appt.get("doctor_name", "").split()[-1] if first_appt.get("doctor_name") else ""
                        f_pat = first_appt.get("patient_name", "").split()[0] if first_appt.get("patient_name") else ""
                        snippet = f"{f_time} Dr.{f_doc}" if role == "patient" else (f"{f_time} {f_pat}" if role == "doctor" else f"{f_time} {f_doc}↔{f_pat}")
                        
                        st.markdown(
                            f"<div style='text-align: center; margin-top: -4px; line-height: 1; font-size: 10px; color: #60a5fa; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;'>"
                            f"{dots_html}<br><span>{snippet}</span>"
                            f"</div>",
                            unsafe_allow_html=True,
                        )

    st.divider()

    # Agenda Section for Selected Date
    try:
        parsed_sel_date = date.fromisoformat(sel_date_str)
        formatted_date_header = parsed_sel_date.strftime("%A, %B %d, %Y")
    except ValueError:
        formatted_date_header = sel_date_str

    selected_day_appts = appts_by_date.get(sel_date_str, [])
    selected_day_appts.sort(key=lambda x: x.get("scheduled_at", ""))

    st.subheader(f"📅 Appointments for {formatted_date_header}")

    if not selected_day_appts:
        st.info(f"No appointments scheduled on {formatted_date_header}.")
        return

    st.caption(f"{len(selected_day_appts)} appointment(s) on this date.")

    # Render appointment detail cards
    for appt in selected_day_appts:
        time_str = "N/A"
        if appt.get("scheduled_at"):
            try:
                time_str = datetime.fromisoformat(appt["scheduled_at"]).strftime("%I:%M %p")
            except ValueError:
                time_str = appt["scheduled_at"][11:16]

        status_lbl = appointment_status_label(appt.get("status", "scheduled"))
        dur = appt.get("duration_minutes", 30)
        pat_name = appt.get("patient_name") or "Patient"
        doc_name = appt.get("doctor_name") or "Doctor"
        spec = appt.get("specialization") or ""
        spec_str = f" ({spec})" if spec else ""

        with st.container(border=True):
            col_info, col_status = st.columns([3, 1])

            with col_info:
                st.markdown(f"### ⏰ `{time_str}` — Dr. {doc_name}{spec_str} appointment with {pat_name}")
                st.caption(f"Duration: `{dur} mins` | Scheduled Time Slot: `{time_str}`")

                if appt.get("reason"):
                    st.write(f"**Reason for Visit:** {appt['reason']}")
                if appt.get("cancellation_reason"):
                    st.caption(f"❌ Cancellation Reason: {appt['cancellation_reason']}")

            with col_status:
                st.markdown(f"**Status:**")
                st.markdown(f"`{status_lbl}`")

            # Actions per role
            if role == "patient":
                cancellable = ("scheduled", "confirmed", "rescheduled")
                if appt.get("status") in cancellable:
                    with st.expander("Cancel Appointment"):
                        with st.form(f"{key_prefix}_pat_cancel_{appt['id']}"):
                            c_reason = st.text_input("Reason for cancellation", key=f"{key_prefix}_pcr_{appt['id']}")
                            c_sub = st.form_submit_button("Confirm Cancel")
                        if c_sub:
                            _, err = try_request(
                                post, f"/appointments/{appt['id']}/cancel", {"cancellation_reason": c_reason or None}
                            )
                            if err:
                                st.error(err)
                            else:
                                st.success("Appointment cancelled.")
                                st.rerun()

            elif role == "doctor":
                actions = _DOCTOR_NEXT_ACTIONS.get(appt.get("status", ""), [])
                if actions:
                    act_cols = st.columns(len(actions))
                    for col, (target_status, label) in zip(act_cols, actions):
                        with col:
                            if st.button(label, key=f"{key_prefix}_doc_st_{target_status}_{appt['id']}", use_container_width=True):
                                _, error = try_request(patch, f"/appointments/{appt['id']}/status", {"status": target_status})
                                if error:
                                    st.error(error)
                                else:
                                    st.rerun()

                with st.expander("📝 Consultation Notes"):
                    with st.form(f"{key_prefix}_doc_notes_{appt['id']}"):
                        notes_val = st.text_area("Notes", value=appt.get("consultation_notes") or "", key=f"{key_prefix}_dn_txt_{appt['id']}")
                        n_sub = st.form_submit_button("Save Notes")
                    if n_sub:
                        _, error = try_request(patch, f"/appointments/{appt['id']}/notes", {"consultation_notes": notes_val})
                        if error:
                            st.error(error)
                        else:
                            st.success("Notes saved.")
                            st.rerun()

            elif role == "admin":
                adm_cancel, adm_resched, adm_assign = st.tabs(["Cancel", "Reschedule", "Reassign Doctor"])

                with adm_cancel:
                    with st.form(f"{key_prefix}_adm_cancel_{appt['id']}"):
                        reason = st.text_input("Cancellation reason (optional)", key=f"{key_prefix}_acr_{appt['id']}")
                        cancel_submitted = st.form_submit_button("Cancel Appointment")
                    if cancel_submitted:
                        _, cancel_error = try_request(
                            post, f"/appointments/{appt['id']}/cancel", {"cancellation_reason": reason or None}
                        )
                        if cancel_error:
                            st.error(cancel_error)
                        else:
                            st.success("Appointment cancelled.")
                            st.rerun()

                with adm_resched:
                    with st.form(f"{key_prefix}_adm_resched_{appt['id']}"):
                        rcol1, rcol2 = st.columns(2)
                        with rcol1:
                            new_date = st.date_input("New date", min_value=date.today(), key=f"{key_prefix}_rd_{appt['id']}")
                        with rcol2:
                            new_time = st.time_input("New time", key=f"{key_prefix}_rt_{appt['id']}")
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

                with adm_assign:
                    doctors_list = all_doctors or []
                    doctor_labels = [f"Dr. {d['full_name']} — {d['specialization']}" for d in doctors_list]
                    if not doctor_labels:
                        st.caption("No doctors available to assign.")
                    else:
                        with st.form(f"{key_prefix}_adm_assign_{appt['id']}"):
                            new_doctor_label = st.selectbox("New doctor", doctor_labels, key=f"{key_prefix}_ad_{appt['id']}")
                            assign_submitted = st.form_submit_button("Assign Doctor")
                        if assign_submitted:
                            new_doctor = doctors_list[doctor_labels.index(new_doctor_label)]
                            _, assign_error = try_request(
                                patch, f"/appointments/{appt['id']}/assign-doctor", {"doctor_id": new_doctor["id"]}
                            )
                            if assign_error:
                                st.error(assign_error)
                            else:
                                st.success("Doctor reassigned.")
                                st.rerun()
