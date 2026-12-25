from pathlib import Path
from flask import Flask, jsonify, render_template, request
from typing import Optional

from minimax_service import (
    MiniMaxServiceError,
    answer_medication_question,
    build_medication_overview,
    build_rescan_guidance,
    synthesize_speech,
)
from ocr_service import OCRServiceError, extract_ocr_document_from_data_url

BASE_DIR = Path(__file__).resolve().parent
app = Flask(
    __name__,
    template_folder=str(BASE_DIR / "templates"),
    static_folder=str(BASE_DIR / "static"),
)


def _audio_payload(text: str, language: str) -> tuple[Optional[dict], Optional[str]]:
    audio = None
    audio_error = None
    try:
        audio = synthesize_speech(text, language=language)
    except MiniMaxServiceError as exc:
        audio_error = str(exc)
    return audio, audio_error


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/health")
def health():
    return jsonify({"status": "ok"})


@app.route("/process-image", methods=["POST"])
def process_image():
    data = request.get_json(silent=True) or {}
    image_data = data.get("image")
    language = (data.get("language") or "English").strip()

    if not image_data:
        return jsonify({"error": "Please capture or upload a medication photo first."}), 400

    try:
        ocr_document = extract_ocr_document_from_data_url(image_data)
    except OCRServiceError as exc:
        return jsonify({"error": str(exc)}), 422

    try:
        if ocr_document["scan_quality"]["status"] == "needs_rescan":
            medication_profile = build_rescan_guidance(ocr_document, language=language)
        else:
            medication_profile = build_medication_overview(ocr_document, language=language)
    except MiniMaxServiceError as exc:
        return jsonify({"error": str(exc), "extracted_text": ocr_document["raw_text"]}), 502

    assistant_message = medication_profile["assistant_message"]
    audio, audio_error = _audio_payload(assistant_message, language)

    return jsonify(
        {
            "ocr_document": ocr_document,
            "extracted_text": ocr_document["raw_text"],
            "medication_profile": medication_profile,
            "assistant_message": assistant_message,
            "audio": audio,
            "audio_error": audio_error,
            "language": language,
        }
    )


@app.route("/medication-chat", methods=["POST"])
def medication_chat():
    data = request.get_json(silent=True) or {}
    question = (data.get("question") or "").strip()
    language = (data.get("language") or "English").strip()
    ocr_document = data.get("ocr_document") or {}
    medication_profile = data.get("medication_profile") or {}
    conversation_history = data.get("conversation_history") or []

    if not question:
        return jsonify({"error": "Please ask a question first."}), 400

    if not ocr_document:
        return jsonify({"error": "I need a medication scan before we can chat about it."}), 400

    try:
        answer_payload = answer_medication_question(
            ocr_document=ocr_document,
            medication_profile=medication_profile,
            question=question,
            conversation_history=conversation_history,
            language=language,
        )
    except MiniMaxServiceError as exc:
        return jsonify({"error": str(exc)}), 502

    audio, audio_error = _audio_payload(answer_payload["answer"], language)
    return jsonify(
        {
            "answer": answer_payload["answer"],
            "short_follow_up": answer_payload["short_follow_up"],
            "audio": audio,
            "audio_error": audio_error,
        }
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5001, debug=True)
