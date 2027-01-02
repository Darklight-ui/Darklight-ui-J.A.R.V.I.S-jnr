# Jarvis UI (React + Vite + TypeScript)

The voice screen taken from the reference screenshot, built as a full-desktop layout
(no phone frame): dark gradient shell, top bar, status pill, glowing glass orb with
drifting pink/blue/violet blobs, large transcript caption, and the bottom controls
(list, glowing mic, cancel) — plus a docked conversation panel on wide screens.

## Run it

```powershell
cd frontend
npm install
npm run dev
```

Open the URL Vite prints (default http://localhost:5173) in a desktop browser window.

## What works

- **Tap the mic** -> browser speech recognition starts (Chrome/Edge/Safari). Speak; the
  caption updates live with interim text. When you stop, the text becomes a chat turn,
  the orb switches to "Thinking…", then "Speaking…" while the reply is read aloud with
  the browser's speech synthesis (prefers a British English voice).
- **Tap the mic while listening** -> stop listening. While speaking -> stop speaking.
- **Cancel (×)** -> abort everything and return to idle.
- **History (list)** -> toggle the conversation panel (docked on the right of wide
  windows, an overlay on narrow ones).
- **Back (←)** -> reset to idle. **More (⋮)** -> also toggles the conversation panel.

## Python brain connection

Start `python main.py --api` from the project root, then start Vite as above. Vite
proxies `/api` to `http://127.0.0.1:8000`, where Python routes each message through
the existing Groq `Brain` and persistent memory. For a different API host, set
`VITE_API_URL` in this folder's `.env` file.

## Files

```
src/
  App.tsx               screen + state machine (idle -> listening -> thinking -> speaking)
  types.ts              status type + pill copy
  index.css             all styling + orb animations
  components/
    VoiceOrb.tsx        animated glossy orb
    Icons.tsx           inline SVG icons
    MessageList.tsx     conversation bubbles
  lib/
    speech.ts           Web Speech recognition + speech synthesis wrappers
    assistant.ts        backend call (or mock reply)
```
