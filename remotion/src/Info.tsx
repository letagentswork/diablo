// "Info" reel style (Free Repo Friday, from the owner's info references): the spoken words type in at the top one
// by one with a blur-in, key words get a blue selection box (some in italic serif), ONE clean UI card sits in the
// middle (repo card, star ring, or the scene's visual), a numbered part pill tracks the story, and the canvas flips
// dark <-> light each time the story moves to a new part. Same props as Reel, so any script can use it.
import { AbsoluteFill, Audio, Sequence, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { fontCss } from "./components/Fonts";
import { chunk } from "./components/Headline";
import { VISUALS } from "./visuals";
import { Ink, RepoCard, StarRing } from "./visuals/Repo";
import { ease, enter } from "./anim";
import { applyTheme, theme } from "./theme";
import type { Beat, ReelProps, Word } from "./types";

const SEL = "#4C8DFF";
const HOT = "#FF5A4E";
const CARD_TOP = 640;
const SCALE = 0.86;

// Parts of the story (consecutive beats with the same section) -> dark, light, dark, ...
const partsOf = (beats: Beat[]) => {
  const ids: number[] = [];
  const names: string[] = [];
  beats.forEach((b, i) => {
    if (i === 0 || b.section !== beats[i - 1].section) names.push(b.section);
    ids.push(names.length - 1);
  });
  return { ids, names };
};
const variantOf = (part: number): "dark" | "light" => (part % 2 ? "light" : "dark");

const Canvas: React.FC<{ variant: "dark" | "light"; opacity: number }> = ({ variant, opacity }) => (
  <AbsoluteFill style={{
    opacity, background: variant === "dark"
      ? "radial-gradient(ellipse at 50% 45%, #1C1C22 0%, #0B0B0E 55%, #050506 100%)"
      : "radial-gradient(ellipse at 50% 45%, #FAFAF8 0%, #ECECE8 60%, #DCDCD6 100%)",
  }} />
);

// One word: blur-in; accent words get the selection box with corner handles.
const KWord: React.FC<{ w: Word; serif: boolean; boxed: boolean; dark: boolean; k: number }> = ({ w, serif, boxed, dark, k }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const at = Math.round(w.s * fps) - 2;
  const p = enter(f, fps, at, "smooth");
  const box = ease(f, [at + 2, at + 9], [0, 1]);
  const text = dark ? "#F2F2F5" : "#16161A";
  const handle = (s: React.CSSProperties) => (
    <div style={{ position: "absolute", width: 11, height: 11, background: "#fff", border: `2.5px solid ${SEL}`, opacity: box, ...s }} />
  );
  return (
    <span style={{
      position: "relative", display: "inline-block", padding: boxed ? "0 10px" : 0,
      fontFamily: serif ? theme.fonts.serif : theme.fonts.display, fontStyle: serif ? "italic" : "normal",
      fontWeight: serif ? 400 : boxed ? 700 : 600, fontSize: (serif ? 86 : 70) * k, letterSpacing: serif ? 0 : -1.2, lineHeight: 1.15,
      color: boxed && !serif ? text : serif ? (dark ? "#DCE6FF" : "#1E3A8A") : text,
      opacity: Math.min(1, p * 1.6), filter: `blur(${(1 - Math.min(1, p)) * 14}px)`, transform: `translateY(${(1 - p) * 18}px)`,
    }}>
      {boxed && (
        <div style={{ position: "absolute", inset: "4px 0 2px 0", border: `2.5px solid ${SEL}`, background: "rgba(76,141,255,0.20)",
          transform: `scaleX(${box})`, transformOrigin: "0 50%" }}>
          {handle({ left: -7, top: -7 })}{handle({ right: -7, top: -7 })}{handle({ left: -7, bottom: -7 })}{handle({ right: -7, bottom: -7 })}
        </div>
      )}
      <span style={{ position: "relative" }}>{w.w}</span>
    </span>
  );
};

// The kinetic line: the current phrase, words appear as they are spoken.
const Kinetic: React.FC<{ words: Word[]; dark: boolean }> = ({ words, dark }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = f / fps;
  const chunks = chunk(words);
  let idx = 0;
  chunks.forEach((c, i) => { if (c[0].s - 0.08 <= t) idx = i; });
  const c = chunks[idx] || [];
  const k = Math.min(1, 24 / Math.max(1, c.reduce((n, w) => n + w.w.length + 1, 0)));  // long phrases stay on one line
  let accents = 0;
  chunks.slice(0, idx).forEach((ch) => ch.forEach((w) => { if (w.accent) accents++; }));
  return (
    <div style={{ position: "absolute", top: 270, left: 70, right: 70, minHeight: 200, display: "flex", flexWrap: "wrap",
      justifyContent: "center", alignItems: "baseline", columnGap: 18, rowGap: 4 }}>
      {c.map((w, i) => {
        if (t < w.s - 0.08) return null;
        const boxed = !!w.accent;
        const n = boxed ? accents++ : -1;
        const serif = boxed ? n % 2 === 1 : /[.!?]$/.test(w.w) && i === c.length - 1 && c.length > 1;
        return <KWord key={`${idx}-${i}`} w={w} boxed={boxed} serif={serif} dark={dark} k={k} />;
      })}
    </div>
  );
};

// Numbered part pill: the current part in coral with its name, the rest as numbers.
const Parts: React.FC<{ names: string[]; cur: number; dark: boolean }> = ({ names, cur, dark }) => {
  const f = useCurrentFrame();
  const show = names.slice(0, 6);
  return (
    <div style={{ position: "absolute", top: 530, left: 0, right: 0, display: "flex", justifyContent: "center", gap: 14, alignItems: "center" }}>
      {show.map((n, i) => (i === cur ? (
        <div key={i} style={{ background: HOT, color: "#fff", borderRadius: 26, padding: "8px 22px", fontFamily: theme.fonts.display,
          fontWeight: 700, fontSize: 26, display: "flex", gap: 10, transform: `scale(${0.96 + 0.04 * Math.sin(f * 0.12)})` }}>
          <span style={{ opacity: 0.8 }}>{i + 1}</span>{n.slice(0, 22)}
        </div>
      ) : (
        <div key={i} style={{ width: 44, height: 44, borderRadius: 22, display: "flex", alignItems: "center", justifyContent: "center",
          fontFamily: theme.fonts.display, fontWeight: 700, fontSize: 22,
          background: i < cur ? (dark ? "#F2F2F5" : "#16161A") : "transparent", color: i < cur ? (dark ? "#111" : "#fff") : dark ? "#6E6E78" : "#9A9AA2",
          border: `2px solid ${i < cur ? "transparent" : dark ? "#33333B" : "#D2D2CC"}` }}>{i < cur ? "✓" : i + 1}</div>
      )))}
    </div>
  );
};

// The scene's card: repo -> repo card, stat -> star ring, anything else -> its catalogue visual in a clean frame.
const Card: React.FC<{ b: Beat; dur: number }> = ({ b, dur }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const k = Ink();
  const p = enter(f, fps, 0, "smooth");
  const out = ease(f, [dur - 8, dur], [0, 1], theme.ease.in);
  const drift = 1 + Math.min(0.04, (f / fps) * 0.01);
  const v = b.visual || { type: "orbit" };
  let body: React.ReactNode;
  if (v.type === "repo") body = <RepoCard v={v} />;
  else if (v.type === "stat") body = <StarRing v={v} />;
  else {
    const V = VISUALS[v.type] || VISUALS.orbit;
    body = (
      <div style={{ width: 1080 * SCALE, height: 900 * SCALE, borderRadius: 34, overflow: "hidden", position: "relative",
        background: k.card, border: `2px solid ${k.line}`, boxShadow: k.shadow }}>
        <div style={{ position: "absolute", left: 0, top: 0, width: 1080, height: 900, transform: `scale(${SCALE})`, transformOrigin: "0 0" }}>
          <div style={{ position: "absolute", left: 0, top: -theme.layout.visualTop, width: 1080, height: 1920 }}>
            <V v={v} dur={dur} />
          </div>
        </div>
      </div>
    );
  }
  return (
    <div style={{ position: "absolute", left: 0, right: 0, top: CARD_TOP, height: 900, display: "flex", alignItems: "center", justifyContent: "center",
      opacity: Math.min(1, p * 1.5) * (1 - out), filter: `blur(${(1 - Math.min(1, p)) * 18 + out * 14}px)`,
      transform: `translateY(${(1 - p) * 70 - out * 30}px) scale(${(0.92 + 0.08 * p) * drift})` }}>
      {body}
    </div>
  );
};

export const Info: React.FC<ReelProps> = (props) => {
  const { fps, durationInFrames } = useVideoConfig();
  const f = useCurrentFrame();
  const t = f / fps;
  const beats = props.beats;
  const active = Math.max(0, beats.findIndex((b, i) => t >= b.start && (i === beats.length - 1 || t < beats[i + 1].start)));
  const { ids, names } = partsOf(beats);
  const part = ids[active] ?? 0;
  const variant = variantOf(part);
  applyTheme(variant); // the catalogue visuals follow the canvas
  const dark = variant === "dark";
  const at = (i: number) => Math.round(beats[i].start * fps);
  const partStart = at(Math.max(0, ids.indexOf(part)));
  const flip = part > 0 ? ease(f, [partStart - 4, partStart + 8], [0, 1]) : 1;

  return (
    <AbsoluteFill>
      <style>{fontCss}</style>
      <Canvas variant={variantOf(Math.max(0, part - 1))} opacity={1} />
      <Canvas variant={variant} opacity={flip} />
      {props.eyebrow && (
        <div style={{ position: "absolute", top: 190, left: 0, right: 0, textAlign: "center", fontFamily: theme.fonts.mono, fontSize: 24,
          letterSpacing: 5, color: dark ? "#8E8E9A" : "#76767E" }}>
          <span style={{ color: HOT }}>●</span> {props.eyebrow.toUpperCase()}
        </div>
      )}
      <Kinetic words={props.words} dark={dark} />
      {names.length > 1 && <Parts names={names} cur={part} dark={dark} />}
      {beats.map((b, i) => {
        const from = at(i);
        const to = i === beats.length - 1 ? durationInFrames : at(i + 1);
        return (
          <Sequence key={i} from={Math.max(0, from - 6)} durationInFrames={Math.max(1, to - from + 6)} layout="none">
            <Card b={b} dur={Math.max(1, to - from + 6)} />
          </Sequence>
        );
      })}
      <div style={{ position: "absolute", top: 1720, left: 0, right: 0, textAlign: "center", fontFamily: theme.fonts.display, fontSize: 30,
        color: dark ? "#6E6E78" : "#9A9AA2" }}>{props.handle}</div>
      <div style={{ position: "absolute", left: 0, bottom: 0, height: 6, width: `${(f / durationInFrames) * 100}%`, background: SEL }} />

      {props.audio && <Audio src={staticFile(props.audio)} />}
      {props.sfx && beats.map((b, i) => i > 0 && (
        <Sequence key={`w${i}`} from={Math.max(0, at(i) - 6)} durationInFrames={24} layout="none">
          <Audio src={staticFile("sfx/whoosh.wav")} volume={ids[i] !== ids[i - 1] ? 0.55 : 0.3} />
        </Sequence>
      ))}
      {props.sfx && props.words.filter((w) => w.accent).map((w, i) => (
        <Sequence key={`s${i}`} from={Math.max(0, Math.round(w.s * fps))} durationInFrames={20} layout="none">
          <Audio src={staticFile("sfx/pop.wav")} volume={0.28} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
