import { AbsoluteFill } from "remotion";
import { Background, Grain } from "../components/Background";
import { Card, Orbit } from "../components/Characters";
import { applyTheme, theme } from "../theme";
import { Arrow, CommentBox, MiniVisual, Pill, Rich, TopBar, display, fit, mono, serif, useFonts } from "./parts";
import type { SlideProps } from "./types";

// 1080x1350 (4:5). The profile grid crops to 3:4 (~34px off each side), so all text stays inside PAD.
const W = 1080;
const H = 1350;
const PAD = 90;
const INNER = W - PAD * 2;
const C = theme.colors;

const Footer: React.FC<{ handle: string; last: boolean }> = ({ handle, last }) => (
  <div style={{ position: "absolute", left: PAD, right: PAD, bottom: 64, display: "flex", justifyContent: "space-between", alignItems: "center",
    fontFamily: mono, fontSize: 26, color: C.dim }}>
    <span>{handle}</span>
    {!last && <span style={{ display: "flex", alignItems: "center", gap: 10, color: C.text, fontWeight: 700 }}>swipe <Arrow size={34} color={C.text} /></span>}
  </div>
);

const Cover: React.FC<SlideProps> = ({ slide }) => {
  const size = fit(slide.headline, 124, 72, INNER, 5);
  return (
    <>
      <div style={{ position: "absolute", left: PAD, right: PAD, top: 170, display: "flex", flexDirection: "column", gap: 40 }}>
        {slide.kicker && (
          <div style={{ alignSelf: "flex-start", background: C.terminal, color: C.mint, fontFamily: mono, fontWeight: 800, fontSize: 28,
            letterSpacing: 3, padding: "12px 26px", borderRadius: 14, border: `4px solid ${C.ink}`, boxShadow: theme.shadow }}>
            {slide.kicker.toUpperCase()}
          </div>
        )}
        <Rich text={slide.headline} accent={slide.accent} size={size} />
        {slide.body && <div style={{ fontFamily: serif, fontStyle: "italic", fontSize: 46, lineHeight: 1.15, color: C.text, maxWidth: 640 }}>{slide.body}</div>}
      </div>
      <div style={{ position: "absolute", left: PAD, bottom: 150 }}>
        <Pill fill={C.mint} color={C.ink}>Save this for later</Pill>
      </div>
      <div style={{ position: "absolute", right: 80, bottom: 130, transform: "rotate(4deg)" }}>
        <Orbit size={250} look={-0.6} wave={18} />
      </div>
    </>
  );
};

const Point: React.FC<SlideProps> = ({ slide }) => {
  const hasVisual = slide.visual && slide.visual.type !== "none";
  const size = fit(slide.headline, hasVisual ? 76 : 92, 54, INNER, hasVisual ? 3 : 4);
  return (
    <div style={{ position: "absolute", left: PAD, right: PAD, top: 160, bottom: 150, display: "flex", flexDirection: "column", gap: 34 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 24 }}>
        <Card style={{ width: 112, height: 112, borderRadius: 24, display: "flex", alignItems: "center", justifyContent: "center", background: C.mint }}>
          <span style={{ fontFamily: display, fontWeight: 700, fontSize: 64, color: C.ink, letterSpacing: -2 }}>{slide.number ?? 1}</span>
        </Card>
        {slide.kicker && <span style={{ fontFamily: mono, fontSize: 28, color: C.dim }}>// {slide.kicker.toLowerCase()}</span>}
      </div>
      <Rich text={slide.headline} accent={slide.accent} size={size} />
      {slide.body && (
        <div style={{ fontFamily: display, fontWeight: 400, fontSize: hasVisual ? 36 : 44, lineHeight: 1.3, color: C.text, opacity: 0.86 }}>{slide.body}</div>
      )}
      {hasVisual && (
        <div style={{ flex: 1, display: "flex", alignItems: "center", paddingRight: 8 }}>
          <MiniVisual v={slide.visual} width={INNER - 8} />
        </div>
      )}
      {!hasVisual && (
        <div style={{ position: "absolute", right: -10, bottom: -20, transform: "rotate(-4deg)" }}>
          <Orbit size={210} look={-0.7} />
        </div>
      )}
    </div>
  );
};

const Cta: React.FC<SlideProps> = ({ slide, handle = "@letagentswork" }) => {
  const kw = (slide.keyword || "").toUpperCase();
  return (
    <>
      <div style={{ position: "absolute", left: PAD, right: PAD, top: 170, display: "flex", flexDirection: "column", gap: 44 }}>
        <Rich text={slide.headline || "Want the full guide?"} accent={slide.accent} size={fit(slide.headline || "", 100, 64, INNER, 3)} />
        {kw && (
          <>
            <div style={{ fontFamily: serif, fontStyle: "italic", fontSize: 50, color: C.text }}>
              Comment <span style={{ color: C.hero }}>{kw}</span> and I'll DM it to you.
            </div>
            <CommentBox keyword={kw} width={INNER - 8} />
          </>
        )}
        {slide.body && <div style={{ fontFamily: display, fontSize: 38, lineHeight: 1.3, color: C.text, opacity: 0.86 }}>{slide.body}</div>}
      </div>
      <div style={{ position: "absolute", left: PAD, bottom: 150, display: "flex", flexDirection: "column", gap: 26, alignItems: "flex-start" }}>
        <Pill fill={C.card} color={C.ink} size={30}>
          <svg width="30" height="34" viewBox="0 0 30 34"><path d="M4 3 H26 V31 L15 23 L4 31 Z" fill={C.mint} stroke={C.ink} strokeWidth={3.5} strokeLinejoin="round" /></svg>
          Save for later
        </Pill>
        <Pill fill={C.card} color={C.ink} size={30}>+ Follow {handle}</Pill>
      </div>
      <div style={{ position: "absolute", right: 80, bottom: 130 }}>
        <Orbit size={230} wave={24} look={-0.4} />
      </div>
    </>
  );
};

export const CarouselSlide: React.FC<SlideProps> = (props) => {
  applyTheme(props.theme === "dark" ? "dark" : "light");
  useFonts();
  const { slide, index = 1, total = 1, handle = "@letagentswork" } = props;
  const Body = slide.kind === "cover" ? Cover : slide.kind === "cta" ? Cta : Point;
  return (
    <AbsoluteFill style={{ backgroundColor: C.paper, width: W, height: H, overflow: "hidden" }}>
      <Background />
      <TopBar left="let agents work" right={`${String(index).padStart(2, "0")}/${String(total).padStart(2, "0")}`} top={70} pad={PAD} />
      <Body {...props} />
      <Footer handle={handle} last={index >= total} />
      <Grain />
    </AbsoluteFill>
  );
};
