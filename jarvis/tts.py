"""Text-to-speech: Groq TTS with a built-in Windows voice fallback."""

from __future__ import annotations

import subprocess
import sys

from .audio import play_wav_bytes
from .config import Config


class Speaker:
    """Speaks text aloud. Engine is chosen by TTS_ENGINE (auto | groq | system | none)."""

    def __init__(self, cfg: Config, client=None):
        self.cfg = cfg
        self.client = client
        self.engine = cfg.tts_engine
        self._groq_broken = False

    def speak(self, text: str) -> None:
        text = (text or "").strip()
        if not text or self.engine == "none":
            return

        if self.engine in ("auto", "groq") and self.client is not None and not self._groq_broken:
            try:
                self._speak_groq(text)
                return
            except Exception as exc:
                self._groq_broken = True
                if self.engine == "groq":
                    print(f"[tts] Groq TTS failed: {exc}. Falling back to the system voice.")

        if self.engine != "none":
            self._speak_system(text)

    def _speak_groq(self, text: str) -> None:
        response = self.client.audio.speech.create(
            model=self.cfg.tts_model,
            voice=self.cfg.tts_voice,
            input=text[:4000],
            response_format="wav",
        )
        data = response.read() if hasattr(response, "read") else response.content
        if not data:
            raise RuntimeError("Groq TTS returned no audio")
        play_wav_bytes(data)

    def _speak_system(self, text: str) -> None:
        """Use the OS built-in voice (Windows: SAPI via PowerShell; no extra dependencies)."""
        if sys.platform == "win32":
            script = (
                "[Console]::InputEncoding = [System.Text.Encoding]::UTF8; "
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "$s.Rate = 1; "
                "$s.Speak([Console]::In.ReadToEnd())"
            )
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", script],
                input=text,
                text=True,
                check=False,
                encoding="utf-8",
            )
        else:
            for cmd in (["say", text], ["espeak", text]):
                try:
                    subprocess.run(cmd, check=False)
                    return
                except FileNotFoundError:
                    continue
