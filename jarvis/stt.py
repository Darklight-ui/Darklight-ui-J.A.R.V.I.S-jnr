"""Speech-to-text using Groq Whisper."""

from __future__ import annotations

import io
import wave

import numpy as np


def to_wav_bytes(audio: np.ndarray, samplerate: int) -> bytes:
    """Convert float32 mono audio in [-1, 1] to 16-bit PCM WAV bytes."""
    audio = np.asarray(audio, dtype=np.float32).flatten()
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak > 1.0:
        audio = audio / peak
    pcm = (np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2")

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(samplerate)
        wf.writeframes(pcm.tobytes())
    return buffer.getvalue()


class Transcriber:
    """Turns recorded speech into text via Groq's Whisper endpoint."""

    def __init__(self, client, model: str, sample_rate: int = 16000):
        self.client = client
        self.model = model
        self.sample_rate = sample_rate

    def transcribe(self, audio: np.ndarray) -> str:
        """Transcribe 16 kHz float32 mono audio. Returns stripped text."""
        if audio is None or len(audio) == 0:
            return ""
        wav_bytes = to_wav_bytes(audio, self.sample_rate)
        response = self.client.audio.transcriptions.create(
            file=("audio.wav", wav_bytes, "audio/wav"),
            model=self.model,
            response_format="json",
        )
        return (getattr(response, "text", "") or "").strip()
