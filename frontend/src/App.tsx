import { useCallback, useEffect, useRef, useState } from "react";
import MessageList, { type ChatTurn } from "./components/MessageList";
import VoiceOrb from "./components/VoiceOrb";
import { ArrowLeftIcon, CloseIcon, ListIcon, MicIcon, MoreIcon } from "./components/Icons";
import { askAssistant } from "./lib/assistant";
import {
  speak,
  speechRecognitionSupported,
  speechSynthesisSupported,
  startListening,
  stopSpeaking,
  type RecognizerHandle,
} from "./lib/speech";
import { STATUS_PILL, type AssistantStatus } from "./types";

const IDLE_CAPTION = "Tap the mic and ask me anything.";

export default function App() {
  const [status, setStatus] = useState<AssistantStatus>("idle");
  const [caption, setCaption] = useState(IDLE_CAPTION);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [showHistory, setShowHistory] = useState<boolean>(
    () => typeof window !== "undefined" && window.innerWidth >= 1024
  );
  const [hint, setHint] = useState<string | null>(null);

  const recognizerRef = useRef<RecognizerHandle | null>(null);
  const cancelSpeechRef = useRef<(() => void) | null>(null);
  const busyRef = useRef(false);
  const cancelledRef = useRef(false);
  const turnId = useRef(0);

  const recognitionSupported = speechRecognitionSupported();
  const nextId = () => `t${++turnId.current}`;

  const clearSpeech = useCallback(() => {
    cancelSpeechRef.current?.();
    cancelSpeechRef.current = null;
    stopSpeaking();
  }, []);

  const resetToIdle = useCallback(() => {
    cancelledRef.current = true;
    recognizerRef.current?.abort();
    recognizerRef.current = null;
    clearSpeech();
    busyRef.current = false;
    setStatus("idle");
    setCaption(IDLE_CAPTION);
  }, [clearSpeech]);

  const finishWithReply = useCallback(async (userText: string) => {
    const text = userText.trim();
    if (!text || busyRef.current) return;
    busyRef.current = true;
    setHint(null);
    setTurns((prev) => [...prev, { id: nextId(), role: "user", text }]);
    setCaption(text);
    setStatus("thinking");

    let reply: string;
    try {
      reply = await askAssistant(text);
    } catch (error) {
      reply = error instanceof Error
        ? error.message
        : "Sorry, I couldn't reach the assistant service. Please try again.";
      console.error(error);
    }

    // The user cancelled while the reply was being generated.
    if (cancelledRef.current) return;

    setTurns((prev) => [...prev, { id: nextId(), role: "assistant", text: reply }]);
    setCaption(reply);
    setStatus("speaking");

    cancelSpeechRef.current = speak(reply, {
      onEnd: () => {
        cancelSpeechRef.current = null;
        busyRef.current = false;
        setStatus("idle");
      },
    });
    if (!speechSynthesisSupported()) busyRef.current = false;
  }, []);

  const startListeningSession = useCallback(() => {
    clearSpeech();
    setHint(null);
    cancelledRef.current = false;
    busyRef.current = false;

    const handle = startListening({
      onInterim: (text) => {
        setCaption(text);
        setStatus("listening");
      },
      onFinal: (text) => {
        recognizerRef.current = null;
        void finishWithReply(text);
      },
      onError: (error) => {
        recognizerRef.current = null;
        if (error === "not-allowed" || error === "service-not-allowed") {
          setHint("Microphone access was blocked. Allow the microphone in your browser settings and try again.");
          setStatus("idle");
          setCaption(IDLE_CAPTION);
        } else if (error === "no-speech") {
          setHint("I didn't hear anything. Tap the mic and try again.");
          setStatus("idle");
          setCaption(IDLE_CAPTION);
        } else if (error !== "aborted") {
          setHint(`Speech recognition error: ${error}`);
          setStatus("idle");
          setCaption(IDLE_CAPTION);
        }
      },
      onEnd: () => {
        if (recognizerRef.current) {
          recognizerRef.current = null;
          setStatus((current) => (current === "listening" ? "idle" : current));
          setCaption((current) => (current === "" ? IDLE_CAPTION : current));
        }
      },
    });

    if (!handle) {
      setHint("Voice input isn't supported in this browser. Try Chrome, Edge or Safari.");
      return;
    }
    recognizerRef.current = handle;
    setStatus("listening");
  }, [clearSpeech, finishWithReply]);

  const handleMicClick = useCallback(() => {
    if (status === "listening") {
      recognizerRef.current?.stop();
      recognizerRef.current = null;
      setStatus("idle");
      return;
    }
    if (status === "speaking") {
      clearSpeech();
      setStatus("idle");
      busyRef.current = false;
      return;
    }
    if (status === "thinking") return;

    if (!recognitionSupported) {
      setHint("Voice input isn't supported in this browser. Try Chrome, Edge or Safari.");
      return;
    }
    startListeningSession();
  }, [clearSpeech, recognitionSupported, startListeningSession, status]);

  // Cleanup on unmount.
  useEffect(() => {
    return () => {
      recognizerRef.current?.abort();
      stopSpeaking();
    };
  }, []);

  const isBusy = status === "thinking" || status === "speaking";

  return (
    <div className="app">
      <div className="shell">
        <header className="topbar">
          <div className="topbar__side">
            <button type="button" className="icon-btn" aria-label="Back" onClick={resetToIdle}>
              <ArrowLeftIcon />
            </button>
          </div>
          <h1 className="topbar__title">Speaking to My bot</h1>
          <div className="topbar__side topbar__side--right">
            <button
              type="button"
              className="icon-btn"
              aria-label="More options"
              aria-pressed={showHistory}
              onClick={() => setShowHistory((v) => !v)}
            >
              <MoreIcon />
            </button>
          </div>
        </header>

        <div className="layout">
          <main className="stage">
            <div className="status-pill" role="status">
              {status === "listening" && <span className="dot" />}
              {STATUS_PILL[status]}
            </div>

            <VoiceOrb status={status} />

            <p
              className={`caption ${status === "listening" ? "caption--live" : ""} ${
                status === "thinking" ? "caption--muted" : ""
              }`}
            >
              {caption}
            </p>

            {hint && <p className="hint">{hint}</p>}

            <footer className="controls">
              <button
                type="button"
                className={`round-btn ${showHistory ? "round-btn--active" : ""}`}
                aria-label="Conversation history"
                aria-pressed={showHistory}
                onClick={() => setShowHistory((v) => !v)}
              >
                <ListIcon />
              </button>

              <button
                type="button"
                className={`mic-btn mic-btn--${status}`}
                aria-label={status === "listening" ? "Stop listening" : "Start talking"}
                aria-pressed={status === "listening"}
                disabled={status === "thinking"}
                onClick={handleMicClick}
              >
                {status === "listening" ? <CloseIcon size={22} /> : <MicIcon size={26} />}
              </button>

              <button
                type="button"
                className={`round-btn ${isBusy ? "round-btn--active" : ""}`}
                aria-label="Cancel"
                onClick={resetToIdle}
              >
                <CloseIcon />
              </button>
            </footer>
          </main>

          <aside className={`panel ${showHistory ? "panel--open" : ""}`} aria-label="Conversation">
            <div className="panel__head">
              <span className="panel__title">Conversation</span>
              <button
                type="button"
                className="icon-btn icon-btn--sm"
                aria-label="Close conversation"
                onClick={() => setShowHistory(false)}
              >
                <CloseIcon size={18} />
              </button>
            </div>
            <div className="panel__body">
              {turns.length > 0 ? (
                <MessageList turns={turns} limit={40} />
              ) : (
                <p className="panel__empty">
                  No conversation yet. Tap the mic and say something.
                </p>
              )}
            </div>
          </aside>
        </div>
      </div>
    </div>
  );
}
