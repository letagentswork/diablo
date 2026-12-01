import { AbsoluteFill, useCurrentFrame } from "remotion";
import { theme } from "../theme";
import { ease } from "../anim";

// Full-screen pattern wipes between sections (checker / stripes / split doors), ~14 frames.
export const Transition: React.FC<{ kind: number; len: number }> = ({ kind, len }) => {
  const f = useCurrentFrame();
  const half = len / 2;
  const cover = f < half ? ease(f, [0, half], [0, 1]) : ease(f, [half, len], [1, 0], theme.ease.in);
  const k = kind % 3;
  if (k === 0) {
    const cols = 6, rows = 11, size = 1080 / cols;
    return (
      <AbsoluteFill>
        {Array.from({ length: cols * rows }, (_, i) => {
          const c = i % cols, r = Math.floor(i / cols);
          const delay = ((c + r) % 4) * 0.12;
          const s = Math.max(0, Math.min(1, (cover - delay) / (1 - 0.36)));
          return (
            <div key={i} style={{
              position: "absolute", left: c * size, top: r * size, width: size, height: size,
              background: (c + r) % 2 ? theme.colors.hero : theme.colors.wipe, transform: `scale(${s})`,
            }} />
          );
        })}
      </AbsoluteFill>
    );
  }
  if (k === 1) {
    return (
      <AbsoluteFill>
        {Array.from({ length: 12 }, (_, i) => (
          <div key={i} style={{
            position: "absolute", left: 0, top: i * 160, height: 160, width: 1080,
            background: i % 2 ? theme.colors.wipe : theme.colors.wipeAlt,
            transform: `translateX(${(1 - cover) * (i % 2 ? 1100 : -1100)}px)`,
          }} />
        ))}
      </AbsoluteFill>
    );
  }
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: 540 * cover, background: theme.colors.wipe }} />
      <div style={{ position: "absolute", right: 0, top: 0, bottom: 0, width: 540 * cover, background: theme.colors.wipe }} />
      <div style={{
        position: "absolute", left: 540 - 6, top: 860, width: 12, height: 200, background: theme.colors.hero,
        opacity: cover > 0.9 ? 1 : 0, borderRadius: 6,
      }} />
    </AbsoluteFill>
  );
};
