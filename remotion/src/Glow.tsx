// "Glow" reel style (owner's reference reels, 19 Dec 2026): black space with faint stars and a floor grid, white glowing
// scene visuals with ONE orange accent, a big headline per scene that writes in word by word, a counting mono label at
// the top left, captions where the spoken word sits in a white box, and a chapter bar with numbered flags and a
// "next chapter ?" teaser. Our own design and mascot (Orbit). Same props as Reel, so any script can use it.
import { AbsoluteFill, Audio, Sequence, random, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { fontCss } from "./components/Fonts";
import { Orbit } from "./components/Characters";
import { chunk } from "./components/Headline";
import { VISUALS } from "./visuals";
import { ease, enter } from "./anim";
import { applyTheme, theme } from "./theme";
import type { Beat, ReelProps, Word } from "./types";

const G = { bg: "#050506", text: "#F4F4F6", dim: "#6E6E78", hot: "#FF6B2C", line: "rgba(255,255,255,0.10)" };
const norm = (w: string) => w.toLowerCase().replace(/[^a-z0-9$%]/g, "");
const hasDigit = (w: string) => /\d/.test(w);

// Fit a headline: largest size whose greedy wrap needs at most 3 lines and no word is wider than a line.
// Text is never shortened or cut; at the smallest size the lines may wrap once more on their own.
export const fitLines = (text: string, maxW = 900, maxSize = 104, minSize = 44, maxLines = 3) => {
  const words = text.toUpperCase().split(/\s+/).filter(Boolean);
  const wrap = (cap: number) => {
    const lines: string[] = [];
    let cur = "";
    for (const w of words) {
      if (cur && (cur + " " + w).length > cap) { lines.push(cur); cur = w; } else cur = cur ? cur + " " + w : w;
    }
    if (cur) lines.push(cur);
    return lines;
  };
  for (let size = maxSize; size >= minSize; size -= 4) {
    const cap = Math.floor(maxW / (size * 0.66));
    const lines = wrap(cap);
    if (lines.length <= maxLines && words.every((w) => w.length <= cap)) return { size, lines };
  }
  return { size: minSize, lines: wrap(Math.floor(maxW / (minSize * 0.66))) };
};

const Stars: React.FC<{ f: number }> = ({ f }) => (
  <svg width={1080} height={1920} style={{ position: "absolute", left: 0, top: 0 }}>
    {Array.from({ length: 60 }, (_, i) => {
      const x = random(`sx${i}`) * 1080;
      const y = (random(`sy${i}`) * 1920 - f * (0.15 + random(`sv${i}`) * 0.25) + 1920 * 4) % 1920;
      const r = 0.8 + random(`sr${i}`) * 1.8;
      const o = 0.25 + 0.5 * (Math.sin(f * 0.07 + i * 1.7) + 1) / 2;
      return <circle key={i} cx={x} cy={y} r={r} fill="#FFFFFF" opacity={o} />;
    })}
  </svg>
);

// Perspective floor: lines running to a vanishing point behind the visual, and a soft light pool.
const Floor: React.FC = () => (
  <svg width={1080} height={1920} style={{ position: "absolute", left: 0, top: 0 }}>
    {Array.from({ length: 13 }, (_, i) => (
      <line key={`v${i}`} x1={540} y1={1180} x2={-900 + i * 240} y2={1920} stroke={G.line} strokeWidth={2} />
    ))}
    {[1250, 1330, 1450, 1620, 1860].map((y) => <line key={y} x1={0} y1={y} x2={1080} y2={y} stroke={G.line} strokeWidth={2} />)}
  </svg>
);

const Eyebrow: React.FC<{ b: Beat; from: number }> = ({ b, from }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = enter(f, fps, from, "smooth");
  const m = b.counter.match(/\d[\d,]*(\.\d+)?/);
  let counter = b.counter;
  if (m) {
    const v = parseFloat(m[0].replace(/,/g, ""));
    if (v >= 10) { // count up, like a live number
      const k = ease(f, [from, from + 20], [0, 1]);
      const cur = m[1] ? (v * k).toFixed(m[1].length - 1) : Math.round(v * k).toLocaleString("en-US");
      counter = b.counter.replace(m[0], m[0].includes(",") || v >= 1000 ? cur : cur.replace(/,/g, ""));
    }
  }
  return (
    <div style={{ position: "absolute", left: 90, top: 150, opacity: Math.min(1, p * 1.4), transform: `translateY(${(1 - p) * 16}px)` }}>
      <div style={{ fontFamily: theme.fonts.mono, fontWeight: 700, fontSize: 44, color: G.text, letterSpacing: 1 }}>{counter}</div>
      <div style={{ fontFamily: theme.fonts.mono, fontWeight: 600, fontSize: 21, color: G.dim, letterSpacing: 4, marginTop: 4 }}>
        {b.section.toUpperCase()}
      </div>
    </div>
  );
};

// The scene headline: words blur in one after another; numbers and the scene's accent words in orange.
const Headline: React.FC<{ text: string; from: number; accents: Set<string>; big?: boolean }> = ({ text, from, accents, big }) => {
  const f = useCurrentFrame();
  const { size, lines } = fitLines(text, 900, big ? 116 : 100, 44, big ? 4 : 3);
  let n = 0;
  return (
    <div style={{ position: "absolute", left: 90, right: 90, top: big ? 250 : 270, textAlign: "center", fontFamily: theme.fonts.display,
      fontWeight: 700, fontSize: size, lineHeight: 1.08, letterSpacing: -1, color: G.text,
      textShadow: "0 0 18px rgba(255,255,255,0.25)" }}>
      {lines.map((l, li) => (
        <div key={li}>
          {l.split(" ").map((w, wi) => {
            const k = ease(f, [from + n * 2, from + n * 2 + 6], [0, 1]);
            n++;
            const hot = hasDigit(w) || accents.has(norm(w));
            return (
              <span key={wi} style={{ display: "inline-block", marginRight: "0.26em", opacity: k, filter: k < 0.97 ? `blur(${(1 - k) * 10}px)` : undefined,
                transform: `translateY(${(1 - k) * 18}px)`, color: hot ? G.hot : G.text,
                textShadow: hot ? "0 0 18px rgba(255,107,44,0.45)" : undefined }}>{w}</span>
            );
          })}
        </div>
      ))}
    </div>
  );
};

// The scene's catalogue visual, gently floating, blurring in and out between scenes.
const Stage: React.FC<{ b: Beat; dur: number }> = ({ b, dur }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = enter(f, fps, 0, "smooth");
  const out = ease(f, [dur - 8, dur], [0, 1], theme.ease.in);
  const V = VISUALS[b.visual?.type] || VISUALS.orbit;
  const blur = Math.max(0, (1 - p) * 12 + out * 10);
  return (
    <AbsoluteFill style={{
      transformOrigin: "540px 1090px",
      transform: `translateY(${-100 + Math.sin(f * 0.05) * 6}px) scale(${0.8 * (0.94 + 0.06 * p + out * 0.04)})`,
      opacity: Math.min(1, p * 1.5) * (1 - out), filter: blur > 0.3 ? `blur(${blur}px)` : undefined, // filters only while moving: renders stay fast
    }}>
      <V v={b.visual || { type: "orbit" }} dur={dur} />
    </AbsoluteFill>
  );
};

// Captions: 2-4 words on a dark pill; the spoken word in a white box, said words white, coming words grey.
const Captions: React.FC<{ words: Word[] }> = ({ words }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = f / fps;
  const chunks = chunk(words);
  let idx = -1;
  chunks.forEach((c, i) => { if (c[0].s - 0.06 <= t) idx = i; });
  const c = chunks[idx];
  if (!c) return null;
  const p = enter(f, fps, Math.round(c[0].s * fps) - 2, "snappy");
  const chars = c.reduce((a, w) => a + w.w.length + 1, 0);
  const size = chars <= 20 ? 62 : chars <= 30 ? 54 : 46;
  return (
    <div style={{ position: "absolute", left: 0, right: 0, top: 1395, display: "flex", justifyContent: "center" }}>
      <div style={{
        background: "rgba(18,18,21,0.82)", border: "1.5px solid rgba(255,255,255,0.10)", borderRadius: 22, padding: "12px 20px",
        display: "flex", gap: 6, maxWidth: 860, flexWrap: "wrap", justifyContent: "center",
        transform: `scale(${0.94 + 0.06 * p})`,
      }}>
        {c.map((w, i) => {
          const now = t >= w.s - 0.03 && t < w.e + 0.05;
          const said = t >= w.s - 0.03;
          return (
            <span key={i} style={{
              fontFamily: theme.fonts.display, fontWeight: 700, fontSize: size, letterSpacing: -0.5, padding: "2px 12px", borderRadius: 12,
              background: now ? "#FFFFFF" : "transparent", color: now ? "#0B0B0D" : w.accent ? G.hot : said ? G.text : G.dim,
            }}>{w.w}</span>
          );
        })}
      </div>
    </div>
  );
};

type Chapter = { name: string; at: number };
const chaptersOf = (beats: Beat[]): Chapter[] => {
  const out: Chapter[] = [];
  beats.forEach((b) => { if (!out.length || out[out.length - 1].name !== b.section) out.push({ name: b.section, at: b.start }); });
  return out;
};

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

// Chapter bar: numbered flags for chapters reached, the current one orange, a teaser bubble for the next one.
const ChapterBar: React.FC<{ beats: Beat[]; total: number; label: string }> = ({ beats, total, label }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = f / fps;
  const X0 = 90, W = 800, Y = 1625;
  const x = (s: number) => X0 + (Math.min(s, total) / total) * W;
  const ch = chaptersOf(beats);
  let cur = 0;
  ch.forEach((c, i) => { if (c.at <= t + 0.01) cur = i; });
  const next = ch[cur + 1];
  return (
    <>
      <div style={{ position: "absolute", left: X0, top: Y, width: W, height: 4, borderRadius: 2, background: "rgba(255,255,255,0.16)" }} />
      <div style={{ position: "absolute", left: X0, top: Y, width: x(t) - X0, height: 4, borderRadius: 2, background: G.text,
        boxShadow: "0 0 14px rgba(255,255,255,0.6)" }} />
      {ch.slice(0, cur + 1).map((c, i) => (
        <div key={i} style={{ position: "absolute", left: x(c.at), top: Y - 38 }}>
          <div style={{ position: "absolute", left: 0, top: 0, width: 2, height: 40, background: i === cur ? G.hot : G.text }} />
          <div style={{ position: "absolute", left: 2, top: 0, minWidth: 28, height: 26, padding: "0 6px", background: i === cur ? G.hot : G.text,
            color: i === cur ? "#FFFFFF" : "#0B0B0D", fontFamily: theme.fonts.mono, fontWeight: 800, fontSize: 18,
            display: "flex", alignItems: "center", justifyContent: "center" }}>{i + 1}</div>
        </div>
      ))}
      {next && (
        <div style={{ position: "absolute", left: x(next.at) - 1, top: Y - 14, width: 2, height: 32, background: "rgba(255,255,255,0.5)" }} />
      )}
      <div style={{ position: "absolute", left: x(t) - 9, top: Y - 7, width: 18, height: 18, borderRadius: 9, background: G.bg,
        border: `3px solid ${G.text}`, boxShadow: "0 0 12px rgba(255,255,255,0.7)" }} />
      <div style={{ position: "absolute", left: X0, top: Y + 22, fontFamily: theme.fonts.mono, fontSize: 20, color: G.dim }}>
        {fmt(t)} / {fmt(total)}
      </div>
      {next && ( // the next chapter as a teaser, under the bar on the right (never over the flags)
        <div style={{ position: "absolute", left: X0 + W - 600, width: 600, top: Y + 18, textAlign: "right" }}>
          <span style={{ padding: "3px 8px", border: "1.5px solid rgba(255,255,255,0.6)", color: G.text, fontFamily: theme.fonts.mono,
            fontWeight: 700, fontSize: 20, letterSpacing: 1, whiteSpace: "nowrap" }}>{`${cur + 2} · ${next.name.toUpperCase()} ?`}</span>
        </div>
      )}
      <div style={{ position: "absolute", right: 90, width: 520, top: 160, textAlign: "right", fontFamily: theme.fonts.mono,
        fontWeight: 700, fontSize: 20, color: G.dim, letterSpacing: 2 }}>{label.toUpperCase()}</div>
    </>
  );
};

export const Glow: React.FC<ReelProps> = (props) => {
  applyTheme("glow"); // the scene visuals draw white on black with the orange accent
  const { fps, durationInFrames } = useVideoConfig();
  const f = useCurrentFrame();
  const t = f / fps;
  const beats = props.beats;
  let active = beats.findIndex((b, i) => t >= b.start && (i === beats.length - 1 || t < beats[i + 1].start));
  active = Math.max(0, active);
  const at = (i: number) => Math.round(beats[i].start * fps);
  const b = beats[active];
  const accents = new Set(props.words.slice(Math.max(0, b.first), b.last + 1).filter((w) => w.accent).map((w) => norm(w.w)));
  // The hook title fills the screen for the first half of scene 1; then every scene shows its own on-screen text.
  const d0 = beats[0].end - beats[0].start;
  const hookEnd = at(0) + Math.round(fps * Math.max(0.3 * d0, Math.min(0.5 * d0, 0.6 * d0 - 0.5)));
  const hook = active === 0 && f < hookEnd && !!(props.title || props.keyword);
  const flash = ease(f, [at(active), at(active) + 7], [1, 0]);
  // Countach's beat grid (when a music bed is planned): the stage breathes on every beat, cut sounds land on a beat.
  const mb = props.music_beats || [];
  let lastBeat = -1;
  for (const x of mb) { if (x <= t) lastBeat = x; else break; }
  const pulse = lastBeat >= 0 ? Math.exp(-(t - lastBeat) * 9) : 0;
  const drift = (1 + (t - b.start) * 0.006) * (1 + 0.012 * pulse);
  const snap = (sec: number) => { // nearest beat or half-beat, at most 160 ms away (the cut itself stays on the voice)
    let best = sec;
    mb.forEach((x, i) => {
      for (const g of i + 1 < mb.length ? [x, (x + mb[i + 1]) / 2] : [x])
        if (Math.abs(g - sec) < 0.16 && Math.abs(g - sec) < Math.abs(best - sec)) best = g;
    });
    return best;
  };
  const cut = (i: number) => Math.max(0, Math.round(snap(beats[i].start) * fps));

  return (
    <AbsoluteFill style={{ backgroundColor: G.bg }}>
      <style>{fontCss}</style>
      <Stars f={f} />
      <Floor />
      <AbsoluteFill style={{ background: `radial-gradient(ellipse 60% 34% at 50% 54%, rgba(255,255,255,${0.07 + 0.05 * pulse}), transparent 70%)` }} />

      <AbsoluteFill style={{ transform: `scale(${drift})`, transformOrigin: "540px 1000px", opacity: hook ? 0 : 1 }}>
        {beats.map((bb, i) => {
          const from = at(i);
          const to = i === beats.length - 1 ? durationInFrames : at(i + 1);
          return (
            <Sequence key={`v${i}`} from={Math.max(0, from - 4)} durationInFrames={Math.max(1, to - from + 6)} layout="none">
              <Stage b={bb} dur={Math.max(1, to - from + 6)} />
            </Sequence>
          );
        })}
      </AbsoluteFill>
      <AbsoluteFill style={{ background: "radial-gradient(ellipse at 50% 50%, transparent 45%, rgba(0,0,0,0.7) 100%)" }} />
      <AbsoluteFill style={{ background: `radial-gradient(circle at 50% 52%, rgba(255,255,255,${0.16 * flash}), transparent 60%)` }} />

      {hook ? (
        <Headline key="hook" text={props.title || props.keyword} from={at(0)} accents={accents} big />
      ) : (
        <>
          <Eyebrow key={`e${active}`} b={b} from={active === 0 ? hookEnd : at(active)} />
          <Headline key={`h${active}`} text={b.label || b.section} from={active === 0 ? hookEnd : at(active)} accents={accents} />
        </>
      )}
      <Captions words={props.words} />
      <ChapterBar beats={beats} total={props.duration} label={props.eyebrow || "let agents work"} />
      <div style={{ position: "absolute", left: 70, top: 1700, opacity: 0.95 }}>
        <Orbit size={86} blink={f % 80 < 4 ? 0.1 : 1} look={Math.sin(f * 0.05)} />
      </div>
      <div style={{ position: "absolute", left: 175, top: 1770, fontFamily: theme.fonts.mono, fontSize: 24, color: G.dim }}>{props.handle}</div>

      {props.audio && <Audio src={staticFile(props.audio)} />}
      {props.sfx && beats.map((_, i) => i > 0 && (
        <Sequence key={`w${i}`} from={Math.max(0, cut(i) - 8)} durationInFrames={24} layout="none">
          <Audio src={staticFile("sfx/whoosh.wav")} volume={0.45} />
        </Sequence>
      ))}
      {props.sfx && beats.map((_, i) => i > 0 && (
        <Sequence key={`h${i}`} from={cut(i)} durationInFrames={21} layout="none">
          <Audio src={staticFile("sfx/hit.wav")} volume={0.3} />
        </Sequence>
      ))}
      {props.sfx && beats.map((bb, i) => i > 0 && bb.section !== beats[i - 1].section && cut(i) > 30 && (
        <Sequence key={`r${i}`} from={cut(i) - 27} durationInFrames={27} layout="none">
          <Audio src={staticFile("sfx/riser.wav")} volume={0.28} />
        </Sequence>
      ))}
      {props.sfx && beats.map((_, i) => (
        <Sequence key={`p${i}`} from={at(i) + 6} durationInFrames={20} layout="none">
          <Audio src={staticFile("sfx/pop.wav")} volume={0.3} />
        </Sequence>
      ))}
      {props.sfx && beats.flatMap((bb, i) => {
        if (bb.visual?.type !== "terminal") return [];
        const typing = Math.min(20, String(bb.visual.command || "claude").length * 1.2); // same pace as the terminal visual
        return Array.from({ length: Math.ceil(typing / 2) }, (_, k) => (
          <Sequence key={`t${i}-${k}`} from={Math.max(0, at(i) - 1 + k * 2)} durationInFrames={3} layout="none">
            <Audio src={staticFile("sfx/tick.wav")} volume={0.22} />
          </Sequence>
        ));
      })}
      {props.sfx && beats.map((bb, i) => bb.visual?.type === "cta" && (
        <Sequence key={`d${i}`} from={at(i) + 10} durationInFrames={24} layout="none">
          <Audio src={staticFile("sfx/ding.wav")} volume={0.35} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
