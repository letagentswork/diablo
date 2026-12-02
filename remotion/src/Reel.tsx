import { AbsoluteFill, Audio, Sequence, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Background, Grain } from "./components/Background";
import { Chrome } from "./components/Chrome";
import { fontCss } from "./components/Fonts";
import { Headline } from "./components/Headline";
import { Transition } from "./components/Transition";
import { VISUALS } from "./visuals";
import { breathe, ease, enter } from "./anim";
import { Orbit } from "./components/Characters";
import { applyTheme, theme } from "./theme";
import type { Beat, ReelProps } from "./types";

const TRANS = 16; // frames per section wipe

// Small Orbit presenter in the lower-left of every scene where he isn't the main visual.
const MiniOrbit: React.FC<{ beatStart: number }> = ({ beatStart }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = enter(f, fps, 6, "bouncy");
  const hop = Math.max(0, Math.sin(Math.min(Math.PI, ((f - beatStart) / 10) * Math.PI))) * 18;
  return (
    <div style={{ position: "absolute", left: 70, top: 1452, transform: `translateY(${(1 - p) * 260 - hop + breathe(f, 3, 0.1)}px)` }}>
      <Orbit size={118} blink={f % 80 < 4 ? 0.1 : 1} look={Math.sin(f * 0.05)} />
    </div>
  );
};

// Wraps a visual with a fast exit so nothing just disappears.
const VisualSlot: React.FC<{ beat: Beat; dur: number }> = ({ beat, dur }) => {
  const f = useCurrentFrame();
  const out = ease(f, [dur - 8, dur], [0, 1], theme.ease.in);
  const V = VISUALS[beat.visual?.type] || VISUALS.orbit;
  return (
    <AbsoluteFill style={{ opacity: 1 - out, transform: `translateY(${-out * 40}px) scale(${1 - out * 0.06})` }}>
      <V v={beat.visual || { type: "orbit" }} dur={dur} />
    </AbsoluteFill>
  );
};

export const Reel: React.FC<ReelProps> = (props) => {
  applyTheme(props.theme === "dark" ? "dark" : "light");
  const { fps, durationInFrames } = useVideoConfig();
  const f = useCurrentFrame();
  const t = f / fps;
  const beats = props.beats;
  const active = beats.findIndex((b, i) => t >= b.start && (i === beats.length - 1 || t < beats[i + 1].start));
  const beat = beats[Math.max(0, active)];
  const beatWords = props.words.slice(beat.first, beat.last + 1);
  const counterAt = Math.round(beat.start * fps);
  // a wipe marks each new section
  const cuts = beats.map((b, i) => (i > 0 && b.section !== beats[i - 1].section ? Math.round(b.start * fps) : -1)).filter((x) => x > 0);

  return (
    <AbsoluteFill style={{ backgroundColor: theme.colors.paper }}>
      <style>{fontCss}</style>
      <Background />
      {beats.map((b, i) => {
        const from = Math.round(b.start * fps);
        const to = i === beats.length - 1 ? durationInFrames : Math.round(beats[i + 1].start * fps);
        return (
          <Sequence key={i} from={from} durationInFrames={Math.max(1, to - from)} layout="none">
            <VisualSlot beat={b} dur={Math.max(1, to - from)} />
          </Sequence>
        );
      })}
      {!["orbit", "agents", "flow"].includes(beat.visual?.type) && <MiniOrbit beatStart={counterAt} />}
      <Headline words={beatWords} />
      <Chrome section={beat.section} counter={beat.counter} counterAt={counterAt} total={durationInFrames} />
      {cuts.map((c, i) => (
        <Sequence key={`t${i}`} from={c - TRANS / 2} durationInFrames={TRANS} layout="none">
          <AbsoluteFill><Transition kind={i} len={TRANS} /></AbsoluteFill>
        </Sequence>
      ))}
      <Grain />
      {props.audio && <Audio src={staticFile(props.audio)} />}
      {props.music && (
        <Audio
          src={staticFile(`music/${props.music}`)}
          loop
          volume={(fr) => {
            // music bed: full between lines, dipped under the voice, faded in and out
            const s = fr / fps;
            const talking = props.words.some((w) => s >= w.start - 0.15 && s <= w.end + 0.3);
            const edge = Math.min(1, fr / (fps * 0.6), (durationInFrames - fr) / (fps * 1.2));
            return Math.max(0, edge) * (talking ? 0.07 : 0.22);
          }}
        />
      )}
      {props.sfx && beats.map((b, i) => (
        <Sequence key={`p${i}`} from={Math.max(0, Math.round(b.start * fps) - 2)} durationInFrames={20} layout="none">
          <Audio src={staticFile("sfx/pop.wav")} volume={0.35} />
        </Sequence>
      ))}
      {props.sfx && cuts.map((c, i) => (
        <Sequence key={`w${i}`} from={Math.max(0, c - TRANS / 2 - 3)} durationInFrames={24} layout="none">
          <Audio src={staticFile("sfx/whoosh.wav")} volume={0.4} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
