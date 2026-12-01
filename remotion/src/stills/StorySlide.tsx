import { AbsoluteFill } from "remotion";
import { Background, Grain } from "../components/Background";
import { Card, Orbit } from "../components/Characters";
import { applyTheme, theme } from "../theme";
import { Arrow, CommentBox, MiniVisual, darkEdge, Pill, Rich, TopBar, display, fit, mono, serif, useFonts } from "./parts";
import type { SlideProps } from "./types";

// 1080x1920 story. Instagram's own UI covers the top ~250px (progress bar, name) and the
// bottom ~340px (reply bar), so everything that matters sits between SAFE_TOP and SAFE_BOTTOM.
const W = 1080;
const H = 1920;
const PAD = 90;
const INNER = W - PAD * 2;
const SAFE_TOP = 260;
const SAFE_BOTTOM = 1580;
const C = theme.colors;

const Chip: React.FC<{ text: string }> = ({ text }) => (
  <div style={{ alignSelf: "flex-start", background: C.terminal, color: C.mint, fontFamily: mono, fontWeight: 800, fontSize: 30,
    letterSpacing: 3, padding: "12px 28px", borderRadius: 14, border: `4px solid ${C.ink}`, boxShadow: theme.shadow }}>
    {text.toUpperCase()}
  </div>
);

// center: content block sits mid-screen instead of hugging the top (fewer dead zones).
const Column: React.FC<{ children: React.ReactNode; gap?: number; center?: boolean }> = ({ children, gap = 48, center }) => (
  <div style={{ position: "absolute", left: PAD, right: PAD, top: SAFE_TOP + 60, bottom: H - SAFE_BOTTOM, display: "flex", flexDirection: "column", gap,
    justifyContent: center ? "center" : "flex-start" }}>
    {children}
  </div>
);

const Teaser: React.FC<SlideProps> = ({ slide }) => (
  <Column>
    <Chip text={slide.kicker || "new reel"} />
    <Rich text={slide.headline} accent={slide.accent} size={fit(slide.headline, 112, 70, INNER, 5)} />
    <Card dark style={{ width: 520, height: 520, alignSelf: "center", marginTop: 10, position: "relative", overflow: "hidden",
      display: "flex", alignItems: "center", justifyContent: "center", transform: "rotate(-3deg)", ...darkEdge() }}>
      <div style={{ position: "absolute", top: 24, left: 28, fontFamily: mono, fontSize: 22, color: "#8A8F94" }}>▶ reel</div>
      <div style={{ width: 150, height: 150, borderRadius: 75, background: C.hero, border: `5px solid ${C.ink}`, display: "flex", alignItems: "center", justifyContent: "center" }}>
        <svg width="64" height="64" viewBox="0 0 64 64"><path d="M20 12 L52 32 L20 52 Z" fill="#FFFFFF" stroke={C.ink} strokeWidth={4} strokeLinejoin="round" /></svg>
      </div>
      <div style={{ position: "absolute", bottom: -18, right: -10 }}><Orbit size={190} look={-0.8} /></div>
    </Card>
    <div style={{ marginTop: "auto", display: "flex", alignItems: "center", gap: 22 }}>
      <div style={{ fontFamily: serif, fontStyle: "italic", fontSize: 56, color: C.text, lineHeight: 1.1 }}>{slide.body || "Watch it on my profile"}</div>
      <Arrow size={90} />
    </div>
  </Column>
);

const Value: React.FC<SlideProps> = ({ slide }) => {
  const hasVisual = slide.visual && slide.visual.type !== "none";
  return (
    <Column gap={44} center>
      {slide.kicker && <Chip text={slide.kicker} />}
      <Rich text={slide.headline} accent={slide.accent} size={fit(slide.headline, 96, 64, INNER, 4)} />
      {slide.body && <div style={{ fontFamily: display, fontSize: 44, lineHeight: 1.3, color: C.text, opacity: 0.86 }}>{slide.body}</div>}
      {hasVisual && <div style={{ marginTop: 16 }}><MiniVisual v={slide.visual} width={INNER - 8} scale={1.22} /></div>}
    </Column>
  );
};

const Poll: React.FC<SlideProps> = ({ slide }) => {
  const [a, b] = slide.options || ["Option A", "Option B"];
  const opt = (letter: string, text: string, fill: string) => (
    <Card style={{ width: INNER - 8, padding: "30px 34px", display: "flex", alignItems: "center", gap: 30, background: fill }}>
      <div style={{ width: 96, height: 96, borderRadius: 48, background: C.terminal, color: C.mint, fontFamily: display, fontWeight: 700,
        fontSize: 54, display: "flex", alignItems: "center", justifyContent: "center", flex: "none", border: `4px solid ${C.ink}` }}>{letter}</div>
      <div style={{ fontFamily: display, fontWeight: 700, fontSize: fit(text, 52, 36, 640, 2), color: C.ink, lineHeight: 1.12 }}>{text}</div>
    </Card>
  );
  return (
    <Column gap={44} center>
      <Chip text={slide.kicker || "which one?"} />
      <Rich text={slide.headline} accent={slide.accent} size={fit(slide.headline, 100, 64, INNER, 4)} />
      {opt("A", a, C.card)}
      {opt("B", b, C.mintSoft)}
      <div style={{ marginTop: 30, display: "flex", alignItems: "center", gap: 20 }}>
        <div style={{ fontFamily: serif, fontStyle: "italic", fontSize: 60, color: C.text }}>
          Reply <span style={{ color: C.hero }}>A</span> or <span style={{ color: C.hero }}>B</span>
        </div>
        <Arrow size={84} rotate={90} />
      </div>
    </Column>
  );
};

const Link: React.FC<SlideProps> = ({ slide, handle = "@letagentswork" }) => {
  const kw = (slide.keyword || "").toUpperCase();
  const dm = slide.action === "dm";
  return (
    <Column gap={48} center>
      <Chip text={slide.kicker || (dm ? "free guide" : "your turn")} />
      <Rich text={slide.headline} accent={slide.accent} size={fit(slide.headline, 104, 66, INNER, 4)} />
      <div style={{ fontFamily: serif, fontStyle: "italic", fontSize: 54, color: C.text, lineHeight: 1.15 }}>
        {dm ? <>DM me <span style={{ color: C.hero }}>{kw}</span></> : <>Comment <span style={{ color: C.hero }}>{kw}</span> on the reel</>}
      </div>
      {dm ? (
        <Card style={{ alignSelf: "flex-end", padding: "28px 44px", borderRadius: "40px 40px 8px 40px", background: C.hero }}>
          <span style={{ fontFamily: display, fontWeight: 700, fontSize: 64, color: "#FFFFFF", letterSpacing: 2 }}>{kw}</span>
        </Card>
      ) : (
        <CommentBox keyword={kw} width={INNER - 8} />
      )}
      {slide.body && <div style={{ fontFamily: display, fontSize: 40, lineHeight: 1.3, color: C.text, opacity: 0.86 }}>{slide.body}</div>}
      <div style={{ marginTop: 40, display: "flex", alignItems: "flex-end", justifyContent: "space-between" }}>
        <Pill fill={C.mint} color={C.ink}>{handle}</Pill>
        <Orbit size={210} wave={24} look={-0.5} />
      </div>
    </Column>
  );
};

export const StorySlide: React.FC<SlideProps> = (props) => {
  applyTheme(props.theme === "dark" ? "dark" : "light");
  useFonts();
  const k = props.slide.kind;
  const Body = k === "teaser" || k === "cover" ? Teaser : k === "poll" ? Poll : k === "link" || k === "cta" ? Link : Value;
  return (
    <AbsoluteFill style={{ backgroundColor: C.paper, width: W, height: H, overflow: "hidden" }}>
      <Background />
      <TopBar left="let agents work" top={SAFE_TOP} pad={PAD} />
      <Body {...props} />
      <Grain />
    </AbsoluteFill>
  );
};
