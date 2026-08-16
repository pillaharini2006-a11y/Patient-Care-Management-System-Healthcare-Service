"""Pages shared across all three roles (Modules 17/18/19). Notifications,
the AI Assistant, and My Files are the same page/data-shape regardless of
role — each backing endpoint is already role-agnostic (any authenticated
user sees/acts on their own)."""

from __future__ import annotations

import streamlit as st

from utils.api import (
    download_bytes,
    get,
    ocr_get_status,
    ocr_parse_lab_report,
    ocr_parse_prescription,
    ocr_scan_image,
    post,
    try_request,
)


_TYPE_ICONS = {
    "appointment_reminder": "⏰",
    "appointment_confirmed": "✅",
    "appointment_cancelled": "❌",
    "appointment_rescheduled": "🔄",
    "new_prescription": "💊",
    "new_medical_record": "📁",
    "new_message": "✉️",
    "system_alert": "📢",
}


def notifications() -> None:
    st.header("Notifications")

    if st.button("Mark all as read"):
        _, error = try_request(post, "/notifications/mine/read-all")
        if error:
            st.error(error)
        else:
            st.rerun()

    page, error = try_request(get, "/notifications/mine", {"limit": 50})
    if error:
        st.error(error)
        return
    if not page["items"]:
        st.info("No notifications yet.")
        return

    for n in page["items"]:
        icon = _TYPE_ICONS.get(n["type"], "🔔")
        with st.container(border=True):
            col1, col2 = st.columns([5, 1])
            with col1:
                weight = "**" if not n["is_read"] else ""
                st.write(f"{icon} {weight}{n['title']}{weight}")
                st.caption(n["message"])
                st.caption(n["created_at"][:16].replace("T", " "))
            with col2:
                if not n["is_read"]:
                    if st.button("Mark read", key=f"read_{n['id']}"):
                        _, error = try_request(post, f"/notifications/{n['id']}/read")
                        if error:
                            st.error(error)
                        else:
                            st.rerun()


import html
import io
import json
import streamlit.components.v1 as components


def _get_audio_bytes(text: str) -> bytes | None:
    """Generate audio MP3 bytes for text-to-speech using gTTS.
    Supports English ('en') and Telugu ('te')."""
    try:
        clean_text = (
            text.replace("**", "")
            .replace("*", "")
            .replace("`", "")
            .replace("•", "")
            .replace("\n", " ")
            .replace("#", "")
            .strip()
        )
        if not clean_text:
            return None
        from gtts import gTTS

        # Detect Telugu characters (\u0c00 - \u0c7f)
        is_telugu = any("\u0c00" <= char <= "\u0c7f" for char in clean_text)
        lang = "te" if is_telugu else "en"

        tts = gTTS(text=clean_text[:600], lang=lang)
        fp = io.BytesIO()
        tts.write_to_fp(fp)
        fp.seek(0)
        return fp.read()
    except Exception:
        return None


def _render_speaker_button(text: str, idx: int, autoplay: bool = False) -> None:
    """Render browser speech synthesis fallback button using window.speechSynthesis (English & Telugu)."""
    clean_text = (
        text.replace("**", "")
        .replace("*", "")
        .replace("`", "")
        .replace("•", "")
        .replace("\n", " ")
        .replace("#", "")
        .strip()
    )
    json_text = json.dumps(clean_text)
    is_telugu = any("\u0c00" <= char <= "\u0c7f" for char in clean_text)
    lang_code = "te-IN" if is_telugu else "en-US"
    label_lang = "Telugu" if is_telugu else "English"
    auto_trigger_js = f"setTimeout(toggleSpeech{idx}, 300);" if autoplay else ""
    js_code = f"""
    <div style="margin-top: 4px; font-family: system-ui, -apple-system, sans-serif;">
        <button id="speak-btn-{idx}" onclick="toggleSpeech{idx}()" style="
            background: linear-gradient(135deg, #2563eb, #1d4ed8);
            color: white;
            border: none;
            padding: 6px 14px;
            border-radius: 20px;
            cursor: pointer;
            font-size: 13px;
            font-weight: 500;
            display: inline-flex;
            align-items: center;
            gap: 6px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
            transition: all 0.2s ease;
        ">
            <span id="speaker-icon-{idx}">🔊</span>
            <span id="speaker-label-{idx}">Browser Speech ({label_lang})</span>
        </button>
    </div>
    <script>
        function toggleSpeech{idx}() {{
            const btn = document.getElementById('speak-btn-{idx}');
            const icon = document.getElementById('speaker-icon-{idx}');
            const label = document.getElementById('speaker-label-{idx}');
            if ('speechSynthesis' in window) {{
                if (window.speechSynthesis.speaking) {{
                    window.speechSynthesis.cancel();
                    icon.innerText = '🔊';
                    label.innerText = 'Browser Speech ({label_lang})';
                    btn.style.background = 'linear-gradient(135deg, #2563eb, #1d4ed8)';
                }} else {{
                    window.speechSynthesis.cancel();
                    const text = {json_text};
                    const utterance = new SpeechSynthesisUtterance(text);
                    utterance.lang = "{lang_code}";
                    utterance.rate = 1.0;
                    utterance.pitch = 1.0;
                    utterance.onend = function() {{
                        icon.innerText = '🔊';
                        label.innerText = 'Browser Speech ({label_lang})';
                        btn.style.background = 'linear-gradient(135deg, #2563eb, #1d4ed8)';
                    }};
                    utterance.onerror = function() {{
                        icon.innerText = '🔊';
                        label.innerText = 'Browser Speech ({label_lang})';
                        btn.style.background = 'linear-gradient(135deg, #2563eb, #1d4ed8)';
                    }};
                    window.speechSynthesis.speak(utterance);
                    icon.innerText = '⏹️';
                    label.innerText = 'Stop';
                    btn.style.background = 'linear-gradient(135deg, #dc2626, #b91c1c)';
                }}
            }} else {{
                alert("Speech Synthesis is not supported in your browser.");
            }}
        }}
        {auto_trigger_js}
    </script>
    """
    components.html(js_code, height=45)


def _render_ai_voice_response(text: str, idx: int, autoplay: bool = True) -> None:
    """Render dual-mode AI voice output:
    1. Base64 HTML5 Audio Player with visual controls (bypasses browser silent autoplay blocks)
    2. Fallback Browser Speech Synthesis (window.speechSynthesis)
    """
    import base64
    audio_bytes = _get_audio_bytes(text)
    if audio_bytes:
        b64_audio = base64.b64encode(audio_bytes).decode("utf-8")
        autoplay_attr = "autoplay" if autoplay else ""
        audio_id = f"ai-voice-player-{idx}"
        audio_html = f"""
        <div style="margin-top: 6px; margin-bottom: 6px; display: flex; align-items: center; gap: 8px;">
            <audio id="{audio_id}" controls {autoplay_attr} style="width: 100%; max-width: 420px; height: 36px; border-radius: 18px; outline: none; background: #1e293b;">
                <source src="data:audio/mp3;base64,{b64_audio}" type="audio/mp3">
                Your browser does not support the audio player.
            </audio>
        </div>
        <script>
            (function() {{
                var a = document.getElementById("{audio_id}");
                if (a && "{autoplay}" === "True") {{
                    a.play().catch(function(e) {{ console.log("Autoplay waiting for user gesture:", e); }});
                }}
            }})();
        </script>
        """
        st.markdown(audio_html, unsafe_allow_html=True)
    else:
        _render_speaker_button(text, idx, autoplay=autoplay)


def ask_assistant() -> None:
    st.header("Ask the Assistant 💬")
    st.caption(
        "Conversational AI Patient Care Assistant. Speak your question using the mic or type below."
    )

    # 1. Process incoming voice prompt from URL search parameters BEFORE state rendering
    if "voice_prompt" in st.query_params:
        voice_prompt = st.query_params.get("voice_prompt")
        st.query_params.clear()
        if voice_prompt and voice_prompt.strip():
            st.session_state["pending_user_input"] = voice_prompt.strip()

    col1, col2, col3 = st.columns([2.5, 1.2, 0.8])
    with col2:
        auto_audio = st.toggle("🔊 Auto Voice Player", value=True, help="Automatically play audio responses from the assistant")
    with col3:
        if st.button("🔄 New Chat", key="new_chat_btn", help="Start a new continuous conversation session"):
            _, error = try_request(post, "/chatbot/new-conversation")
            if not error:
                st.session_state["chat_messages"] = []
                st.session_state["chat_loaded"] = True
                st.session_state.pop("pending_user_input", None)
                st.session_state.pop("latest_audio_reply", None)
                st.rerun()

    # 2. Load conversation history or initialize greeting
    if "chat_loaded" not in st.session_state:
        history, error = try_request(get, "/chatbot/history", {"limit": 50})
        if not error and isinstance(history, list) and len(history) > 0:
            st.session_state["chat_messages"] = [
                {"sender": m["sender"], "content": m["content"]}
                for m in history
            ]
        else:
            st.session_state["chat_messages"] = [
                {"sender": "assistant", "content": "Hello! How can I help you today?"}
            ]
        st.session_state["chat_loaded"] = True

    # Ensure at least an initial greeting exists if history is empty
    if not st.session_state.get("chat_messages"):
        st.session_state["chat_messages"] = [
            {"sender": "assistant", "content": "Hello! How can I help you today?"}
        ]

    # 3. Handle pending user message (from voice input or URL query)
    pending_input = st.session_state.pop("pending_user_input", None)
    if pending_input:
        user_content = pending_input
        st.session_state["chat_messages"].append({"sender": "user", "content": user_content})
        
        # Query AI backend
        with st.spinner("Thinking..."):
            result, error = try_request(post, "/chatbot/message", {"message": user_content.replace("🎙️ ", "")})
        
        if error:
            reply = f"Sorry, I couldn't process your request right now. Please try again. ({error})"
        elif result and "reply" in result:
            reply = result["reply"]
        else:
            reply = "Sorry, I couldn't process your request right now. Please try again."
        
        st.session_state["chat_messages"].append({"sender": "assistant", "content": reply})
        if auto_audio:
            st.session_state["latest_audio_reply"] = reply
        st.rerun()

    # 4. Clean, Single Native AI Voice Receiver
    with st.container(border=True):
        st.markdown(
            "<div style='display: flex; align-items: center; gap: 8px; margin-bottom: 4px;'>"
            "<span style='font-size: 1.25rem;'>🎙️</span>"
            "<strong style='font-size: 1rem; color: #38bdf8;'>Voice Input</strong>"
            "<span style='font-size: 0.85rem; color: #94a3b8;'>— Speak in English or Telugu (తెలుగు)</span>"
            "</div>",
            unsafe_allow_html=True,
        )

        recorded_audio_bytes = None
        if hasattr(st, "audio_input"):
            recorded_clip = st.audio_input(
                "Click mic icon to record voice question",
                key="assistant_mic_input",
                help="Click mic icon, speak your question, then stop recording"
            )
            if recorded_clip is not None:
                recorded_audio_bytes = recorded_clip.getvalue()
        else:
            try:
                from audio_recorder_streamlit import audio_recorder
                recorded_audio_bytes = audio_recorder(
                    text="Click Mic to Record",
                    recording_color="#e11d48",
                    neutral_color="#2563eb",
                    icon_name="microphone",
                    icon_size="2x",
                    key="assistant_red_mic_recorder",
                )
            except Exception:
                recorded_audio_bytes = None

        # Auto-process recorded audio clip seamlessly
        if recorded_audio_bytes is not None and len(recorded_audio_bytes) > 0:
            clip_hash = hash(recorded_audio_bytes)
            if st.session_state.get("last_processed_audio_hash") != clip_hash:
                st.session_state["last_processed_audio_hash"] = clip_hash
                with st.spinner("🎙️ Transcribing voice audio & getting AI response..."):
                    files = {"file": ("voice_msg.wav", recorded_audio_bytes, "audio/wav")}
                    result, error = try_request(post, "/chatbot/audio-message", files=files)
                    if error:
                        st.error(f"⚠️ Could not process voice: {error}")
                    else:
                        transcription = result.get("transcription", "")
                        reply = result.get("reply", "Sorry, I couldn't process your request right now.")
                        st.session_state["chat_messages"].append({"sender": "user", "content": f"🎙️ {transcription}"})
                        st.session_state["chat_messages"].append({"sender": "assistant", "content": reply})
                        if auto_audio:
                            st.session_state["latest_audio_reply"] = reply
                        st.rerun()

    # 5. Retrieve & pop pending autoplay reply target
    latest_reply = st.session_state.pop("latest_audio_reply", None)

    # 6. Render Chat Messages History (EXACTLY ONE audio player per assistant message)
    messages = st.session_state.get("chat_messages", [])
    for idx, msg in enumerate(messages):
        role = "user" if msg["sender"] == "user" else "assistant"
        avatar = "👤" if role == "user" else "🤖"
        with st.chat_message(role, avatar=avatar):
            st.write(msg["content"])
            if role == "assistant" and msg["content"] != "Hello! How can I help you today?":
                should_autoplay = bool(latest_reply and auto_audio and msg["content"] == latest_reply and idx == len(messages) - 1)
                _render_ai_voice_response(msg["content"], idx, autoplay=should_autoplay)

    # 7. Single Unified Text Input Box
    user_input = st.chat_input("Ask about your appointments, doctors, prescriptions, or records...")
    if user_input:
        st.session_state["chat_messages"].append({"sender": "user", "content": user_input})

        with st.spinner("Thinking..."):
            result, error = try_request(post, "/chatbot/message", {"message": user_input})
        if error:
            reply = f"Sorry, I couldn't process your request right now. Please try again. ({error})"
        elif result and "reply" in result:
            reply = result["reply"]
        else:
            reply = "Sorry, I couldn't process your request right now. Please try again."

        st.session_state["chat_messages"].append({"sender": "assistant", "content": reply})
        if auto_audio:
            st.session_state["latest_audio_reply"] = reply
        st.rerun()

    # 8. Medical Safety & Clinical Safeguard Disclaimer
    st.markdown("---")
    st.caption(
        "⚕️ **Medical Disclaimer**: SmartCare AI Assistant provides general health information and hospital care management. "
        "It does not provide official medical diagnoses or prescribe medications. For severe or emergency symptoms, please consult a healthcare professional immediately."
    )




def my_files() -> None:
    st.header("My Files")
    st.caption(
        "Upload and download your own files (reports, documents). "
        "Max size and allowed file types are enforced by the server."
    )

    uploaded = st.file_uploader("Upload a file")
    if uploaded is not None and st.button("Upload"):
        files = {"upload": (uploaded.name, uploaded.getvalue(), uploaded.type or "application/octet-stream")}
        _, error = try_request(post, "/files/upload", files=files)
        if error:
            st.error(error)
        else:
            st.success(f"Uploaded '{uploaded.name}'.")
            st.rerun()

    page, error = try_request(get, "/files/mine", {"limit": 50})
    if error:
        st.error(error)
        return
    if not page["items"]:
        st.info("No files uploaded yet.")
        return

    # `st.download_button` needs its `data` ready at render time (no native
    # lazy-fetch-on-click), so every listed file's bytes are fetched eagerly
    # on each render — fine for a personal file list, would need a
    # different UI pattern (e.g. a per-row "prepare download" button) if
    # this list ever needs to hold many large files.
    for f in page["items"]:
        with st.container(border=True):
            size_kb = f["file_size_bytes"] / 1024
            st.write(f"**{f['original_filename']}** ({size_kb:.1f} KB) — {f['created_at'][:16].replace('T', ' ')}")
            content, error = try_request(download_bytes, f"/files/{f['id']}/download")
            if error:
                st.caption(f"Download unavailable: {error}")
            else:
                st.download_button(
                    "Download", data=content, file_name=f["original_filename"], key=f"dl_{f['id']}"
                )


def medical_ocr() -> None:
    st.header("📄 Medical OCR Scanner (PaddleOCR)")
    st.caption("Scan medical documents, paper prescriptions, and lab reports using high-fidelity PaddleOCR text recognition.")

    # Service status indicator
    status_resp, status_err = try_request(ocr_get_status)
    if status_resp:
        engine_name = status_resp.get("engine", "PaddleOCR")
        st.success(f"**OCR Engine Status:** Active ({engine_name})")

    mode = st.radio(
        "Select Scan Mode",
        options=["Prescription Parser", "Lab Report Analyzer", "General Document Scan"],
        horizontal=True
    )

    uploaded_file = st.file_uploader(
        "Upload Medical Document (JPG, PNG, WEBP)",
        type=["jpg", "jpeg", "png", "webp"]
    )

    if uploaded_file is not None:
        file_bytes = uploaded_file.getvalue()
        col1, col2 = st.columns([1, 1])

        with col1:
            st.subheader("Document Image")
            st.image(file_bytes, use_column_width=True)

        with col2:
            st.subheader("Extracted Details & Insights")
            if st.button("🚀 Process with PaddleOCR", type="primary", use_container_width=True):
                with st.spinner("Analyzing document with PaddleOCR..."):
                    if mode == "Prescription Parser":
                        result, error = try_request(ocr_parse_prescription, file_bytes, uploaded_file.name)
                        if error:
                            st.error(error)
                        elif result:
                            st.success(f"Processed in {result['processing_time_ms']} ms")
                            st.markdown(f"**Doctor:** {result['doctor_name'] or 'N/A'} | **Patient:** {result['patient_name'] or 'N/A'} | **Date:** {result['date'] or 'N/A'}")

                            st.write("### Prescribed Medicines")
                            for med in result.get("medicines", []):
                                with st.container(border=True):
                                    st.markdown(f"💊 **{med['medicine_name']}** — {med.get('dosage', '')}")
                                    st.caption(f"**Frequency:** {med.get('frequency')} | **Duration:** {med.get('duration')} | **Instructions:** {med.get('instructions')}")

                            with st.expander("Show Raw OCR Text"):
                                st.code(result.get("full_text", ""))

                    elif mode == "Lab Report Analyzer":
                        result, error = try_request(ocr_parse_lab_report, file_bytes, uploaded_file.name)
                        if error:
                            st.error(error)
                        elif result:
                            st.success(f"Processed in {result['processing_time_ms']} ms")
                            st.markdown(f"**Lab:** {result['lab_name']} | **Patient:** {result['patient_name']} | **Date:** {result['report_date']}")

                            st.write("### Diagnostic Test Results")
                            for item in result.get("items", []):
                                with st.container(border=True):
                                    flag = "⚠️ **ABNORMAL**" if item.get("is_abnormal") else "✅ Normal"
                                    st.markdown(f"🧪 **{item['test_name']}**: `{item['value']} {item.get('unit', '')}` ({flag})")
                                    st.caption(f"Reference Range: {item.get('reference_range', 'N/A')}")

                            with st.expander("Show Raw OCR Text"):
                                st.code(result.get("full_text", ""))

                    else:  # General Document Scan
                        result, error = try_request(ocr_scan_image, file_bytes, uploaded_file.name)
                        if error:
                            st.error(error)
                        elif result:
                            st.success(f"Recognized {result['total_words']} words in {result['processing_time_ms']} ms")
                            st.text_area("Extracted Document Text", value=result.get("full_text", ""), height=250)

                            with st.expander("Bounding Boxes & Confidence Scores"):
                                for wb in result.get("word_boxes", []):
                                    st.write(f"- **{wb['text']}** (conf: {wb['confidence']*100:.1f}%)")
