# J.A.R.V.I.S.

A desktop voice assistant for Windows, built in Python and powered by [Groq](https://groq.com).

Say **"Jarvis, what time is it?"** and it answers out loud. It can also open apps and websites, search the web, and report system status — with a dry butler wit.

## How it works

```
mic -> silence detection -> Groq Whisper (speech-to-text)
    -> Groq Llama 3.3 70B (chat + tool calls) -> Groq TTS / Windows voice -> speakers
```

- **Ears**: records from your microphone, stops when you stop talking, transcribes with `whisper-large-v3-turbo`.
- **Brain**: `openai/gpt-oss-120b` with function calling and conversation memory (saved to `data/memory.json`).
- **Voice**: ElevenLabs neural voice (if `ELEVENLABS_API_KEY` is set — free tier works), then Groq's Orpheus voice, and finally the built-in Windows voice. Replies are cleaned before speaking (markdown, URLs and emoji stripped) and long replies are split at sentence boundaries.
- **Wake word**: say "jarvis" once to wake it, then keep talking normally — no need to repeat "jarvis" for follow-up commands. It stays in conversation for `FOLLOW_UP_SECONDS` (default 30s) after each reply, then goes back to standby until you say "jarvis" again. Say "that's all" or "go to sleep" to end the conversation immediately.

## What Jarvis can do right now

| Ask | Tool used |
| --- | --- |
| "Jarvis, open notepad" / "open Spotify" / "open Settings" | `open_application` |
| "Jarvis, open youtube.com" / "search for pizza near me" | `open_url` |
| "Jarvis, what time is it?" | `get_datetime` |
| "Jarvis, how's my PC doing?" | `get_system_info` |
| Anything else | normal conversation with memory |

Available app aliases: notepad, calculator, paint, cmd, powershell, terminal, explorer, chrome, edge, firefox, vs code, spotify, whatsapp, telegram, discord, slack, zoom, teams, word, excel, powerpoint, outlook, settings, task manager, control panel, camera, clock, store — or just say any app name that's on your PATH. For Store/MSIX apps (like WhatsApp) that aren't on PATH, it also searches common install folders and falls back to the app's protocol URI (`whatsapp:`, `spotify:`, …).

## Setup

1. **Get a free API key** at <https://console.groq.com/keys>.
2. **Paste it into `.env`** in this folder:
   ```
   GROQ_API_KEY=gsk_...
   ```
3. **Install dependencies** (once):
   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
4. **Run it**:
   ```powershell
   python main.py
   ```

## Usage

```powershell
python main.py              # voice mode, wake word "jarvis"
python main.py --text       # type instead of talking (great for testing)
python main.py --mute       # don't speak replies aloud
python main.py --no-wake    # respond to everything without saying "jarvis"
python main.py --list-mics  # show microphones (pick one with INPUT_DEVICE in .env)
python main.py --models     # show which chat models your Groq key can use
python main.py --api        # serve the React UI's Python brain on localhost:8000
```

If the configured `GROQ_MODEL` has been retired by Groq (a 404 error), Jarvis automatically falls back through other current Groq models and prints which one it settled on. Run `--models` to see your options and set `GROQ_MODEL` in `.env` to make the choice permanent.

Say **"Jarvis, goodbye"** (or press Ctrl+C) to exit. Say **"that's all"** / **"go to sleep"** to end a conversation and return to standby.

## Configuration (`.env`)

| Variable | Default | What it does |
| --- | --- | --- |
| `GROQ_API_KEY` | — | **Required.** Your Groq API key. |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Chat model (run `--models` to see your options). |
| `GROQ_STT_MODEL` | `whisper-large-v3-turbo` | Speech-to-text model. |
| `TTS_ENGINE` | `auto` | `auto` (ElevenLabs → Groq → Windows voice), `elevenlabs`, `groq`, `system` (offline Windows voice), `none`. |
| `ELEVENLABS_API_KEY` | — | ElevenLabs API key (free tier works). When set, ElevenLabs is used in `auto` mode. |
| `ELEVENLABS_VOICE_ID` | `JBFqnCBsd6RMkjVDRZzb` | ElevenLabs voice ID (default "George", British male). Browse voices in the ElevenLabs voice library. |
| `ELEVENLABS_MODEL` | `eleven_multilingual_v2` | ElevenLabs TTS model. |
| `GROQ_TTS_MODEL` | `canopylabs/orpheus-v1-english` | Groq TTS model (Orpheus is the most natural). |
| `GROQ_TTS_VOICE` | `daniel` | Orpheus voice: `daniel`, `troy`, `austin` (male), `hannah`, `diana`, `autumn` (female). |
| `INPUT_MODE` | `wake` | `wake` (say "jarvis"), `vad` (any speech), or `text` (typing). |
| `WAKE_WORD` | `jarvis` | Word that wakes Jarvis. |
| `FOLLOW_UP_SECONDS` | `30` | How long the conversation stays open after each reply (no wake word needed). |
| `USER_NAME` | `sir` | What Jarvis calls you. |
| `INPUT_DEVICE` | default mic | Microphone index (see `--list-mics`). |
| `SILENCE_SECONDS` | `1.1` | How long a pause ends your sentence. |
| `MAX_UTTERANCE_SECONDS` | `20` | Maximum recording length. |

## Project layout

```
main.py              entry point / CLI flags
jarvis/
  config.py          .env loading & settings
  audio.py           mic recording (silence detection) + WAV playback
  stt.py             Groq Whisper transcription
  brain.py           Groq chat + tool calling + memory
  tools.py           PC tools (open apps/URLs, time, system info)
  tts.py             Groq TTS + Windows voice fallback
  assistant.py       the listen -> think -> speak loop
  web.py             local HTTP API used by the browser UI
data/memory.json     conversation memory (auto-created, git-ignored)
```

## Browser UI

Start the Python API and Vite in separate terminals:

```powershell
python main.py --api
cd frontend
npm install
npm run dev
```

Open the Vite URL (normally `http://localhost:5173`). The UI sends chat messages
to the same Python `Brain` used by voice and text mode, including its tools and
`data/memory.json` conversation history. Vite proxies `/api` to
`http://127.0.0.1:8000`; set `VITE_API_URL` only when using a different API host.

## Troubleshooting

- **"GROQ_API_KEY is missing"** — put your key in `.env` (no quotes, no spaces around `=`).
- **Mic not detected / access denied** — Settings > Privacy & security > Microphone: enable "Let desktop apps access your microphone". Try `python main.py --list-mics`, then set `INPUT_DEVICE=<index>` in `.env`.
- **It doesn't hear me** — speak a bit louder; lower `SILENCE_SECONDS`; the speech threshold auto-calibrates to room noise on startup.
- **"The AI service returned an error (404)"** — the chat model was retired by Groq. Jarvis now auto-falls back to other models; run `python main.py --models` and put a current model in `.env` as `GROQ_MODEL`.
- **"[tts] Groq model '…' needs its terms accepted first"** — open <https://console.groq.com> as the org admin, find the Orpheus TTS model, accept its terms, then restart. Until then Jarvis uses the Windows voice. (`playai-tts` has been decommissioned by Groq.)
- **"TTS errors / silent replies"** — `TTS_ENGINE=system` uses the offline Windows voice. `TTS_ENGINE=none` disables speech.
- **ElevenLabs errors** — check the console for `[tts] elevenlabs unavailable (...)`. A 401 means a bad `ELEVENLABS_API_KEY`; 429/quota means the monthly free credits are used up (it then falls back to the next voice).
- **Test without a microphone** — `python main.py --text`.

## Ideas for next steps

- Add more tools in `jarvis/tools.py` (volume control, media keys, screenshots, reminders, weather).
- Swap the chat model with `GROQ_MODEL` (e.g. `openai/gpt-oss-120b` or `moonshotai/kimi-k2-instruct`).
- True always-on wake-word detection (e.g. `openwakeword`) to avoid transcribing every sound.
- Start Jarvis automatically on Windows login (Task Scheduler / Startup folder).
