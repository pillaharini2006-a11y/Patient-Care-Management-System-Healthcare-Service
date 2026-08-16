from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

import crud
from auth import authenticate_user, create_access_token
from database import Base, engine, get_db
from models import Role
from routes import admin, chatbot, doctor, patient
from schemas import PatientRegister, Token, UserOut

Base.metadata.create_all(bind=engine)

app = FastAPI(title="PatientCareSystem API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

app.include_router(admin.router)
app.include_router(doctor.router)
app.include_router(patient.router)
app.include_router(chatbot.router)


DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_PASSWORD = "admin123"


@app.on_event("startup")
def seed_default_admin():
    db = next(get_db())
    try:
        if not crud.get_user_by_username(db, DEFAULT_ADMIN_USERNAME):
            crud.create_user(
                db,
                full_name="System Administrator",
                username=DEFAULT_ADMIN_USERNAME,
                email="admin@patientcare.local",
                password=DEFAULT_ADMIN_PASSWORD,
                role=Role.admin,
            )
            print(
                f"Seeded default admin account -> username: {DEFAULT_ADMIN_USERNAME}, "
                f"password: {DEFAULT_ADMIN_PASSWORD} (change this in production)"
            )
    finally:
        db.close()


@app.get("/")
def root():
    return {"status": "ok", "service": "PatientCareSystem API"}


@app.post("/auth/register", response_model=UserOut, status_code=201)
def register_patient(payload: PatientRegister, db: Session = Depends(get_db)):
    if crud.get_user_by_username(db, payload.username):
        raise HTTPException(status_code=400, detail="Username already exists")
    if crud.get_user_by_email(db, payload.email):
        raise HTTPException(status_code=400, detail="Email already registered")

    user = crud.create_user(
        db,
        full_name=payload.full_name,
        username=payload.username,
        email=payload.email,
        password=payload.password,
        role=Role.patient,
    )
    crud.create_patient_profile(
        db,
        user_id=user.id,
        date_of_birth=payload.date_of_birth,
        gender=payload.gender,
        phone=payload.phone,
        address=payload.address,
        blood_group=payload.blood_group,
    )
    return user


@app.post("/auth/login", response_model=Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = authenticate_user(db, form_data.username, form_data.password)
    if not user:
        raise HTTPException(status_code=401, detail="Incorrect username or password")

    access_token = create_access_token(data={"sub": str(user.id), "role": user.role.value})
    return Token(
        access_token=access_token,
        role=user.role,
        full_name=user.full_name,
        user_id=user.id,
    )
