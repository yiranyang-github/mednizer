import base64
import re
import tempfile
from pathlib import Path
from typing import Any, Optional


MIME_SUFFIXES = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/heic": ".heic",
}
_OCR_ENGINE = None


class OCRServiceError(RuntimeError):
    """Raised when OCR cannot extract useful label text."""


def _decode_image_data(image_data: str) -> tuple[bytes, str]:
    if "," in image_data and image_data.startswith("data:"):
        header, encoded = image_data.split(",", 1)
        mime_type = header[5:].split(";", 1)[0].lower()
        suffix = MIME_SUFFIXES.get(mime_type, ".jpg")
    else:
        encoded = image_data
        suffix = ".jpg"

    try:
        return base64.b64decode(encoded), suffix
    except (ValueError, base64.binascii.Error) as exc:
        raise OCRServiceError("The uploaded image could not be decoded.") from exc


def _get_ocr_engine() -> Any:
    global _OCR_ENGINE

    if _OCR_ENGINE is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError as exc:
            raise OCRServiceError(
                "OCR support is not installed. Run `./.venv/bin/pip install -r requirements.txt` first."
            ) from exc

        _OCR_ENGINE = RapidOCR()

    return _OCR_ENGINE


def _line_sort_key(item: list[Any]) -> tuple[float, float]:
    points = item[0]
    avg_y = sum(point[1] for point in points) / len(points)
    min_x = min(point[0] for point in points)
    return (round(avg_y / 12), min_x)


def _normalize_line(item: list[Any], index: int) -> dict[str, Any]:
    points = item[0]
    text = item[1].strip()
    confidence = round(float(item[2]), 4) if len(item) > 2 else None
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return {
        "index": index,
        "text": text,
        "confidence": confidence,
        "bbox": {
            "left": round(min(xs), 2),
            "top": round(min(ys), 2),
            "right": round(max(xs), 2),
            "bottom": round(max(ys), 2),
        },
    }


def _looks_like_medication_name(text: str) -> bool:
    lowered = text.lower()
    if lowered.startswith(("take ", "refill", "use ", "warning", "caution")):
        return False
    return bool(
        re.search(r"\b\d+\s?(mg|mcg|g|ml|%)\b", text, re.IGNORECASE)
        or re.search(r"\b\d+[oO]\s?(mg|mcg|g|ml|%)\b", text, re.IGNORECASE)
        or re.search(r"\b(tab|tablet|capsule|cap|solution|syrup)\b", text, re.IGNORECASE)
    )


def _infer_candidate_fields(lines: list[dict[str, Any]]) -> dict[str, Any]:
    medication_name = None
    dosage = None
    directions = []
    warnings = []
    refill_info = None
    dates = []

    for line in lines:
        text = line["text"]
        lowered = text.lower()

        if medication_name is None and _looks_like_medication_name(text):
            medication_name = text

        if dosage is None:
            match = re.search(r"\b(\d+|\d+[oO])\s?(mg|mcg|g|ml|%)\b", text, re.IGNORECASE)
            if match:
                dosage = match.group(0)

        if any(keyword in lowered for keyword in ["take ", "tablet", "capsule", "mouth", "daily", "twice", "once"]):
            directions.append(text)

        if any(keyword in lowered for keyword in ["warning", "caution", "avoid", "side effect", "drows", "pain", "call"]):
            warnings.append(text)

        if refill_info is None and "refill" in lowered:
            refill_info = text

        if re.search(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b", text) or re.search(r"\b\d{2}/\d{4}\b", text):
            dates.append(text)

    return {
        "medication_name_candidate": medication_name,
        "dosage_candidate": dosage,
        "directions_candidates": directions[:3],
        "warning_candidates": warnings[:4],
        "refill_candidate": refill_info,
        "date_candidates": dates[:4],
    }


def _assess_scan_quality(
    raw_text: str, average_confidence: Optional[float], candidate_fields: dict[str, Any]
) -> dict[str, Any]:
    reasons = []
    guidance_parts = []

    if not candidate_fields.get("medication_name_candidate"):
        reasons.append("I can't clearly make out the medication name yet.")
        guidance_parts.append("move a little closer so the medication name fills more of the frame")

    if average_confidence is not None and average_confidence < 0.9:
        reasons.append("Some of the label text still looks blurry or uncertain.")
        guidance_parts.append("hold the bottle steadier and let the camera focus before scanning")

    if len(raw_text) < 24:
        reasons.append("I only picked up a small amount of text.")
        guidance_parts.append("tilt the label to reduce glare and keep the printed side facing the camera")

    if reasons:
        unique_guidance = []
        for item in guidance_parts:
            if item not in unique_guidance:
                unique_guidance.append(item)
        return {
            "status": "needs_rescan",
            "reasons": reasons,
            "message": (
                "I can't see the label clearly enough yet. Please "
                + ", then ".join(unique_guidance[:3])
                + ", and try again."
            ),
        }

    return {
        "status": "ready",
        "reasons": [],
        "message": "The label looks clear enough to talk through together.",
    }


def extract_ocr_document_from_data_url(image_data: str) -> dict[str, Any]:
    image_bytes, suffix = _decode_image_data(image_data)

    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_image:
        temp_image.write(image_bytes)
        temp_image_path = Path(temp_image.name)

    try:
        result, elapsed = _get_ocr_engine()(str(temp_image_path))
    except Exception as exc:
        raise OCRServiceError("The OCR step could not be completed.") from exc
    finally:
        temp_image_path.unlink(missing_ok=True)

    if not result:
        raise OCRServiceError(
            "I couldn't read enough medication text from that image. Please try a sharper, closer photo."
        )

    sorted_items = sorted(result, key=_line_sort_key)
    lines = []
    for index, item in enumerate(sorted_items):
        if len(item) > 1 and item[1].strip():
            lines.append(_normalize_line(item, index))

    extracted_text = "\n".join(line["text"] for line in lines).strip()
    if len(extracted_text) < 8:
        raise OCRServiceError(
            "I couldn't read enough medication text from that image. Please try a sharper, closer photo."
        )

    confidences = [line["confidence"] for line in lines if line["confidence"] is not None]
    average_confidence = round(sum(confidences) / len(confidences), 4) if confidences else None
    processing_ms = None
    if elapsed:
        processing_ms = round(sum(float(part) for part in elapsed) * 1000, 2)

    candidate_fields = _infer_candidate_fields(lines)
    scan_quality = _assess_scan_quality(extracted_text, average_confidence, candidate_fields)

    return {
        "raw_text": extracted_text,
        "line_count": len(lines),
        "average_confidence": average_confidence,
        "processing_ms": processing_ms,
        "lines": lines,
        "candidate_fields": candidate_fields,
        "scan_quality": scan_quality,
    }
