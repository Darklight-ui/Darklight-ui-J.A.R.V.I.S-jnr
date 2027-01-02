/**
 * Browser voice plumbing: speech recognition (Web Speech API) + speech synthesis.
 * Everything degrades gracefully when the browser does not support a feature.
 */

type RecognitionResultEvent = {
  resultIndex: number;
  results: ArrayLike<{
    isFinal: boolean;
    0: { transcript: string };
  }>;
};

type RecognitionErrorEvent = { error: string };

type RecognitionLike = {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  start(): void;
  stop(): void;
  abort(): void;
  onresult: ((event: RecognitionResultEvent) => void) | null;
  onerror: ((event: RecognitionErrorEvent) => void) | null;
  onend: (() => void) | null;
};

type RecognitionCtor = new () => RecognitionLike;

function getRecognitionCtor(): RecognitionCtor | null {
  const w = window as unknown as {
    SpeechRecognition?: RecognitionCtor;
    webkitSpeechRecognition?: RecognitionCtor;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export function speechRecognitionSupported(): boolean {
  return getRecognitionCtor() !== null;
}

export function speechSynthesisSupported(): boolean {
  return "speechSynthesis" in window && typeof SpeechSynthesisUtterance !== "undefined";
}

export type RecognizerHandlers = {
  onInterim: (text: string) => void;
  onFinal: (text: string) => void;
  onError?: (error: string) => void;
  onEnd?: () => void;
};

export type RecognizerHandle = {
  stop: () => void;
  abort: () => void;
};

/** Start listening. Returns null if the browser does not support speech recognition. */
export function startListening(handlers: RecognizerHandlers): RecognizerHandle | null {
  const Ctor = getRecognitionCtor();
  if (!Ctor) return null;

  const recognition = new Ctor();
  recognition.continuous = false;
  recognition.interimResults = true;
  recognition.lang = "en-GB";

  let finalText = "";

  recognition.onresult = (event) => {
    let interim = "";
    for (let i = event.resultIndex; i < event.results.length; i++) {
      const result = event.results[i];
      const text = result[0].transcript;
      if (result.isFinal) {
        finalText += text;
      } else {
        interim += text;
      }
    }
    if (finalText) handlers.onFinal(finalText.trim());
    else if (interim) handlers.onInterim(interim.trim());
  };

  recognition.onerror = (event) => {
    handlers.onError?.(event.error);
  };

  recognition.onend = () => {
    handlers.onEnd?.();
  };

  try {
    recognition.start();
  } catch {
    handlers.onError?.("start-failed");
    return null;
  }

  return {
    stop: () => {
      try {
        recognition.stop();
      } catch {
        /* already stopped */
      }
    },
    abort: () => {
      try {
        recognition.abort();
      } catch {
        /* already stopped */
      }
    },
  };
}

// ---------------------------------------------------------------------------
// Speech synthesis
// ---------------------------------------------------------------------------

const PREFERRED_VOICES = [
  "Google UK English Male",
  "Microsoft George",
  "Microsoft Ryan Online",
  "Microsoft Ryan",
  "Daniel",
  "Google UK English Female",
  "Microsoft Sonia",
];

let cachedVoice: SpeechSynthesisVoice | null | undefined;

function pickVoice(): SpeechSynthesisVoice | null {
  if (cachedVoice !== undefined) return cachedVoice;
  const voices = window.speechSynthesis.getVoices();
  if (!voices.length) return null; // voices may still be loading

  for (const name of PREFERRED_VOICES) {
    const match = voices.find((v) => v.name.toLowerCase().includes(name.toLowerCase()));
    if (match) {
      cachedVoice = match;
      return match;
    }
  }
  cachedVoice = voices.find((v) => v.lang.toLowerCase().startsWith("en")) ?? voices[0] ?? null;
  return cachedVoice;
}

// Voices load asynchronously in Chrome; reset the cache when they arrive.
if (speechSynthesisSupported()) {
  window.speechSynthesis.onvoiceschanged = () => {
    cachedVoice = undefined;
  };
}

export type SpeakHandlers = {
  onStart?: () => void;
  onEnd?: () => void;
};

/** Speak text aloud. Returns a cancel function. */
export function speak(text: string, handlers: SpeakHandlers = {}): () => void {
  if (!speechSynthesisSupported() || !text.trim()) {
    handlers.onStart?.();
    handlers.onEnd?.();
    return () => {};
  }

  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  const voice = pickVoice();
  if (voice) utterance.voice = voice;
  utterance.lang = voice?.lang ?? "en-GB";
  utterance.rate = 1.02;
  utterance.pitch = 0.95;
  utterance.volume = 1;

  let finished = false;
  const finish = () => {
    if (finished) return;
    finished = true;
    handlers.onEnd?.();
  };

  utterance.onstart = () => handlers.onStart?.();
  utterance.onend = finish;
  utterance.onerror = finish;

  window.speechSynthesis.speak(utterance);
  return () => {
    window.speechSynthesis.cancel();
    finish();
  };
}

export function stopSpeaking(): void {
  if (speechSynthesisSupported()) window.speechSynthesis.cancel();
}
