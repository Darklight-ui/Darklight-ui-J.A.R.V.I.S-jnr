"""The 'brain': Groq chat completions with tool calling and persistent memory."""

from __future__ import annotations

import json
from datetime import datetime

from groq import APIStatusError

from .config import Config
from .personal import format_personal_context, load_personal_data
from .tools import TOOL_SCHEMAS, execute_tool

MAX_TOOL_ROUNDS = 6
MAX_HISTORY_MESSAGES = 20

# If the configured chat model is no longer hosted by Groq (404 / decommissioned),
# try these in order until one works.
FALLBACK_MODELS = [
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3.8-27b",
    "allam-2-7b",
]


class ModelUnavailableError(RuntimeError):
    """Raised when Groq rejects every configured/fallback chat model."""


def _looks_like_missing_model(exc: APIStatusError) -> bool:
    """True if the API error means 'this model doesn't exist / was retired'."""
    if exc.status_code == 404:
        return True
    text = str(exc).lower()
    return exc.status_code == 400 and "model" in text and any(
        word in text for word in ("decommission", "does not exist", "not exist", "unavailable")
    )


class Brain:
    """Talks to the Groq Chat Completions API and manages conversation memory."""

    def __init__(self, client, cfg: Config):
        self.client = client
        self.cfg = cfg
        self.history: list[dict] = self._load_history()
        self.personal_data = load_personal_data(cfg.personal_file)
        self._candidates = self._build_candidates()
        self.model = self._candidates[0]
        self._rejected: set[str] = set()

    def _build_candidates(self) -> list[str]:
        seen: set[str] = set()
        ordered: list[str] = []
        for name in [self.cfg.llm_model, *FALLBACK_MODELS]:
            name = (name or "").strip()
            if name and name not in seen:
                seen.add(name)
                ordered.append(name)
        return ordered

    # ------------------------------------------------------------------ memory
    def _load_history(self) -> list[dict]:
        try:
            raw = self.cfg.memory_file.read_text(encoding="utf-8")
            data = json.loads(raw)
            messages = data.get("messages", []) if isinstance(data, dict) else data
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(messages, list):
            return []
        return [
            m
            for m in messages
            if isinstance(m, dict)
            and m.get("role") in ("user", "assistant")
            and isinstance(m.get("content"), str)
        ]

    def _save_history(self) -> None:
        try:
            self.cfg.memory_file.parent.mkdir(parents=True, exist_ok=True)
            payload = {"messages": self.history}
            self.cfg.memory_file.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
            )
        except OSError as exc:
            print(f"[memory] Could not save conversation: {exc}")

    def _trim_and_save(self) -> None:
        if len(self.history) > MAX_HISTORY_MESSAGES:
            self.history = self.history[-MAX_HISTORY_MESSAGES:]
            while self.history and self.history[0]["role"] != "user":
                self.history.pop(0)
        self._save_history()

    # ------------------------------------------------------------------ prompt
    def _system_prompt(self) -> str:
        profile = self.personal_data.get("profile", {})
        name = profile.get("name") if isinstance(profile, dict) else None
        name = name or self.cfg.user_name or "sir"
        now = datetime.now()
        personal_context = format_personal_context(self.personal_data)
        profile_block = f"\nKnown personal context:\n{personal_context}\n" if personal_context else ""
        return (
            "You are J.A.R.V.I.S., a witty, calm and loyal personal AI assistant running on a "
            f"Windows PC. You address the user as '{name}' and have a dry, British butler-style "
            "wit, but you are always helpful and never rude.\n"
            f"The user's confirmed name is '{name}'. If asked what the user's name is, answer "
            f"that it is '{name}' exactly; do not say that the name is unknown.\n"
            f"Current local date and time: {now:%A}, {now:%B} {now.day}, {now:%Y} at {now:%I:%M %p}.\n"
            f"{profile_block}"
            "Rules:\n"
            "- Treat the known personal context as user-approved information. Use it to personalize "
            "briefings, scheduling and task help, and do not pretend to know facts that are absent.\n"
            "- If the user gives a stable personal fact or preference, use the remember_user_fact tool "
            "rather than relying only on conversation history.\n"
            "- Before adding a reminder or task, confirm the exact text and time when the request is ambiguous.\n"
            "- Your replies are spoken aloud, so keep them short (1-3 sentences) unless the user "
            "asks for detail. Avoid markdown, bullet lists, code blocks and emoji.\n"
            "- Use the provided tools to open apps and websites and to check the time or system "
            "status. Never claim you did something unless the tool reported success.\n"
            "- If a tool fails, say so briefly and suggest what to try instead.\n"
            "- If the user asks for something you have no tool for, say plainly that you cannot do it."
        )

    # ------------------------------------------------------------------- model
    def _create_completion(self, messages: list[dict]):
        """Call the chat API, falling back to other models if the current one is missing."""
        for model in self._candidates:
            if model in self._rejected:
                continue
            try:
                response = self.client.chat.completions.create(
                    model=model,
                    messages=messages,
                    tools=TOOL_SCHEMAS,
                    tool_choice="auto",
                    temperature=0.6,
                    max_tokens=1024,
                )
            except APIStatusError as exc:
                if _looks_like_missing_model(exc):
                    detail = (getattr(exc, "message", None) or str(exc)).strip()
                    print(f"[brain] Model '{model}' is not available on Groq ({detail}). Trying another...")
                    self._rejected.add(model)
                    continue
                raise

            if model != self.model:
                print(f"[brain] Using chat model '{model}' (set GROQ_MODEL={model} in .env to make it permanent).")
                self.model = model
            return response

        tried = ", ".join(self._candidates)
        raise ModelUnavailableError(
            "None of the chat models I tried are available on your Groq account "
            f"({tried}). Run 'python main.py --models' to see which models your key can use, "
            "then put one in .env as GROQ_MODEL."
        )

    # ------------------------------------------------------------------- chat
    def chat(self, user_text: str) -> str:
        """Send a user message, run any tool calls, and return Jarvis's final reply."""
        self.personal_data = load_personal_data(self.cfg.personal_file)
        self.history.append({"role": "user", "content": user_text})
        messages: list[dict] = [{"role": "system", "content": self._system_prompt()}] + self.history

        try:
            for _ in range(MAX_TOOL_ROUNDS):
                response = self._create_completion(messages)
                message = response.choices[0].message
                tool_calls = getattr(message, "tool_calls", None) or []

                if not tool_calls:
                    reply = (message.content or "").strip() or "I'm not sure what to say to that, sir."
                    self.history.append({"role": "assistant", "content": reply})
                    self._trim_and_save()
                    return reply

                messages.append(
                    {
                        "role": "assistant",
                        "content": message.content or "",
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {
                                    "name": tc.function.name,
                                    "arguments": tc.function.arguments,
                                },
                            }
                            for tc in tool_calls
                        ],
                    }
                )
                for tc in tool_calls:
                    print(f"  [tool] {tc.function.name}({tc.function.arguments})")
                    result = execute_tool(tc.function.name, tc.function.arguments)
                    result_preview = result.replace("\n", " | ")
                    print(f"  [tool] -> {result_preview}")
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})
        except ModelUnavailableError:
            # Don't keep the failed exchange in memory.
            self.history.pop()
            raise

        reply = "Sorry, sir, I got stuck working on that. Could you rephrase?"
        self.history.append({"role": "assistant", "content": reply})
        self._trim_and_save()
        return reply
