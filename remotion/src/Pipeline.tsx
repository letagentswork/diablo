// "Pipeline" reel style: the story is a chain of agent nodes on a big dark canvas; the camera glides from node to
// node, each node's visual pops up as a UI card above it, finished steps light green, captions ride in a pill,
// and the last beat pulls back to show the whole finished pipeline. Same props as Reel, so any script can use it.
import { AbsoluteFill, Audio, Sequence, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { fontCss } from "./components/Fonts";
import { Orbit } from "./components/Characters";
import { chunk } from "./components/Headline";
import { VISUALS } from "./visuals";
import { ease, enter } from "./anim";
import { applyTheme, theme } from "./theme";
import type { Beat, ReelProps, Word } from "./types";

const P = {
  bg: "#131317", grid: "#24242B", node: "#1D1D23", nodeLine: "#34343E", text: "#F2F2F5", dim: "#8E8E9A",
  hot: "#FF5A4E", hotGlow: "rgba(255,90,78,0.45)", done: "#3DDC84", pill: "#FFFFFF", pillText: "#141418",
};
const GLYPH: Record<string, string> = {
  terminal: ">_", agents: "◎", chat: "✉", price: "$", checklist: "✓", stat: "#", flipboard: "Aa", window: "▣",
  flow: "⇢", compare: "⇄", orbit: "✦", cta: "★",
};
const STEP_X = 640;
const NODE_W = 330;
const NODE_H = 118;
const CX = 540; // where the camera puts the focus point on screen
const CY = 1060;
const CARD_SCALE = 0.86;
const MOVE = 22; // frames of camera glide between nodes

const nodePos = (i: number) => ({ x: i * STEP_X, y: Math.round(Math.sin(i * 1.25) * 210) });

// Camera: glide to the active node (ease in-out), slow push-in while it talks.
const camera = (f: number, fps: number, beats: Beat[], active: number) => {
  const at = (i: number) => Math.round(beats[i].start * fps);
  const focus = (i: number) => ({ x: nodePos(i).x, y: nodePos(i).y - 330 });
  const cur = focus(active);
  const prev = focus(Math.max(0, active - 1));
  const k = active === 0 ? 1 : ease(f, [at(active) - 6, at(active) - 6 + MOVE], [0, 1], theme.ease.inOut);
  const x = prev.x + (cur.x - prev.x) * k;
  const y = prev.y + (cur.y - prev.y) * k;
  const into = (f - at(active)) / fps;
  const s = 1.0 + Math.min(0.06, into * 0.012);
  return { x, y, s };
};

const Node: React.FC<{ b: Beat; i: number; state: "done" | "active" | "next"; pulse: number }> = ({ b, i, state, pulse }) => {
  const { x, y } = nodePos(i);
  const hot = state === "active";
  return (
    <div style={{
      position: "absolute", left: x - NODE_W / 2, top: y - NODE_H / 2, width: NODE_W, height: NODE_H, borderRadius: 26,
      background: P.node, border: `3px solid ${hot ? P.hot : state === "done" ? P.done : P.nodeLine}`,
      boxShadow: hot ? `0 0 ${36 + pulse * 18}px ${P.hotGlow}` : "0 10px 30px rgba(0,0,0,0.5)",
      display: "flex", alignItems: "center", gap: 20, padding: "0 22px", opacity: state === "next" ? 0.45 : 1,
    }}>
      <div style={{
        width: 70, height: 70, borderRadius: 18, flexShrink: 0, display: "flex", alignItems: "center", justifyContent: "center",
        background: hot ? `linear-gradient(135deg, ${P.hot}, #FF8A5C)` : "#2A2A33", color: "#fff",
        fontFamily: theme.fonts.mono, fontSize: 32, fontWeight: 700,
      }}>{GLYPH[b.visual?.type] || "✦"}</div>
      <div style={{ overflow: "hidden" }}>
        <div style={{ fontFamily: theme.fonts.display, fontWeight: 700, fontSize: 30, color: P.text, whiteSpace: "nowrap",
          textOverflow: "ellipsis", overflow: "hidden" }}>{b.label || b.section}</div>
        <div style={{ fontFamily: theme.fonts.mono, fontSize: 19, color: P.dim, marginTop: 4 }}>{b.counter}</div>
      </div>
      {state === "done" && (
        <div style={{ position: "absolute", right: -14, top: -14, width: 40, height: 40, borderRadius: 20, background: P.done,
          color: P.bg, fontSize: 26, fontWeight: 800, display: "flex", alignItems: "center", justifyContent: "center" }}>✓</div>
      )}
    </div>
  );
};

// A wire between two nodes: grey dashed ahead, drawing in coral as the camera arrives, green once done.
const Wire: React.FC<{ i: number; state: "done" | "active" | "next"; draw: number }> = ({ i, state, draw }) => {
  const a = nodePos(i - 1);
  const b = nodePos(i);
  const x1 = a.x + NODE_W / 2, x2 = b.x - NODE_W / 2;
  const d = `M${x1} ${a.y} C${x1 + 140} ${a.y}, ${x2 - 140} ${b.y}, ${x2} ${b.y}`;
  const color = state === "done" ? P.done : state === "active" ? P.hot : P.nodeLine;
  return (
    <>
      <path d={d} stroke={P.nodeLine} strokeWidth={5} fill="none" strokeDasharray="10 12" />
      {state !== "next" && (
        <path d={d} stroke={color} strokeWidth={6} fill="none" pathLength={1} strokeDasharray="1 1"
          strokeDashoffset={state === "done" ? 0 : 1 - draw} strokeLinecap="round" />
      )}
    </>
  );
};

// The scene's own visual (the existing catalogue), framed as a floating UI card above its node.
const Card: React.FC<{ b: Beat; dur: number }> = ({ b, dur }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = enter(f, fps, 0, "smooth");
  const out = ease(f, [dur - 8, dur], [0, 1], theme.ease.in);
  const V = VISUALS[b.visual?.type] || VISUALS.orbit;
  return (
    <div style={{
      width: 1080 * CARD_SCALE, height: 900 * CARD_SCALE, borderRadius: 34, overflow: "hidden", position: "relative",
      background: "#0C0C10", border: `2px solid ${P.nodeLine}`, boxShadow: "0 30px 80px rgba(0,0,0,0.6)",
      opacity: Math.min(1, p * 1.5) * (1 - out), transform: `translateY(${(1 - p) * 60 + out * -30}px) scale(${0.9 + 0.1 * p})`,
    }}>
      <div style={{ position: "absolute", left: 0, top: 0, width: 1080, height: 900, transform: `scale(${CARD_SCALE})`, transformOrigin: "0 0" }}>
        <div style={{ position: "absolute", left: 0, top: -theme.layout.visualTop, width: 1080, height: 1920 }}>
          <V v={b.visual || { type: "orbit" }} dur={dur} />
        </div>
      </div>
    </div>
  );
};

// Captions: a white pill with 2-4 words; the spoken word turns coral.
const Captions: React.FC<{ words: Word[] }> = ({ words }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = f / fps;
  const chunks = chunk(words);
  let idx = -1;
  chunks.forEach((c, i) => { if (c[0].s - 0.06 <= t) idx = i; });
  const c = chunks[idx];
  if (!c) return null;
  const p = enter(f, fps, Math.round(c[0].s * fps) - 2, "bouncy");
  return (
    <div style={{ position: "absolute", left: 0, right: 0, top: 1545, display: "flex", justifyContent: "center" }}>
      <div style={{
        background: P.pill, borderRadius: 22, padding: "14px 30px", display: "flex", gap: 14, maxWidth: 920, flexWrap: "wrap",
        justifyContent: "center", boxShadow: "0 12px 40px rgba(0,0,0,0.5)", transform: `scale(${0.85 + 0.15 * p})`, opacity: Math.min(1, p * 2),
      }}>
        {c.map((w, i) => (
          <span key={i} style={{
            fontFamily: theme.fonts.display, fontWeight: 700, fontSize: 52, letterSpacing: -1,
            color: t >= w.s - 0.03 ? (w.accent || t < w.e + 0.05 ? P.hot : P.pillText) : "#B9B9C2",
          }}>{w.w}</span>
        ))}
      </div>
    </div>
  );
};

const Title: React.FC<{ title: string }> = ({ title }) => {
  const words = title.toUpperCase().split(/\s+/).filter(Boolean);
  const half = Math.ceil(words.length / 2);
  const lines = [words.slice(0, half).join(" "), words.slice(half).join(" ")];
  const size = Math.min(66, Math.floor(1700 / Math.max(10, ...lines.map((l) => l.length))));
  return (
    <div style={{ position: "absolute", top: 150, left: 60, right: 60, textAlign: "center", fontFamily: theme.fonts.display,
      fontWeight: 700, fontSize: size, lineHeight: 1.12, letterSpacing: -0.5 }}>
      <div style={{ color: P.hot }}>{lines[0]}</div>
      <div style={{ color: P.text }}>{lines[1]}</div>
    </div>
  );
};

export const Pipeline: React.FC<ReelProps> = (props) => {
  applyTheme("dark"); // the scene visuals inside the cards use the dark palette
  const { fps, durationInFrames } = useVideoConfig();
  const f = useCurrentFrame();
  const t = f / fps;
  const beats = props.beats;
  let active = beats.findIndex((b, i) => t >= b.start && (i === beats.length - 1 || t < beats[i + 1].start));
  active = Math.max(0, active);
  const cam = camera(f, fps, beats, active);
  const at = (i: number) => Math.round(beats[i].start * fps);
  const pulse = (Math.sin(f * 0.15) + 1) / 2;
  const finale = active === beats.length - 1 && beats.length > 2;

  return (
    <AbsoluteFill style={{ backgroundColor: P.bg }}>
      <style>{fontCss}</style>
      {/* dotted floor that drifts with the camera (parallax) */}
      <AbsoluteFill style={{
        backgroundImage: `radial-gradient(${P.grid} 2.2px, transparent 2.2px)`, backgroundSize: "44px 44px",
        backgroundPosition: `${-cam.x * 0.5}px ${-cam.y * 0.5}px`, opacity: 0.9,
      }} />
      <AbsoluteFill style={{ background: "radial-gradient(ellipse at 50% 55%, transparent 35%, rgba(0,0,0,0.75) 100%)" }} />

      {/* the world */}
      <div style={{ position: "absolute", left: 0, top: 0, transformOrigin: "0 0",
        transform: `translate(${CX}px, ${CY}px) scale(${cam.s}) translate(${-cam.x}px, ${-cam.y}px)` }}>
        <svg style={{ position: "absolute", left: -400, top: -800, overflow: "visible" }} width={10} height={10}>
          <g transform="translate(400 800)">
            {beats.map((_, i) => i > 0 && (
              <Wire key={i} i={i} state={i < active || finale ? "done" : i === active ? "active" : "next"}
                draw={ease(f, [at(i) - 6, at(i) - 6 + MOVE], [0, 1], theme.ease.inOut)} />
            ))}
          </g>
        </svg>
        {beats.map((b, i) => (
          <Node key={i} b={b} i={i} pulse={pulse}
            state={i < active || (finale && i < beats.length - 1) ? "done" : i === active ? "active" : "next"} />
        ))}
        {beats.map((b, i) => {
          const from = at(i);
          const to = i === beats.length - 1 ? durationInFrames : at(i + 1);
          const { x, y } = nodePos(i);
          return (
            <Sequence key={`c${i}`} from={Math.max(0, from - 8)} durationInFrames={Math.max(1, to - from + 8)} layout="none">
              <div style={{ position: "absolute", left: x - (1080 * CARD_SCALE) / 2, top: y - NODE_H / 2 - 50 - 900 * CARD_SCALE }}>
                <Card b={b} dur={Math.max(1, to - from + 8)} />
              </div>
            </Sequence>
          );
        })}
      </div>

      <AbsoluteFill style={{ background: `linear-gradient(${P.bg} 0%, ${P.bg} 15%, transparent 24%)` }} />
      <Title title={props.title || props.keyword} />
      <Captions words={props.words} />
      <div style={{ position: "absolute", left: 46, top: 1700, opacity: 0.95 }}>
        <Orbit size={104} blink={f % 80 < 4 ? 0.1 : 1} look={Math.sin(f * 0.05)} />
      </div>
      <div style={{ position: "absolute", left: 175, top: 1790, fontFamily: theme.fonts.mono, fontSize: 24, color: P.dim }}>{props.handle}</div>
      <div style={{ position: "absolute", left: 0, bottom: 0, height: 8, width: `${(f / durationInFrames) * 100}%`, background: P.hot }} />

      {props.audio && <Audio src={staticFile(props.audio)} />}
      {props.music && (
        <Audio src={staticFile(`music/${props.music}`)} loop volume={(fr) => {
          const s = fr / fps;
          const talking = props.words.some((w) => s >= w.s - 0.15 && s <= w.e + 0.3);
          const edge = Math.min(1, fr / (fps * 0.6), (durationInFrames - fr) / (fps * 1.2));
          return Math.max(0, edge) * (talking ? 0.07 : 0.22);
        }} />
      )}
      {props.sfx && beats.map((b, i) => i > 0 && (
        <Sequence key={`w${i}`} from={Math.max(0, at(i) - 8)} durationInFrames={24} layout="none">
          <Audio src={staticFile("sfx/whoosh.wav")} volume={0.45} />
        </Sequence>
      ))}
      {props.sfx && beats.map((b, i) => (
        <Sequence key={`p${i}`} from={at(i) + 6} durationInFrames={20} layout="none">
          <Audio src={staticFile("sfx/pop.wav")} volume={0.3} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
