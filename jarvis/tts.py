"""Text-to-speech: ElevenLabs / Groq Orpheus neural voices with Windows fallback."""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
import wave
from typing import Callable

from .audio import play_wav_bytes
from .config import Config

# Groq's Orpheus TTS is far more natural than the legacy PlayAI voices.
# Orpheus is limited to ~200 characters per request, so longer replies are chunked.
ORPHEUS_MODEL = "canopylabs/orpheus-v1-english"
ORPHEUS_VOICES = ["daniel", "troy", "austin", "hannah", "diana", "autumn"]
ORPHEUS_MAX_CHARS = 200

ELEVENLABS_DEFAULT_VOICE = "JBFqnCBsd6RMkjVDRZzb"  # "George" - British male
ELEVENLABS_PCM_RATE = 16000
ELEVENLABS_MAX_CHARS = 2000

_EMOJI_RE = re.compile(r"[\U0001F000-\U0001FAFF☀-➿️‍]")
_CODE_BLOCK_RE = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`([^`]*)`")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_URL_RE = re.compile(r"https?://\S+|www\.\S+")
_HEADING_RE = re.compile(r"(?m)^\s*#{1,6}\s*")
_BULLET_RE = re.compile(r"(?m)^\s*(?:[-*+•]|\d+[.)])\s+")
_EMPHASIS_RE = re.compile(r"[*_~`|>]+")


def _clean_for_speech(text: str) -> str:
    """Turn a chat reply into plain spoken text (no markdown, URLs, emoji)."""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CODE_BLOCK_RE.sub(" ", text)
    text = _INLINE_CODE_RE.sub(r"\1", text)
    text = _MD_LINK_RE.sub(r"\1", text)
    text = _URL_RE.sub("the link", text)
    text = _HEADING_RE.sub("", text)
    text = _BULLET_RE.sub("", text)
    text = _EMPHASIS_RE.sub("", text)
    text = _EMOJI_RE.sub("", text)
    text = re.sub(r"J\.A\.R\.V\.I\.S\.?", "Jarvis", text, flags=re.IGNORECASE)

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) > 1:
        # Bullet lists read more naturally as separate sentences.
        sentences = [ln if ln[-1] in ".!?,;:" else ln + "." for ln in lines]
        text = " ".join(sentences)
    else:
        text = lines[0] if lines else ""
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)
    return text.strip()


def _chunk_text(text: str, limit: int) -> list[str]:
    """Split text into chunks of at most `limit` characters, preferring sentence breaks."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= limit:
        return [text]

    chunks: list[str] = []
    remaining = text
    while len(remaining) > limit:
        window = remaining[:limit]
        split_at = -1
        for i in range(len(window) - 1, 0, -1):
            if window[i] in ".!?;:" and (i + 1 >= len(window) or window[i + 1].isspace()):
                split_at = i + 1
                break
        if split_at == -1:
            comma = window.rfind(", ")
            if comma != -1:
                split_at = comma + 1
            else:
                space = window.rfind(" ")
                split_at = space if space > 0 else limit
        chunk = remaining[:split_at].strip()
        if chunk:
            chunks.append(chunk)
        remaining = remaining[split_at:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks


def _pcm16_to_wav_bytes(pcm: bytes, rate: int) -> bytes:
    """Wrap raw 16-bit mono little-endian PCM in a WAV header."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm)
    return buffer.getvalue()


def _short_error(exc: Exception) -> str:
    first_line = str(exc).strip().splitlines()[0] if str(exc).strip() else exc.__class__.__name__
    return first_line[:140]


def _model_problem(exc: Exception) -> str | None:
    """Classify errors that concern the model itself (not the voice):
    returns 'terms' | 'missing' | 'decommissioned' | None."""
    msg = str(exc).lower()
    if "terms acceptance" in msg or "accept the terms" in msg or "terms of service" in msg:
        return "terms"
    if "decommission" in msg:
        return "decommissioned"
    if getattr(exc, "status_code", None) == 404:
        return "missing"
    if "model" in msg and any(w in msg for w in ("not found", "does not exist", "not supported")):
        return "missing"
    return None


class Speaker:
    """Speaks text aloud. Engine is chosen by TTS_ENGINE (auto | elevenlabs | groq | system | none)."""

    def __init__(self, cfg: Config, client=None):
        self.cfg = cfg
        self.client = client
        self.engine = cfg.tts_engine
        self._broken: set[str] = set()
        self._active: str | None = None
        self._providers: list[tuple[str, Callable[[str], None]]] = self._build_providers()

    @property
    def active_provider(self) -> str | None:
        """Key of the voice provider that last worked (e.g. 'groq:...:daniel' or 'system')."""
        return self._active

    # ------------------------------------------------------------- providers
    def _build_providers(self) -> list[tuple[str, Callable[[str], None]]]:
        providers: list[tuple[str, Callable[[str], None]]] = []
        if self.engine == "none":
            return providers

        if self.engine in ("auto", "elevenlabs"):
            if self.cfg.elevenlabs_api_key:
                providers.append(("elevenlabs", self._speak_elevenlabs))
            elif self.engine == "elevenlabs":
                print("[tts] ELEVENLABS_API_KEY is not set; falling back to the Windows voice.")

        if self.engine in ("auto", "groq") and self.client is not None:
            for model, voice, limit in self._groq_candidates():
                key = f"groq:{model}:{voice}"
                providers.append((key, self._make_groq_provider(model, voice, limit)))

        # System voice is the final fallback for auto / elevenlabs / groq / system.
        providers.append(("system", self._speak_system))
        return providers

    def _groq_candidates(self) -> list[tuple[str, str, int]]:
        result: list[tuple[str, str, int]] = []
        seen: set[tuple[str, str]] = set()

        def add(model: str, voice: str) -> None:
            model, voice = (model or "").strip(), (voice or "").strip()
            if not model or not voice or (model, voice) in seen:
                return
            seen.add((model, voice))
            limit = ORPHEUS_MAX_CHARS if "orpheus" in model.lower() else 4000
            result.append((model, voice, limit))

        add(self.cfg.tts_model, self.cfg.tts_voice)
        # Orpheus voices, configured one first if we're already on Orpheus.
        if self.cfg.tts_model == ORPHEUS_MODEL:
            voices = [self.cfg.tts_voice] + ORPHEUS_VOICES
        else:
            voices = ["daniel"] + ORPHEUS_VOICES
        for voice in voices:
            add(ORPHEUS_MODEL, voice)
        return result

    def _make_groq_provider(self, model: str, voice: str, max_chars: int) -> Callable[[str], None]:
        def speak(text: str) -> None:
            self._speak_groq(text, model, voice, max_chars)

        return speak

    # ------------------------------------------------------------------ speak
    def speak(self, text: str) -> None:
        text = _clean_for_speech(text)
        if not text or not self._providers:
            return

        ordered: list[tuple[str, Callable[[str], None]]] = []
        if self._active is not None:
            for key, fn in self._providers:
                if key == self._active and key not in self._broken:
                    ordered.append((key, fn))
                    break
        for key, fn in self._providers:
            if key != self._active and key not in self._broken:
                ordered.append((key, fn))

        for key, fn in ordered:
            if key in self._broken:
                continue
            try:
                fn(text)
                self._active = key
                return
            except Exception as exc:
                self._broken.add(key)
                if key == self._active:
                    self._active = None
                problem = _model_problem(exc) if key.startswith("groq:") else None
                if problem:
                    # The whole model is unusable on this key - skip its other voices.
                    model = key.split(":", 2)[1]
                    for other_key, _ in self._providers:
                        if other_key.startswith(f"groq:{model}:"):
                            self._broken.add(other_key)
                    if problem == "terms":
                        print(
                            f"[tts] Groq model '{model}' needs its terms accepted first. "
                            "Open https://console.groq.com (as the org admin), accept the model's terms, "
                            "then restart. Using the Windows voice until then."
                        )
                    else:
                        print(f"[tts] Groq model '{model}' is unavailable ({_short_error(exc)}). Using another voice...")
                else:
                    print(f"[tts] {key} unavailable ({_short_error(exc)}). Trying another voice...")

    # ------------------------------------------------------------------- groq
    def _speak_groq(self, text: str, model: str, voice: str, max_chars: int) -> None:
        for chunk in _chunk_text(text, max_chars):
            response = self.client.audio.speech.create(
                model=model,
                voice=voice,
                input=chunk,
                response_format="wav",
            )
            data = response.read() if hasattr(response, "read") else response.content
            if not data:
                raise RuntimeError("Groq TTS returned no audio")
            play_wav_bytes(data)

    # ------------------------------------------------------------ elevenlabs
    def _speak_elevenlabs(self, text: str) -> None:
        """Synthesize with ElevenLabs (free tier works) and play the audio."""
        voice_id = (self.cfg.elevenlabs_voice_id or ELEVENLABS_DEFAULT_VOICE).strip()
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=pcm_16000"
        headers = {
            "xi-api-key": self.cfg.elevenlabs_api_key,
            "Content-Type": "application/json",
            "Accept": "audio/pcm",
        }
        payload = {
            "text": text[:ELEVENLABS_MAX_CHARS],
            "model_id": self.cfg.elevenlabs_model or "eleven_multilingual_v2",
        }
        request = urllib.request.Request(
            url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                audio = response.read()
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                body = exc.read().decode("utf-8", errors="replace")
                detail = json.loads(body).get("detail", {}).get("message", body)
            except Exception:
                pass
            raise RuntimeError(f"ElevenLabs HTTP {exc.code}: {detail[:200]}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"ElevenLabs request failed: {exc.reason}") from exc

        if not audio:
            raise RuntimeError("ElevenLabs returned no audio")
        play_wav_bytes(_pcm16_to_wav_bytes(audio, ELEVENLABS_PCM_RATE))

    # ----------------------------------------------------------------- system
    def _speak_system(self, text: str) -> None:
        """OS built-in voice (Windows: SAPI via PowerShell; no extra dependencies)."""
        if sys.platform == "win32":
            script = (
                "[Console]::InputEncoding = [System.Text.Encoding]::UTF8; "
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "$s.Rate = 1; "
                "$s.Speak([Console]::In.ReadToEnd())"
            )
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", script],
                input=text,
                text=True,
                check=False,
                encoding="utf-8",
            )
            if result.returncode != 0:
                print(f"[tts] Windows voice returned exit code {result.returncode}.")
        else:
            for cmd in (["say", text], ["espeak", text]):
                try:
                    subprocess.run(cmd, check=False)
                    return
                except FileNotFoundError:
                    continue
