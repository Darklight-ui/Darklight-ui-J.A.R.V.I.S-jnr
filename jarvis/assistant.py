"""The main assistant loop: listen -> transcribe -> think -> speak."""

from __future__ import annotations

import re
import time

from groq import APIConnectionError, APIStatusError, Groq, RateLimitError

from .audio import MicRecorder
from .brain import Brain, ModelUnavailableError
from .config import Config
from .stt import Transcriber
from .tts import Speaker

EXIT_PHRASES = {
    "exit",
    "quit",
    "goodbye",
    "good bye",
    "bye",
    "shut down",
    "shutdown",
    "power down",
    "stop listening",
}

# While the conversation window is open, these make Jarvis go back to sleep.
SLEEP_PHRASES = {
    "go to sleep",
    "sleep",
    "go to sleep now",
    "standby",
    "stand by",
    "that's all",
    "thats all",
    "that's it",
    "thats it",
    "never mind",
    "nevermind",
    "dismissed",
    "stop",
    "no thanks",
}


class ConfigError(RuntimeError):
    """Raised when the project is not configured (e.g. missing API key)."""


class Assistant:
    def __init__(self, cfg: Config, *, mute: bool = False, text_mode: bool = False, no_wake: bool = False):
        if not cfg.groq_api_key:
            raise ConfigError(
                "GROQ_API_KEY is missing.\n"
                "  1. Get a free key at https://console.groq.com/keys\n"
                "  2. Paste it into the .env file:  GROQ_API_KEY=gsk_...\n"
                "  3. Run again."
            )
        self.cfg = cfg
        self.text_mode = text_mode
        self.user_name = cfg.user_name or "sir"

        self.client = Groq(api_key=cfg.groq_api_key)
        self.brain = Brain(self.client, cfg)
        self.speaker = Speaker(cfg, client=None if mute else self.client)

        self.mic: MicRecorder | None = None
        self.transcriber: Transcriber | None = None
        if not text_mode:
            self.mic = MicRecorder(cfg)
            self.transcriber = Transcriber(self.client, cfg.stt_model)

        self.wake_word = ""
        if not text_mode and not no_wake and cfg.input_mode == "wake":
            self.wake_word = cfg.wake_word.lower().strip()

        # Monotonic time until which follow-up commands need no wake word (0 = asleep).
        self._awake_until = 0.0

    # ------------------------------------------------------------- wake state
    def _wake(self) -> None:
        """Open (or refresh) the follow-up conversation window."""
        self._awake_until = time.monotonic() + self.cfg.follow_up_window

    def _is_awake(self) -> bool:
        return self._awake_until > 0 and time.monotonic() < self._awake_until

    def _sleep(self) -> None:
        self._awake_until = 0.0

    # ------------------------------------------------------------------ loop
    def run(self) -> None:
        self._banner()
        if self.mic is not None:
            noise = self.mic.calibrate()
            print(f"[mic] Calibrated (ambient noise: {noise:.4f}).")
            if self.wake_word:
                window = f"{self.cfg.follow_up_window:.0f}s"
                print(
                    f'[mic] Say "{self.wake_word.capitalize()}" to wake me (e.g. "{self.wake_word.capitalize()}, what time is it?").\n'
                    f"[mic] After waking, you can keep talking without the wake word for {window} after each reply.\n"
                    f"[mic] Say \"that's all\" or \"go to sleep\" to end the conversation. Press Ctrl+C to exit."
                )
            else:
                print("[mic] Listening for speech. Press Ctrl+C to exit.")
            print()

        while True:
            user_text = self._get_input()
            if user_text is None:
                continue

            if user_text.lower() in EXIT_PHRASES:
                farewell = f"Goodbye, {self.user_name}."
                print(f"J.A.R.V.I.S.: {farewell}")
                self.speaker.speak(farewell)
                return

            if self.wake_word and self._is_awake() and user_text.lower() in SLEEP_PHRASES:
                self._sleep()
                reply = f"Going back to standby, {self.user_name}. Say '{self.wake_word}' when you need me."
                print(f"J.A.R.V.I.S.: {reply}")
                self.speaker.speak(reply)
                continue

            try:
                reply = self.brain.chat(user_text)
            except RateLimitError:
                reply = "I'm being rate limited at the moment, sir. Give me a few seconds and try again."
            except APIConnectionError:
                reply = "I can't reach the Groq servers. Please check your internet connection, sir."
            except APIStatusError as exc:
                detail = (getattr(exc, "message", None) or str(exc)).strip()
                print(f"[brain] API error {exc.status_code}: {detail}")
                if exc.status_code == 401:
                    reply = "Your Groq API key was rejected. Please check it in the .env file, sir."
                elif exc.status_code == 429:
                    reply = "I'm being rate limited at the moment, sir. Give me a few seconds and try again."
                elif exc.status_code == 404:
                    reply = (
                        "That model isn't available on Groq anymore, sir. "
                        "Run python main.py --models to see which models your key can use."
                    )
                else:
                    reply = f"The AI service returned an error ({exc.status_code}), sir. Check the console for details."
            except ModelUnavailableError as exc:
                print(f"[brain] {exc}")
                reply = "I couldn't reach any working AI model, sir. Check the console for details."

            print(f"J.A.R.V.I.S.: {reply}")
            self.speaker.speak(reply)
            if self.wake_word:
                # Keep the conversation open for the next reply window.
                self._wake()

    # ----------------------------------------------------------------- input
    def _banner(self) -> None:
        mode = "text" if self.text_mode else self.cfg.input_mode
        engine = self.cfg.tts_engine
        print("=" * 60)
        print("  J.A.R.V.I.S.  -  Personal AI Assistant (powered by Groq)")
        print(f"  Brain: {self.cfg.llm_model}   |   Input: {mode}   |   Voice: {engine}")
        print("=" * 60)
        if self.text_mode:
            print("Type your message and press Enter. Type 'exit' to quit.")

    def _get_input(self) -> str | None:
        if self.text_mode:
            try:
                text = input("\nYou: ").strip()
            except EOFError:
                raise KeyboardInterrupt
            return text or None

        assert self.mic is not None and self.transcriber is not None
        while True:
            awake = self._is_awake()
            timeout = max(0.0, self._awake_until - time.monotonic()) if awake else None
            if awake and timeout <= 0.05:
                print(f"[wake] Conversation timed out after {self.cfg.follow_up_window:.0f}s - going back to standby.")
                self._sleep()
                continue
            try:
                audio = self.mic.record_utterance(timeout=timeout)
            except Exception as exc:
                print(f"[mic] Recording error: {exc}")
                time.sleep(0.5)
                continue
            if audio is None:
                if awake:
                    print(f"[wake] Conversation timed out after {self.cfg.follow_up_window:.0f}s - going back to standby.")
                    self._sleep()
                continue

            try:
                heard = self.transcriber.transcribe(audio)
            except (RateLimitError, APIConnectionError, APIStatusError) as exc:
                print(f"[stt] Transcription failed: {exc}")
                continue

            if not heard:
                continue
            print(f"You (voice): {heard}")

            if not self.wake_word:
                return heard

            addressed, command = self._parse_wake(heard)
            if addressed:
                # Wake word said (with or without a command): open the conversation window.
                self._wake()
                if command:
                    return command
                reply = f"Yes, {self.user_name}?"
                print(f"J.A.R.V.I.S.: {reply}")
                self.speaker.speak(reply)
                continue

            if self._is_awake():
                # Already in a conversation - no need to repeat the wake word.
                return heard

            print(f'[wake] Not addressed to me (say "{self.wake_word}"). Still listening...')

    def _parse_wake(self, text: str) -> tuple[bool, str]:
        """Return (was_addressed, command_without_wake_word)."""
        wake = re.escape(self.wake_word)
        leading = re.compile(rf"^\s*(?:hey\s+|ok(?:ay)?\s+)?{wake}\b[\s,;:.!?-]*", re.IGNORECASE)
        match = leading.match(text)
        if match:
            return True, text[match.end():].strip()
        if re.search(rf"\b{wake}\b", text, re.IGNORECASE):
            return True, re.sub(
                rf"\b{wake}\b[\s,;:.!?-]*", "", text, count=1, flags=re.IGNORECASE
            ).strip()
        return False, ""
