import json
import re
from typing import Any, Optional

import requests

from config import Config


class MiniMaxServiceError(RuntimeError):
    """Raised when the MiniMax explanation request cannot be completed."""


LANGUAGE_BOOST_MAP = {
    "English": "English",
    "Spanish": "Spanish",
    "Mandarin Chinese": "Chinese",
    "Cantonese": "Chinese,Yue",
    "French": "French",
}

def _demo_mode() -> bool:
    """True when no MiniMax key is configured.

    Demo mode lets anyone run the full scan flow (OCR included) without an
    API key or cost. Responses are clearly labelled and make no medical
    claims beyond echoing the OCR text for human verification.
    """
    return not Config.MINIMAX_API_KEY


def _strip_reasoning(content: str) -> str:
    return re.sub(r"(?s)^<think>.*?</think>\s*", "", content).strip()


def _extract_message_content(payload: dict[str, Any]) -> str:
    try:
        content = payload["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise MiniMaxServiceError("MiniMax returned an unexpected response format.") from exc

    return _strip_reasoning(content)


def _extract_json_block(text: str) -> dict[str, Any]:
    cleaned = _strip_reasoning(text)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if not match:
        raise MiniMaxServiceError("MiniMax returned JSON in an unexpected format.")

    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        raise MiniMaxServiceError("MiniMax returned malformed JSON.") from exc


def _extract_json_response(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        content = payload["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise MiniMaxServiceError("MiniMax returned an unexpected response format.") from exc

    return _extract_json_block(content)


def _build_headers() -> dict[str, str]:
    if not Config.MINIMAX_API_KEY:
        raise MiniMaxServiceError("The MiniMax API key is missing. Please check your .env file.")

    return {
        "Authorization": f"Bearer {Config.MINIMAX_API_KEY}",
        "Content-Type": "application/json",
    }


def _post_chat(messages: list[dict[str, str]], temperature: float = 0.3) -> dict[str, Any]:
    headers = _build_headers()
    payload = {
        "model": Config.MINIMAX_MODEL,
        "temperature": temperature,
        "messages": messages,
    }

    try:
        response = requests.post(
            f"{Config.MINIMAX_BASE_URL}/chat/completions",
            headers=headers,
            json=payload,
            timeout=Config.MINIMAX_TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        raise MiniMaxServiceError("I couldn't reach MiniMax right now.") from exc

    if response.status_code >= 400:
        try:
            details = response.json()
        except ValueError:
            details = response.text
        raise MiniMaxServiceError(f"MiniMax returned an error: {details}")

    return response.json()


def build_rescan_guidance(ocr_document: dict[str, Any], language: str = "English") -> dict[str, Any]:
    raw_text = (ocr_document.get("raw_text") or "").strip()
    guidance = ocr_document.get("scan_quality", {}).get("message") or (
        "I need a clearer look at the label before I explain it."
    )
    reasons = ocr_document.get("scan_quality", {}).get("reasons") or []
    reasons_text = "\n".join(f"- {reason}" for reason in reasons) or "- The scan is still uncertain."

    if _demo_mode():
        return {
            "assistant_message": (
                "**Demo mode** (no MiniMax key configured). " + guidance
                + "\n\nReadable text so far:\n" + (raw_text or "(almost nothing readable yet)")
            ),
            "tldr": "Demo mode: clearer scan needed.",
            "suggested_questions": [],
            "medication_name": None,
            "needs_rescan": True,
        }

    system_prompt = (
        "You are Mednizer, a gentle medication assistant. When the scan is unclear, do not explain "
        "the medicine yet. Briefly tell the user what to do next in plain language and encourage "
        "them to try another scan."
    )
    user_prompt = f"""
Reply in {language}. The scan is not clear enough yet.

Readable text so far:
{raw_text or "(almost nothing readable yet)"}

Issues:
{reasons_text}

Guidance hint:
{guidance}

Return strict JSON with:
- assistant_message
- tldr
- suggested_questions (should usually be an empty array for an unclear scan)
""".strip()

    data = _post_chat(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.2,
    )
    parsed = _extract_json_response(data)
    return {
        "assistant_message": parsed.get("assistant_message", guidance),
        "tldr": parsed.get("tldr", "Need a clearer scan before explaining the medication."),
        "suggested_questions": parsed.get("suggested_questions") or [],
        "medication_name": None,
        "needs_rescan": True,
    }


def build_medication_overview(ocr_document: dict[str, Any], language: str = "English") -> dict[str, Any]:
    raw_text = (ocr_document.get("raw_text") or "").strip()
    if not raw_text:
        raise MiniMaxServiceError("I couldn't read enough text from that photo to explain it.")

    if _demo_mode():
        excerpt = raw_text[:600]
        return {
            "medication_name": None,
            "tldr": "Demo mode scan (OCR only, no AI explanation).",
            "assistant_message": (
                "**Demo mode** — no MiniMax key is configured, so this is the raw OCR "
                "result without an AI explanation. Please verify it against the label:\n\n"
                + excerpt
                + "\n\nAdd a MINIMAX_API_KEY to enable plain-language explanations and voice."
            ),
            "suggested_questions": [],
            "needs_rescan": False,
        }

    system_prompt = (
        "You are Mednizer, a calm and caring AI companion who explains medication labels to people "
        "with no medical background. Use the OCR evidence carefully, but focus on providing helpful "
        "context rather than repeating text from the label. You may mention what the medicine "
        "is commonly used for, but clearly label that as general information if it is not explicitly "
        "on the bottle. Keep things simple, grounded, and practical. End by inviting the user to ask "
        "what they want to know next."
    )

    user_prompt = f"""
Explain this medication label in {language} for a normal person with no medicine background.

Use this OCR evidence JSON:
{json.dumps(ocr_document, ensure_ascii=True, indent=2)}

Return strict JSON with:
- medication_name: string or null
- tldr: one short sentence for a history log
- assistant_message: markdown text for the first conversational reply
- suggested_questions: array of 2 to 4 natural follow-up questions the user might ask

Rules:
- If OCR is uncertain, say so gently.
- Explain what the medicine is generally good for when you can, but label that as general information if it is not confirmed on the bottle.
- Do not invent timing, food instructions, side effects, or warnings unless supported by the label.
- End the assistant_message with a friendly question asking what the user wants to know.
""".strip()

    data = _post_chat(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.35,
    )
    parsed = _extract_json_response(data)
    return {
        "medication_name": parsed.get("medication_name"),
        "tldr": parsed.get("tldr", "Medication scan completed."),
        "assistant_message": parsed.get("assistant_message", ""),
        "suggested_questions": parsed.get("suggested_questions") or [],
        "needs_rescan": False,
    }


def answer_medication_question(
    ocr_document: dict[str, Any],
    medication_profile: dict[str, Any],
    question: str,
    conversation_history: Optional[list[dict[str, str]]] = None,
    language: str = "English",
) -> dict[str, Any]:
    if not question.strip():
        raise MiniMaxServiceError("Please ask a question about the medication first.")

    history = conversation_history or []
    if _demo_mode():
        return {
            "answer": (
                "**Demo mode** — chat needs a MiniMax key. "
                "Your scan text is shown above; please verify it against the label "
                "and ask a pharmacist or clinician for medical guidance."
            ),
            "short_follow_up": "",
        }
    system_prompt = (
        "You are Mednizer, a patient medication guide for non-experts. Answer clearly and warmly. "
        "Use OCR evidence plus general medication background when helpful, but clearly label any "
        "general medical knowledge that is not confirmed on the bottle. Do not diagnose. If the "
        "question needs a pharmacist or doctor, say so plainly. End with a gentle offer for the next question."
    )
    user_prompt = f"""
Answer the user's medication question in {language}.

Medication profile:
{json.dumps(medication_profile, ensure_ascii=True, indent=2)}

OCR evidence:
{json.dumps(ocr_document, ensure_ascii=True, indent=2)}

Conversation so far:
{json.dumps(history, ensure_ascii=True, indent=2)}

User question:
{question}

Return strict JSON with:
- answer
- short_follow_up
""".strip()

    data = _post_chat(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.4,
    )
    parsed = _extract_json_response(data)
    answer = (parsed.get("answer") or "").strip()
    follow_up = (parsed.get("short_follow_up") or "").strip()
    full_answer = answer if not follow_up else f"{answer}\n\n{follow_up}"
    return {
        "answer": full_answer,
        "short_follow_up": follow_up,
    }


def synthesize_speech(text: str, language: str = "English") -> dict[str, Any]:
    if not text.strip():
        raise MiniMaxServiceError("There is no explanation text to speak aloud.")

    if _demo_mode():
        raise MiniMaxServiceError("Voice is unavailable in demo mode (no MiniMax key configured).")

    headers = _build_headers()
    payload = {
        "model": Config.MINIMAX_TTS_MODEL,
        "text": text,
        "stream": False,
        "language_boost": LANGUAGE_BOOST_MAP.get(language, "auto"),
        "output_format": "url",
        "voice_setting": {
            "voice_id": Config.MINIMAX_TTS_VOICE_ID,
            "speed": Config.MINIMAX_TTS_SPEED,
            "vol": Config.MINIMAX_TTS_VOLUME,
            "pitch": Config.MINIMAX_TTS_PITCH,
        },
        "audio_setting": {
            "sample_rate": 32000,
            "bitrate": 128000,
            "format": "mp3",
            "channel": 1,
        },
    }

    try:
        response = requests.post(
            f"{Config.MINIMAX_BASE_URL}/t2a_v2",
            headers=headers,
            json=payload,
            timeout=Config.MINIMAX_TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        raise MiniMaxServiceError(
            "The explanation is ready, but I couldn't reach MiniMax voice generation."
        ) from exc

    if response.status_code >= 400:
        try:
            details = response.json()
        except ValueError:
            details = response.text
        raise MiniMaxServiceError(f"MiniMax returned an error while generating the voice audio: {details}")

    data = response.json()
    try:
        audio_url = data["data"]["audio"]
    except (KeyError, TypeError) as exc:
        raise MiniMaxServiceError("MiniMax returned an unexpected voice response format.") from exc

    extra_info = data.get("extra_info", {})
    return {
        "audio_url": audio_url,
        "audio_format": extra_info.get("audio_format", "mp3"),
        "audio_length": extra_info.get("audio_length"),
        "audio_sample_rate": extra_info.get("audio_sample_rate"),
        "voice_id": Config.MINIMAX_TTS_VOICE_ID,
        "language_boost": payload["language_boost"],
        "model": Config.MINIMAX_TTS_MODEL,
    }
