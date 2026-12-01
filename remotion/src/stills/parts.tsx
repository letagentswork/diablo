import { useEffect, useState } from "react";
import { continueRender, delayRender, staticFile } from "remotion";
import { theme } from "../theme";
import { Card } from "../components/Characters";
import type { Mini } from "./types";

const C = theme.colors;
export const mono = theme.fonts.mono;
export const display = theme.fonts.display;
export const serif = theme.fonts.serif;

// Stills are captured on one frame, so fonts must be loaded before it is taken.
const FONTS: [string, string, FontFaceDescriptors][] = [
  ["Space Grotesk", "fonts/SpaceGrotesk.ttf", { weight: "300 700" }],
  ["Instrument Serif", "fonts/InstrumentSerif-Italic.ttf", { style: "italic" }],
  ["JetBrains Mono", "fonts/JetBrainsMono.ttf", { weight: "100 800" }],
];
let loading: Promise<unknown> | null = null;
export const useFonts = () => {
  const [handle] = useState(() => delayRender("stills fonts"));
  useEffect(() => {
    loading = loading || Promise.all(FONTS.map(async ([fam, file, d]) => {
      const face = new FontFace(fam, `url(${staticFile(file)})`, d);
      document.fonts.add(await face.load());
    }));
    loading.then(() => continueRender(handle), () => continueRender(handle));
  }, [handle]);
};

// Dark cards on the dark theme need a light outline or they melt into the background.
export const darkEdge = (): React.CSSProperties =>
  theme.variant === "dark" ? { border: `${theme.stroke}px solid #3A3F44` } : {};

const norm = (w: string) => w.toLowerCase().replace(/[^a-z0-9$%]/g, "");

// Headline with up to two accent words in pink italic serif. Size shrinks with length.
export const Rich: React.FC<{ text: string; accent?: string[]; size: number; color?: string; align?: "left" | "center" }> = ({
  text, accent = [], size, color = C.text, align = "left",
}) => {
  const acc = new Set(accent.slice(0, 2).flatMap((a) => String(a).split(/\s+/)).map(norm).filter(Boolean));
  return (
    <div style={{ display: "flex", flexWrap: "wrap", columnGap: size * 0.24, rowGap: 0, alignItems: "baseline",
      justifyContent: align === "center" ? "center" : "flex-start" }}>
      {text.split(/\s+/).filter(Boolean).map((w, i) => {
        const a = acc.has(norm(w));
        return (
          <span key={i} style={{ fontFamily: a ? serif : display, fontStyle: a ? "italic" : "normal", fontWeight: a ? 400 : 700,
            fontSize: a ? size * 1.18 : size, lineHeight: 1.06, letterSpacing: a ? 0 : -size * 0.025, color: a ? C.hero : color }}>
            {w}
          </span>
        );
      })}
    </div>
  );
};

// Pick a headline size so long hooks still fit: chars per line ~ width / (0.55 * size).
export const fit = (text: string, max: number, min: number, width: number, lines: number) => {
  for (let s = max; s > min; s -= 4) {
    const perLine = Math.floor(width / (s * 0.56));
    const words = text.split(/\s+/);
    let n = 1, cur = 0;
    for (const w of words) {
      if (cur && cur + 1 + w.length > perLine) { n += 1; cur = w.length; } else cur += (cur ? 1 : 0) + w.length;
    }
    if (n <= lines) return s;
  }
  return min;
};

// Top labels: brand section on the left, page counter on the right.
export const TopBar: React.FC<{ left: string; right?: string; top: number; pad: number }> = ({ left, right, top, pad }) => (
  <div style={{ position: "absolute", left: pad, right: pad, top, display: "flex", justifyContent: "space-between",
    fontFamily: mono, fontSize: 27, letterSpacing: 1, color: C.dim }}>
    <span>// {left.toLowerCase()}</span>
    {right && <span style={{ color: C.text, fontWeight: 700 }}>{right}</span>}
  </div>
);

export const Pill: React.FC<{ children: React.ReactNode; fill?: string; color?: string; size?: number }> = ({
  children, fill = C.hero, color = "#FFFFFF", size = 32,
}) => (
  <div style={{ display: "inline-flex", alignItems: "center", gap: 14, background: fill, color, fontFamily: display, fontWeight: 700,
    fontSize: size, padding: `${size * 0.42}px ${size * 0.95}px`, borderRadius: 999, border: `${theme.stroke}px solid ${C.ink}`,
    boxShadow: theme.shadow }}>
    {children}
  </div>
);

const Tick: React.FC<{ on?: boolean }> = ({ on = true }) => (
  <svg width="48" height="48" viewBox="0 0 48 48" style={{ flex: "none" }}>
    <circle cx="24" cy="24" r="20" fill={on ? C.mint : "#FFFFFF"} stroke={C.ink} strokeWidth={4.5} />
    {on && <path d="M14 25 L21 32 L34 17" fill="none" stroke={C.ink} strokeWidth={5} strokeLinecap="round" strokeLinejoin="round" />}
  </svg>
);

// Small static visuals for point slides (no animation: these are stills).
export const MiniVisual: React.FC<{ v?: Mini; width: number; scale?: number }> = ({ v, width, scale = 1 }) => {
  if (!v || v.type === "none") return null;
  if (scale !== 1) {
    return <div style={{ zoom: scale }}><MiniVisual v={v} width={width / scale} /></div>;
  }
  if (v.type === "checklist") {
    return (
      <Card style={{ width, padding: "26px 36px 30px" }}>
        {v.title && <div style={{ fontFamily: mono, fontSize: 24, color: C.hero, marginBottom: 8 }}>// {v.title.toLowerCase()}</div>}
        {(v.items || []).slice(0, 4).map((it, i) => (
          <div key={i} style={{ display: "flex", alignItems: "center", gap: 22, padding: "13px 0", borderTop: i ? `3px dashed ${C.cardAlt}` : undefined }}>
            <Tick />
            <div style={{ fontFamily: display, fontSize: 36, fontWeight: 600, color: C.ink, lineHeight: 1.15 }}>{it}</div>
          </div>
        ))}
      </Card>
    );
  }
  if (v.type === "terminal") {
    return (
      <Card dark style={{ width, padding: 0, overflow: "hidden", ...darkEdge() }}>
        <div style={{ height: 52, background: "#1C1F22", display: "flex", alignItems: "center", gap: 12, paddingLeft: 24 }}>
          {["#FF5F57", "#FEBC2E", "#28C840"].map((c) => <div key={c} style={{ width: 16, height: 16, borderRadius: 8, background: c }} />)}
          <div style={{ marginLeft: 16, fontFamily: mono, fontSize: 20, color: "#8A8F94" }}>~/agents — zsh</div>
        </div>
        <div style={{ padding: "22px 32px 26px", fontFamily: mono, fontSize: 29, lineHeight: 1.55, color: C.termText }}>
          <div style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}><span style={{ color: "#8A8F94" }}>~ $ </span>{v.command}</div>
          {(v.lines || []).slice(0, 3).map((l, i) => (
            <div key={i} style={{ color: "#C9CDD1" }}><span style={{ color: "#8A8F94" }}>{i ? "◇ " : "┌ "}</span>{l}<span style={{ color: C.mint }}> ✓</span></div>
          ))}
          {v.result && <div style={{ marginTop: 10, color: C.mint, fontWeight: 700 }}>✓ {v.result}</div>}
        </div>
      </Card>
    );
  }
  if (v.type === "compare") {
    const side = (s: { label: string; value: string }, hot: boolean) => (
      <Card style={{ flex: 1, padding: "26px 24px", textAlign: "center", background: hot ? C.mintSoft : C.card }}>
        <div style={{ fontFamily: mono, fontSize: 22, color: C.dim, textTransform: "uppercase" }}>{s.label}</div>
        <div style={{ fontFamily: display, fontWeight: 700, fontSize: 54, color: C.ink, marginTop: 8, lineHeight: 1.05,
          textDecoration: hot ? "none" : "line-through", textDecorationColor: C.hero, textDecorationThickness: 6 }}>{s.value}</div>
      </Card>
    );
    return (
      <div style={{ width, display: "flex", gap: 28, alignItems: "stretch" }}>
        {side(v.left, false)}
        <div style={{ alignSelf: "center", fontFamily: display, fontWeight: 700, fontSize: 56, color: C.text }}>→</div>
        {side(v.right, true)}
      </div>
    );
  }
  if (v.type === "stat") {
    return (
      <div style={{ width, display: "flex", alignItems: "center", gap: 34 }}>
        <Card style={{ padding: "18px 44px" }}>
          <div style={{ fontFamily: display, fontWeight: 700, fontSize: 120, lineHeight: 1, color: C.ink, letterSpacing: -4 }}>{v.value}</div>
        </Card>
        {v.label && <div style={{ fontFamily: serif, fontStyle: "italic", fontSize: 48, lineHeight: 1.1, color: C.text, flex: 1 }}>{v.label}</div>}
      </div>
    );
  }
  if (v.type === "flow") {
    const nodes = (v.nodes || []).slice(0, 4);
    return (
      <div style={{ width, display: "flex", flexDirection: "column", gap: 0, alignItems: "flex-start" }}>
        {nodes.map((n, i) => (
          <div key={i} style={{ display: "flex", flexDirection: "column", alignItems: "flex-start" }}>
            <Card style={{ padding: "16px 30px", background: i === nodes.length - 1 ? C.mintSoft : C.card }}>
              <span style={{ fontFamily: mono, fontSize: 24, color: C.dim, marginRight: 16 }}>{String(i + 1).padStart(2, "0")}</span>
              <span style={{ fontFamily: display, fontWeight: 600, fontSize: 36, color: C.ink }}>{n}</span>
            </Card>
            {i < nodes.length - 1 && <div style={{ width: 5, height: 26, background: C.line, marginLeft: 46 }} />}
          </div>
        ))}
      </div>
    );
  }
  return null;
};

// Comment box with the keyword typed in, plus a send button (the reel CTA, frozen).
export const CommentBox: React.FC<{ keyword: string; width: number; label?: string }> = ({ keyword, width, label = "Add a comment…" }) => (
  <Card style={{ width, height: 124, borderRadius: 62, display: "flex", alignItems: "center", gap: 24, padding: "0 24px" }}>
    <div style={{ width: 76, height: 76, borderRadius: 38, background: C.amber, border: `4px solid ${C.ink}`, flex: "none" }} />
    <div style={{ flex: 1, fontFamily: display, fontWeight: 700, fontSize: 52, letterSpacing: 2, color: C.ink }}>
      {keyword || <span style={{ color: C.dim, fontWeight: 500, fontSize: 36 }}>{label}</span>}
    </div>
    <div style={{ width: 80, height: 80, borderRadius: 40, background: C.hero, border: `4px solid ${C.ink}`, flex: "none",
      display: "flex", alignItems: "center", justifyContent: "center" }}>
      <svg width="40" height="40" viewBox="0 0 40 40"><path d="M6 20 L34 6 L26 34 L20 22 Z" fill="#FFFFFF" stroke={C.ink} strokeWidth={3} strokeLinejoin="round" /></svg>
    </div>
  </Card>
);

export const Arrow: React.FC<{ size?: number; rotate?: number; color?: string }> = ({ size = 120, rotate = 0, color = C.hero }) => (
  <svg width={size} height={size} viewBox="0 0 100 100" style={{ transform: `rotate(${rotate}deg)`, overflow: "visible" }}>
    <path d="M10 50 L78 50 M56 26 L82 50 L56 74" fill="none" stroke={color} strokeWidth={12} strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);
