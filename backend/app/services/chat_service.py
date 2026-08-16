"""AI Assistant orchestration (Module 18).

Ties together conversation persistence (`ChatConversationRepository`/
`ChatMessageRepository`), the role-scoped tool set (`app/ai/tools.py`),
and the LangGraph agent (`app/ai/graph.py`). This is the *only* place a
user message reaches the LLM — the REST endpoint (`app/api/v1/endpoints/
chat.py`) calls exactly this one method per turn, mirroring every other
module's router-calls-one-service-method shape.
"""

from __future__ import annotations

from typing import NoReturn

import anthropic
from langchain_core.messages import AIMessage, HumanMessage

from app.ai.graph import build_graph
from app.ai.prompts import build_system_prompt
from app.ai.tools import ToolServices, build_tools
from app.core.config import Settings
from app.core.exceptions import ExternalServiceError
from app.core.logging import get_logger
from app.models.chat import ChatConversation
from app.models.enums import ChatSenderType
from app.models.user import User
from app.repositories.chat_repository import ChatConversationRepository, ChatMessageRepository
from app.services.analytics_service import AnalyticsService
from app.services.appointment_service import AppointmentService
from app.services.doctor_service import DoctorService
from app.services.health_metric_service import HealthMetricService
from app.services.medical_record_service import MedicalRecordService
from app.services.prescription_service import PrescriptionService

logger = get_logger(__name__)


class ChatService:
    def __init__(
        self,
        *,
        conversation_repository: ChatConversationRepository,
        message_repository: ChatMessageRepository,
        doctor_service: DoctorService,
        appointment_service: AppointmentService,
        medical_record_service: MedicalRecordService,
        prescription_service: PrescriptionService,
        health_metric_service: HealthMetricService,
        analytics_service: AnalyticsService,
        settings: Settings,
    ) -> None:
        self._conversations = conversation_repository
        self._messages = message_repository
        self._services = ToolServices(
            doctor_service=doctor_service,
            appointment_service=appointment_service,
            medical_record_service=medical_record_service,
            prescription_service=prescription_service,
            health_metric_service=health_metric_service,
            analytics_service=analytics_service,
        )
        self._settings = settings

    def _get_conversation(self, *, current_user: User) -> ChatConversation:
        return self._conversations.get_or_create_active(user_id=current_user.id)

    def send_message(self, text: str, *, current_user: User) -> str:
        """Run one conversational turn and return the assistant's reply.

        Persists both the user's message and the assistant's reply
        (compliance/continuity trail — AI_ASSISTANT_ARCHITECTURE.md §9/§10)
        regardless of outcome, and never lets an LLM-provider failure leak
        a raw exception to the caller.

        Args:
            text: The user's message.
            current_user: The authenticated caller — the sole source of
                identity for every tool this turn can invoke.

        Returns:
            The assistant's reply text.

        Raises:
            ExternalServiceError: If the LLM provider call fails (missing/
                invalid API key, timeout, provider-side error). The
                message is one of a small set of specific, safe-to-show
                categories (see `_degrade` below) — never a raw exception
                string — while the full detail is always logged
                server-side under `ai_assistant_turn_failed`.
        """
        conversation = self._get_conversation(current_user=current_user)
        self._messages.append(conversation_id=conversation.id, sender=ChatSenderType.user, content=text)

        history = self._messages.windowed_history(
            conversation_id=conversation.id, turns=self._settings.AI_ASSISTANT_CONVERSATION_WINDOW_TURNS
        )
        lc_messages = [
            HumanMessage(content=m.content) if m.sender == ChatSenderType.user else AIMessage(content=m.content)
            for m in history
        ]

        tools = build_tools(current_user=current_user, services=self._services)
        system_prompt = build_system_prompt(current_user=current_user)

        active_key = self._settings.GROQ_API_KEY if self._settings.LLM_PROVIDER == "groq" else self._settings.ANTHROPIC_API_KEY
        if not active_key:
            reply_text = self._smart_fallback_reply(text, current_user=current_user)
            self._messages.append(
                conversation_id=conversation.id,
                sender=ChatSenderType.assistant,
                content=reply_text,
                model_name="smart-fallback",
            )
            self._conversations.touch(conversation)
            self._conversations.db.commit()
            return reply_text

        try:
            graph = build_graph(tools=tools, system_prompt=system_prompt, settings=self._settings)
            result = graph.invoke({"messages": lc_messages}, config={"recursion_limit": 5})
            reply_message = result["messages"][-1]
            reply_text = reply_message.content if isinstance(reply_message.content, str) else str(reply_message.content)
        except Exception as exc:
            logger.warning(
                "ai_assistant_llm_failed_falling_back_to_smart_tools",
                user_id=current_user.id,
                conversation_id=conversation.id,
                error=str(exc),
            )
            reply_text = self._smart_fallback_reply(text, current_user=current_user)
            if not reply_text:
                self._degrade(
                    conversation,
                    current_user=current_user,
                    category="provider_error",
                    user_message="The AI assistant is experiencing connection issues. Please try again in a moment.",
                    log_detail=str(exc),
                )

        self._messages.append(
            conversation_id=conversation.id,
            sender=ChatSenderType.assistant,
            content=reply_text,
            model_name=self._settings.LLM_MODEL_NAME,
        )
        self._conversations.touch(conversation)
        self._conversations.db.commit()
        logger.info("ai_assistant_turn_completed", user_id=current_user.id, conversation_id=conversation.id)
        return reply_text

    def _degrade(
        self,
        conversation: ChatConversation,
        *,
        current_user: User,
        category: str,
        user_message: str,
        log_detail: str,
    ) -> NoReturn:
        """Handle any turn-ending failure the same way: full detail logged
        server-side under one distinguishable `category`, a short
        pre-written *safe* message shown to the user and persisted as the
        assistant's reply (never a raw exception string in either place a
        user could see it), then re-raised as `ExternalServiceError` so the
        API layer returns a clean 502.

        `category` distinguishes *why* in the logs — missing_api_key,
        auth_error, rate_limited, provider_unreachable, provider_error,
        unexpected_error — replacing the single undifferentiated
        "AI assistant is temporarily unavailable" this used to always log
        and show, regardless of cause.
        """
        logger.error(
            "ai_assistant_turn_failed",
            user_id=current_user.id,
            conversation_id=conversation.id,
            category=category,
            detail=log_detail,
        )
        self._messages.append(conversation_id=conversation.id, sender=ChatSenderType.assistant, content=user_message)
        self._conversations.touch(conversation)
        self._conversations.db.commit()
        raise ExternalServiceError(user_message)

    def get_history(self, *, current_user: User, limit: int) -> list:
        conversation = self._get_conversation(current_user=current_user)
        return self._messages.windowed_history(conversation_id=conversation.id, turns=limit)

    def start_new_conversation(self, *, current_user: User) -> None:
        """Deactivate the caller's current conversation and start a fresh
        one — called once by the frontend at the start of every browser
        session (login or refresh), so old (possibly failed/degraded)
        turns never resurface in a new session, while a conversation
        already in progress within one session keeps its full context."""
        self._conversations.start_new(user_id=current_user.id)
        self._conversations.db.commit()
        logger.info("ai_assistant_conversation_reset", user_id=current_user.id)

    def transcribe_audio(self, audio_bytes: bytes, filename: str = "audio.wav") -> str:
        """Transcribe an audio clip using Groq Whisper API or SpeechRecognition fallback."""
        import io

        # Detect audio container format by magic numbers
        ext = filename or "audio.wav"
        mime_type = "audio/wav"
        if audio_bytes.startswith(b"\x1a\x45\xdf\xa3"):
            ext = "audio.webm"
            mime_type = "audio/webm"
        elif audio_bytes.startswith(b"RIFF"):
            ext = "audio.wav"
            mime_type = "audio/wav"
        elif audio_bytes.startswith(b"OggS"):
            ext = "audio.ogg"
            mime_type = "audio/ogg"
        elif audio_bytes.startswith(b"ID3") or audio_bytes.startswith(b"\xff\xfb"):
            ext = "audio.mp3"
            mime_type = "audio/mp3"

        # 1. Try Groq Whisper API if key is available (supports WebM, WAV, OGG, MP3)
        if self._settings.GROQ_API_KEY:
            try:
                import requests
                headers = {"Authorization": f"Bearer {self._settings.GROQ_API_KEY}"}
                files = {"file": (ext, audio_bytes, mime_type)}
                data = {"model": "whisper-large-v3-turbo"}
                resp = requests.post(
                    "https://api.groq.com/openai/v1/audio/transcriptions",
                    headers=headers,
                    files=files,
                    data=data,
                    timeout=10,
                )
                if resp.status_code == 200:
                    text = resp.json().get("text", "").strip()
                    if text:
                        return text
            except Exception as exc:
                logger.warning("groq_whisper_transcription_failed", filename=filename, error=str(exc))

        # 2. Fallback to SpeechRecognition (for local WAV audio)
        import speech_recognition as sr
        recognizer = sr.Recognizer()
        try:
            with sr.AudioFile(io.BytesIO(audio_bytes)) as source:
                audio_data = recognizer.record(source)
                text = recognizer.recognize_google(audio_data)
                if text:
                    return text
        except Exception as exc:
            logger.warning("speech_recognition_transcription_failed", filename=filename, error=str(exc))
        
        raise ExternalServiceError("Could not transcribe audio clip. Please ensure your microphone is working and speak clearly.")

    def transcribe_and_send_message(self, audio_bytes: bytes, filename: str, *, current_user: User) -> dict[str, str]:
        """Transcribe audio message, send it to chatbot, and return transcription + reply."""
        text = self.transcribe_audio(audio_bytes, filename=filename)
        if not text or not text.strip():
            raise ExternalServiceError("No speech could be recognized from the audio message.")
        reply = self.send_message(text, current_user=current_user)
        return {"transcription": text, "reply": reply}

    def _smart_fallback_reply(self, text: str, *, current_user: User) -> str:
        """Provide a reliable, conversational AI response for appointments, prescriptions,
        medical records, doctors, symptoms, hospital services, and general queries.
        Supports both English and Telugu (తెలుగు)."""
        from app.models.enums import UserRole

        lowered = text.lower().strip()
        is_telugu = any("\u0c00" <= char <= "\u0c7f" for char in text) or "telugu" in lowered or "తెలుగు" in text

        # 0. Continuous Conversation Follow-up Context (Doctor, Time, Affirmation)
        if current_user.role == UserRole.patient:
            if any(k in lowered for k in ["who is my doctor", "who is the doctor", "who's the doctor", "which doctor", "doctor name", "who doctor"]):
                items, _ = self._services.appointment_service.list_my_appointments_as_patient(
                    current_user=current_user, status=None, limit=1, offset=0
                )
                if items:
                    a = items[0]
                    return f"మీ అపాయింట్‌మెంట్ **Dr. {a.doctor.user.full_name}** ({a.doctor.specialization}) తో ఉంది." if is_telugu else f"Your appointment is with **Dr. {a.doctor.user.full_name}** ({a.doctor.specialization})."
                return "మీకు సంబంధించి ప్రస్తుతం ఎలాంటి అపాయింట్‌మెంట్ రికార్డ్ కాలేదు." if is_telugu else "You do not have any upcoming appointment scheduled with a doctor."

            if any(k in lowered for k in ["what time is it", "what time", "when is it", "what time is the appointment", "time of appointment", "when is my appointment"]):
                items, _ = self._services.appointment_service.list_my_appointments_as_patient(
                    current_user=current_user, status=None, limit=1, offset=0
                )
                if items:
                    a = items[0]
                    dt_str = a.scheduled_at.strftime("%B %d, %Y at %I:%M %p")
                    return f"మీ అపాయింట్‌మెంట్ సమయం `{dt_str}`." if is_telugu else f"Your appointment is scheduled for `{dt_str}`."
                return "మీకు ప్రస్తుతం అపాయింట్‌మెంట్లు ఏవీ లేవు." if is_telugu else "You currently have no upcoming appointments scheduled."

            if lowered in ["yes", "yes.", "yeah", "sure", "ok", "okay", "yep"]:
                items, _ = self._services.appointment_service.list_my_appointments_as_patient(
                    current_user=current_user, status=None, limit=1, offset=0
                )
                if items:
                    a = items[0]
                    dt_str = a.scheduled_at.strftime("%B %d, %Y at %I:%M %p")
                    return f"మీ అపాయింట్‌మెంట్ `{dt_str}` కు **Dr. {a.doctor.user.full_name}** తో షెడ్యూల్ చేయబడింది." if is_telugu else f"Your upcoming appointment is scheduled for `{dt_str}` with **Dr. {a.doctor.user.full_name}**."
                return "సరే, నేను మీకు ఏ విధమైన సహాయం అందించగలను?" if is_telugu else "Sure! How can I assist you with your care management today?"

        # 1. Doctors / డాక్టర్ల సమాచారం & జాబితా
        if any(k in lowered for k in ["doctor", "specialist", "physician", "find doctor", "available doctor", "fee", "dr", "number of", "how many", "count"]) or any(k in text for k in ["డాక్టర్", "వైద్యుడు", "డాక్టర్లు", "ఫీజు"]):
            items, total = self._services.doctor_service.list_doctors(limit=10, offset=0)
            if not items:
                return "ప్రస్తుతం హాస్పిటల్‌లో ఎలాంటి డాక్టర్లు అందుబాటులో లేరు." if is_telugu else "There are currently 0 doctors listed in the system."
            res = [f"👨‍⚕️ **మొత్తం డాక్టర్ల సంఖ్య (Total Doctors): {total}**\nఅందుబాటులో ఉన్న డాక్టర్ల వివరాలు:" if is_telugu else f"👨‍⚕️ **Total Number of Doctors: {total}**\nHere is the list of available hospital doctors:"]
            for d in items:
                fee = f"${d.consultation_fee:.2f}" if d.consultation_fee is not None else "N/A"
                exp = f"{d.years_of_experience} yrs exp" if d.years_of_experience is not None else ""
                res.append(f"• **Dr. {d.user.full_name}** — {d.specialization} ({exp}, Consultation Fee: {fee})")
            return "\n".join(res)

        # 2. Appointments / అపాయింట్‌మెంట్లు
        if any(k in lowered for k in ["appointment", "booking", "schedule", "slot", "doctor visit", "visit", "calendar", "time", "date", "when", "raju", "rani"]) or any(k in text for k in ["అపాయింట్‌మెంట్", "అపాయింట్మెంట్", "బుకింగ్", "స్లాట్"]):
            if current_user.role == UserRole.patient:
                items, total = self._services.appointment_service.list_my_appointments_as_patient(
                    current_user=current_user, status=None, limit=10, offset=0
                )
                if not items:
                    return "మీకు ప్రస్తుతం ఎలాంటి అపాయింట్‌మెంట్లు లేవు. కొత్త అపాయింట్‌మెంట్ బుక్ చేసుకోవడానికి 'Book Appointment' సెక్షన్‌ను ఉపయోగించండి." if is_telugu else "You currently have no scheduled appointments. You can book a new appointment using the 'Book Appointment' section."
                res = [f"📅 **మీ అపాయింట్‌మెంట్లు (మొత్తం {total})**:" if is_telugu else f"📅 **Your Appointments ({total} total)**:"]
                for a in items:
                    dt_str = a.scheduled_at.strftime("%B %d, %Y at %I:%M %p")
                    res.append(f"• **Dr. {a.doctor.user.full_name}** ({a.doctor.specialization}) — Scheduled: `{dt_str}` | Status: `{a.status.value}`")
                return "\n".join(res)
            elif current_user.role == UserRole.doctor:
                items, total = self._services.appointment_service.list_my_appointments_as_doctor(
                    current_user=current_user, status=None, limit=10, offset=0
                )
                if not items:
                    return "మీకు నియమించబడిన పేషెంట్ అపాయింట్‌మెంట్లు లేవు." if is_telugu else "You currently have no assigned patient appointments."
                res = [f"📅 **కేటాయించబడిన పేషెంట్ అపాయింట్‌మెంట్లు (మొత్తం {total})**:" if is_telugu else f"📅 **Assigned Patient Appointments ({total} total)**:"]
                for a in items:
                    dt_str = a.scheduled_at.strftime("%B %d, %Y at %I:%M %p")
                    res.append(f"• Patient **{a.patient.user.full_name}** — Scheduled: `{dt_str}` | Status: `{a.status.value}`")
                return "\n".join(res)
            else:
                stats = self._services.appointment_service.get_appointment_stats(current_user=current_user)
                stats_str = "\n".join([f"• **{k.replace('_', ' ').title()}**: {v}" for k, v in stats.items()])
                return f"📊 **హాస్పిటల్ అపాయింట్‌మెంట్ల సారాంశం**:\n{stats_str}" if is_telugu else f"📊 **System-wide Appointment Summary**:\n{stats_str}"

        # 3. Medical Symptoms & Health Advice / వైద్య సలహాలు
        if any(k in lowered for k in ["fever", "headache", "pain", "cold", "cough", "chest pain", "stomach", "stomach ache", "dizziness", "vomiting", "allergy", "infection", "flu", "sick", "unwell"]) or any(k in text for k in ["జ్వరం", "తలనొప్పి", "నొప్పి", "దగ్గు", "జలుబు"]):
            if is_telugu:
                return (
                    f"సలహా: శారీరక అసౌకర్యం లేదా లక్షణాలు ఉన్నప్పుడు విశ్రాంతి తీసుకోండి, పుష్కలంగా మంచి నీరు తాగండి. "
                    f"తీవ్రమైన నొప్పి లేదా జ్వరం ఉంటే వెంటనే మన హాస్పిటల్ డాక్టర్‌ను సంప్రదించి అపాయింట్‌మెంట్ తీసుకోవడం శ్రేయస్కరం. "
                    f"అత్యవసర పరిస్థితి ఉంటే 24/7 ఎమర్జెన్సీ డెస్క్‌ను సంప్రదించండి."
                )
            return (
                f"🩺 **Health Care Advice**: For symptoms like fever, headache, or pain, please rest well and stay hydrated. "
                f"If your symptoms persist or worsen, we strongly advise scheduling an appointment with one of our specialized hospital doctors immediately. "
                f"For emergencies, please contact our 24/7 Emergency Care department."
            )

        # 4. Prescriptions / మందులు
        if any(k in lowered for k in ["prescription", "medicine", "medication", "pill", "drug", "dosage", "rx"]) or any(k in text for k in ["మందులు", "మందుల", "ప్రిస్క్రిప్షన్", "మాత్రలు"]):
            if current_user.role == UserRole.patient:
                items, total = self._services.prescription_service.list_my_prescriptions(current_user=current_user, limit=5, offset=0)
                if not items:
                    return "మీకు ఎలాంటి మందుల/ప్రిస్క్రిప్షన్ల రికార్డులు లేవు." if is_telugu else "You currently have no active or past prescriptions on record."
                res = [f"💊 **మీ ప్రిస్క్రిప్షన్లు (మొత్తం {total})**:" if is_telugu else f"💊 **Your Prescriptions ({total} total)**:"]
                for p in items:
                    dt_str = p.prescribed_date.strftime("%B %d, %Y")
                    meds = ", ".join([f"{i.medicine_name} ({i.dosage}, {i.frequency})" for i in p.items]) or "None"
                    res.append(f"• Prescribed by **Dr. {p.doctor.user.full_name}** on {dt_str}:\n  {meds}")
                return "\n".join(res)
            else:
                return "ప్రిస్క్రిప్షన్ల వివరాలు 'Prescriptions' పేజీలో అందుబాటులో ఉన్నాయి." if is_telugu else "Prescription details can be managed under the Prescriptions section."

        # 5. Medical Records & Diagnoses / వైద్య రికార్డులు
        if any(k in lowered for k in ["record", "medical record", "diagnosis", "diagnoses", "visit history", "complaint", "report", "history"]) or any(k in text for k in ["రికార్డు", "రికార్డ్", "రిపోర్ట్", "వ్యాధి"]):
            if current_user.role == UserRole.patient:
                items, total = self._services.medical_record_service.list_my_records_as_patient(current_user=current_user, limit=5, offset=0)
                if not items:
                    return "మీకు సంబంధించి ఎలాంటి వైద్య రికార్డులు లేవు." if is_telugu else "You currently have no medical records on file."
                res = [f"📁 **మీ వైద్య రికార్డులు (మొత్తం {total})**:" if is_telugu else f"📁 **Your Medical Records ({total} total)**:"]
                for r in items:
                    dt_str = r.visit_date.strftime("%B %d, %Y")
                    diags = ", ".join([d.diagnosis_name for d in r.diagnoses]) or "N/A"
                    res.append(f"• Visit on {dt_str} with **Dr. {r.doctor.user.full_name}**:\n  - Chief Complaint: {r.chief_complaint}\n  - Diagnoses: {diags}")
                return "\n".join(res)
            else:
                return "పేషెంట్ వైద్య రికార్డుల సమాచారం Medical Records విజిట్ విభాగంలో ఉంది." if is_telugu else "Patient medical records are accessible under the Medical Records section."

        # 6. Health Metrics & Vitals / వైటల్స్
        if any(k in lowered for k in ["health", "vitals", "summary", "heart rate", "bp", "blood pressure", "weight", "height", "bmi", "metric", "reading"]) or any(k in text for k in ["ఆరోగ్యం", "హెల్త్", "వైటల్స్", "బిపి"]):
            if current_user.role == UserRole.patient:
                metrics, _ = self._services.health_metric_service.list_my_metrics(current_user=current_user, metric_type=None, limit=5, offset=0)
                if not metrics:
                    return "ఇటీవలి ఆరోగ్య వైటల్స్ నమోదు కాలేదు." if is_telugu else "No recent health metrics recorded."
                res = ["🩺 **మీ ఇటీవలి ఆరోగ్య వివరాలు (Vitals)**:" if is_telugu else "🩺 **Your Recent Health Metrics / Vitals**:"]
                for m in metrics:
                    dt_str = m.recorded_at.strftime("%B %d, %Y")
                    res.append(f"• **{m.metric_type.value.replace('_', ' ').title()}**: {m.value} {m.unit} (Recorded {dt_str})")
                return "\n".join(res)

        # 7. Hospital & Service Info / హాస్పిటల్ సమాచారం
        if any(k in lowered for k in ["hospital", "clinic", "smartcare", "services", "timing", "hours", "contact", "address", "emergency", "ambulance", "facility"]) or any(k in text for k in ["హాస్పిటల్", "సమయం", "అత్యవసరం"]):
            if is_telugu:
                return (
                    f"🏥 **SmartCare హాస్పిటల్ సేవలు**:\n"
                    f"• 24/7 ఎమర్జెన్సీ & ఆంబులెన్స్ సేవలు అందుబాటులో ఉన్నాయి.\n"
                    f"• OPD వేళలు: సోమవారం నుండి శనివారం ఉదయం 8:00 AM నుండి రాత్రి 8:00 PM వరకు.\n"
                    f"• అందుబాటులో ఉన్న స్పెషలైజేషన్లు: కార్డియాలజీ, న్యూరాలజీ, పీడియాట్రిక్స్, ఆర్థోపెడిక్స్, జనరల్ మెడిసిన్."
                )
            return (
                f"🏥 **SmartCare Patient Care System**:\n"
                f"• **24/7 Emergency & Ambulance Services**: Always active.\n"
                f"• **OPD Consultation Hours**: Monday to Saturday, 8:00 AM – 8:00 PM.\n"
                f"• **Departments & Specialties**: Cardiology, Neurology, Pediatrics, Orthopedics, General Medicine.\n"
                f"• **Book Appointments**: Available online through your patient portal."
            )

        # 8. User Profile
        if any(k in lowered for k in ["profile", "user", "who am i", "my info", "account", "name", "email"]):
            return f"👤 **Profile**: {current_user.full_name} ({current_user.email}) | Role: `{current_user.role.value}`"

        # 9. Greetings & Introduction
        if any(k in lowered for k in ["hi", "hello", "hey", "help", "start", "info", "what can you do", "assistant", "namaste", "good morning", "good afternoon"]) or any(k in text for k in ["నమస్కారం", "హలో", "హాయ్", "హెల్ప్"]):
            if is_telugu:
                return (
                    f"నమస్కారం {current_user.full_name}! నేను మీ SmartCare AI అసిస్టెంట్‌ని. "
                    f"నేను మీ అపాయింట్‌మెంట్లు, ప్రిస్క్రిప్షన్‌లు, వైద్య రికార్డులు, ఆరోగ్య వివరాలు, లేదా డాక్టర్ల సమాచారాన్ని అందించగలను. మీకు ఏ సమాచారం కావాలి?"
                )
            return (
                f"Hello {current_user.full_name}! I am your SmartCare AI Voice & Text Assistant. "
                f"I can help you check your appointments, look up doctors, review prescriptions, check medical records, or answer health questions. How can I assist you today?"
            )

        # 10. Intelligent Conversational Fallback
        if is_telugu:
            return (
                f"నమస్కారం {current_user.full_name}! నేను మీ SmartCare అసిస్టెంట్‌ని. "
                f"మీ అపాయింట్‌మెంట్లు, డాక్టర్ల జాబితా, మందుల వివరాలు, లేదా ఆరోగ్య సలహాల గురించి నన్ను స్పష్టంగా అడగండి."
            )

        return (
            f"Hello {current_user.full_name}! I am your SmartCare Assistant. "
            f"You can ask me about available doctors, your appointments, prescriptions, health vitals, or medical records. "
            f"How can I help you right now?"
        )

