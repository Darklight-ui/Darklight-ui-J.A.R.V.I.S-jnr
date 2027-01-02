import type { AssistantStatus } from "../types";

type Props = {
  status: AssistantStatus;
};

/**
 * The central glow orb: a circular glass disc holding drifting pink / blue /
 * violet blobs, with a soft rim light and an outer halo. Animations change with
 * the assistant status (idle = slow drift, listening = beat, thinking = spin,
 * speaking = gentle pulse).
 */
export default function VoiceOrb({ status }: Props) {
  return (
    <div className={`orb orb--${status}`} aria-hidden="true">
      <div className="orb__halo" />
      <div className="orb__disc">
        <div className="orb__blob orb__blob--pink" />
        <div className="orb__blob orb__blob--blue" />
        <div className="orb__blob orb__blob--violet" />
        <div className="orb__blob orb__blob--light" />
        <div className="orb__streak" />
        <div className="orb__rim" />
        <div className="orb__shine" />
      </div>
    </div>
  );
}
