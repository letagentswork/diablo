import { useCurrentFrame, useVideoConfig } from "remotion";
import { theme } from "../theme";
import { ease, enter } from "../anim";

const mono: React.CSSProperties = { fontFamily: theme.fonts.mono, fontSize: 27, letterSpacing: 1, color: theme.colors.dim };

// Top corner labels (section + counter) and the bottom build progress bar.
export const Chrome: React.FC<{ section: string; counter: string; counterAt: number; total: number }> = ({
  section, counter, counterAt, total,
}) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = Math.min(1, f / total);
  const bump = enter(f, fps, counterAt, "bouncy");
  const { pad, barY } = theme.layout;
  return (
    <>
      <div style={{ position: "absolute", left: pad, top: 118, ...mono }}>// {section.toLowerCase()}</div>
      <div
        style={{
          position: "absolute", right: pad, top: 118, ...mono,
          color: bump < 0.98 ? theme.colors.hero : theme.colors.dim,
          transform: `scale(${1 + (1 - bump) * 0.25})`, transformOrigin: "right center",
        }}
      >
        {counter.toUpperCase()}
      </div>
      <div style={{ position: "absolute", left: pad, top: barY - 46, ...mono, fontSize: 24 }}>// build</div>
      <div
        style={{
          position: "absolute", left: pad, top: barY, width: 1080 - pad * 2 - 130, height: 22,
          borderRadius: 11, background: theme.colors.track, overflow: "hidden",
        }}
      >
        <div style={{ width: `${p * 100}%`, height: "100%", borderRadius: 11, background: theme.colors.hero }} />
      </div>
      <div style={{ position: "absolute", right: pad + 46, top: barY - 6, ...mono, fontSize: 26 }}>{Math.round(p * 100)}%</div>
      <div
        style={{
          position: "absolute", right: pad, top: barY - 7, width: 34, height: 34, borderRadius: 17,
          border: `3px solid ${theme.colors.line}`, opacity: 0.55 + 0.45 * ease(f % 30, [0, 15], [0, 1]),
        }}
      />
    </>
  );
};
