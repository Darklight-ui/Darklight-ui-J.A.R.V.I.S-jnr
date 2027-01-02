"""Configuration loaded from environment variables / .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _env(name: str, default: str = "") -> str:
    value = os.getenv(name)
    return value.strip() if value is not None and value.strip() != "" else default


def _env_float(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
    except ValueError:
        return default


def _env_int(name: str, default: int | None) -> int | None:
    raw = _env(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass
class Config:
    groq_api_key: str = ""
    llm_model: str = "openai/gpt-oss-120b"
    stt_model: str = "whisper-large-v3-turbo"

    tts_engine: str = "auto"  # auto | elevenlabs | groq | system | none
    tts_model: str = "canopylabs/orpheus-v1-english"
    tts_voice: str = "daniel"

    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "JBFqnCBsd6RMkjVDRZzb"
    elevenlabs_model: str = "eleven_multilingual_v2"

    input_mode: str = "wake"  # wake | vad | text
    wake_word: str = "jarvis"
    follow_up_window: float = 30.0  # seconds to keep accepting commands after waking
    user_name: str = "Emmanuel"

    sample_rate: int = 16000
    silence_seconds: float = 1.1
    max_utterance_seconds: float = 20.0
    input_device: int | None = None

    memory_file: Path = ROOT / "data" / "memory.json"
    personal_file: Path = ROOT / "data" / "personal.json"

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            groq_api_key=_env("GROQ_API_KEY"),
            llm_model=_env("GROQ_MODEL", "openai/gpt-oss-120b"),
            stt_model=_env("GROQ_STT_MODEL", "whisper-large-v3-turbo"),
            tts_engine=_env("TTS_ENGINE", "auto").lower(),
            tts_model=_env("GROQ_TTS_MODEL", "canopylabs/orpheus-v1-english"),
            tts_voice=_env("GROQ_TTS_VOICE", "daniel"),
            elevenlabs_api_key=_env("ELEVENLABS_API_KEY"),
            elevenlabs_voice_id=_env("ELEVENLABS_VOICE_ID", "JBFqnCBsd6RMkjVDRZzb"),
            elevenlabs_model=_env("ELEVENLABS_MODEL", "eleven_multilingual_v2"),
            input_mode=_env("INPUT_MODE", "wake").lower(),
            wake_word=_env("WAKE_WORD", "jarvis"),
            follow_up_window=_env_float("FOLLOW_UP_SECONDS", 30.0),
            user_name=_env("USER_NAME", "Emmanuel"),
            sample_rate=_env_int("SAMPLE_RATE", 16000) or 16000,
            silence_seconds=_env_float("SILENCE_SECONDS", 1.1),
            max_utterance_seconds=_env_float("MAX_UTTERANCE_SECONDS", 20.0),
            input_device=_env_int("INPUT_DEVICE", None),
            memory_file=ROOT / "data" / "memory.json",
            personal_file=ROOT / "data" / "personal.json",
        )
