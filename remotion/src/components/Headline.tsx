import { useCurrentFrame, useVideoConfig } from "remotion";
import { theme } from "../theme";
import { enter } from "../anim";
import type { Word } from "../types";

// Split a beat's words into short phrases (max 4 words or at punctuation), like the reference.
export const chunk = (words: Word[]): Word[][] => {
  const out: Word[][] = [];
  let cur: Word[] = [];
  for (const w of words) {
    cur.push(w);
    if (cur.length >= 4 || /[.,!?;:]$/.test(w.w)) {
      out.push(cur);
      cur = [];
    }
  }
  if (cur.length) out.push(cur);
  return out;
};

// Word-by-word headline synced to the voice; accent words in italic serif pink.
export const Headline: React.FC<{ words: Word[] }> = ({ words }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = f / fps;
  const chunks = chunk(words);
  let idx = 0;
  chunks.forEach((c, i) => {
    if (c[0].s - 0.06 <= t) idx = i;
  });
  const active = chunks[idx] || [];
  return (
    <div
      style={{
        position: "absolute", left: theme.layout.pad, right: theme.layout.pad, top: theme.layout.headlineY,
        display: "flex", flexWrap: "wrap", justifyContent: "center", alignItems: "baseline",
        columnGap: 22, rowGap: 6, minHeight: 230,
      }}
    >
      {active.map((w, i) => {
        const p = enter(f, fps, Math.round(w.s * fps) - 2, "snappy");
        const accent = !!w.accent;
        return (
          <span
            key={`${idx}-${i}`}
            style={{
              fontFamily: accent ? theme.fonts.serif : theme.fonts.display,
              fontStyle: accent ? "italic" : "normal",
              fontWeight: accent ? 400 : 700,
              fontSize: accent ? 104 : 84,
              lineHeight: 1.08,
              letterSpacing: accent ? 0 : -1.5,
              color: accent ? theme.colors.hero : theme.colors.text,
              opacity: Math.min(1, p * 1.6),
              transform: `translateY(${(1 - p) * 26}px)`,
              display: "inline-block",
            }}
          >
            {w.w}
          </span>
        );
      })}
    </div>
  );
};
