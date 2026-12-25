# Mednizer - Design and Development Overview

## Project Goal

Mednizer is a web-based AI companion that helps users understand medication labels with less stress. It is aimed especially at elderly users and non-native speakers who may struggle with tiny print, unfamiliar wording, or incomplete instructions on prescription bottles.

The product goal is not just technical accuracy. It is emotional clarity: helping someone feel calm, informed, and supported.

## Current Product Shape

The app now supports the core scan-and-explain loop end to end:

1. The user captures a medication label from the browser camera or uploads a photo.
2. The backend extracts visible text from the image with local OCR and builds a structured OCR document.
3. That structured OCR evidence is sent to MiniMax M2.7.
4. MiniMax returns a grounded, plain-language explanation in its own chosen wording and format.
5. The backend sends the final explanation text to MiniMax T2A.
6. MiniMax returns a temporary MP3 URL for playback.
7. The frontend displays both the raw extracted text and the explanation, then plays the generated MiniMax voice audio.

## High-Level Design

The application uses a lightweight client-server architecture.

### Frontend

The frontend is a single-page HTML/CSS/JavaScript application that:

- Requests camera access when available
- Supports photo upload as a fallback path
- Captures image data from the video stream or chosen file
- Lets the user choose an explanation language
- Sends the image to the Flask backend
- Displays OCR output alongside the explanation
- Plays backend-provided MiniMax audio through a standard HTML audio player

### Backend

The backend is a small Flask application that:

- Serves the frontend
- Accepts base64 image payloads at `/process-image`
- Runs OCR locally on the received image
- Builds a structured OCR document with raw text, confidence, layout hints, and candidate fields
- Sends that OCR document to MiniMax for explanation
- Sends the final explanation text to MiniMax T2A for voice generation
- Returns extracted text, OCR metadata, explanation text, and audio metadata as JSON

## Why OCR Is Local

The original concept was to let MiniMax do both OCR and explanation. After validating the current official MiniMax compatible text APIs, the practical implementation changed:

- MiniMax is excellent for the explanation layer
- MiniMax's current compatible text endpoints do not accept image input directly

Because of that, the app now performs OCR locally and delegates the language-heavy interpretation and bedside manner to MiniMax. This keeps the architecture simple while still giving the model the most meaningful work.

Voice generation now also runs through MiniMax, so the explanation and the spoken interaction are produced by the same AI stack rather than split between backend AI and browser speech synthesis.

## Technology Stack

- **Backend**: Python + Flask
- **Frontend**: HTML, CSS, JavaScript
- **OCR**: `rapidocr-onnxruntime`
- **AI Explanation**: MiniMax M2.7 via the OpenAI-compatible `/chat/completions` endpoint
- **Voice Output**: MiniMax T2A via `POST /v1/t2a_v2`
- **Configuration**: `.env` loaded with `python-dotenv`

## Main Implementation Notes

### API Flow

`POST /process-image`

Request:

- JSON body with base64 `image`
- Optional `language`

Response:

- `extracted_text`
- `ocr_document`
- `explanation`
- `audio`
- `audio_error`
- `language`

### Prompting Strategy

The MiniMax prompt is designed to:

- explain the label gently and clearly
- avoid inventing facts that are not supported by the OCR evidence
- use structured OCR hints like line confidence and candidate fields
- distinguish general medication knowledge from bottle-confirmed instructions
- avoid adding warnings or interactions unless they are present in the OCR result
- avoid adding timing, food, or other administration details unless the label supports them

This matters because medication guidance is a high-trust interaction, and the app should stay grounded when the label is partial or blurry.

### Voice Generation Strategy

After the explanation text is created, the backend sends it to MiniMax T2A and asks for a non-streaming MP3 URL. The frontend can then autoplay or replay the same generated voice without depending on browser-specific speech synthesis quality.

This gives the experience:

- more consistent voice quality across browsers
- backend-controlled language and voice settings
- a cleaner path for future branded or cloned voices

### UX Decisions

Several implementation choices were made to better match the product motivation:

- Upload fallback exists because camera permissions are often flaky in real browsers
- The extracted label text is shown directly so users can verify what the app actually read
- Voice playback is replayable rather than one-shot
- OCR metadata is surfaced so users can see when the scan may be less reliable
- The UI uses calm status messaging instead of abrupt technical errors

## What Changed From The Original Plan

The original design document described several TODOs that are now complete:

- camera capture is implemented
- `/process-image` is implemented
- MiniMax integration is real, not stubbed
- the explanation voice is generated by MiniMax instead of browser speech synthesis
- language selection is available in the UI

The biggest architectural changes are:

- OCR is no longer treated as a MiniMax responsibility; it is a local preprocessing step
- the backend now sends MiniMax a richer structured OCR document instead of only plain text
- MiniMax now handles both the explanation and the generated voice response

## Remaining Gaps And Future Work

- Improve OCR robustness for difficult lighting, curved bottles, and dense pharmacy labels
- Add stronger accessibility support and larger text controls
- Consider structured medication parsing for dose, refill count, warnings, and expiration details
- Add reminders and persistence once the core explanation flow is stable
- Revisit a fully remote multimodal flow if MiniMax exposes stable image-input support in future APIs
