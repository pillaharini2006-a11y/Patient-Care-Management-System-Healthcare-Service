"""Patient-management business logic (BACKEND_ARCHITECTURE.md §7).

Owns patient-profile self-service and admin-driven lookups/corrections
only. Deliberately does **not** include patient account creation —
unlike doctors (who cannot self-register and need `DoctorService.
create_doctor_account`), patients already have a self-service path
(`AuthService.register_patient`, Module 6); there is no legitimate
"admin creates a patient on their behalf" flow to add here.

Doctor-scoped patient search ("my patients") is also not implemented
here. Module 11 (Appointments) now supplies the doctor-patient
relationship this would need — `AppointmentRepository.doctor_has_treated_patient`
and `.list_by_doctor` (docs/AUTHORIZATION_GUIDE.md §4's relationship-check
pattern) — but building an unrestricted doctor-facing patient search
still isn't this service's job: it belongs to whichever module first
needs a doctor to browse "my patients" as a first-class feature (likely
Module 12, alongside a patient's medical-record list), scoped through
that relationship rather than a raw `PatientRepository` query. Patient
search stays admin-only here in the meantime.
"""

from __future__ import annotations

import uuid as uuid_pkg

from app.core.exceptions import NotFoundError
from app.core.logging import get_logger
from app.models.profile import PatientProfile
from app.models.user import User
from app.repositories.patient_repository import PatientRepository
from app.schemas.patient import PatientProfileAdminUpdate, PatientProfileSelfUpdate

logger = get_logger(__name__)


class PatientService:
    """Patient-profile self-service and admin-lookup use cases.

    Authorization note: `list_patients`/`get_patient` are reachable only
    via `require_admin` routes — admin has unrestricted access to this
    resource per the permission matrix, so no `ensure_owner` call applies.
    `get_my_profile`/`update_my_profile` are inherently self-scoped (no id
    parameter, resolved from `current_user`), so `require_patient`
    (Layer 1) is sufficient — there's no id to guess.
    """

    def __init__(self, *, patient_repository: PatientRepository) -> None:
        """Wire the service to its repository.

        Args:
            patient_repository: Data access for `patient_profiles`.
        """
        self._patients = patient_repository

    def list_patients(self, *, search: str | None, limit: int, offset: int) -> tuple[list[PatientProfile], int]:
        """List patient profiles, optionally text-filtered, paginated (admin-only).

        Args:
            search: Optional name/username/email substring filter.
            limit: Max rows to return.
            offset: Rows to skip.

        Returns:
            A tuple of (page of `PatientProfile` rows, total matching count).
        """
        return self._patients.list_filtered(search=search, limit=limit, offset=offset)

    def get_patient(self, patient_uuid: uuid_pkg.UUID) -> PatientProfile:
        """Fetch one patient profile by its public identifier (admin-only).

        Args:
            patient_uuid: The profile's public UUID.

        Returns:
            The matching `PatientProfile`.

        Raises:
            NotFoundError: If no profile has that UUID.
        """
        profile = self._patients.get_by_uuid(patient_uuid)
        if profile is None:
            raise NotFoundError("Patient not found")
        return profile

    def get_my_profile(self, *, current_user: User) -> PatientProfile:
        """Fetch the calling patient's own profile.

        Args:
            current_user: The authenticated patient.

        Returns:
            The caller's `PatientProfile`.

        Raises:
            NotFoundError: If the account has no patient profile (should
                not happen for a `role == patient` account created via
                `AuthService.register_patient`, but guarded rather than assumed).
        """
        profile = self._patients.get_by_user_id(current_user.id)
        if profile is None:
            raise NotFoundError("Patient profile not found")
        return profile

    def update_my_profile(self, payload: PatientProfileSelfUpdate, *, current_user: User) -> PatientProfile:
        """Apply a partial self-service update to the caller's own profile.

        Args:
            payload: Fields to update — unset fields are left unchanged.
            current_user: The authenticated patient.

        Returns:
            The updated `PatientProfile`.
        """
        profile = self.get_my_profile(current_user=current_user)
        updates = payload.model_dump(exclude_unset=True)
        for field, value in updates.items():
            setattr(profile, field, value)
        self._patients.db.commit()
        logger.info("patient_profile_updated", user_id=current_user.id, fields=list(updates.keys()))
        return profile

    def update_patient_profile(self, patient_uuid: uuid_pkg.UUID, payload: PatientProfileAdminUpdate) -> PatientProfile:
        """Apply a partial admin-driven update to any patient's profile.

        Args:
            patient_uuid: The profile's public UUID.
            payload: Fields to update, including `date_of_birth` — unset
                fields are left unchanged.

        Returns:
            The updated `PatientProfile`.

        Raises:
            NotFoundError: If no profile has that UUID.
        """
        profile = self.get_patient(patient_uuid)
        updates = payload.model_dump(exclude_unset=True)
        for field, value in updates.items():
            setattr(profile, field, value)
        self._patients.db.commit()
        logger.info("patient_profile_admin_updated", patient_id=profile.id, fields=list(updates.keys()))
        return profile
