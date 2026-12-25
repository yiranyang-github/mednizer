# Mednizer

*Your caring AI companion for understanding medication.*

🏆 **2nd Place, AI for Good Hackathon** · Live demo: https://mednizer-sigma.vercel.app

Mednizer helps people who feel stressed or uncertain reading medication labels — especially older adults and non-native speakers — turn a confusing bottle label into a calm, plain-language explanation, spoken aloud.

> This is a cleaned portfolio copy of our hackathon team project. Original repository: https://github.com/fr42k/mednizer — co-developed as a team of two with my teammate (fr42k); we pair-worked across product, frontend, and the OCR → LLM → voice pipeline.

## What it does

- Scan a medication label with the live camera, or upload a photo
- Local OCR (RapidOCR) extracts structured text with line confidence and candidate fields
- MiniMax explains the label in plain language, grounded in the OCR evidence
- Choose an explanation language (English, Spanish, Mandarin Chinese, Cantonese, French)
- MiniMax text-to-speech reads the explanation aloud, with replay
- Ask follow-up questions about the scanned medication, by text or voice

## Architecture

```
Browser (camera / upload)
  → Flask backend  /process-image
    → RapidOCR (local) → structured OCR document
      → MiniMax chat → grounded plain-language explanation
        → MiniMax T2A → spoken audio
  ← explanation text + audio
```

OCR runs locally because MiniMax's text endpoints don't accept image input directly; sending structured OCR evidence (text + confidence + candidate fields) instead of raw text keeps the explanation grounded in what was actually on the label. See [DESIGN.md](DESIGN.md) for the full design overview.

## Safety notes

Mednizer is an information aid, not medical advice. OCR can misread text — including dosage — and an LLM can phrase things incorrectly, so the app shows the raw extracted text alongside the explanation for human verification, and users should always confirm with the label, a pharmacist, or their clinician.

## Run locally

```bash
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
cp .env.example .env   # optional: add your own MINIMAX_API_KEY
./.venv/bin/python app.py
```

Then open http://127.0.0.1:5001.

**Demo mode:** with no `MINIMAX_API_KEY` set, the app still runs end to end — OCR works, and explanation/chat/voice return clearly labelled demo responses instead of errors. Add a key to enable the full MiniMax explanation and voice. Deployed on Vercel via `vercel.json` → `api/index.py`; set `MINIMAX_API_KEY` in the Vercel project's environment variables.

## What I would do next

- Camera-permission timeout with a clear upload fallback message
- Confidence-aware UI: highlight low-confidence OCR fields for verification
- Evaluation set of sample labels to measure OCR/explanation accuracy
