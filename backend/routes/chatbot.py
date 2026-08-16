from fastapi import APIRouter

from schemas import ChatRequest, ChatResponse

router = APIRouter(prefix="/chatbot", tags=["chatbot"])

FAQ_RULES: list[tuple[tuple[str, ...], str]] = [
    (
        ("hour", "open", "timing", "time"),
        "Our hospital is open 24/7 for emergencies. Outpatient department hours are Mon-Sat, 9 AM to 6 PM.",
    ),
    (
        ("appointment", "book", "schedule"),
        "You can book an appointment by logging in as a patient and visiting the 'Book Appointment' page, "
        "where you can pick a doctor and a time slot.",
    ),
    (
        ("cancel",),
        "To cancel an appointment, go to 'My Appointments' in your patient dashboard and select cancel "
        "next to the relevant appointment.",
    ),
    (
        ("emergency", "urgent"),
        "If this is a medical emergency, please call our emergency line immediately or visit the nearest "
        "emergency room. This chatbot cannot provide emergency medical assistance.",
    ),
    (
        ("record", "report", "prescription", "history"),
        "Your medical records and prescriptions are available under 'My Records' in your patient dashboard.",
    ),
    (
        ("doctor", "specialist", "specialization"),
        "You can view the list of available doctors and their specializations from the 'Find a Doctor' page "
        "after logging in.",
    ),
    (
        ("password", "login", "account"),
        "If you're having trouble logging in, contact the hospital admin to verify or reset your account.",
    ),
    (
        ("hello", "hi", "hey"),
        "Hello! I'm the PatientCare assistant. Ask me about appointments, doctors, hours, or your records.",
    ),
]

DEFAULT_REPLY = (
    "I'm not sure about that yet. I can help with appointments, doctor info, hospital hours, "
    "records, or account questions. For medical emergencies, please contact the hospital directly."
)


def get_faq_reply(message: str) -> str:
    lowered = message.lower()
    for keywords, reply in FAQ_RULES:
        if any(keyword in lowered for keyword in keywords):
            return reply
    return DEFAULT_REPLY


@router.post("/", response_model=ChatResponse)
def chat(payload: ChatRequest):
    return ChatResponse(reply=get_faq_reply(payload.message))
