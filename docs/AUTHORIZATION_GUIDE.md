# Authorization Guide — How Every Future Module Must Enforce It

**Audience:** whoever builds Module 8 onward (Users, Doctors, Patients, Appointments, Medical Records, AI Assistant, ...).
**Status:** the two primitives this guide covers are implemented and tested (Module 6/7). Nothing here is aspirational — every pattern below is backed by a passing test you can point to.

This is not a repeat of `ARCHITECTURE.md` §5 or `BACKEND_ARCHITECTURE.md` §5 — those explain *why* the system has two authorization layers. This guide is the *how*: which function to call, where, with a worked example of the one mistake that's easy to make.

---

## 1. The two layers, and where each one lives

| Layer | Question it answers | Lives in | Primitive |
|---|---|---|---|
| **1 — Route-level RBAC** | "Can this *role* ever call this endpoint?" | `app/api/v1/deps.py` | `require_admin`, `require_doctor`, `require_patient`, `require_admin_or_doctor`, or `require_role(*roles)` |
| **2 — Object-level authorization** | "Does this *specific object* belong to this caller?" | Service layer, per module | `app/core/authorization.ensure_owner` |

Layer 1 alone is never enough. It stops a patient from calling a doctor-only endpoint; it does **not** stop one doctor from fetching another doctor's patient by guessing an id, because it never looks at *which* object is being requested. Every endpoint that returns or mutates a specific row (an appointment, a medical record, a profile) needs both layers.

## 2. Layer 1 — guarding a route

Use the pre-built guards from `app.api.v1.deps` — don't call `require_role(...)` ad hoc in a new module; the pre-built ones exist specifically so the same role sets can't drift or typo across 15+ future endpoints.

```python
from fastapi import APIRouter, Depends
from app.api.v1.deps import require_admin, require_doctor, require_patient
from app.models.user import User

router = APIRouter(prefix="/appointments", tags=["appointments"])

@router.get("/mine")
def list_my_appointments(current_user: User = Depends(require_patient)) -> ...:
    ...

@router.post("/{appointment_id}/status")
def update_status(appointment_id: str, current_user: User = Depends(require_doctor)) -> ...:
    ...

@router.get("/all")
def list_all_appointments(current_user: User = Depends(require_admin)) -> ...:
    ...
```

If an endpoint is reachable by more than one role but not all three, use `require_admin_or_doctor`, or `require_role(UserRole.doctor, UserRole.patient)` for a combination that doesn't have a named shortcut yet — add the shortcut to `deps.py` if a third module ends up needing the same combination, rather than repeating the raw call.

If an endpoint just needs *any* authenticated user regardless of role (e.g. "my own profile," "my own notifications"), depend on `get_current_user` directly — that's what `/auth/me`, `/auth/logout`, and `/auth/change-password` already do. Don't wrap it in `require_role` with all three roles listed; that's what `get_current_user` already means.

**Never do this:** raise `HTTPException` or hand-roll a role check with an `if` inside the route function. If you find yourself writing `if current_user.role != "admin": raise ...` inside a router, that logic belongs in `deps.py` as a guard, not inline.

## 3. Layer 2 — object-level ownership

Call `ensure_owner` from the **service method**, immediately after loading the resource and before returning or mutating it. Never from the router, never from a repository.

```python
from app.core.authorization import ensure_owner
from app.core.exceptions import NotFoundError

class MedicalRecordService:
    def get_record(self, *, record_id: int, current_user: User) -> MedicalRecord:
        record = self._records.get_by_id(record_id)
        if record is None:
            raise NotFoundError("Medical record not found")

        patient = self._patients.get_by_id(record.patient_id)
        ensure_owner(
            current_user=current_user,
            resource_owner_user_id=patient.user_id,   # <-- see §3.1 below
            resource_type="medical_record",
            resource_id=record.id,
        )
        return record
```

### 3.1 The mistake this is designed to catch: `users.id` vs. `<profile>.id`

`ensure_owner`'s `resource_owner_user_id` parameter must be a `users.id` — the same id space as `current_user.id`. It is **not** the id of the `patient_profiles`/`doctor_profiles` row.

- `medical_records.patient_id` → `patient_profiles.id`
- `patient_profiles.user_id` → `users.id`  ← **this** is what `ensure_owner` needs

So the correct call always goes through the profile to reach `user_id`, exactly as in the example above (`patient.user_id`, not `record.patient_id` and not `patient.id`). Comparing `current_user.id == record.patient_id` would silently be comparing a `users.id` against a `patient_profiles.id` — two different id spaces that happen to both be small integers, so the bug wouldn't throw, it would just be *wrong*: either always-deny or, worse, an accidental allow if the ids happen to collide in test data. This is exactly the class of bug `DATABASE_DESIGN.md` §4's UUID-vs-sequential-id design and this whole layer exist to prevent — get the id space right at the call site.

### 3.2 Bypass roles

`ensure_owner` defaults to `bypass_roles=(UserRole.admin,)` — admins can access any resource. Two other cases:

- **Tighten it**: pass `bypass_roles=()` for something even an admin shouldn't read directly (rare — think twice before doing this).
- **A doctor needs access too**: don't just add `UserRole.doctor` to `bypass_roles` — that would let *any* doctor read *any* patient's record, which is wrong. See §4.

## 4. Relationship-based authorization (doctor ↔ patient) — the pattern for Module 12 onward

`ensure_owner` only models direct ownership ("this row belongs to this user"). A doctor reading a patient's record isn't ownership — it's a *relationship* ("this doctor has treated this patient"), which can only be answered with a query, not a simple id comparison. Module 11 (Appointments) built the table and the primitive this needs: `AppointmentRepository.doctor_has_treated_patient(doctor_id, patient_id) -> bool` (`backend/app/repositories/appointment_repository.py`) — real code now, not the placeholder this section originally described. Module 11 itself doesn't call it (an appointment already has its own direct `doctor_id`/`patient_id` columns, so `AppointmentService` uses plain `ensure_owner` against `appointment.doctor.user_id`, per §3 — that's ownership, not a transitive relationship). Every later module that reads a *different* table scoped by `patient_id` alone (Medical Records/12, Prescriptions/13, Health Metrics/14, Reports/15, the AI Assistant) must call this same method rather than trusting a doctor-supplied `patient_id` outright:

```python
class MedicalRecordService:
    def get_record_for_doctor(self, *, record_id: int, doctor_user: User) -> MedicalRecord:
        record = self._records.get_by_id(record_id)
        if record is None:
            raise NotFoundError("Medical record not found")

        doctor_profile = self._doctors.get_by_user_id(doctor_user.id)
        has_treated = self._appointments.doctor_has_treated_patient(
            doctor_id=doctor_profile.id, patient_id=record.patient_id
        )
        if not has_treated and doctor_user.role != UserRole.admin:
            raise PermissionDeniedError("You do not have permission to access this medical_record")

        return record
```

Rules for this pattern, so it stays consistent across every module that needs it:

1. The relationship check is a **repository method that returns a bool** (e.g. `doctor_has_treated_patient`), not a raw query inlined in the service — keeps the query itself testable and reusable.
2. The service raises `PermissionDeniedError` directly when the relationship check fails — `ensure_owner` doesn't apply here since there's no single "owner" id to compare.
3. Still check `UserRole.admin` as a bypass, for consistency with `ensure_owner`'s default.
4. Log the denial the same way `ensure_owner` does (`logger.warning("object_level_authorization_denied", ...)`), so admin audit tooling built later has one consistent event shape to query regardless of which check produced it.

## 5. Verification checklist for every new module

Run through this before considering any module's authorization "done" — it's exactly what Module 7 verified for Module 6, and what should be re-verified for every module after:

- [ ] Every endpoint that isn't intentionally public depends on `get_current_user`, `require_admin`, `require_doctor`, `require_patient`, or `require_admin_or_doctor` — never a hand-rolled check.
- [ ] Every endpoint returning or mutating one specific row calls `ensure_owner` (or the relationship pattern in §4) from the **service**, after loading the resource.
- [ ] No router file contains an `if current_user.role ...` or constructs `PermissionDeniedError`/`AuthenticationError` itself — grep for it: `grep -rn "PermissionDeniedError\|AuthenticationError" app/api/v1/endpoints/` should return nothing.
- [ ] No repository file imports `app.core.authorization` or `app.core.exceptions.PermissionDeniedError` — grep: `grep -rln "PermissionDeniedError\|role ==" app/repositories/` should return nothing.
- [ ] `resource_owner_user_id` passed to `ensure_owner` is traced back to a `users.id` — re-read §3.1 if the resource is a patient/doctor-owned row rather than a `users` row directly.
- [ ] Unit tests: mock the repositories, assert `PermissionDeniedError` is raised for a non-owner/wrong-role caller and *not* raised for the owner/correct role — see `tests/unit/test_authorization.py` and `tests/unit/test_auth_service.py` for the pattern.
- [ ] Integration tests: `TestClient` + `app.dependency_overrides[get_user_repository]` (see `tests/integration/test_authorization_integration.py`) to hit the real route and assert the HTTP status + error envelope, not just the Python exception.

## 6. Quick reference

| I need... | Use |
|---|---|
| Any authenticated user, any role | `Depends(get_current_user)` |
| Admin only | `Depends(require_admin)` |
| Doctor only | `Depends(require_doctor)` |
| Patient only | `Depends(require_patient)` |
| Admin or doctor | `Depends(require_admin_or_doctor)` |
| Some other role combination | `Depends(require_role(UserRole.x, UserRole.y))` — add a named shortcut to `deps.py` if a second module needs the same combination |
| "This row belongs to the caller" | `ensure_owner(current_user=..., resource_owner_user_id=<the row's owning users.id>, ...)` in the **service** |
| "This doctor treats this patient" | The relationship pattern in §4 — repository bool method + explicit `PermissionDeniedError` in the service |
