// 16:9 building blocks for the LongForm composition (Veyron). Brand tokens come from ../theme.
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { theme } from "../theme";
import { breathe, ease, enter } from "../anim";
import { chunk } from "../components/Headline";
import { Orbit } from "../components/Characters";
import type { Word } from "../types";

export const W = 1920;
export const H = 1080;
const mono = theme.fonts.mono;
const display = theme.fonts.display;
const serif = theme.fonts.serif;

// Chapter title card: big number slams in, title rises, pink underline draws. Shown for `len` frames.
export const ChapterCard: React.FC<{ index: number; total: number; title: string; series: string; len: number }> = ({
  index, total, title, series, len,
}) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const C = theme.colors;
  const n = enter(f, fps, 0, "bouncy");
  const t = enter(f, fps, 5, "snappy");
  const line = ease(f, [8, 22], [0, 1]);
  const out = ease(f, [len - 9, len], [0, 1], theme.ease.in);
  const words = title.split(" ");
  return (
    <AbsoluteFill style={{ opacity: 1 - out, transform: `translateY(${-out * 50}px)` }}>
      <div style={{ position: "absolute", left: 150, top: 150, fontFamily: mono, fontSize: 30, color: C.dim, letterSpacing: 2 }}>
        // {series.toLowerCase()} · chapter {index} of {total}
      </div>
      <div style={{
        position: "absolute", left: 140, top: 230, fontFamily: display, fontWeight: 700, fontSize: 300, lineHeight: 1,
        color: C.hero, letterSpacing: -12, transform: `scale(${0.6 + 0.4 * n})`, transformOrigin: "left top", opacity: Math.min(1, n * 1.5),
        textShadow: `10px 10px 0 ${C.shadowColor}`,
      }}>
        {String(index).padStart(2, "0")}
      </div>
      <div style={{
        position: "absolute", left: 150, top: 580, width: 1300, fontFamily: display, fontWeight: 700, fontSize: 96,
        lineHeight: 1.05, letterSpacing: -2, color: C.text, opacity: Math.min(1, t * 1.6), transform: `translateY(${(1 - t) * 40}px)`,
      }}>
        {words.map((w, i) => (
          <span key={i} style={i === words.length - 1 ? { fontFamily: serif, fontStyle: "italic", fontWeight: 400, color: C.hero } : {}}>
            {w}{i < words.length - 1 ? " " : ""}
          </span>
        ))}
      </div>
      <div style={{ position: "absolute", left: 150, top: 820, height: 12, width: 520 * line, background: C.hero, borderRadius: 6 }} />
      <div style={{ position: "absolute", right: 170, bottom: 120, transform: `translateY(${(1 - n) * 300 + breathe(f, 4, 0.1)}px)` }}>
        <Orbit size={250} blink={f % 70 < 4 ? 0.1 : 1} look={-0.4} wave={Math.sin(f * 0.3)} />
      </div>
    </AbsoluteFill>
  );
};

// Narration on the left half: phrase by phrase (up to ~7 words), accents in italic serif pink.
export const SideCaption: React.FC<{ words: Word[] }> = ({ words }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const C = theme.colors;
  const t = f / fps;
  // join pairs of the reel phrase chunks so 16:9 shows longer lines
  const base = chunk(words);
  const chunks: Word[][] = [];
  for (let i = 0; i < base.length; i += 2) chunks.push([...base[i], ...(base[i + 1] || [])]);
  let idx = 0;
  chunks.forEach((c, i) => {
    if (c[0].s - 0.06 <= t) idx = i;
  });
  const active = chunks[idx] || [];
  return (
    <div style={{ position: "absolute", left: 110, top: 300, width: 700, minHeight: 420, display: "flex", flexWrap: "wrap",
      alignContent: "flex-start", columnGap: 18, rowGap: 4 }}>
      {active.map((w, i) => {
        const p = enter(f, fps, Math.round(w.s * fps) - 2, "snappy");
        const spoken = t >= w.s - 0.02;
        const accent = !!w.accent;
        return (
          <span key={`${idx}-${i}`} style={{
            fontFamily: accent ? serif : display, fontStyle: accent ? "italic" : "normal", fontWeight: accent ? 400 : 700,
            fontSize: accent ? 82 : 66, lineHeight: 1.12, letterSpacing: accent ? 0 : -1,
            color: accent ? C.hero : C.text, opacity: Math.min(1, p * 1.6) * (spoken ? 1 : 0.35),
            transform: `translateY(${(1 - p) * 22}px)`, display: "inline-block",
          }}>{w.w}</span>
        );
      })}
    </div>
  );
};

// Top labels, chapter progress bar and chapter pips along the bottom.
export const LongChrome: React.FC<{ section: string; counter: string; counterAt: number; total: number; chapter: number; chapters: number; handle: string }> = ({
  section, counter, counterAt, total, chapter, chapters, handle,
}) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const C = theme.colors;
  const p = Math.min(1, f / Math.max(1, total));
  const bump = enter(f, fps, counterAt, "bouncy");
  const label: React.CSSProperties = { fontFamily: mono, fontSize: 26, letterSpacing: 1, color: C.dim };
  return (
    <>
      <div style={{ position: "absolute", left: 110, top: 70, ...label }}>// {section.toLowerCase()}</div>
      <div style={{ position: "absolute", right: 110, top: 70, ...label, color: bump < 0.98 ? C.hero : C.dim,
        transform: `scale(${1 + (1 - bump) * 0.25})`, transformOrigin: "right center" }}>{counter.toUpperCase()}</div>
      <div style={{ position: "absolute", left: 110, bottom: 62, display: "flex", gap: 12, alignItems: "center" }}>
        {Array.from({ length: chapters }, (_, i) => {
          const done = i + 1 < chapter, now = i + 1 === chapter;
          return (
            <div key={i} style={{ width: now ? 210 : 70, height: 16, borderRadius: 8, background: done ? C.ink : C.track,
              border: theme.variant === "dark" ? `2px solid ${C.track}` : "none", overflow: "hidden" }}>
              {now && <div style={{ width: `${p * 100}%`, height: "100%", background: C.hero, borderRadius: 8 }} />}
            </div>
          );
        })}
        <div style={{ ...label, marginLeft: 14, fontSize: 24 }}>CH {chapter}/{chapters}</div>
      </div>
      <div style={{ position: "absolute", right: 110, bottom: 56, ...label, fontSize: 24 }}>{handle}</div>
    </>
  );
};

export const MiniOrbit16: React.FC<{ beatStart: number }> = ({ beatStart }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = enter(f, fps, 6, "bouncy");
  const hop = Math.max(0, Math.sin(Math.min(Math.PI, ((f - beatStart) / 10) * Math.PI))) * 16;
  return (
    <div style={{ position: "absolute", left: 110, top: 760, transform: `translateY(${(1 - p) * 300 - hop + breathe(f, 3, 0.1)}px)` }}>
      <Orbit size={120} blink={f % 80 < 4 ? 0.1 : 1} look={Math.sin(f * 0.05)} />
    </div>
  );
};

// 16:9 section wipe: diagonal bars (ink / pink) sweep across.
export const Wipe16: React.FC<{ len: number; kind: number }> = ({ len, kind }) => {
  const f = useCurrentFrame();
  const C = theme.colors;
  const half = len / 2;
  const cover = f < half ? ease(f, [0, half], [0, 1]) : ease(f, [half, len], [1, 0], theme.ease.in);
  const dir = kind % 2 ? 1 : -1;
  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      {Array.from({ length: 8 }, (_, i) => (
        <div key={i} style={{
          position: "absolute", top: -200, height: H + 400, left: i * 300 - 300, width: 300,
          background: i % 2 ? C.hero : C.wipe, transform: `skewX(-14deg) translateY(${(1 - Math.min(1, cover * 1.15 - (i % 3) * 0.05)) * dir * (H + 400)}px)`,
        }} />
      ))}
    </AbsoluteFill>
  );
};
