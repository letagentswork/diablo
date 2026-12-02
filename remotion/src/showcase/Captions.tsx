// Kinetic captions for the Showcase look (same idea as Info.tsx, copied so Info stays untouched): the current phrase,
// words blur in as they are spoken, accent words get a coral highlight (every 2nd in italic serif).
import { useCurrentFrame, useVideoConfig } from "remotion";
import { chunk } from "../components/Headline";
import { ease, enter } from "../anim";
import { theme } from "../theme";
import type { Word } from "../types";

const KWord: React.FC<{ w: Word; serif: boolean; boxed: boolean; accent: string; k: number }> = ({ w, serif, boxed, accent, k }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const at = Math.round(w.s * fps) - 2;
  const p = enter(f, fps, at, "smooth");
  const box = ease(f, [at + 2, at + 9], [0, 1]);
  return (
    <span style={{
      position: "relative", display: "inline-block", padding: boxed ? "0 12px" : 0,
      fontFamily: serif ? theme.fonts.serif : theme.fonts.display, fontStyle: serif ? "italic" : "normal",
      fontWeight: serif ? 400 : boxed ? 700 : 600, fontSize: (serif ? 84 : 68) * k, letterSpacing: serif ? 0 : -1.2, lineHeight: 1.15,
      color: boxed && !serif ? "#111114" : "#F4F4F6",
      opacity: Math.min(1, p * 1.6), filter: `blur(${(1 - Math.min(1, p)) * 14}px)`, transform: `translateY(${(1 - p) * 18}px)`,
    }}>
      {boxed && (
        <div style={{ position: "absolute", inset: "6px 0 4px 0", borderRadius: 12, background: serif ? "transparent" : accent,
          borderBottom: serif ? `6px solid ${accent}` : "none", transform: `scaleX(${box})`, transformOrigin: "0 50%" }} />
      )}
      <span style={{ position: "relative" }}>{w.w}</span>
    </span>
  );
};

export const Captions: React.FC<{ words: Word[]; accent: string; top: number }> = ({ words, accent, top }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = f / fps;
  const chunks = chunk(words);
  let idx = 0;
  chunks.forEach((c, i) => { if (c[0].s - 0.08 <= t) idx = i; });
  const c = chunks[idx] || [];
  const k = Math.min(1, 24 / Math.max(1, c.reduce((n, w) => n + w.w.length + 1, 0)));
  let accents = 0;
  chunks.slice(0, idx).forEach((ch) => ch.forEach((w) => { if (w.accent) accents++; }));
  return (
    <div style={{ position: "absolute", top, left: 70, right: 70, height: 220, display: "flex", flexWrap: "wrap",
      justifyContent: "center", alignContent: "center", alignItems: "baseline", columnGap: 18, rowGap: 4 }}>
      {c.map((w, i) => {
        if (t < w.s - 0.08) return null;
        const boxed = !!w.accent;
        const n = boxed ? accents++ : -1;
        const serif = boxed ? n % 2 === 1 : /[.!?]$/.test(w.w) && i === c.length - 1 && c.length > 1;
        return <KWord key={`${idx}-${i}`} w={w} boxed={boxed} serif={serif} accent={accent} k={k} />;
      })}
    </div>
  );
};
