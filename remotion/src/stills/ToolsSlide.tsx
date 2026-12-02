// "10 Free Tools" weekly carousel (series tools): an editorial dark deck. Cover = masthead, big headline and a fanned
// stack of repo cards; tool slides = huge number, tool name and our own drawn repo card in a browser-style frame
// (the "screenshot"); CTA = comment keyword + the issue's contents. Repo facts come from GitHub via carousel.plan_tools.
// 1080x1350; the profile grid crops ~34px each side, so all text stays inside PAD.
import { AbsoluteFill, Sequence, useCurrentFrame } from "remotion";
import { applyTheme } from "../theme";
import { RepoCard, fmtStars } from "../visuals/Repo";
import { display, fit, mono, serif, useFonts } from "./parts";
import type { DeckProps, Slide } from "./types";

const W = 1080;
const H = 1350;
const PAD = 90;
const INNER = W - PAD * 2;
const K = {
  bg: "#0D0D0F", paper: "#F2EEE5", dim: "#8D8A82", rule: "#2E2D2A", accent: "#FFB020", accentInk: "#141210",
  frame: "#1A1A1E", frameBar: "#232328", strike: "#FF6B4A",
};

type Props = { slide: Slide; slides: Slide[]; handle: string; index: number; total: number };

const pad2 = (n: number) => String(n).padStart(2, "0");
const norm = (w: string) => w.toLowerCase().replace(/[^a-z0-9$%]/g, "");
const toolsIn = (slides: Slide[]) => slides.filter((s) => s.kind === "point");

// RepoCard animates from frame 0 and the deck's frame is just the slide index (Remotion clamps it to the deck length,
// so <Freeze frame={300}> would not help). Shifting the clock 300 frames on shows it fully settled.
const Card: React.FC<{ s: Slide; width: number }> = ({ s, width }) => (
  <Sequence from={-300} layout="none">
    <RepoCard v={{ type: "repo", ...(s.repo || {}) }} width={width} />
  </Sequence>
);

const Masthead: React.FC<{ left: string; right: string }> = ({ left, right }) => (
  <div style={{ position: "absolute", left: PAD, right: PAD, top: 66 }}>
    <div style={{ display: "flex", justifyContent: "space-between", fontFamily: mono, fontSize: 25, letterSpacing: 3, color: K.dim }}>
      <span style={{ color: K.paper, fontWeight: 700 }}>{left}</span>
      <span>{right}</span>
    </div>
    <div style={{ marginTop: 18, height: 2, background: K.paper, opacity: 0.85 }} />
    <div style={{ marginTop: 5, height: 1, background: K.rule }} />
  </div>
);

const Footer: React.FC<{ handle: string; last: boolean }> = ({ handle, last }) => (
  <div style={{ position: "absolute", left: PAD, right: PAD, bottom: 60 }}>
    <div style={{ height: 1, background: K.rule, marginBottom: 20 }} />
    <div style={{ display: "flex", justifyContent: "space-between", fontFamily: mono, fontSize: 25, color: K.dim, letterSpacing: 1 }}>
      <span>{handle}</span>
      <span style={{ color: K.paper, fontWeight: 700 }}>{last ? "new list every thursday" : "swipe →"}</span>
    </div>
  </div>
);

// Headline: bold grotesk, accent words on an amber highlight block, numbers in italic serif.
const Headline: React.FC<{ text: string; accent?: string[]; size: number; exact?: boolean }> = ({ text, accent = [], size, exact }) => {
  const acc = new Set(accent.flatMap((a) => String(a).split(/\s+/)).map(norm).filter(Boolean));
  return (
    <div style={{ display: "flex", flexWrap: "wrap", columnGap: size * 0.26, rowGap: size * 0.08, alignItems: "baseline" }}>
      {text.split(/\s+/).filter(Boolean).map((w, i) => {
        const a = exact ? accent.includes(w) : acc.has(norm(w));
        const num = /^\d+$/.test(w);
        return (
          <span key={i} style={{ fontFamily: num ? serif : display, fontStyle: num ? "italic" : "normal", fontWeight: num ? 400 : 700,
            fontSize: num ? size * 1.25 : size, lineHeight: 1.02, letterSpacing: num ? 0 : -size * 0.03,
            color: a ? K.accentInk : num ? K.accent : K.paper, background: a ? K.accent : "transparent",
            padding: a ? `0 ${size * 0.12}px` : 0, borderRadius: a ? 6 : 0 }}>{w}</span>
        );
      })}
    </div>
  );
};

const Cover: React.FC<Props> = ({ slide, slides }) => {
  const tools = toolsIn(slides);
  const fan = tools.slice(0, 3);
  const size = fit(slide.headline, 104, 64, INNER - 40, 3);
  const pose = [
    { x: -135, y: 46, r: -8 },
    { x: 135, y: 64, r: 7 },
    { x: 0, y: 0, r: -1.5 },
  ];
  const order = fan.length === 3 ? [fan[1], fan[2], fan[0]] : fan; // the #1 tool lands on top
  return (
    <>
      <div style={{ position: "absolute", left: PAD, right: PAD, top: 168 }}>
        <div style={{ fontFamily: serif, fontStyle: "italic", fontSize: 44, color: K.accent, marginBottom: 18 }}>This week's list —</div>
        <Headline text={slide.headline} accent={slide.accent} size={size} />
        <div style={{ marginTop: 30, fontFamily: mono, fontSize: 24, letterSpacing: 2, color: K.dim }}>
          OPEN SOURCE · REAL GITHUB STARS · $0
        </div>
      </div>
      <div style={{ position: "absolute", left: 0, right: 0, top: 730, height: 400 }}>
        {order.map((s, i) => {
          const p = pose[pose.length - order.length + i];
          return (
            <div key={i} style={{ position: "absolute", left: W / 2 - 330 + p.x, top: p.y, width: 660,
              transform: `rotate(${p.r}deg)`, filter: i < order.length - 1 ? "brightness(0.72)" : "none" }}>
              <div style={{ zoom: 0.62 }}><Card s={s} width={1060} /></div>
            </div>
          );
        })}
      </div>
    </>
  );
};

const Tool: React.FC<Props> = ({ slide }) => {
  const r = slide.repo || {};
  const name = String(r.repo || slide.kicker || "").split("/").pop() || slide.headline;
  const nameSize = fit(name, 84, 52, 560, 1);
  const body = slide.body || "";
  return (
    <>
      <div style={{ position: "absolute", left: PAD, right: PAD, top: 150, display: "flex", alignItems: "flex-end", gap: 34 }}>
        <div style={{ fontFamily: serif, fontStyle: "italic", fontSize: 250, lineHeight: 0.8, color: K.accent, letterSpacing: -6 }}>
          {pad2(slide.number ?? 1)}
        </div>
        <div style={{ flex: 1, minWidth: 0, paddingBottom: 8 }}>
          <div style={{ fontFamily: display, fontWeight: 700, fontSize: nameSize, lineHeight: 1, color: K.paper, letterSpacing: -nameSize * 0.03,
            whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{name}</div>
          <div style={{ marginTop: 16, display: "flex", gap: 22, alignItems: "baseline", fontFamily: mono, fontSize: 24, color: K.dim }}>
            <span style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", maxWidth: 380 }}>{String(r.repo || "")}</span>
            {Number(r.stars) > 0 && <span style={{ color: K.accent, fontWeight: 700, whiteSpace: "nowrap" }}>★ {fmtStars(Number(r.stars))}</span>}
          </div>
        </div>
      </div>
      <div style={{ position: "absolute", left: PAD, right: PAD, top: 380, bottom: 140, display: "flex", flexDirection: "column",
        justifyContent: "center", gap: 64 }}>
      {/* the "screenshot": our own repo card in a browser-style frame */}
      <div style={{ marginLeft: 6, width: INNER - 12, transform: "rotate(-1.4deg)",
        background: K.frame, borderRadius: 22, border: `2px solid ${K.rule}`, boxShadow: "0 40px 90px rgba(0,0,0,0.7)" }}>
        <div style={{ height: 54, background: K.frameBar, borderRadius: "20px 20px 0 0", display: "flex", alignItems: "center", gap: 11, padding: "0 22px" }}>
          {["#FF5F57", "#FEBC2E", "#28C840"].map((c) => <div key={c} style={{ width: 15, height: 15, borderRadius: 8, background: c }} />)}
          <div style={{ marginLeft: 18, flex: 1, height: 32, borderRadius: 16, background: K.bg, fontFamily: mono, fontSize: 18, color: K.dim,
            display: "flex", alignItems: "center", padding: "0 18px", whiteSpace: "nowrap", overflow: "hidden" }}>
            github.com/{String(r.repo || "")}
          </div>
        </div>
        <div style={{ padding: "44px 40px 30px 30px" }}>
          <div style={{ zoom: 0.78 }}><Card s={slide} width={1000} /></div>
        </div>
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 22 }}>
        {slide.replaces && (
          <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
            <span style={{ fontFamily: mono, fontWeight: 700, fontSize: 22, letterSpacing: 3, color: K.accentInk, background: K.accent,
              padding: "6px 14px", borderRadius: 6 }}>REPLACES</span>
            <span style={{ fontFamily: serif, fontStyle: "italic", fontSize: 46, color: K.paper, textDecoration: "line-through",
              textDecorationColor: K.strike, textDecorationThickness: 4 }}>{slide.replaces}</span>
          </div>
        )}
        {body && <div style={{ fontFamily: display, fontSize: fit(body, 44, 32, INNER, 3), lineHeight: 1.28, color: K.paper, opacity: 0.9 }}>{body}</div>}
      </div>
      </div>
    </>
  );
};

const Cta: React.FC<Props> = ({ slide, slides, handle }) => {
  const kw = (slide.keyword || "GUIDE").toUpperCase();
  const tools = toolsIn(slides);
  const half = Math.ceil(tools.length / 2);
  return (
    <>
      <div style={{ position: "absolute", left: PAD, right: PAD, top: 168 }}>
        <div style={{ fontFamily: serif, fontStyle: "italic", fontSize: 44, color: K.accent, marginBottom: 14 }}>Want the setup guide?</div>
        <Headline text={`Comment ${kw} for the setup guide`} accent={[kw]} exact size={fit(`Comment ${kw} for the setup guide`, 104, 70, INNER, 3)} />
        <div style={{ marginTop: 26, fontFamily: display, fontSize: 36, lineHeight: 1.3, color: K.paper, opacity: 0.85 }}>
          Links and setup steps for all {tools.length || 10}, straight to your DMs.
        </div>
        {tools.length > 0 && (
        <div style={{ marginTop: 56 }}>
          <div style={{ fontFamily: mono, fontSize: 22, letterSpacing: 3, color: K.dim, marginBottom: 14 }}>IN THIS ISSUE</div>
          <div style={{ height: 1, background: K.rule }} />
          <div style={{ display: "flex", gap: 50, marginTop: 16 }}>
            {[tools.slice(0, half), tools.slice(half)].map((col, c) => (
              <div key={c} style={{ flex: 1, minWidth: 0 }}>
                {col.map((t, i) => (
                  <div key={i} style={{ display: "flex", gap: 18, alignItems: "baseline", padding: "8px 0", borderBottom: `1px solid ${K.rule}` }}>
                    <span style={{ fontFamily: serif, fontStyle: "italic", fontSize: 34, color: K.accent, width: 44 }}>{pad2(t.number ?? c * half + i + 1)}</span>
                    <span style={{ fontFamily: display, fontWeight: 600, fontSize: 30, color: K.paper, whiteSpace: "nowrap", overflow: "hidden",
                      textOverflow: "ellipsis" }}>{String(t.repo?.repo || t.kicker || "").split("/").pop()}</span>
                  </div>
                ))}
              </div>
            ))}
          </div>
        </div>
        )}
      </div>
      <div style={{ position: "absolute", left: PAD, right: PAD, bottom: 140, display: "flex", gap: 20, fontFamily: mono, fontSize: 24, letterSpacing: 2 }}>
        <span style={{ color: K.accentInk, background: K.accent, padding: "10px 20px", borderRadius: 8, fontWeight: 700 }}>SAVE THIS</span>
        <span style={{ color: K.paper, border: `2px solid ${K.paper}`, padding: "8px 20px", borderRadius: 8 }}>FOLLOW {handle.toUpperCase()}</span>
      </div>
    </>
  );
};

export const ToolsSlide: React.FC<Props> = (props) => {
  applyTheme("dark"); // RepoCard reads the theme for its dark ink
  useFonts();
  const { slide, slides, index, total, handle } = props;
  const n = toolsIn(slides).length || 10;
  const issue = slides[0]?.issue;
  const left = `${n} FREE TOOLS${issue ? ` · NO. ${issue}` : ""}`;
  const Body = slide.kind === "cover" ? Cover : slide.kind === "cta" ? Cta : Tool;
  return (
    <AbsoluteFill style={{ backgroundColor: K.bg, width: W, height: H, overflow: "hidden" }}>
      <div style={{ position: "absolute", inset: 0, background: "radial-gradient(ellipse 80% 55% at 50% 72%, rgba(255,176,32,0.07), transparent 70%)" }} />
      <Masthead left={left} right={`${pad2(index)}/${pad2(total)}`} />
      <Body {...props} />
      <Footer handle={handle} last={index >= total} />
    </AbsoluteFill>
  );
};

export const ToolsDeck: React.FC<DeckProps> = (p) => {
  const f = useCurrentFrame();
  const slides = p.slides || [];
  const i = Math.min(slides.length - 1, Math.max(0, f));
  return <ToolsSlide slide={slides[i]} slides={slides} handle={p.handle || "@letagentswork"} index={i + 1} total={slides.length} />;
};
