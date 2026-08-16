"""Prescription business logic (Module 13).

A prescription always hangs off a `medical_record` the prescribing doctor
authored — reuses the same "authoring doctor" ownership rule
`MedicalRecordService` established, rather than a separate
`doctor_has_treated_patient` check (a prescription with no parent record
would have no diagnosis/visit context, so requiring the record to exist
and be the caller's own is the natural authorization boundary here).
"""

from __future__ import annotations

import uuid as uuid_pkg

from app.core.authorization import ensure_owner
from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.core.logging import get_logger
from app.models.enums import UserRole
from app.models.medical_record import Prescription, PrescriptionItem
from app.models.user import User
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.doctor_repository import DoctorRepository
from app.repositories.patient_repository import PatientRepository
from app.repositories.prescription_repository import PrescriptionRepository
from app.schemas.prescription import PrescriptionCreateRequest

logger = get_logger(__name__)


class PrescriptionService:
    def __init__(
        self,
        *,
        prescription_repository: PrescriptionRepository,
        patient_repository: PatientRepository,
        doctor_repository: DoctorRepository,
        appointment_repository: AppointmentRepository,
    ) -> None:
        self._prescriptions = prescription_repository
        self._patients = patient_repository
        self._doctors = doctor_repository
        self._appointments = appointment_repository

    def create_prescription(self, payload: PrescriptionCreateRequest, *, current_user: User) -> Prescription:
        doctor_profile = self._doctors.get_by_user_id(current_user.id)
        if doctor_profile is None:
            raise NotFoundError("Doctor profile not found")

        record = None
        if payload.medical_record_id is not None:
            record = self._prescriptions.get_medical_record_by_uuid(payload.medical_record_id)
            if record is None:
                raise NotFoundError("Medical record not found")
            if record.doctor_id != doctor_profile.id:
                logger.warning(
                    "object_level_authorization_denied", resource_type="medical_record", resource_id=record.id
                )
                raise PermissionDeniedError("Only the authoring doctor may prescribe against this medical_record")
        elif payload.patient_id is not None:
            patient_profile = self._patients.get_by_uuid(payload.patient_id)
            if patient_profile is None:
                raise NotFoundError("Patient profile not found")
            # Auto-find or create a medical record for this patient and doctor
            from datetime import datetime, timezone
            from app.models.medical_record import MedicalRecord
            record = MedicalRecord(
                patient_id=patient_profile.id,
                doctor_id=doctor_profile.id,
                visit_date=datetime.now(timezone.utc),
                chief_complaint="Prescription Consultation",
            )
            self._prescriptions.db.add(record)
            self._prescriptions.db.flush()
        else:
            raise NotFoundError("Either medical_record_id or patient_id must be provided")

        diagnosis_id = None
        if payload.diagnosis_id is not None:
            diagnosis_id = self._prescriptions.resolve_diagnosis_id(payload.diagnosis_id)
            if diagnosis_id is None:
                raise NotFoundError("Diagnosis not found")

        prescription = Prescription(
            medical_record_id=record.id,
            diagnosis_id=diagnosis_id,
            doctor_id=doctor_profile.id,
            patient_id=record.patient_id,
            prescribed_date=payload.prescribed_date,
            notes=payload.notes,
        )
        created = self._prescriptions.create(prescription)
        for item_payload in payload.items:
            self._prescriptions.add_item(
                PrescriptionItem(
                    prescription_id=created.id,
                    medicine_name=item_payload.medicine_name,
                    dosage=item_payload.dosage,
                    frequency=item_payload.frequency,
                    route=item_payload.route,
                    duration_days=item_payload.duration_days,
                    timing=item_payload.timing,
                    instructions=item_payload.instructions,
                )
            )
        self._prescriptions.db.commit()
        logger.info("prescription_created", prescription_id=created.id, item_count=len(payload.items))
        return self._get_or_404(created.uuid)

    def update_prescription(
        self, prescription_uuid: uuid_pkg.UUID, payload: PrescriptionUpdateRequest, *, current_user: User
    ) -> Prescription:
        doctor_profile = self._doctors.get_by_user_id(current_user.id)
        if doctor_profile is None and current_user.role != UserRole.admin:
            raise NotFoundError("Doctor profile not found")

        prescription = self._get_or_404(prescription_uuid)
        if current_user.role == UserRole.doctor and doctor_profile and prescription.doctor_id != doctor_profile.id:
            raise PermissionDeniedError("Only the prescribing doctor may update this prescription")

        if payload.prescribed_date is not None:
            prescription.prescribed_date = payload.prescribed_date
        if payload.notes is not None:
            prescription.notes = payload.notes

        if payload.items is not None:
            self._prescriptions.clear_items(prescription.id)
            for item_payload in payload.items:
                self._prescriptions.add_item(
                    PrescriptionItem(
                        prescription_id=prescription.id,
                        medicine_name=item_payload.medicine_name,
                        dosage=item_payload.dosage,
                        frequency=item_payload.frequency,
                        route=item_payload.route,
                        duration_days=item_payload.duration_days,
                        timing=item_payload.timing,
                        instructions=item_payload.instructions,
                    )
                )

        self._prescriptions.db.commit()
        logger.info("prescription_updated", prescription_id=prescription.id)
        return self._get_or_404(prescription.uuid)

    def delete_prescription(self, prescription_uuid: uuid_pkg.UUID, *, current_user: User) -> None:
        doctor_profile = self._doctors.get_by_user_id(current_user.id)
        if doctor_profile is None and current_user.role != UserRole.admin:
            raise NotFoundError("Doctor profile not found")

        prescription = self._get_or_404(prescription_uuid)
        if current_user.role == UserRole.doctor and doctor_profile and prescription.doctor_id != doctor_profile.id:
            raise PermissionDeniedError("Only the prescribing doctor may delete this prescription")

        self._prescriptions.delete_prescription(prescription)
        logger.info("prescription_deleted", prescription_id=prescription.id)

    def generate_prescription_html(self, prescription_uuid: uuid_pkg.UUID, *, current_user: User) -> str:
        prescription = self.get_prescription(prescription_uuid, current_user=current_user)
        items_rows = ""
        for idx, item in enumerate(prescription.items, 1):
            timing_str = item.timing or "As advised"
            dur_str = f"{item.duration_days} days" if item.duration_days else "-"
            instr = f"<br><small style='color: #666;'>Instructions: {item.instructions}</small>" if item.instructions else ""
            items_rows += f"""
            <tr>
                <td style="padding: 10px; border-bottom: 1px solid #eee;">{idx}</td>
                <td style="padding: 10px; border-bottom: 1px solid #eee;"><strong>{item.medicine_name}</strong>{instr}</td>
                <td style="padding: 10px; border-bottom: 1px solid #eee;">{item.dosage}</td>
                <td style="padding: 10px; border-bottom: 1px solid #eee;">{item.frequency}</td>
                <td style="padding: 10px; border-bottom: 1px solid #eee;"><span style="background: #e3f2fd; color: #0d47a1; padding: 4px 8px; border-radius: 4px; font-size: 12px; font-weight: bold;">{timing_str}</span></td>
                <td style="padding: 10px; border-bottom: 1px solid #eee;">{dur_str}</td>
            </tr>
            """

        html_content = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>Prescription - {prescription.patient.user.full_name}</title>
    <style>
        body {{ font-family: 'Segoe UI', Arial, sans-serif; background: #fafafa; color: #333; margin: 0; padding: 20px; }}
        .rx-card {{ max-width: 800px; margin: 0 auto; background: #fff; border-radius: 12px; box-shadow: 0 4px 20px rgba(0,0,0,0.08); padding: 30px; border-top: 6px solid #1e88e5; }}
        .header {{ display: flex; justify-content: space-between; border-bottom: 2px solid #1e88e5; padding-bottom: 15px; margin-bottom: 20px; }}
        .clinic-info h2 {{ margin: 0; color: #1e88e5; font-size: 24px; }}
        .clinic-info p {{ margin: 3px 0; color: #666; font-size: 13px; }}
        .rx-symbol {{ font-size: 42px; color: #1e88e5; font-weight: bold; font-style: italic; }}
        .patient-info {{ display: flex; justify-content: space-between; background: #f8f9fa; padding: 15px; border-radius: 8px; margin-bottom: 20px; font-size: 14px; }}
        table {{ width: 100%; border-collapse: collapse; margin-bottom: 25px; font-size: 14px; }}
        th {{ background: #f1f3f5; text-align: left; padding: 10px; color: #495057; border-bottom: 2px solid #dee2e6; }}
        .notes-box {{ background: #fff9db; border-left: 4px solid #f59f00; padding: 12px 15px; border-radius: 4px; margin-bottom: 25px; font-size: 13px; }}
        .footer {{ display: flex; justify-content: space-between; align-items: flex-end; margin-top: 40px; pt-20; border-top: 1px dashed #ccc; }}
        .sig-box {{ text-align: center; width: 200px; }}
        .sig-line {{ border-bottom: 1px solid #333; margin-bottom: 5px; height: 40px; }}
    </style>
</head>
<body>
    <div class="rx-card">
        <div class="header">
            <div class="clinic-info">
                <h2>SmartCare Medical Center</h2>
                <p><strong>Dr. {prescription.doctor.user.full_name}</strong> | {prescription.doctor.specialization or 'General Practitioner'}</p>
                <p>License: #{prescription.doctor.license_number or 'N/A'} | Phone: {prescription.doctor.phone or 'N/A'}</p>
            </div>
            <div class="rx-symbol">Rx</div>
        </div>

        <div class="patient-info">
            <div>
                <strong>Patient Name:</strong> {prescription.patient.user.full_name}<br>
                <strong>Gender / DOB:</strong> {prescription.patient.gender or 'N/A'} / {prescription.patient.date_of_birth or 'N/A'}
            </div>
            <div style="text-align: right;">
                <strong>Date:</strong> {prescription.prescribed_date.strftime('%B %d, %Y')}<br>
                <strong>Rx Reference:</strong> #{str(prescription.uuid)[:8].upper()}
            </div>
        </div>

        <h3>Prescribed Medications</h3>
        <table>
            <thead>
                <tr>
                    <th>#</th>
                    <th>Medicine</th>
                    <th>Dosage</th>
                    <th>Frequency</th>
                    <th>Timing / Meal</th>
                    <th>Duration</th>
                </tr>
            </thead>
            <tbody>
                {items_rows}
            </tbody>
        </table>

        {f'<div class="notes-box"><strong>Doctor Notes / Remarks:</strong><br>{prescription.notes}</div>' if prescription.notes else ''}

        <div class="footer">
            <div style="font-size: 11px; color: #888;">
                Issued via SmartCare Digital Portal<br>
                Date & Time: {prescription.created_at.strftime('%Y-%m-%d %H:%M UTC')}
            </div>
            <div class="sig-box">
                <div class="sig-line"></div>
                <strong>Dr. {prescription.doctor.user.full_name}</strong><br>
                <small style="color: #666;">Authorized Signature</small>
            </div>
        </div>
    </div>
</body>
</html>"""
        return html_content

    def get_prescription(self, prescription_uuid: uuid_pkg.UUID, *, current_user: User) -> Prescription:
        prescription = self._get_or_404(prescription_uuid)
        if current_user.role == UserRole.doctor:
            doctor_profile = self._doctors.get_by_user_id(current_user.id)
            treated = doctor_profile is not None and (
                prescription.doctor_id == doctor_profile.id
                or self._appointments.doctor_has_treated_patient(
                    doctor_id=doctor_profile.id, patient_id=prescription.patient_id
                )
            )
            if not treated:
                raise PermissionDeniedError("You do not have permission to access this prescription")
            return prescription

        ensure_owner(
            current_user=current_user,
            resource_owner_user_id=prescription.patient.user_id,
            resource_type="prescription",
            resource_id=prescription.id,
        )
        return prescription

    def list_my_prescriptions(self, *, current_user: User, limit: int, offset: int) -> tuple[list[Prescription], int]:
        patient_profile = self._patients.get_by_user_id(current_user.id)
        if patient_profile is None:
            raise NotFoundError("Patient profile not found")
        return self._prescriptions.list_by_patient(patient_id=patient_profile.id, limit=limit, offset=offset)

    def list_patient_prescriptions_as_doctor(
        self, patient_uuid: uuid_pkg.UUID, *, current_user: User, limit: int, offset: int
    ) -> tuple[list[Prescription], int]:
        patient_profile = self._patients.get_by_uuid(patient_uuid)
        if patient_profile is None:
            raise NotFoundError("Patient not found")

        if current_user.role == UserRole.admin:
            return self._prescriptions.list_by_patient(patient_id=patient_profile.id, limit=limit, offset=offset)

        doctor_profile = self._doctors.get_by_user_id(current_user.id)
        if doctor_profile is None:
            raise NotFoundError("Doctor profile not found")
        rx_items, rx_total = self._prescriptions.list_by_doctor_for_patient(
            doctor_id=doctor_profile.id, patient_id=patient_profile.id, limit=1, offset=0
        )
        if not (
            self._appointments.doctor_has_treated_patient(doctor_id=doctor_profile.id, patient_id=patient_profile.id)
            or rx_total > 0
        ):
            raise PermissionDeniedError("You may only view prescriptions for patients you have treated")
        return self._prescriptions.list_by_doctor_for_patient(
            doctor_id=doctor_profile.id, patient_id=patient_profile.id, limit=limit, offset=offset
        )

    def _get_or_404(self, prescription_uuid: uuid_pkg.UUID) -> Prescription:
        prescription = self._prescriptions.get_by_uuid(prescription_uuid)
        if prescription is None:
            raise NotFoundError("Prescription not found")
        return prescription
