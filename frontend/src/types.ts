export type AssistantStatus = "idle" | "listening" | "thinking" | "speaking";

export const STATUS_PILL: Record<AssistantStatus, string> = {
  idle: "Tap the mic to talk",
  listening: "Go ahead, I'm listening",
  thinking: "Thinking…",
  speaking: "Speaking…",
};
