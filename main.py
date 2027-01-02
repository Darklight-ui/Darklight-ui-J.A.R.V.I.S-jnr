"""Entry point for J.A.R.V.I.S.

Usage:
    python main.py              # voice mode (default: wake word "jarvis")
    python main.py --text       # type instead of talking
    python main.py --mute       # don't speak replies aloud
    python main.py --no-wake    # respond to everything, no wake word needed
    python main.py --list-mics  # show available microphones
    python main.py --models     # show chat models your Groq key can use
    python main.py --api        # serve the browser UI API on 127.0.0.1:8000
    python main.py --test-voice # speak a test phrase and report which voice worked
"""

from __future__ import annotations

import argparse
import sys

from jarvis.assistant import Assistant, ConfigError
from jarvis.config import Config


def _test_voice(cfg: Config, text: str) -> int:
    from jarvis.tts import Speaker

    client = None
    if cfg.groq_api_key:
        from groq import Groq

        client = Groq(api_key=cfg.groq_api_key)

    print(f"TTS engine: {cfg.tts_engine} | model: {cfg.tts_model} | voice: {cfg.tts_voice}")
    print(f"Speaking: {text!r}")
    speaker = Speaker(cfg, client=client)
    speaker.speak(text)
    if speaker.active_provider:
        print(f"Audio was sent to speakers using provider: {speaker.active_provider}")
        print("If you still heard nothing, check the Windows output device and volume.")
        return 0
    print("No voice provider succeeded.")
    print("  - Check your speakers / Windows output device and volume (Settings > System > Sound).")
    print("  - Check the app isn't muted in the Windows Volume Mixer.")
    return 1


def _show_models(cfg: Config) -> int:
    if not cfg.groq_api_key:
        print("GROQ_API_KEY is missing from .env. Get a key at https://console.groq.com/keys")
        return 1
    from groq import Groq

    try:
        models = Groq(api_key=cfg.groq_api_key).models.list().data
    except Exception as exc:
        print(f"Could not list models: {exc}")
        return 1

    ids = sorted(str(m.id) for m in models)
    print(f"Chat model configured in .env: {cfg.llm_model}")
    print(f"Speech-to-text model:          {cfg.stt_model}")
    print(f"Text-to-speech model:          {cfg.tts_model}\n")
    print(f"Models available to your key ({len(ids)}):")
    for model_id in ids:
        print(f"  {model_id}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="J.A.R.V.I.S. - a desktop voice assistant powered by Groq."
    )
    parser.add_argument("--text", action="store_true", help="Type messages instead of speaking (no microphone).")
    parser.add_argument("--mute", action="store_true", help="Don't speak replies aloud.")
    parser.add_argument("--no-wake", action="store_true", help="Respond to every utterance without a wake word.")
    parser.add_argument("--list-mics", action="store_true", help="List available microphones and exit.")
    parser.add_argument("--models", action="store_true", help="Show the Groq models your key can use and exit.")
    parser.add_argument("--api", action="store_true", help="Run the local HTTP API for the browser UI.")
    parser.add_argument("--api-port", type=int, default=8000, help="Port for --api (default: 8000).")
    parser.add_argument(
        "--test-voice",
        nargs="?",
        const="Testing, one two three. Can you hear me?",
        metavar="TEXT",
        help="Speak a test phrase with the configured voice and exit.",
    )
    args = parser.parse_args()

    if args.list_mics:
        from jarvis.audio import list_input_devices

        list_input_devices()
        return 0

    cfg = Config.from_env()
    if args.api:
        from jarvis.web import serve

        try:
            serve(cfg, port=args.api_port)
        except (RuntimeError, OSError) as exc:
            print(f"\nStartup error: {exc}\n")
            return 1
        return 0
    if args.models:
        return _show_models(cfg)
    if args.test_voice is not None:
        return _test_voice(cfg, args.test_voice)
    try:
        assistant = Assistant(cfg, mute=args.mute, text_mode=args.text, no_wake=args.no_wake)
        assistant.run()
    except ConfigError as exc:
        print(f"\nConfiguration error:\n  {exc}\n")
        return 1
    except RuntimeError as exc:
        print(f"\nStartup error: {exc}\n")
        return 1
    except KeyboardInterrupt:
        print("\n\nGoodbye.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
