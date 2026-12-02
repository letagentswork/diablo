// GitHub-style pieces for repo reels: a repo card (real name, description, topics, stars from the GitHub API, filled
// in by motion.build_props) and a glowing star ring that counts up. Drawn in our own style, no GitHub artwork.
import { useCurrentFrame, useVideoConfig } from "remotion";
import { ease, enter } from "../anim";
import { theme } from "../theme";
import type { Visual } from "../types";

const str = (x: any, d = "") => (x === undefined || x === null ? d : String(x));

const clip = (s: string, n: number) => (s.length <= n ? s : s.slice(0, s.lastIndexOf(" ", n)).replace(/[,.;:]$/, "") + "…");

export const fmtStars = (n: number) => {
  if (n < 1000) return String(Math.round(n));
  const k = n / 1000;
  return `${k >= 100 ? Math.round(k) : k.toFixed(1)}K`;
};

export const Ink = () => {
  const dark = theme.variant === "dark";
  return {
    card: dark ? "#141418" : "#FFFFFF", line: dark ? "#2A2A31" : "#E4E4E0", text: dark ? "#F2F2F5" : "#16161A",
    dim: dark ? "#8E8E9A" : "#76767E", chip: dark ? "rgba(76,141,255,0.16)" : "#E8F0FF", chipText: "#4C8DFF",
    shadow: dark ? "0 30px 80px rgba(0,0,0,0.65)" : "0 26px 70px rgba(20,20,30,0.13)",
  };
};

// Hand-drawn repo glyph (a book with a bookmark), not GitHub's logo.
const RepoGlyph: React.FC<{ color: string }> = ({ color }) => (
  <svg width={40} height={40} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={2} strokeLinecap="round">
    <path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z" /><path d="M5 17a3 3 0 0 1 3-3h11" /><path d="M10 4v6l2-1.5L14 10V4" />
  </svg>
);

export const RepoCard: React.FC<{ v: Visual; width?: number }> = ({ v, width = 900 }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const k = Ink();
  const [owner, name] = str(v.repo, "owner/repo").split("/");
  const stars = Number(v.stars) || 0;
  const shown = fmtStars(ease(f, [10, 46], [0, stars]));
  const topics: string[] = (Array.isArray(v.topics) ? v.topics : []).slice(0, 4).map((t: any) => str(t));
  const tag = enter(f, fps, 14, "bouncy");
  return (
    <div style={{ width, position: "relative", background: k.card, border: `2px solid ${k.line}`, borderRadius: 34,
      padding: "40px 46px", boxShadow: k.shadow, fontFamily: theme.fonts.display, boxSizing: "border-box" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
        <RepoGlyph color={k.dim} />
        <div style={{ fontSize: 38, color: k.dim, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
          {owner} / <span style={{ color: k.text, fontWeight: 700 }}>{name || owner}</span>
        </div>
      </div>
      <div style={{ marginTop: 26, fontSize: 34, lineHeight: 1.35, color: k.text, opacity: 0.85 }}>{clip(str(v.about), 150)}</div>
      {topics.length > 0 && (
        <div style={{ marginTop: 26, display: "flex", gap: 12, flexWrap: "wrap" }}>
          {topics.map((t, i) => (
            <div key={i} style={{ background: k.chip, color: k.chipText, fontSize: 24, fontWeight: 600, padding: "6px 18px", borderRadius: 20,
              opacity: Math.min(1, enter(f, fps, 8 + i * 3) * 1.5) }}>{t}</div>
          ))}
        </div>
      )}
      <div style={{ marginTop: 30, display: "flex", alignItems: "center", gap: 30, fontSize: 26, color: k.dim }}>
        {v.lang && <span><span style={{ color: "#F1C40F" }}>●</span> {str(v.lang)}</span>}
        {v.license && <span>⚖ {str(v.license)}</span>}
        <span style={{ marginLeft: "auto", fontSize: 40, fontWeight: 700, color: k.text }}>
          <span style={{ color: "#FFB020" }}>★</span> {shown}
        </span>
      </div>
      <div style={{ position: "absolute", right: -22, top: -30, background: "#3DDC84", color: "#08240F", fontWeight: 800, fontSize: 40,
        padding: "8px 26px", borderRadius: 14, transform: `rotate(-8deg) scale(${tag})`, boxShadow: "0 10px 30px rgba(61,220,132,0.35)" }}>FREE</div>
    </div>
  );
};

// Star ring: amber arc fills, ticks round the edge, number counts up and lands.
export const StarRing: React.FC<{ v: Visual }> = ({ v }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const k = Ink();
  const target = Number(v.value) || 0;
  const p = ease(f, [6, 48], [0, 1]);
  const land = enter(f, fps, 48, "bouncy");
  const R = 250;
  const C2 = 2 * Math.PI * R;
  const big = target >= 1000;
  const shown = big ? fmtStars(target * p) : Math.round(target * p).toLocaleString("en-US");
  const glow = theme.variant === "dark" ? `drop-shadow(0 0 ${18 + 14 * p}px rgba(255,176,32,${0.25 + 0.35 * p}))` : "none";
  return (
    <div style={{ position: "relative", width: 640, height: 640, display: "flex", alignItems: "center", justifyContent: "center" }}>
      <svg width={640} height={640} style={{ position: "absolute", filter: glow }}>
        {Array.from({ length: 72 }).map((_, i) => {
          const a = (i / 72) * Math.PI * 2 - Math.PI / 2;
          const on = i / 72 <= p;
          return <line key={i} x1={320 + Math.cos(a) * 286} y1={320 + Math.sin(a) * 286} x2={320 + Math.cos(a) * (i % 6 ? 296 : 304)}
            y2={320 + Math.sin(a) * (i % 6 ? 296 : 304)} stroke={on ? "#FFB020" : k.line} strokeWidth={3} />;
        })}
        <circle cx={320} cy={320} r={R} stroke={k.line} strokeWidth={16} fill="none" />
        <circle cx={320} cy={320} r={R} stroke="#FFB020" strokeWidth={16} fill="none" strokeLinecap="round"
          strokeDasharray={C2} strokeDashoffset={C2 * (1 - p)} transform="rotate(-90 320 320)" />
        <circle cx={320 + Math.cos(p * 2 * Math.PI - Math.PI / 2) * R} cy={320 + Math.sin(p * 2 * Math.PI - Math.PI / 2) * R} r={16} fill="#FFD27A" />
      </svg>
      <div style={{ textAlign: "center", transform: `scale(${1 + (1 - land) * 0.06})` }}>
        <div style={{ fontSize: 62, color: "#FFB020" }}>★</div>
        <div style={{ fontFamily: theme.fonts.display, fontWeight: 700, fontSize: Math.min(150, Math.floor(820 / Math.max(3, shown.length + str(v.prefix).length + str(v.suffix).length))),
          color: k.text, letterSpacing: -4, lineHeight: 1 }}>{str(v.prefix)}{shown}{str(v.suffix)}</div>
        <div style={{ marginTop: 14, fontFamily: theme.fonts.display, fontSize: 30, color: k.dim }}>{str(v.label, "GitHub stars").slice(0, 30)}</div>
      </div>
    </div>
  );
};
