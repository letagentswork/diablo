// LongForm: one 1920x1080 chapter of a Let Agents Work long video (Veyron renders each chapter
// separately, then joins them with ffmpeg). Reuses the reel visuals, theme, fonts and Orbit.
import { AbsoluteFill, Audio, Sequence, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Background } from "./components/Background";
import { fontCss } from "./components/Fonts";
import { VISUALS } from "./visuals";
import { ease } from "./anim";
import { applyTheme, theme } from "./theme";
import { ChapterCard, LongChrome, MiniOrbit16, SideCaption, Wipe16 } from "./longform/parts";
import type { Beat, Word } from "./types";

export type LongFormProps = {
  fps: number;
  audio: string | null;
  duration: number; // seconds of narration (after the title card)
  intro: number; // seconds of chapter title card before the narration starts
  words: Word[];
  beats: Beat[];
  keyword: string;
  handle: string;
  sfx: boolean;
  theme?: "light" | "dark";
  series: string;
  chapter: { index: number; total: number; title: string };
};

const TRANS = 16;

// The reel visuals are laid out for a 1080-wide stage at y 640..1540; shift that stage to the right half.
const RightStage: React.FC<{ beat: Beat; dur: number }> = ({ beat, dur }) => {
  const f = useCurrentFrame();
  const out = ease(f, [dur - 8, dur], [0, 1], theme.ease.in);
  const V = VISUALS[beat.visual?.type] || VISUALS.orbit;
  return (
    <div style={{ position: "absolute", left: 820, top: 90 - theme.layout.visualTop, width: 1080,
      height: theme.layout.visualTop + theme.layout.visualH, opacity: 1 - out,
      transform: `translateY(${-out * 40}px) scale(${0.86 - out * 0.05})`,
      transformOrigin: `540px ${theme.layout.visualTop + theme.layout.visualH / 2}px` }}>
      <V v={beat.visual || { type: "orbit" }} dur={dur} />
    </div>
  );
};

const Body: React.FC<LongFormProps & { frames: number }> = (props) => {
  const { fps } = useVideoConfig();
  const f = useCurrentFrame();
  const t = f / fps;
  const beats = props.beats;
  const active = beats.findIndex((b, i) => t >= b.start && (i === beats.length - 1 || t < beats[i + 1].start));
  const beat = beats[Math.max(0, active)];
  const words = props.words.slice(beat.first, beat.last + 1);
  const counterAt = Math.round(beat.start * fps);
  const cuts = beats.map((b, i) => (i > 0 ? Math.round(b.start * fps) : -1)).filter((x) => x > 0);
  return (
    <AbsoluteFill>
      {beats.map((b, i) => {
        const from = Math.round(b.start * fps);
        const to = i === beats.length - 1 ? props.frames : Math.round(beats[i + 1].start * fps);
        return (
          <Sequence key={i} from={from} durationInFrames={Math.max(1, to - from)} layout="none">
            <RightStage beat={b} dur={Math.max(1, to - from)} />
          </Sequence>
        );
      })}
      {!["orbit", "agents", "flow"].includes(beat.visual?.type) && <MiniOrbit16 beatStart={counterAt} />}
      <SideCaption words={words} />
      <LongChrome section={beat.section} counter={beat.counter} counterAt={counterAt} total={props.frames}
        chapter={props.chapter.index} chapters={props.chapter.total} handle={props.handle} />
      {props.audio && <Audio src={staticFile(props.audio)} />}
      {props.sfx && cuts.map((c, i) => (
        <Sequence key={`p${i}`} from={Math.max(0, c - 2)} durationInFrames={20} layout="none">
          <Audio src={staticFile("sfx/pop.wav")} volume={0.3} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};

export const LongForm: React.FC<LongFormProps> = (props) => {
  applyTheme(props.theme === "dark" ? "dark" : "light");
  const { fps, durationInFrames } = useVideoConfig();
  const intro = Math.round((props.intro || 0) * fps);
  return (
    <AbsoluteFill style={{ backgroundColor: theme.colors.paper }}>
      <style>{fontCss}</style>
      <Background />
      {intro > 0 && (
        <Sequence from={0} durationInFrames={intro + TRANS / 2} layout="none">
          <ChapterCard index={props.chapter.index} total={props.chapter.total} title={props.chapter.title}
            series={props.series} len={intro + TRANS / 2} />
        </Sequence>
      )}
      <Sequence from={intro} durationInFrames={Math.max(1, durationInFrames - intro)} layout="none">
        <Body {...props} frames={Math.max(1, durationInFrames - intro)} />
      </Sequence>
      {intro > 0 && (
        <Sequence from={intro - TRANS / 2} durationInFrames={TRANS} layout="none">
          <Wipe16 len={TRANS} kind={props.chapter.index} />
        </Sequence>
      )}
      {props.sfx && intro > 0 && (
        <Sequence from={Math.max(0, intro - TRANS / 2 - 3)} durationInFrames={24} layout="none">
          <Audio src={staticFile("sfx/whoosh.wav")} volume={0.4} />
        </Sequence>
      )}
      {/* vignette only: the reel's SVG noise grain costs ~2x render time at 1920x1080 */}
      <AbsoluteFill style={{ pointerEvents: "none", background: "radial-gradient(ellipse at center, transparent 62%, rgba(60,50,30,0.14) 100%)" }} />
    </AbsoluteFill>
  );
};

export const longFormFrames = (p: LongFormProps) => Math.max(30, Math.ceil(((p.intro || 0) + p.duration) * p.fps));
