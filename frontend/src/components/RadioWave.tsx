import type { CSSProperties } from "react";
import type { AssistantStatus } from "../types";

type Props = {
  status: AssistantStatus;
};

const BARS = [12, 24, 38, 18, 54, 78, 42, 92, 64, 28, 48, 72, 34, 56, 20, 40, 16];

export default function RadioWave({ status }: Props) {
  return (
    <div
      className={`radio-wave radio-wave--${status}`}
      role="img"
      aria-label={status === "speaking" ? "Jarvis is speaking" : "Voice assistant ready"}
    >
      <span className="radio-wave__line" />
      {BARS.map((height, index) => (
        <span
          key={index}
          className="radio-wave__bar"
          style={{
            "--bar-height": `${height}%`,
            "--bar-delay": `${index * -75}ms`,
          } as CSSProperties}
        />
      ))}
      <span className="radio-wave__line" />
    </div>
  );
}
