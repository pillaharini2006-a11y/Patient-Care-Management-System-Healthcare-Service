"""Doctor-management business logic (BACKEND_ARCHITECTURE.md §7).

Owns the doctor directory, doctor-onboarding (admin-driven `User` +
`DoctorProfile` creation), and profile self-service/admin updates.
"my patients" derivation (BACKEND_ARCHITECTURE.md §7's `DoctorService`
responsibility list) is still not implemented here — Module 11
(Appointments) now provides the primitive it would need
(`AppointmentRepository.doctor_has_treated_patient`,
`AppointmentRepository.list_by_doctor`), but the roster feature itself
(a doctor-scoped patient search/listing page) is deferred to whichever
module actually needs it first (likely Module 12, alongside a patient's
medical-record list), per docs/AUTHORIZATION_GUIDE.md §4's
relationship-check pattern.
"""

from __future__ import annotations

import uuid as uuid_pkg

from app.core.exceptions import ConflictError, NotFoundError
from app.core.logging import get_logger
from app.core.security import hash_password
from app.models.enums import UserRole
from app.models.profile import DoctorProfile
from app.models.user import User
from app.repositories.doctor_repository import DoctorRepository
from app.repositories.user_repository import UserRepository
from app.schemas.doctor import AdminDoctorCreateRequest, DoctorProfileAdminUpdate, DoctorProfileSelfUpdate
from app.services.email_service import EmailService

logger = get_logger(__name__)


class DoctorService:
    """Doctor-directory and doctor-account use cases."""

    def __init__(
        self,
        *,
        doctor_repository: DoctorRepository,
        user_repository: UserRepository,
        email_service: EmailService | None = None,
    ) -> None:
        """Wire the service to its repositories and email service.

        Args:
            doctor_repository: Data access for `doctor_profiles`.
            user_repository: Data access for `users`.
            email_service: Service for sending SMTP notifications.
        """
        self._doctors = doctor_repository
        self._users = user_repository
        self._email_service = email_service or EmailService()

    def list_doctors(
        self, *, specialization: str | None = None, search: str | None = None, limit: int = 10, offset: int = 0
    ) -> tuple[list[DoctorProfile], int]:
        """List doctor profiles with optional filters, paginated."""
        return self._doctors.list_filtered(specialization=specialization, search=search, limit=limit, offset=offset)

    def get_doctor(self, doctor_uuid: uuid_pkg.UUID) -> DoctorProfile:
        """Fetch one doctor profile by its public identifier."""
        profile = self._doctors.get_by_uuid(doctor_uuid)
        if profile is None:
            raise NotFoundError("Doctor not found")
        return profile

    def get_my_profile(self, *, current_user: User) -> DoctorProfile:
        """Fetch the calling doctor's own profile."""
        profile = self._doctors.get_by_user_id(current_user.id)
        if profile is None:
            raise NotFoundError("Doctor profile not found")
        return profile

    def create_doctor_account(self, payload: AdminDoctorCreateRequest) -> DoctorProfile:
        """Create a new doctor account and its profile (admin-only).

        Args:
            payload: Validated doctor-onboarding payload.

        Returns:
            The newly created `DoctorProfile`, with `.user` populated.

        Raises:
            ConflictError: If the username, email, or license number is
                already registered.
        """
        if self._users.username_exists(payload.username):
            raise ConflictError("Username already exists")
        if self._users.email_exists(payload.email):
            raise ConflictError("Email already registered")
        if self._doctors.license_number_exists(payload.license_number):
            raise ConflictError("License number already registered")

        user = self._users.create(
            User(
                full_name=payload.full_name,
                username=payload.username,
                email=payload.email,
                hashed_password=hash_password(payload.password),
                role=UserRole.doctor,
                is_active=True,
            )
        )
        profile = DoctorProfile(
            user_id=user.id,
            specialization=payload.specialization,
            license_number=payload.license_number,
            years_of_experience=payload.years_of_experience,
            consultation_fee=payload.consultation_fee,
            phone=payload.phone,
            qualification=payload.qualification,
            bio=payload.bio,
        )
        profile.user = user  # populate the relationship in-memory, avoiding a lazy-load on the response DTO
        self._users.db.add(profile)
        self._users.db.commit()
        logger.info("doctor_account_created", user_id=user.id, username=user.username)

        # Trigger automatic credentials email dispatch
        if self._email_service:
            sent_ok, msg = self._email_service.send_doctor_credentials_email(
                to_email=payload.email,
                doctor_name=payload.full_name,
                username=payload.username,
                password=payload.password,
                specialization=payload.specialization,
            )
            logger.info("doctor_credentials_email_dispatch", user_id=user.id, email_sent=sent_ok, detail=msg)

        return profile


    def update_my_profile(self, payload: DoctorProfileSelfUpdate, *, current_user: User) -> DoctorProfile:
        """Apply a partial self-service update to the caller's own profile.

        Args:
            payload: Fields to update — unset fields are left unchanged.
            current_user: The authenticated doctor.

        Returns:
            The updated `DoctorProfile`.
        """
        profile = self.get_my_profile(current_user=current_user)
        updates = payload.model_dump(exclude_unset=True)
        for field, value in updates.items():
            setattr(profile, field, value)
        self._users.db.commit()
        logger.info("doctor_profile_updated", user_id=current_user.id, fields=list(updates.keys()))
        return profile

    def update_doctor_profile(self, doctor_uuid: uuid_pkg.UUID, payload: DoctorProfileAdminUpdate) -> DoctorProfile:
        """Apply a partial admin-driven update to any doctor's profile.

        Args:
            doctor_uuid: The profile's public UUID.
            payload: Fields to update, including `license_number` — unset
                fields are left unchanged.

        Returns:
            The updated `DoctorProfile`.

        Raises:
            NotFoundError: If no profile has that UUID.
            ConflictError: If the new license number is already registered
                to a different doctor.
        """
        profile = self.get_doctor(doctor_uuid)
        updates = payload.model_dump(exclude_unset=True)

        new_license = updates.get("license_number")
        if (
            new_license is not None
            and new_license != profile.license_number
            and self._doctors.license_number_exists(new_license)
        ):
            raise ConflictError("License number already registered")

        for field, value in updates.items():
            setattr(profile, field, value)
        self._users.db.commit()
        logger.info("doctor_profile_admin_updated", doctor_id=profile.id, fields=list(updates.keys()))
        return profile
