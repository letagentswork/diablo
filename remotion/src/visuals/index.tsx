import { useCurrentFrame, useVideoConfig } from "remotion";
import { theme } from "../theme";
import { breathe, ease, enter, pop } from "../anim";
import { Bot, Card, Orbit } from "../components/Characters";
import type { Visual } from "../types";
import { RepoCard } from "./Repo";

const C = theme.colors;
type VP = { v: Visual; dur: number };
const mono = theme.fonts.mono;
const display = theme.fonts.display;
const str = (x: any, d = "") => (x === undefined || x === null ? d : String(x));
const list = (x: any): string[] => (Array.isArray(x) ? x.map((i) => str(i)).filter(Boolean) : []);

// Area all visuals live in (below the headline, above the progress bar).
const Stage: React.FC<{ children: React.ReactNode; style?: React.CSSProperties }> = ({ children, style }) => (
  <div style={{ position: "absolute", left: 0, right: 0, top: theme.layout.visualTop, height: theme.layout.visualH,
    display: "flex", alignItems: "center", justifyContent: "center", ...style }}>
    {children}
  </div>
);

// ---- terminal: command types in, CLI lines flow, success line -------------------------------
const Terminal: React.FC<VP> = ({ v }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const cmd = str(v.command, "claude");
  const lines = list(v.lines).slice(0, 5);
  const result = str(v.result);
  const typeLen = Math.min(20, cmd.length * 1.2); // long commands still finish typing in ~0.7s
  const typed = Math.floor(ease(f, [3, 3 + typeLen], [0, cmd.length]));
  const lineStart = 6 + typeLen;
  const p = enter(f, fps, 0, "smooth");
  return (
    <Stage>
      <Card dark style={{ width: 900, minHeight: 600, padding: 0, overflow: "hidden", ...pop(p, 60) }}>
        <div style={{ height: 62, background: "#1C1F22", display: "flex", alignItems: "center", gap: 14, paddingLeft: 26 }}>
          {["#FF5F57", "#FEBC2E", "#28C840"].map((c) => <div key={c} style={{ width: 18, height: 18, borderRadius: 9, background: c }} />)}
          <div style={{ marginLeft: 20, fontFamily: mono, fontSize: 22, color: "#8A8F94" }}>~/agents — zsh</div>
        </div>
        <div style={{ padding: "30px 38px", fontFamily: mono, fontSize: 34, lineHeight: 1.55, color: C.termText }}>
          <div>
            <span style={{ color: "#8A8F94" }}>~ $ </span>
            {cmd.slice(0, typed)}
            {typed < cmd.length && <span style={{ opacity: f % 16 < 8 ? 1 : 0 }}>▊</span>}
          </div>
          {lines.map((l, i) => {
            const at = lineStart + 6 + i * 9;
            const q = ease(f, [at, at + 8], [0, 1]);
            return (
              <div key={i} style={{ opacity: q, transform: `translateX(${(1 - q) * -20}px)`, color: "#C9CDD1" }}>
                <span style={{ color: "#8A8F94" }}>{i === 0 ? "┌ " : "◇ "}</span>{l}
                {f > at + 14 && <span style={{ color: C.mint }}> ✓</span>}
              </div>
            );
          })}
          {result && (() => {
            const at = lineStart + 10 + lines.length * 9;
            const q = enter(f, fps, at, "bouncy");
            return (
              <div style={{ marginTop: 18, color: C.mint, fontWeight: 700, opacity: Math.min(1, q * 1.5), transform: `scale(${0.9 + 0.1 * q})`, transformOrigin: "left" }}>
                ✓ {result}
              </div>
            );
          })()}
        </div>
      </Card>
    </Stage>
  );
};

// ---- agents: a team of bots pops in, under a dark sign --------------------------------------
const Agents: React.FC<VP> = ({ v }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const n = Math.max(2, Math.min(12, Number(v.count) || 6));
  const cols = n <= 4 ? n : n <= 6 ? 3 : 4;
  const label = str(v.label, "AGENT HQ");
  const s = enter(f, fps, 0, "bouncy");
  const fills = [C.mint, C.heroSoft, "#FFFFFF"];
  return (
    <Stage style={{ flexDirection: "column", gap: 46 }}>
      <div style={{ background: C.terminal, color: C.mint, fontFamily: mono, fontWeight: 800, fontSize: 46, letterSpacing: 4,
        padding: "22px 46px", borderRadius: 18, border: `5px solid ${C.ink}`, boxShadow: theme.shadow, ...pop(s, -40) }}>
        {label.toUpperCase()}
      </div>
      <div style={{ display: "grid", gridTemplateColumns: `repeat(${cols}, 170px)`, gap: 26 }}>
        {Array.from({ length: n }, (_, i) => {
          const p = enter(f, fps, 6 + i * 4, "bouncy");
          return (
            <div key={i} style={{ height: 170, borderRadius: 22, background: i % 3 === 1 ? C.heroSoft : C.cardAlt,
              border: `5px solid ${C.ink}`, display: "flex", alignItems: "center", justifyContent: "center", ...pop(p, 50) }}>
              <div style={{ transform: `translateY(${breathe(f, 5, 0.12, i)}px)` }}>
                <Bot size={104} fill={fills[i % 3]} blink={(f + i * 11) % 70 < 3 ? 0.1 : 1} />
              </div>
            </div>
          );
        })}
      </div>
    </Stage>
  );
};

// ---- chat: a forum / DM post appears, then a reply ---------------------------------------------
const Chat: React.FC<VP> = ({ v }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = enter(f, fps, 0, "smooth");
  const q = enter(f, fps, 18, "bouncy");
  const r = enter(f, fps, 34, "bouncy");
  return (
    <Stage style={{ flexDirection: "column", gap: 34 }}>
      <Card style={{ width: 860, padding: 0, overflow: "hidden", ...pop(p, 60) }}>
        <div style={{ height: 64, borderBottom: `4px solid ${C.ink}`, background: C.cardAlt, display: "flex", alignItems: "center",
          justifyContent: "space-between", padding: "0 30px", fontFamily: mono, fontSize: 24, color: C.dim }}>
          <span>// {str(v.place, "community forum").toLowerCase()}</span><span>● online</span>
        </div>
        <div style={{ padding: 34, ...pop(q, 30) }}>
          <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
            <div style={{ width: 78, height: 78, borderRadius: 39, background: C.amber, border: `4px solid ${C.ink}` }} />
            <div style={{ fontFamily: display, fontWeight: 700, fontSize: 36, color: C.ink }}>{str(v.name, "Sam")}
              <span style={{ fontFamily: mono, fontWeight: 400, fontSize: 24, color: C.dim }}>  · 2h</span></div>
          </div>
          <div style={{ marginTop: 22, fontFamily: display, fontSize: 44, lineHeight: 1.25, color: C.ink, fontWeight: 500 }}>{str(v.text)}</div>
          <div style={{ marginTop: 22, fontFamily: mono, fontSize: 24, color: C.hero }}>♥ {12 + Math.floor(ease(f, [20, 60], [0, 30]))}   ↩ {str(v.replies, "3")} replies</div>
        </div>
      </Card>
      {v.reply && (
        <Card style={{ width: 700, padding: "24px 30px", alignSelf: "flex-end", marginRight: 110, background: C.mintSoft, ...pop(r, 40) }}>
          <div style={{ fontFamily: display, fontSize: 38, fontWeight: 600, color: C.ink }}>{str(v.reply)}</div>
        </Card>
      )}
    </Stage>
  );
};

// ---- price: hanging tag, old price swapped for the new one -------------------------------------
const Price: React.FC<VP> = ({ v }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const drop = enter(f, fps, 0, "bouncy");
  const swap = f > 24;
  const s = enter(f, fps, 24, "bouncy");
  const swing = Math.sin(f * 0.09) * 4 * (1 - Math.min(1, f / 90)) + Math.sin(f * 0.05) * 1.2;
  return (
    <Stage>
      <div style={{ position: "absolute", top: 70, left: -20, right: -20, height: 38, border: `5px solid ${C.line}`,
        backgroundColor: C.paper, backgroundImage: `repeating-linear-gradient(45deg, ${C.line} 0 6px, transparent 6px 24px)` }} />
      <div style={{ transform: `translateY(${(1 - drop) * -500}px) rotate(${swing}deg)`, transformOrigin: "top center", display: "flex", flexDirection: "column", alignItems: "center", marginTop: 60 }}>
        <div style={{ width: 6, height: 120, background: C.line }} />
        <Card style={{ width: 520, padding: "36px 40px 44px", textAlign: "center", borderRadius: "40px 40px 26px 26px" }}>
          <div style={{ width: 34, height: 34, borderRadius: 17, border: `5px solid ${C.ink}`, margin: "0 auto 18px" }} />
          <div style={{ fontFamily: mono, fontSize: 32, letterSpacing: 6, color: C.ink }}>{str(v.label, "PRICE").toUpperCase()}</div>
          <div style={{ margin: "20px auto 0", border: `5px solid ${C.ink}`, borderRadius: 18, padding: "16px 10px",
            fontFamily: display, fontWeight: 700, fontSize: 130, lineHeight: 1, color: swap ? C.hero : C.ink,
            transform: swap ? `scale(${0.7 + 0.3 * s})` : undefined }}>
            {swap ? str(v.after, "$0") : str(v.before, "$$$$")}
          </div>
          <div style={{ marginTop: 16, fontFamily: theme.fonts.serif, fontStyle: "italic", fontSize: 40, color: C.dim }}>{str(v.note, "/ forever")}</div>
        </Card>
      </div>
    </Stage>
  );
};

// ---- checklist: items tick one by one ---------------------------------------------------------
const Checklist: React.FC<VP> = ({ v }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const items = list(v.items).slice(0, 5);
  const p = enter(f, fps, 0, "smooth");
  return (
    <Stage>
      <Card style={{ width: 860, padding: "34px 44px 40px", ...pop(p, 60) }}>
        <div style={{ fontFamily: mono, fontSize: 26, color: C.hero, marginBottom: 18 }}>// {str(v.title, "checklist").toLowerCase()}</div>
        {items.map((it, i) => {
          const at = 10 + i * 10;
          const q = enter(f, fps, at, "snappy");
          const done = f > at + 8;
          const tick = enter(f, fps, at + 8, "bouncy");
          return (
            <div key={i} style={{ display: "flex", alignItems: "center", gap: 24, padding: "16px 0", borderTop: i ? `3px dashed ${C.cardAlt}` : undefined, ...pop(q, 24) }}>
              <div style={{ width: 54, height: 54, borderRadius: 27, border: `5px solid ${C.ink}`, background: done ? C.mint : "#fff",
                display: "flex", alignItems: "center", justifyContent: "center", fontSize: 34, fontWeight: 800, color: C.ink, transform: `scale(${done ? 0.8 + 0.2 * tick : 1})` }}>
                {done ? "✓" : ""}
              </div>
              <div style={{ fontFamily: display, fontSize: 42, fontWeight: 600, color: C.ink }}>{it}</div>
            </div>
          );
        })}
      </Card>
    </Stage>
  );
};

// ---- stat: big number counts up -----------------------------------------------------------------
const Stat: React.FC<VP> = ({ v }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const target = Number(v.value) || 0;
  const n = ease(f, [4, 40], [0, target]);
  const shown = target % 1 ? n.toFixed(1) : Math.round(n).toLocaleString("en-US");
  const p = enter(f, fps, 0, "bouncy");
  const land = enter(f, fps, 40, "bouncy");
  const chars = (str(v.prefix) + Math.round(target).toLocaleString("en-US") + str(v.suffix)).length;
  const size = Math.min(230, Math.floor(1500 / Math.max(1, chars)));  // long values ("$0/month") shrink to fit
  return (
    <Stage style={{ flexDirection: "column", gap: 30 }}>
      <Card style={{ padding: "40px 70px", textAlign: "center", ...pop(p, 60) }}>
        <div style={{ fontFamily: display, fontWeight: 700, fontSize: size, lineHeight: 1, color: C.ink, letterSpacing: -6,
          transform: `scale(${1 + (1 - land) * 0.08})` }}>
          {str(v.prefix)}{shown}<span style={{ color: C.hero }}>{str(v.suffix)}</span>
        </div>
      </Card>
      <div style={{ fontFamily: theme.fonts.serif, fontStyle: "italic", fontSize: 60, color: C.text, ...pop(enter(f, fps, 16), 20) }}>{str(v.label)}</div>
    </Stage>
  );
};

// ---- flipboard: split-flap word reveal ---------------------------------------------------------
const GLYPHS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";
const Flipboard: React.FC<VP> = ({ v }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const rows = [str(v.top, "AGENTS"), str(v.bottom)].filter(Boolean).map((r) => r.toUpperCase().slice(0, 10));
  const p = enter(f, fps, 0, "smooth");
  return (
    <Stage>
      <div style={{ ...pop(p, -80), display: "flex", flexDirection: "column", alignItems: "center" }}>
        <div style={{ display: "flex", gap: 520, marginBottom: -4 }}>
          <div style={{ width: 5, height: 90, background: C.line, transform: "rotate(-8deg)" }} />
          <div style={{ width: 5, height: 90, background: C.line, transform: "rotate(8deg)" }} />
        </div>
        <Card dark style={{ padding: "30px 30px 36px", display: "flex", flexDirection: "column", gap: 18, alignItems: "center" }}>
          {rows.map((row, ri) => (
            <div key={ri} style={{ display: "flex", gap: 10 }}>
              {row.split("").map((ch, i) => {
                const settle = 10 + ri * 14 + i * 3;
                const shown = ch === " " ? " " : f >= settle ? ch : GLYPHS[(f * 7 + i * 13) % GLYPHS.length];
                return (
                  <div key={i} style={{ width: 74, height: 104, borderRadius: 10, background: "#26292C", position: "relative",
                    display: "flex", alignItems: "center", justifyContent: "center", fontFamily: mono, fontWeight: 800,
                    fontSize: 70, color: ri === 1 ? C.hero : C.termText }}>
                    {shown}
                    <div style={{ position: "absolute", left: 0, right: 0, top: 51, height: 3, background: "#111" }} />
                  </div>
                );
              })}
            </div>
          ))}
        </Card>
      </div>
    </Stage>
  );
};

// ---- window: an app / browser window with rows filling in ---------------------------------------
const Window: React.FC<VP> = ({ v }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const rows = list(v.rows).slice(0, 5);
  const p = enter(f, fps, 0, "smooth");
  return (
    <Stage>
      <Card style={{ width: 880, padding: 0, overflow: "hidden", ...pop(p, 60) }}>
        <div style={{ height: 70, background: C.cardAlt, borderBottom: `4px solid ${C.ink}`, display: "flex", alignItems: "center", gap: 12, padding: "0 24px" }}>
          {[0, 1, 2].map((i) => <div key={i} style={{ width: 18, height: 18, borderRadius: 9, border: `3px solid ${C.ink}` }} />)}
          <div style={{ marginLeft: 16, flex: 1, height: 40, borderRadius: 20, background: "#fff", border: `3px solid ${C.ink}`,
            fontFamily: mono, fontSize: 22, color: C.dim, display: "flex", alignItems: "center", paddingLeft: 18 }}>{str(v.url, "app.local")}</div>
        </div>
        <div style={{ padding: "28px 36px 36px" }}>
          <div style={{ fontFamily: display, fontWeight: 700, fontSize: 50, color: C.ink, marginBottom: 18 }}>{str(v.title)}</div>
          {rows.map((r, i) => {
            const q = enter(f, fps, 12 + i * 8, "snappy");
            const hl = i === Number(v.highlight ?? -1);
            return (
              <div key={i} style={{ display: "flex", alignItems: "center", gap: 18, padding: "16px 20px", marginTop: 12, borderRadius: 16,
                border: `4px solid ${C.ink}`, background: hl ? C.heroSoft : "#fff", ...pop(q, 24) }}>
                <div style={{ width: 22, height: 22, borderRadius: 6, background: hl ? C.hero : C.mint, border: `3px solid ${C.ink}` }} />
                <div style={{ fontFamily: display, fontSize: 38, fontWeight: 500, color: C.ink }}>{r}</div>
              </div>
            );
          })}
        </div>
      </Card>
    </Stage>
  );
};

// ---- flow: nodes linked by arrows, a signal travels through ------------------------------------
const Flow: React.FC<VP> = ({ v }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const nodes = list(v.nodes).slice(0, 4);
  const n = Math.max(2, nodes.length);
  const gap = 760 / (n - 1);
  const y0 = 60;
  return (
    <Stage>
      <div style={{ position: "relative", width: 900, height: 860 }}>
        <svg width={900} height={860} style={{ position: "absolute", inset: 0, overflow: "visible" }}>
          {nodes.slice(1).map((_, i) => {
            const at = 10 + i * 12;
            const d = ease(f, [at, at + 12], [0, 1]);
            const yA = y0 + i * gap + 120, yB = y0 + (i + 1) * gap - 10;
            return (
              <g key={i}>
                <line x1={450} y1={yA} x2={450} y2={yA + (yB - yA) * d} stroke={C.line} strokeWidth={6} strokeDasharray="14 10" />
                {d > 0.95 && <path d={`M432 ${yB - 22} L450 ${yB} L468 ${yB - 22}`} stroke={C.line} strokeWidth={6} fill="none" strokeLinecap="round" />}
              </g>
            );
          })}
        </svg>
        {nodes.map((t, i) => {
          const p = enter(f, fps, i * 12, "bouncy");
          const active = Math.floor(((f - 40) / 18) % n) === i && f > 40;
          return (
            <div key={i} style={{ position: "absolute", left: 90, width: 720, top: y0 + i * gap - 40, height: 120, ...pop(p, 30) }}>
              <Card style={{ height: "100%", display: "flex", alignItems: "center", gap: 22, padding: "0 30px",
                background: active ? C.mintSoft : C.card }}>
                <div style={{ width: 62, height: 62, borderRadius: 16, background: i === n - 1 ? C.hero : C.ink, color: "#fff",
                  fontFamily: mono, fontWeight: 800, fontSize: 32, display: "flex", alignItems: "center", justifyContent: "center" }}>{i + 1}</div>
                <div style={{ fontFamily: display, fontSize: 42, fontWeight: 600, color: C.ink }}>{t}</div>
              </Card>
            </div>
          );
        })}
      </div>
    </Stage>
  );
};

// ---- compare: before vs after ----------------------------------------------------------------------
const Compare: React.FC<VP> = ({ v }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const L = v.left || {}, R = v.right || {};
  const a = enter(f, fps, 0, "smooth"), b = enter(f, fps, 14, "bouncy"), x = enter(f, fps, 26, "bouncy");
  const box = (side: any, good: boolean, p: number) => (
    <Card style={{ width: 400, padding: "34px 30px", textAlign: "center", background: good ? C.mintSoft : C.card, ...pop(p, 50) }}>
      <div style={{ fontFamily: mono, fontSize: 26, color: C.dim }}>{str(side.label, good ? "after" : "before").toUpperCase()}</div>
      <div style={{ marginTop: 18, fontFamily: display, fontWeight: 700, fontSize: 64, lineHeight: 1.05, color: C.ink }}>{str(side.value)}</div>
      <div style={{ marginTop: 22, fontSize: 70, fontWeight: 800, color: good ? C.ink : C.hero, transform: `scale(${good ? x : 1})` }}>{good ? "✓" : "✕"}</div>
    </Card>
  );
  return (
    <Stage style={{ gap: 36 }}>
      {box(L, false, a)}
      {box(R, true, b)}
    </Stage>
  );
};

// ---- orbit: the mascot reacts, with a speech bubble -------------------------------------------------
const OrbitSays: React.FC<VP> = ({ v }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = enter(f, fps, 0, "bouncy");
  const b = enter(f, fps, 12, "bouncy");
  const says = str(v.says);
  return (
    <Stage style={{ flexDirection: "column", gap: 10 }}>
      {says && (
        <Card style={{ padding: "22px 36px", maxWidth: 760, borderRadius: 40, ...pop(b, 30) }}>
          <div style={{ fontFamily: display, fontWeight: 700, fontSize: 48, color: C.ink, textAlign: "center" }}>{says}</div>
        </Card>
      )}
      <div style={{ transform: `translateY(${(1 - p) * 300 + breathe(f, 8, 0.08)}px) rotate(${breathe(f, 2, 0.05)}deg)` }}>
        <Orbit size={400} blink={f % 75 < 4 ? 0.1 : 1} look={Math.sin(f * 0.04)} wave={f < 40 ? Math.sin(f * 0.5) * 25 : 0} />
      </div>
    </Stage>
  );
};

// ---- cta: comment box types the keyword, then a stamp lands -------------------------------------------
const Cta: React.FC<VP> = ({ v }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const kw = str(v.keyword, "AGENT").toUpperCase();
  const p = enter(f, fps, 0, "smooth");
  const typed = Math.floor(ease(f, [10, 10 + kw.length * 3], [0, kw.length]));
  const stamp = enter(f, fps, 16 + kw.length * 3, "bouncy");
  return (
    <Stage style={{ flexDirection: "column", gap: 70 }}>
      <Card style={{ width: 760, height: 130, borderRadius: 65, display: "flex", alignItems: "center", gap: 24, padding: "0 26px", ...pop(p, 40) }}>
        <div style={{ width: 80, height: 80, borderRadius: 40, background: C.amber, border: `4px solid ${C.ink}` }} />
        <div style={{ flex: 1, fontFamily: display, fontWeight: 700, fontSize: 54, letterSpacing: 2, color: C.ink }}>
          {kw.slice(0, typed)}<span style={{ opacity: typed < kw.length && f % 14 < 7 ? 1 : 0 }}>|</span>
        </div>
        <div style={{ width: 84, height: 84, borderRadius: 42, background: C.hero, border: `4px solid ${C.ink}`, color: "#fff",
          fontSize: 44, display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${typed >= kw.length ? 1 + 0.1 * Math.sin(f * 0.3) : 1})` }}>➤</div>
      </Card>
      <div style={{ opacity: Math.min(1, stamp * 2), transform: `rotate(-8deg) scale(${2.2 - 1.2 * stamp})`, border: `10px solid ${C.hero}`,
        borderRadius: 16, padding: "10px 46px", fontFamily: display, fontWeight: 700, fontSize: 130, color: C.hero, letterSpacing: 6 }}>{kw}</div>
      <div style={{ fontFamily: mono, fontSize: 30, color: C.dim, ...pop(enter(f, fps, 30 + kw.length * 3), 20) }}>{str(v.handle, "@letagentswork")}</div>
    </Stage>
  );
};

// ---- repo: a GitHub repo card with real stars (filled from the GitHub API) ------------------------
const Repo: React.FC<VP> = ({ v }) => (
  <Stage><div style={{ ...pop(enter(useCurrentFrame(), useVideoConfig().fps, 0, "smooth"), 50) }}><RepoCard v={v} /></div></Stage>
);

export const VISUALS: Record<string, React.FC<VP>> = {
  repo: Repo,
  terminal: Terminal, agents: Agents, chat: Chat, price: Price, checklist: Checklist, stat: Stat,
  flipboard: Flipboard, window: Window, flow: Flow, compare: Compare, orbit: OrbitSays, cta: Cta,
};
