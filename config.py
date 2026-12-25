import os

from dotenv import load_dotenv


load_dotenv()


class Config:
    MINIMAX_API_KEY = os.getenv("MINIMAX_API_KEY", "")
    MINIMAX_BASE_URL = os.getenv("MINIMAX_BASE_URL", "https://api.minimax.io/v1").rstrip("/")
    MINIMAX_MODEL = os.getenv("MINIMAX_MODEL", "MiniMax-M2.7")
    MINIMAX_TIMEOUT_SECONDS = int(os.getenv("MINIMAX_TIMEOUT_SECONDS", "45"))
    MINIMAX_TTS_MODEL = os.getenv("MINIMAX_TTS_MODEL", "speech-2.8-turbo")
    MINIMAX_TTS_VOICE_ID = os.getenv("MINIMAX_TTS_VOICE_ID", "English_expressive_narrator")
    MINIMAX_TTS_SPEED = float(os.getenv("MINIMAX_TTS_SPEED", "1.0"))
    MINIMAX_TTS_VOLUME = float(os.getenv("MINIMAX_TTS_VOLUME", "1.0"))
    MINIMAX_TTS_PITCH = int(os.getenv("MINIMAX_TTS_PITCH", "0"))
