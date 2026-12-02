// "Company Map" reel style (Tuesday series, from the owner's AI-systems reference: company map dive). A deep-navy
// blueprint: the whole small business is drawn as department tiles wired to a hub; the camera DIVES into the focus
// department, which opens into its agents (node cards handing work along a wire); each beat moves the camera to the
// next agent with the scene's visual pinned below it as a paper print; the last beat zooms back out to the map with
// the focus department glowing and the total stamped. Words blur in at the top (amber highlighter on accents).
import { AbsoluteFill, Audio, Sequence, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { fontCss } from "./components/Fonts";
import { chunk } from "./components/Headline";
import { VISUALS } from "./visuals";
import { ease, enter } from "./anim";
import { applyTheme, theme } from "./theme";
import { agentGlyph, deptGlyph, Glyph } from "./map/Glyphs";
import { mapData, type Agent, type MapData } from "./map/data";
import type { Beat, ReelProps, Word } from "./types";

const B = {
  bg: "#0B2647", bgDeep: "#061A33", grid: "rgba(150,195,255,0.07)", gridMajor: "rgba(150,195,255,0.15)",
  ink: "#EAF2FF", dim: "#8FB0D8", line: "rgba(190,220,255,0.55)", tile: "rgba(18,58,104,0.72)",
  amber: "#FFC24B", amberSoft: "rgba(255,194,75,0.16)", navyText: "#0B2647", paper: "#F3EFE4",
};
const MCX = 540; // map world centre (identity at zoom 0)
const MCY = 1010;
const TW = 330; // department tile
const TH = 200;
const SMAX = 5.5; // dive zoom
const DIVE = 30; // frames
const STEP = 720; // agent spacing
const AY = 690; // agent card centre (screen, inside the dive)
const AW = 620;
const AH = 250;
const VIS_SCALE = 0.6;

const mono = theme.fonts.mono;
const display = theme.fonts.display;

// ---------- layout ----------
const tilePos = (i: number, n: number) => {
  const rows = Math.ceil(n / 2);
  const row = Math.floor(i / 2);
  const y = MCY + (row - (rows - 1) / 2) * 270;
  const lone = n % 2 === 1 && i === n - 1;
  return { x: lone ? MCX : i % 2 === 0 ? 290 : 790, y };
};

// ---------- background ----------
const Blueprint: React.FC<{ dx: number; dy: number; s: number }> = ({ dx, dy, s }) => {
  const minor = 36 * s, major = 180 * s;
  return (
    <AbsoluteFill style={{ background: `radial-gradient(ellipse at 50% 48%, ${B.bg} 0%, ${B.bgDeep} 100%)` }}>
      <AbsoluteFill style={{
        backgroundImage: `linear-gradient(${B.gridMajor} 1.5px, transparent 1.5px), linear-gradient(90deg, ${B.gridMajor} 1.5px, transparent 1.5px),
          linear-gradient(${B.grid} 1px, transparent 1px), linear-gradient(90deg, ${B.grid} 1px, transparent 1px)`,
        backgroundSize: `${major}px ${major}px, ${major}px ${major}px, ${minor}px ${minor}px, ${minor}px ${minor}px`,
        backgroundPosition: `${dx}px ${dy}px`,
      }} />
      <AbsoluteFill style={{ background: "radial-gradient(ellipse at 50% 50%, transparent 45%, rgba(3,12,26,0.7) 100%)" }} />
    </AbsoluteFill>
  );
};

// Corner ticks, like a drafting frame.
const Ticks: React.FC<{ color: string; len?: number }> = ({ color, len = 22 }) => (
  <>
    {[["left", "top"], ["right", "top"], ["left", "bottom"], ["right", "bottom"]].map(([h, v]) => (
      <div key={h + v} style={{ position: "absolute", [h]: -10, [v]: -10, width: len, height: len,
        [`border${v === "top" ? "Top" : "Bottom"}`]: `2px solid ${color}`, [`border${h === "left" ? "Left" : "Right"}`]: `2px solid ${color}` } as any} />
    ))}
  </>
);

// ---------- kinetic words (top) ----------
const KWord: React.FC<{ w: Word; serif: boolean; boxed: boolean; k: number }> = ({ w, serif, boxed, k }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const at = Math.round(w.s * fps) - 2;
  const p = enter(f, fps, at, "smooth");
  const box = ease(f, [at + 2, at + 10], [0, 1]);
  return (
    <span style={{
      position: "relative", display: "inline-block", padding: boxed ? "0 12px" : 0,
      fontFamily: serif ? theme.fonts.serif : display, fontStyle: serif ? "italic" : "normal",
      fontWeight: serif ? 400 : boxed ? 700 : 600, fontSize: (serif ? 84 : 68) * k, letterSpacing: serif ? 0 : -1, lineHeight: 1.18,
      color: boxed ? B.navyText : serif ? B.amber : B.ink,
      opacity: Math.min(1, p * 1.6), filter: `blur(${(1 - Math.min(1, p)) * 14}px)`, transform: `translateY(${(1 - p) * 18}px)`,
    }}>
      {boxed && <div style={{ position: "absolute", inset: "8px 0 4px 0", background: B.amber, borderRadius: 6,
        transform: `scaleX(${box}) skewX(-6deg)`, transformOrigin: "0 50%" }} />}
      <span style={{ position: "relative" }}>{w.w}</span>
    </span>
  );
};

const Kinetic: React.FC<{ words: Word[] }> = ({ words }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = f / fps;
  const chunks = chunk(words || []);
  let idx = 0;
  chunks.forEach((c, i) => { if (c[0].s - 0.08 <= t) idx = i; });
  const c = chunks[idx] || [];
  const k = Math.min(1, 24 / Math.max(1, c.reduce((n, w) => n + w.w.length + 1, 0)));
  let accents = 0;
  chunks.slice(0, idx).forEach((ch) => ch.forEach((w) => { if (w.accent) accents++; }));
  return (
    <div style={{ position: "absolute", top: 225, left: 70, right: 70, minHeight: 190, display: "flex", flexWrap: "wrap",
      justifyContent: "center", alignContent: "center", alignItems: "baseline", columnGap: 16, rowGap: 2 }}>
      {c.map((w, i) => {
        if (t < w.s - 0.08) return null;
        const accent = !!w.accent;
        const n = accent ? accents++ : -1;
        return <KWord key={`${idx}-${i}`} w={w} boxed={accent && n % 2 === 0} serif={accent && n % 2 === 1} k={k} />;
      })}
    </div>
  );
};

// ---------- the map ----------
const Tile: React.FC<{ d: MapData; i: number; show: number; glow: number; cue: number; agents: number }> = ({ d, i, show, glow, cue, agents }) => {
  const f = useCurrentFrame();
  const dep = d.departments[i];
  const { x, y } = tilePos(i, d.departments.length);
  const hot = i === d.focus;
  const lit = hot ? Math.max(glow, cue * 0.6) : 0;
  const border = lit > 0.05 ? B.amber : B.line;
  return (
    <div style={{
      position: "absolute", left: x - TW / 2, top: y - TH / 2, width: TW, height: TH, borderRadius: 30,
      background: hot && glow > 0 ? `linear-gradient(160deg, rgba(255,194,75,${0.12 + 0.18 * glow}), ${B.tile})` : B.tile,
      border: `${hot ? 3 : 2}px ${hot && cue > 0 && glow === 0 ? "dashed" : "solid"} ${border}`,
      boxShadow: lit > 0 ? `0 0 ${30 + 50 * lit + 10 * Math.sin(f * 0.2)}px rgba(255,194,75,${0.45 * lit})` : "0 18px 40px rgba(0,8,20,0.45)",
      opacity: Math.min(1, show * 1.4), transform: `scale(${0.8 + 0.2 * show})`, padding: "26px 28px",
      display: "flex", flexDirection: "column", justifyContent: "space-between",
    }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <div style={{ width: 66, height: 66, borderRadius: 18, border: `2px solid ${hot && lit > 0.05 ? B.amber : B.line}`,
          display: "flex", alignItems: "center", justifyContent: "center" }}>
          <Glyph g={deptGlyph(dep.icon, dep.name)} size={40} color={hot && lit > 0.05 ? B.amber : B.ink} label={dep.name} />
        </div>
        <div style={{ fontFamily: mono, fontSize: 20, color: B.dim, letterSpacing: 2 }}>D-{String(i + 1).padStart(2, "0")}</div>
      </div>
      <div>
        <div style={{ fontFamily: display, fontWeight: 700, fontSize: dep.name.length > 11 ? 34 : 42, color: B.ink, letterSpacing: -0.5,
          whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{dep.name}</div>
        {hot && glow > 0 && (
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 6, opacity: glow }}>
            {Array.from({ length: agents }).map((_, k) => (
              <div key={k} style={{ width: 14, height: 14, borderRadius: 7, background: B.amber, opacity: ease(f, [k * 3, k * 3 + 6], [0.3, 1]) }} />
            ))}
            <span style={{ fontFamily: mono, fontSize: 20, color: B.amber, marginLeft: 4 }}>{agents} agent{agents === 1 ? "" : "s"}</span>
          </div>
        )}
      </div>
      {hot && <Ticks color={lit > 0.05 ? B.amber : "transparent"} />}
    </div>
  );
};

const Wires: React.FC<{ d: MapData; draw: number; glow: number }> = ({ d, draw, glow }) => {
  const f = useCurrentFrame();
  const n = d.departments.length;
  const rows = Math.ceil(n / 2);
  return (
    <svg width={1080} height={1920} style={{ position: "absolute", left: 0, top: 0, overflow: "visible" }}>
      {/* the spine the departments hang on */}
      <path d={`M${MCX} ${MCY - (rows - 1) * 135 - 60} V${n % 2 ? tilePos(n - 1, n).y - TH / 2 : MCY + (rows - 1) * 135 + 60}`} stroke={B.line} strokeWidth={2}
        pathLength={1} strokeDasharray="1 1" strokeDashoffset={1 - draw} fill="none" />
      {d.departments.map((_, i) => {
        const p = tilePos(i, n);
        if (p.x === MCX) return null; // the lone bottom tile sits on the spine
        const x1 = p.x < MCX ? p.x + TW / 2 : p.x - TW / 2;
        const hot = i === d.focus;
        return (
          <g key={i}>
            <path d={`M${x1} ${p.y} H${MCX}`} stroke={hot && glow > 0 ? B.amber : B.line} strokeWidth={hot && glow > 0 ? 4 : 2}
              pathLength={1} strokeDasharray="1 1" strokeDashoffset={1 - draw} fill="none" />
            <circle cx={MCX} cy={p.y} r={7} fill={hot && glow > 0 ? B.amber : B.bg} stroke={B.line} strokeWidth={2} opacity={draw} />
            {/* a packet riding each wire */}
            {draw >= 1 && (() => {
              const q = ((f * 0.018 + i * 0.37) % 1);
              const x = MCX + (x1 - MCX) * q;
              return <rect x={x - 6} y={p.y - 6} width={12} height={12} rx={3} fill={hot && glow > 0 ? B.amber : B.dim} opacity={0.85} />;
            })()}
          </g>
        );
      })}
    </svg>
  );
};

const MapLayer: React.FC<{ d: MapData; glow: number; cue: number; stamp: number }> = ({ d, glow, cue, stamp }) => {
  const f = useCurrentFrame();
  const draw = ease(f, [4, 34], [0, 1]);
  const n = d.departments.length;
  const rows = Math.ceil(n / 2);
  const top = MCY - (rows - 1) * 135 - TH / 2;
  const bottom = MCY + (rows - 1) * 135 + TH / 2;
  return (
    <>
      {/* title block */}
      <div style={{ position: "absolute", left: 125, right: 125, top: top - 110, height: 64, border: `2px solid ${B.line}`, borderRadius: 10,
        display: "flex", alignItems: "center", fontFamily: mono, color: B.ink, opacity: ease(f, [0, 12], [0, 1]), overflow: "hidden" }}>
        <div style={{ padding: "0 18px", fontSize: 18, color: B.dim, borderRight: `2px solid ${B.line}`, height: "100%", display: "flex", alignItems: "center", letterSpacing: 2 }}>SHEET 01</div>
        <div style={{ padding: "0 18px", fontSize: 25, fontWeight: 700, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", flex: 1 }}>
          {d.company}{d.kind && <span style={{ color: B.dim, fontWeight: 400 }}> · {d.kind}</span>}
        </div>
      </div>
      <Wires d={d} draw={draw} glow={glow} />
      {d.departments.map((_, i) => (
        <Tile key={i} d={d} i={i} show={enter(f, 30, 6 + i * 4, "snappy")} glow={glow} cue={cue} agents={d.agents.length} />
      ))}
      {d.total && stamp > 0 && (
        <div style={{ position: "absolute", left: 0, right: 0, top: bottom + 50, display: "flex", justifyContent: "center" }}>
          <div style={{ border: `4px solid ${B.amber}`, borderRadius: 16, padding: "16px 34px", color: B.amber, fontFamily: display, fontWeight: 700,
            fontSize: 50, letterSpacing: -0.5, background: "rgba(6,26,51,0.85)", opacity: Math.min(1, stamp * 1.5),
            transform: `rotate(${-3 * stamp}deg) scale(${1.6 - 0.6 * stamp})`, boxShadow: `0 0 40px rgba(255,194,75,${0.3 * stamp})` }}>
            {d.total}
          </div>
        </div>
      )}
    </>
  );
};

// ---------- the dive: agents ----------
const AgentCard: React.FC<{ a: Agent; i: number; n: number; state: "done" | "active" | "next" }> = ({ a, i, n, state }) => {
  const f = useCurrentFrame();
  const hot = state === "active";
  return (
    <div style={{
      position: "absolute", left: -AW / 2, top: -AH / 2, width: AW, height: AH, borderRadius: 28, padding: "26px 30px",
      background: hot ? "rgba(20,64,114,0.95)" : B.tile, border: `${hot ? 3 : 2}px solid ${hot ? B.amber : B.line}`,
      boxShadow: hot ? `0 0 ${40 + 12 * Math.sin(f * 0.15)}px rgba(255,194,75,0.35)` : "0 18px 40px rgba(0,8,20,0.45)",
      opacity: state === "next" ? 0.55 : 1, display: "flex", gap: 26,
    }}>
      <div style={{ width: 118, height: 118, borderRadius: 26, flexShrink: 0, display: "flex", alignItems: "center", justifyContent: "center",
        border: `2px solid ${hot ? B.amber : B.line}`, background: hot ? B.amberSoft : "transparent" }}>
        <Glyph g={agentGlyph(a.name, a.job, i)} size={70} color={hot ? B.amber : B.ink} label={a.name} w={1.6} />
      </div>
      <div style={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column" }}>
        <div style={{ fontFamily: mono, fontSize: 19, letterSpacing: 3, color: hot ? B.amber : B.dim }}>
          AGENT {String(i + 1).padStart(2, "0")}/{String(n).padStart(2, "0")}
        </div>
        <div style={{ fontFamily: display, fontWeight: 700, fontSize: a.name.length > 15 ? 36 : 44, color: B.ink, letterSpacing: -0.6,
          whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", marginTop: 2 }}>{a.name}</div>
        <div style={{ fontFamily: mono, fontSize: 21, lineHeight: 1.3, color: B.dim, marginTop: 4, height: 55, overflow: "hidden" }}>{a.job}</div>
        {a.metric && (
          <div style={{ marginTop: "auto", alignSelf: "flex-start", display: "flex", alignItems: "center", gap: 8, padding: "5px 14px", borderRadius: 999,
            border: `2px solid ${hot ? B.amber : B.line}`, color: hot ? B.amber : B.ink, fontFamily: mono, fontSize: 20, whiteSpace: "nowrap", maxWidth: "100%", overflow: "hidden" }}>
            <span>◷</span>{a.metric}
          </div>
        )}
      </div>
      {state === "done" && (
        <div style={{ position: "absolute", right: -14, top: -14, width: 40, height: 40, borderRadius: 20, background: B.amber, color: B.navyText,
          fontSize: 24, fontWeight: 800, display: "flex", alignItems: "center", justifyContent: "center" }}>✓</div>
      )}
    </div>
  );
};

// The beat's visual, pinned under its agent as a paper print (catalogue visual) or a spec sheet (unknown visual).
const Print: React.FC<{ b: Beat; a: Agent; dur: number }> = ({ b, a, dur }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = enter(f, fps, 4, "smooth");
  const out = ease(f, [dur - 8, dur], [0, 1], theme.ease.in);
  const W = 1080 * VIS_SCALE, H = 900 * VIS_SCALE;
  const V: React.FC<any> | undefined = b.visual ? VISUALS[b.visual.type] : undefined;
  const style: React.CSSProperties = {
    position: "absolute", left: -W / 2, top: AH / 2 + 70, width: W, height: H,
    opacity: Math.min(1, p * 1.5) * (1 - out), transform: `translateY(${(1 - p) * 50 - out * 20}px) rotate(${(1 - p) * 2 - 0.6}deg)`,
  };
  return (
    <div style={style}>
      {/* connector from the agent to its print */}
      <div style={{ position: "absolute", left: W / 2 - 1, top: -70, width: 2, height: 70, background: B.amber, transformOrigin: "top", transform: `scaleY(${p})` }} />
      {V ? (
        <div style={{ width: W, height: H, borderRadius: 18, overflow: "hidden", position: "relative", background: B.paper,
          boxShadow: "0 30px 70px rgba(0,8,20,0.55)" }}>
          <div style={{ position: "absolute", left: 0, top: 0, width: 1080, height: 900, transform: `scale(${VIS_SCALE})`, transformOrigin: "0 0" }}>
            <div style={{ position: "absolute", left: 0, top: -theme.layout.visualTop, width: 1080, height: 1920 }}>
              <V v={b.visual} dur={dur} />
            </div>
          </div>
        </div>
      ) : (
        <div style={{ width: W, height: H, borderRadius: 18, border: `2px dashed ${B.line}`, display: "flex", flexDirection: "column",
          alignItems: "center", justifyContent: "center", gap: 18, padding: 40, textAlign: "center" }}>
          <div style={{ fontFamily: mono, fontSize: 22, letterSpacing: 4, color: B.dim }}>SPEC · {a.name.toUpperCase()}</div>
          <div style={{ fontFamily: display, fontWeight: 700, fontSize: 64, color: B.amber, lineHeight: 1.05 }}>{a.metric || b.counter}</div>
          <div style={{ fontFamily: mono, fontSize: 26, color: B.ink, lineHeight: 1.35 }}>{a.job}</div>
        </div>
      )}
      {/* tape */}
      {V && <div style={{ position: "absolute", left: W / 2 - 60, top: -14, width: 120, height: 30, background: "rgba(255,194,75,0.55)", transform: "rotate(-3deg)" }} />}
    </div>
  );
};

const AgentWire: React.FC<{ i: number; state: "done" | "active" | "next"; draw: number }> = ({ i, state, draw }) => {
  const f = useCurrentFrame();
  const x1 = (i - 1) * STEP + AW / 2, x2 = i * STEP - AW / 2;
  const q = (f * 0.03) % 1;
  return (
    <svg style={{ position: "absolute", left: x1, top: -20, overflow: "visible" }} width={x2 - x1} height={40}>
      <line x1={0} y1={20} x2={x2 - x1} y2={20} stroke={B.line} strokeWidth={3} strokeDasharray="8 8" />
      {state !== "next" && <line x1={0} y1={20} x2={(x2 - x1) * (state === "done" ? 1 : draw)} y2={20} stroke={B.amber} strokeWidth={4} />}
      <path d={`M${x2 - x1 - 14} 10 L${x2 - x1} 20 L${x2 - x1 - 14} 30`} stroke={state === "next" ? B.line : B.amber} strokeWidth={3} fill="none" />
      {state === "active" && draw >= 1 && <rect x={(x2 - x1 - 24) * q} y={12} width={16} height={16} rx={3} fill={B.amber} />}
    </svg>
  );
};

// ---------- composition ----------
export const CompanyMap: React.FC<ReelProps> = (props) => {
  applyTheme("light"); // catalogue visuals print on paper
  const { fps, durationInFrames: F } = useVideoConfig();
  const f = useCurrentFrame();
  const t = f / fps;
  const d = mapData(props);
  const beats: Beat[] = props.beats || [];
  const N = beats.length;
  const A = d.agents.length;
  const at = (i: number) => Math.round((beats[i]?.start ?? 0) * fps);
  const active = Math.max(0, beats.findIndex((b, i) => t >= b.start && (i === N - 1 || t < beats[i + 1].start)));

  // when the camera dives in and comes back out
  const diveAt = N >= 2 ? at(1) - 10 : Math.round(F * 0.25);
  const outAt = N >= 3 ? at(N - 1) - 10 : Math.round(F * 0.78);
  const z = ease(f, [diveAt, diveAt + DIVE], [0, 1], theme.ease.inOut) - ease(f, [outAt, outAt + DIVE], [0, 1], theme.ease.inOut);
  const inside = z > 0.001;

  // which agent the camera sits on: beat i -> agent (i-1) mod A; with < 3 beats, step through them in time
  const agentAt = (frame: number) => {
    if (N >= 3) {
      const b = Math.max(0, beats.findIndex((x, i) => frame / fps >= x.start && (i === N - 1 || frame / fps < beats[i + 1].start)));
      return Math.max(0, Math.min(N - 2, b) - 1) % A;
    }
    const span = Math.max(1, outAt - diveAt);
    return Math.max(0, Math.min(A - 1, Math.floor(((frame - diveAt) / span) * A)));
  };
  const stops: number[] = N >= 3 ? beats.slice(2, N - 1).map((_, k) => at(k + 2) - 8) : Array.from({ length: A - 1 }, (_, k) => diveAt + Math.round(((k + 1) * (outAt - diveAt)) / A) - 8);
  let camX = 0;
  {
    let from = agentAt(diveAt + DIVE);
    camX = from * STEP;
    for (const s of stops) {
      if (f < s) break;
      const to = agentAt(s + 12);
      const g = ease(f, [s, s + 22], [0, 1], theme.ease.inOut);
      camX = (from + (to - from) * g) * STEP;
      from = to;
    }
  }
  const cur = agentAt(f);
  const wireDraw = (k: number) => {
    const s = stops.find((x) => agentAt(x + 12) === k && f >= x);
    return s === undefined ? 1 : ease(f, [s, s + 22], [0, 1], theme.ease.inOut);
  };

  // map camera (zoom into the focus tile)
  const fc = tilePos(d.focus, d.departments.length);
  const s = Math.pow(SMAX, z);
  const cx = MCX + (fc.x - MCX) * z, cy = MCY + (fc.y - MCY) * z;
  const mapOpacity = 1 - ease(z, [0.5, 0.85], [0, 1]);
  const agentOpacity = ease(z, [0.45, 0.85], [0, 1]);
  const sa = Math.pow(SMAX, z - 1);
  const ox = (fc.x - cx) * s, oy = (fc.y - cy) * s;
  const finale = f >= outAt;
  const glow = finale ? ease(f, [outAt + DIVE - 6, outAt + DIVE + 8], [0, 1]) : 0;
  const stampAt = outAt + DIVE + 6;
  const stamp = finale ? enter(f, fps, stampAt, "bouncy") : 0;
  const cue = !finale && f < diveAt + 4 ? ease(f, [diveAt - 26, diveAt - 10], [0, 1]) : 0;

  return (
    <AbsoluteFill style={{ backgroundColor: B.bgDeep }}>
      <style>{fontCss}</style>
      <Blueprint dx={inside ? -camX * 0.3 * agentOpacity : 0} dy={0} s={1 + (s - 1) * 0.15} />

      {/* map */}
      {mapOpacity > 0.01 && (
        <div style={{ position: "absolute", left: 0, top: 0, width: 1080, height: 1920, transformOrigin: "0 0", opacity: mapOpacity,
          filter: z > 0.3 ? `blur(${ease(z, [0.3, 0.85], [0, 6])}px)` : undefined,
          transform: `translate(${MCX}px, ${MCY}px) scale(${s}) translate(${-cx}px, ${-cy}px)` }}>
          <MapLayer d={d} glow={glow} cue={cue} stamp={stamp} />
        </div>
      )}

      {/* inside the focus department */}
      {agentOpacity > 0.01 && (
        <div style={{ position: "absolute", left: 0, top: 0, width: 1080, height: 1920, transformOrigin: "0 0", opacity: agentOpacity,
          transform: `translate(${MCX + ox}px, ${MCY + oy}px) scale(${sa}) translate(${-MCX}px, ${-MCY}px)` }}>
          <div style={{ position: "absolute", top: 505, left: 0, right: 0, display: "flex", justifyContent: "center" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 14, padding: "10px 24px", borderRadius: 999, border: `2px solid ${B.line}`,
              fontFamily: mono, fontSize: 22, color: B.dim, letterSpacing: 2, background: "rgba(6,26,51,0.7)" }}>
              <span>MAP</span><span>›</span>
              <Glyph g={deptGlyph(d.departments[d.focus]?.icon || "", d.departments[d.focus]?.name || "")} size={26} color={B.amber} label={d.departments[d.focus]?.name} />
              <span style={{ color: B.amber, fontWeight: 700 }}>{(d.departments[d.focus]?.name || "").toUpperCase()}</span>
            </div>
          </div>
          <div style={{ position: "absolute", left: MCX - camX, top: AY }}>
            {d.agents.map((_, i) => i > 0 && (
              <AgentWire key={`w${i}`} i={i} state={i < cur ? "done" : i === cur ? "active" : "next"} draw={wireDraw(i)} />
            ))}
            {d.agents.map((a, i) => (
              <div key={i} style={{ position: "absolute", left: i * STEP, top: 0 }}>
                <AgentCard a={a} i={i} n={A} state={i < cur ? "done" : i === cur ? "active" : "next"} />
              </div>
            ))}
            {N >= 3 && beats.map((b, i) => {
              if (i === 0 || i === N - 1) return null;
              const from = at(i), to = at(i + 1);
              const k = (i - 1) % A;
              return (
                <Sequence key={`p${i}`} from={Math.max(0, from - 6)} durationInFrames={Math.max(1, to - from + 6)} layout="none">
                  <div style={{ position: "absolute", left: k * STEP, top: 0 }}>
                    <Print b={b} a={d.agents[k]} dur={Math.max(1, to - from + 6)} />
                  </div>
                </Sequence>
              );
            })}
            {N < 3 && (
              <div style={{ position: "absolute", left: cur * STEP, top: 0 }}>
                <Print b={{ ...(beats[N - 1] || ({} as Beat)), visual: { type: "_spec" } }} a={d.agents[cur]} dur={99999} />
              </div>
            )}
          </div>
        </div>
      )}

      {/* chrome */}
      <AbsoluteFill style={{ background: `linear-gradient(${B.bgDeep} 0%, rgba(6,26,51,0.92) 20%, transparent 26%)`, pointerEvents: "none" }} />
      <div style={{ position: "absolute", top: 160, left: 0, right: 0, textAlign: "center", fontFamily: mono, fontSize: 24, letterSpacing: 6, color: B.dim }}>
        <span style={{ color: B.amber }}>◆</span> {(props.eyebrow || "Company Map").toUpperCase()}
      </div>
      <Kinetic words={props.words} />
      <div style={{ position: "absolute", top: 1740, left: 0, right: 0, textAlign: "center", fontFamily: mono, fontSize: 26, color: B.dim }}>{props.handle}</div>
      <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: 22,
        backgroundImage: `linear-gradient(90deg, ${B.line} 2px, transparent 2px)`, backgroundSize: "54px 10px", backgroundRepeat: "repeat-x", backgroundPosition: "0 12px", opacity: 0.5 }} />
      <div style={{ position: "absolute", left: 0, bottom: 0, height: 7, width: `${(f / F) * 100}%`, background: B.amber }} />

      {props.audio && <Audio src={staticFile(props.audio)} />}
      {props.sfx && beats.map((_, i) => i > 0 && (
        <Sequence key={`w${i}`} from={Math.max(0, at(i) - 8)} durationInFrames={24} layout="none">
          <Audio src={staticFile("sfx/whoosh.wav")} volume={i === 1 || i === N - 1 ? 0.55 : 0.35} />
        </Sequence>
      ))}
      {props.sfx && N < 3 && [diveAt, outAt].filter((_, i) => N < 2 || i === 1).map((s0, i) => (
        <Sequence key={`d${i}`} from={Math.max(0, s0)} durationInFrames={24} layout="none">
          <Audio src={staticFile("sfx/whoosh.wav")} volume={0.5} />
        </Sequence>
      ))}
      {props.sfx && (props.words || []).filter((w) => w.accent).map((w, i) => (
        <Sequence key={`s${i}`} from={Math.max(0, Math.round(w.s * fps))} durationInFrames={20} layout="none">
          <Audio src={staticFile("sfx/pop.wav")} volume={0.26} />
        </Sequence>
      ))}
      {props.sfx && d.total && stampAt < F && (
        <Sequence from={stampAt} durationInFrames={20} layout="none">
          <Audio src={staticFile("sfx/pop.wav")} volume={0.4} />
        </Sequence>
      )}
    </AbsoluteFill>
  );
};
