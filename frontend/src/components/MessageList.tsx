export type ChatTurn = {
  id: string;
  role: "user" | "assistant";
  text: string;
};

type Props = {
  turns: ChatTurn[];
  limit?: number;
};

/** Recent conversation bubbles (most recent on the right / assistant on the left). */
export default function MessageList({ turns, limit = 4 }: Props) {
  const visible = turns.slice(-limit);
  if (!visible.length) return null;

  return (
    <div className="messages" role="log" aria-live="polite">
      {visible.map((turn) => (
        <div key={turn.id} className={`bubble bubble--${turn.role}`}>
          {turn.text}
        </div>
      ))}
    </div>
  );
}
