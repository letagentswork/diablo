// "Showcase" reel style (We Built This): our sample site scrolls inside a drawn monitor + browser window while the
// camera slowly pushes in; spoken words blur in above as kinetic captions; each beat scrolls the site to its section
// (beat i -> section i) and a callout pill points at what was built. Site = props.site (self-contained HTML in
// public/, see diablo/production/showcase.py), else a built-in mock site drawn in JSX. Never crashes on missing data.
// extra.build = true: the site is put together on screen, each section a grey outline until its beat fills it in.
import { useCallback, useRef, useState } from "react";
import { AbsoluteFill, Audio, IFrame, Sequence, continueRender, delayRender, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { fontCss } from "./components/Fonts";
import { ease, enter } from "./anim";
import { theme } from "./theme";
import { Captions } from "./showcase/Captions";
import { DEFAULT_BIZ, MockSite, SECTION_H, type Biz } from "./showcase/MockSite";
import type { Beat, ReelProps } from "./types";

const HOT = "#FF5A4E";
// Monitor geometry (output px)
const MON_TOP = 520;
const MON_W = 980;
const BEZEL = 14;
const BAR = 66;
const VIEW_W = MON_W - BEZEL * 2;
const VIEW_H = 880;
const SITE_W = 1280;
const K = VIEW_W / SITE_W; // site px -> output px
const VIEW_SITE_H = VIEW_H / K; // how much of the site is visible
const SITE_H = 5200; // fixed iframe height, no measuring
const MON_H = BEZEL * 2 + BAR + VIEW_H;

const str = (x: any, d = "") => (typeof x === "string" && x.trim() ? x : d);

const bizOf = (extra: Record<string, any> | undefined): Biz & { domain: string; built_in: string; cost: string } => {
  const e = extra || {};
  const c = e.colors || {};
  const sections = Array.isArray(e.sections) && e.sections.length ? e.sections.map(String).slice(0, 6) : DEFAULT_BIZ.sections;
  const name = str(e.name, DEFAULT_BIZ.name);
  return {
    name, kind: str(e.kind, DEFAULT_BIZ.kind), city: str(e.city, DEFAULT_BIZ.city), tagline: str(e.tagline, DEFAULT_BIZ.tagline),
    sections, items: Array.isArray(e.items) && e.items.length ? e.items.map(String).slice(0, 4) : DEFAULT_BIZ.items,
    colors: { bg: str(c.bg, DEFAULT_BIZ.colors.bg), ink: str(c.ink, DEFAULT_BIZ.colors.ink), accent: str(c.accent, DEFAULT_BIZ.colors.accent) },
    domain: str(e.domain, name.toLowerCase().replace(/&/g, "and").replace(/[^a-z0-9]/g, "") + ".offdefault.site"),
    built_in: str(e.built_in, "1 day"), cost: str(e.cost, ""),
  };
};

// The site inside the browser viewport. Waits for the iframe's web fonts so no frame shows the fallback face.
const SiteLayer: React.FC<{ site?: string; biz: Biz; scroll: number; filled?: number[] }> = ({ site, biz, scroll, filled }) => {
  const ref = useRef<HTMLIFrameElement>(null);
  const [handle] = useState(() => (site ? delayRender("Showcase site fonts") : null));
  const done = useRef(false);
  const finish = useCallback(() => {
    if (handle !== null && !done.current) { done.current = true; continueRender(handle); }
  }, [handle]);
  const onLoad = useCallback(() => {
    try {
      const fonts = ref.current?.contentDocument?.fonts;
      if (!fonts) return finish();
      Promise.race([fonts.ready, new Promise((r) => setTimeout(r, 4000))]).then(finish, finish);
    } catch {
      finish();
    }
  }, [finish]);
  return (
    <div style={{ position: "absolute", left: 0, top: 0, width: SITE_W, height: SITE_H, transform: `scale(${K}) translateY(${-scroll}px)`,
      transformOrigin: "0 0" }}>
      {site
        ? <IFrame ref={ref} src={staticFile(site)} onLoad={onLoad} onError={finish} scrolling="no"
            style={{ width: SITE_W, height: SITE_H, border: 0, display: "block", background: biz.colors.bg }} />
        : <MockSite b={biz} />}
      {filled?.map((done, i) => <Outline key={i} i={i} done={done} accent={biz.colors.accent} />)}
    </div>
  );
};

// Build mode: the outline that covers section `i` until it is filled in from the top (done 0 -> 1). Site px.
const Outline: React.FC<{ i: number; done: number; accent: string }> = ({ i, done, accent }) => {
  if (done >= 1) return null;
  const block = (left: number, top: number, width: number, height: number, round = 14) => (
    <div style={{ position: "absolute", left, top, width, height, borderRadius: round, background: "#DADAE0", border: "3px dashed #B4B4BF",
      boxSizing: "border-box" }} />
  );
  return (
    <div style={{ position: "absolute", left: 0, top: i * SECTION_H, width: SITE_W, height: SECTION_H }}>
      <div style={{ position: "absolute", inset: 0, background: "#F1F1F4", borderBottom: "3px dashed #C6C6CF", boxSizing: "border-box",
        clipPath: `inset(${done * 100}% 0 0 0)` }}>
        {i === 0 ? <>{block(110, 80, 220, 34)}{block(900, 80, 270, 34)}{block(110, 300, 620, 90)}{block(110, 420, 480, 90)}
          {block(110, 560, 420, 34)}{block(110, 650, 240, 74, 37)}{block(780, 240, 390, 560, 40)}</>
          : <>{block(110, 110, 460, 70)}{i % 2
            ? <>{block(110, 260, 330, 520, 28)}{block(475, 260, 330, 520, 28)}{block(840, 260, 330, 520, 28)}</>
            : <>{block(110, 260, 600, 90)}{block(110, 380, 600, 90)}{block(110, 500, 600, 90)}{block(110, 640, 260, 74, 37)}{block(780, 260, 390, 454, 28)}</>}</>}
      </div>
      {done > 0 && <div style={{ position: "absolute", left: 0, top: done * SECTION_H - 4, width: SITE_W, height: 8, background: accent,
        boxShadow: `0 0 40px ${accent}` }} />}
    </div>
  );
};

const Dot: React.FC<{ c: string }> = ({ c }) => <div style={{ width: 16, height: 16, borderRadius: 8, background: c }} />;

// Drawn mouse cursor (our own arrow).
const Cursor: React.FC<{ x: number; y: number; press: number }> = ({ x, y, press }) => (
  <svg width={46} height={54} viewBox="0 0 23 27" style={{ position: "absolute", left: x, top: y, transform: `scale(${1 - press * 0.15})`,
    transformOrigin: "0 0", filter: "drop-shadow(0 4px 8px rgba(0,0,0,0.35))" }}>
    <path d="M2 2 L2 22 L7.5 17 L11 25 L14.5 23.5 L11 15.8 L18.5 15.8 Z" fill="#111" stroke="#fff" strokeWidth={1.6} strokeLinejoin="round" />
  </svg>
);

// Where each beat's callout sits (output px, monitor-relative) and the viewport point it points at.
const SPOTS = [
  { side: "right" as const, y: 210, ax: 600, ay: 330 },
  { side: "left" as const, y: 470, ax: 480, ay: 320 },
  { side: "right" as const, y: 600, ax: 500, ay: 420 },
  { side: "left" as const, y: 180, ax: 470, ay: 420 },
];

const Callout: React.FC<{ text: string; i: number; dur: number; accent: string; hot?: boolean }> = ({ text, i, dur, accent, hot }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = SPOTS[i % SPOTS.length];
  const p = enter(f, fps, 14, "bouncy");
  const line = ease(f, [8, 22], [0, 1]);
  const out = ease(f, [dur - 8, dur], [0, 1], theme.ease.in);
  const left = s.side === "left";
  const pillX = left ? -30 : MON_W - 380;  // overlaps the monitor's edge
  const pillY = BEZEL + BAR + s.y;
  const ax = BEZEL + s.ax;
  const ay = BEZEL + BAR + s.ay;
  const fromX = left ? pillX + 60 : pillX + 320;  // from under the pill (it covers the line start), whatever its width
  const fromY = pillY + 40;
  const lx = fromX + (ax - fromX) * line;
  const ly = fromY + (ay - fromY) * line;
  return (
    <div style={{ position: "absolute", inset: 0, opacity: 1 - out }}>
      <svg width={MON_W} height={MON_H} style={{ position: "absolute", left: 0, top: 0, overflow: "visible" }}>
        <line x1={fromX} y1={fromY} x2={lx} y2={ly} stroke="#fff" strokeWidth={9} strokeLinecap="round" opacity={0.9} />
        <line x1={fromX} y1={fromY} x2={lx} y2={ly} stroke={hot ? HOT : accent} strokeWidth={4} strokeLinecap="round" />
        <circle cx={ax} cy={ay} r={14 * line} fill={hot ? HOT : accent} stroke="#fff" strokeWidth={4} />
        <circle cx={ax} cy={ay} r={14 + 26 * ((f % 40) / 40)} fill="none" stroke="#fff" strokeWidth={3} opacity={line * (1 - (f % 40) / 40)} />
      </svg>
      <div style={{ position: "absolute", left: pillX, top: pillY, width: 380, display: "flex", justifyContent: left ? "flex-start" : "flex-end",
        transform: `scale(${p})`, transformOrigin: left ? "0 50%" : "100% 50%" }}>
        <div style={{ background: hot ? HOT : "#FFFFFF", color: hot ? "#fff" : "#111114", borderRadius: 40, padding: "18px 30px",
          fontFamily: theme.fonts.display, fontWeight: 700, fontSize: 38, letterSpacing: -0.5, whiteSpace: "nowrap", maxWidth: 380,
          overflow: "hidden", textOverflow: "ellipsis", boxShadow: "0 18px 40px rgba(0,0,0,0.45)", display: "flex", alignItems: "center", gap: 14 }}>
          <span style={{ width: 14, height: 14, borderRadius: 7, background: hot ? "#fff" : accent, flexShrink: 0 }} />
          {text}
        </div>
      </div>
    </div>
  );
};

const calloutText = (b: Beat, i: number, n: number, biz: ReturnType<typeof bizOf>, keyword: string) => {
  if (b.visual?.type === "cta") return `Comment "${keyword}"`;
  const label = str(b.label);
  if (label && label.toLowerCase() !== str(b.section).toLowerCase()) return label.slice(0, 22);
  const fallback = [biz.sections[Math.min(n, biz.sections.length - 1)], `Built in ${biz.built_in}`, biz.cost || "Mobile-ready"];
  return (label || fallback[i % fallback.length] || "Built by us").slice(0, 22);
};

export const Showcase: React.FC<ReelProps> = (props) => {
  const { fps, durationInFrames } = useVideoConfig();
  const f = useCurrentFrame();
  const t = f / fps;
  const beats = props.beats && props.beats.length ? props.beats
    : [{ start: 0, end: props.duration || 4, section: "site", counter: "", first: 0, last: -1, visual: { type: "orbit" } }];
  const words = props.words || [];
  const biz = bizOf(props.extra);
  const accent = biz.colors.accent;
  const nSec = biz.sections.length;
  const at = (i: number) => Math.round(beats[i].start * fps);
  const active = Math.max(0, beats.findIndex((b, i) => t >= b.start && (i === beats.length - 1 || t < beats[i + 1].start)));

  // Which section each beat shows: the section its words or label name, else spread evenly over the story (a script
  // usually has more scenes than the site has sections), the closing CTA on the last section. Never scrolls back.
  const secOf: number[] = [];
  beats.forEach((b, i) => {
    const said = [str(b.label), str(b.section), ...words.slice(Math.max(0, b.first), b.last + 1).map((w) => w.w)].join(" ").toLowerCase();
    const named = biz.sections.findIndex((name) => {
      const key = name.toLowerCase().split(/[^a-z0-9]+/).find((x) => x.length >= 4);
      return !!key && said.includes(key);
    });
    const spread = beats.length > 1 ? Math.round((i * (nSec - 1)) / Math.max(1, beats.length - 1)) : 0;
    const want = b.visual?.type === "cta" ? nSec - 1 : named >= 0 ? named : spread;
    secOf.push(Math.max(i ? secOf[i - 1] : 0, Math.min(nSec - 1, want)));
  });
  const maxScroll = Math.max(0, Math.min(nSec * SECTION_H, SITE_H) - VIEW_SITE_H);
  const target = (i: number) => Math.min(maxScroll, secOf[i] * SECTION_H);
  let scroll = target(0);
  for (let i = 1; i < beats.length; i++) scroll += (target(i) - target(i - 1)) * ease(f, [at(i) - 8, at(i) + 22], [0, 1], theme.ease.inOut);
  // Small "reading" drift inside a beat, gone again by the next glide.
  const bStart = at(active);
  const bEnd = active < beats.length - 1 ? at(active + 1) : durationInFrames;
  scroll += Math.min(maxScroll - scroll, 60) * ease(f, [bStart + 22, bEnd - 8], [0, 1], theme.ease.inOut) * (1 - ease(f, [bEnd - 8, bEnd + 22], [0, 1]));
  scroll = Math.max(0, Math.min(maxScroll, scroll));

  // Build mode: a section fills in when the story first reaches it (one that is never reached: with the last beat).
  const filled = props.extra?.build ? biz.sections.map((_, s) => {
    const hit = secOf.findIndex((x) => x >= s);
    const from = at(hit < 0 ? beats.length - 1 : hit) + 10;
    return ease(f, [from, from + 34], [0, 1], theme.ease.inOut);
  }) : undefined;

  // Camera: slow push-in + gentle pan, a small punch on every beat.
  const prog = f / Math.max(1, durationInFrames);
  const punch = beats.reduce((s, _, i) => s + (i > 0 ? 0.012 * Math.max(0, 1 - Math.abs(f - at(i)) / 14) : 0), 0);
  const intro = enter(f, fps, 0, "smooth");
  const zoom = (0.94 + 0.06 * intro) * (1 + 0.045 * prog + punch);
  const panX = Math.sin(f / 70) * 10;
  const panY = (1 - intro) * 80 - prog * 20;

  // Cursor eases toward the active callout's anchor.
  const spot = SPOTS[active % SPOTS.length];
  const prev = SPOTS[Math.max(0, active - 1) % SPOTS.length];
  const mv = active === 0 ? 1 : ease(f, [bStart, bStart + 24], [0, 1], theme.ease.inOut);
  const cx = BEZEL + prev.ax + (spot.ax - prev.ax) * mv + 8;
  const cy = BEZEL + BAR + prev.ay + (spot.ay - prev.ay) * mv + 10;
  const press = Math.max(0, 1 - Math.abs(f - (bStart + 30)) / 5);

  const eyebrow = str(props.eyebrow, "We Built This").toUpperCase();
  return (
    <AbsoluteFill style={{ background: "#0B0B0E" }}>
      <style>{fontCss}</style>
      <AbsoluteFill style={{ background: `radial-gradient(ellipse 70% 45% at 50% 56%, ${accent}40 0%, transparent 70%),
        radial-gradient(ellipse at 50% 40%, #1A1B21 0%, #0B0B0E 60%, #050506 100%)` }} />
      <div style={{ position: "absolute", top: 150, left: 0, right: 0, textAlign: "center", fontFamily: theme.fonts.mono, fontSize: 26,
        letterSpacing: 6, color: "#9A9AA6" }}><span style={{ color: HOT }}>●</span> {eyebrow}</div>
      <Captions words={words} accent={accent} top={205} />

      {/* monitor + callouts move together with the camera */}
      <div style={{ position: "absolute", left: (1080 - MON_W) / 2, top: MON_TOP, width: MON_W, height: MON_H,
        transform: `translate(${panX}px, ${panY}px) scale(${zoom})`, transformOrigin: "50% 45%", opacity: Math.min(1, intro * 1.4) }}>
        {/* stand */}
        <div style={{ position: "absolute", left: MON_W / 2 - 70, top: MON_H - 4, width: 140, height: 74,
          background: "linear-gradient(180deg, #2A2B31, #1A1B20)" }} />
        <div style={{ position: "absolute", left: MON_W / 2 - 190, top: MON_H + 66, width: 380, height: 18, borderRadius: 9,
          background: "linear-gradient(180deg, #34353C, #1C1D22)", boxShadow: "0 18px 40px rgba(0,0,0,0.6)" }} />
        {/* bezel */}
        <div style={{ position: "absolute", inset: 0, borderRadius: 30, background: "#17181D", border: "2px solid #2C2D34",
          boxShadow: "0 50px 120px rgba(0,0,0,0.7)", overflow: "hidden" }}>
          {/* browser chrome */}
          <div style={{ position: "absolute", left: BEZEL, top: BEZEL, width: VIEW_W, height: BAR, background: "#F1F1F3",
            borderRadius: "18px 18px 0 0", display: "flex", alignItems: "center", padding: "0 24px", gap: 12, boxSizing: "border-box" }}>
            <Dot c="#FF5F57" /><Dot c="#FEBC2E" /><Dot c="#28C840" />
            <div style={{ marginLeft: 26, flex: 1, height: 40, borderRadius: 20, background: "#FFFFFF", border: "1.5px solid #E1E1E6",
              display: "flex", alignItems: "center", justifyContent: "center", gap: 10, fontFamily: theme.fonts.display, fontSize: 24, color: "#55555E" }}>
              <svg width={16} height={18} viewBox="0 0 16 18"><rect x={2} y={8} width={12} height={9} rx={2} fill="#8A8A94" />
                <path d="M5 8V5.5a3 3 0 0 1 6 0V8" stroke="#8A8A94" strokeWidth={2} fill="none" /></svg>
              {biz.domain}
            </div>
            <div style={{ width: 56 }} />
          </div>
          {/* viewport */}
          <div style={{ position: "absolute", left: BEZEL, top: BEZEL + BAR, width: VIEW_W, height: VIEW_H, overflow: "hidden",
            background: biz.colors.bg, borderRadius: "0 0 18px 18px" }}>
            <SiteLayer site={props.site} biz={biz} scroll={scroll} filled={filled} />
            {/* scrollbar */}
            <div style={{ position: "absolute", right: 6, top: 8 + (VIEW_H - 136) * (maxScroll ? scroll / maxScroll : 0), width: 8, height: 120,
              borderRadius: 4, background: "rgba(0,0,0,0.28)" }} />
          </div>
        </div>
        <Cursor x={cx} y={cy} press={press} />
        {beats.map((b, i) => {
          const from = at(i);
          const to = i === beats.length - 1 ? durationInFrames : at(i + 1);
          const dur = Math.max(1, to - from);
          return (
            <Sequence key={i} from={from} durationInFrames={dur} layout="none">
              <Callout text={calloutText(b, i, secOf[i], biz, props.keyword)} i={i} dur={dur} accent={accent} hot={b.visual?.type === "cta"} />
            </Sequence>
          );
        })}
      </div>

      <div style={{ position: "absolute", top: 1730, left: 0, right: 0, textAlign: "center", fontFamily: theme.fonts.display, fontSize: 30,
        color: "#7A7A86" }}>{props.handle}</div>
      <div style={{ position: "absolute", left: 0, bottom: 0, height: 6, width: `${(f / durationInFrames) * 100}%`, background: accent }} />

      {props.audio && <Audio src={staticFile(props.audio)} />}
      {props.sfx && beats.map((_, i) => i > 0 && (
        <Sequence key={`w${i}`} from={Math.max(0, at(i) - 6)} durationInFrames={24} layout="none">
          <Audio src={staticFile("sfx/whoosh.wav")} volume={0.4} />
        </Sequence>
      ))}
      {props.sfx && words.filter((w) => w.accent).map((w, i) => (
        <Sequence key={`s${i}`} from={Math.max(0, Math.round(w.s * fps))} durationInFrames={20} layout="none">
          <Audio src={staticFile("sfx/pop.wav")} volume={0.28} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
