"""Small loopback HTTP API for the browser interface."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from urllib.parse import urlsplit

from groq import APIConnectionError, APIStatusError, RateLimitError

from .brain import Brain, ModelUnavailableError
from .config import Config

MAX_BODY_BYTES = 16_384
ALLOWED_ORIGINS = {
    "http://localhost:5173",
    "http://127.0.0.1:5173",
}


class JarvisHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], brain: Brain):
        super().__init__(address, JarvisRequestHandler)
        self.brain = brain
        # Brain history and its on-disk memory are shared by all browser requests.
        self.brain_lock = Lock()


class JarvisRequestHandler(BaseHTTPRequestHandler):
    server: JarvisHTTPServer

    def log_message(self, fmt: str, *args: object) -> None:
        print(f"[api] {self.address_string()} - {fmt % args}")

    def _send_json(self, status: int, payload: dict[str, str]) -> None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        origin = self.headers.get("Origin")
        if origin in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(encoded)

    def do_OPTIONS(self) -> None:
        origin = self.headers.get("Origin")
        if origin not in ALLOWED_ORIGINS:
            self._send_json(403, {"error": "Origin not allowed."})
            return
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Vary", "Origin")
        self.end_headers()

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/health":
            self._send_json(200, {"status": "ok"})
        elif path == "/api/profile":
            profile = self.server.brain.personal_data.get("profile", {})
            name = profile.get("name") if isinstance(profile, dict) else None
            self._send_json(200, {"name": str(name or "")})
        else:
            self._send_json(404, {"error": "Not found."})

    def do_POST(self) -> None:
        if urlsplit(self.path).path != "/api/chat":
            self._send_json(404, {"error": "Not found."})
            return

        origin = self.headers.get("Origin")
        if origin and origin not in ALLOWED_ORIGINS:
            self._send_json(403, {"error": "Origin not allowed."})
            return
        if self.headers.get_content_type() != "application/json":
            self._send_json(415, {"error": "Content-Type must be application/json."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = MAX_BODY_BYTES + 1
        if size <= 0 or size > MAX_BODY_BYTES:
            self._send_json(413 if size > MAX_BODY_BYTES else 400, {"error": "Invalid request size."})
            return
        try:
            payload = json.loads(self.rfile.read(size))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_json(400, {"error": "Request body must be valid JSON."})
            return
        message = payload.get("message") if isinstance(payload, dict) else None
        if not isinstance(message, str) or not message.strip():
            self._send_json(400, {"error": "A non-empty message is required."})
            return

        try:
            with self.server.brain_lock:
                reply = self.server.brain.chat(message.strip())
        except RateLimitError:
            self._send_json(429, {"error": "Groq is rate limiting requests. Please try again shortly."})
        except APIConnectionError:
            self._send_json(503, {"error": "Could not reach Groq. Check your internet connection."})
        except APIStatusError as exc:
            print(f"[api] Groq returned HTTP {exc.status_code}: {exc}")
            self._send_json(502, {"error": f"The AI service returned an error ({exc.status_code})."})
        except ModelUnavailableError as exc:
            print(f"[api] {exc}")
            self._send_json(502, {"error": "No configured Groq chat model is available."})
        except Exception as exc:
            print(f"[api] Brain request failed: {exc}")
            self._send_json(500, {"error": "The assistant could not process that request."})
        else:
            self._send_json(200, {"reply": reply})


def serve(cfg: Config, port: int = 8000) -> None:
    if not cfg.groq_api_key:
        raise RuntimeError("GROQ_API_KEY is missing. Add it to the project .env file first.")
    from groq import Groq

    brain = Brain(Groq(api_key=cfg.groq_api_key), cfg)
    server = JarvisHTTPServer(("127.0.0.1", port), brain)
    print(f"J.A.R.V.I.S. API ready at http://127.0.0.1:{port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping J.A.R.V.I.S. API.")
    finally:
        server.server_close()
