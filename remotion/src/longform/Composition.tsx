// <LongFormComposition /> registers the 16:9 chapter composition. Veyron renders it through
// src/longform/entry.ts; the lead may also add it to src/Root.tsx (see docs/integration/veyron.md).
import { Composition } from "remotion";
import { LongForm, longFormFrames, type LongFormProps } from "../LongForm";

const demo: LongFormProps = {
  fps: 30, audio: null, duration: 4, intro: 1.5, keyword: "AGENT", handle: "@letagentswork", sfx: false,
  series: "full walkthrough", theme: "light",
  chapter: { index: 1, total: 6, title: "Why your inbox needs an agent" },
  words: [{ w: "Your", s: 0.1, e: 0.3 }, { w: "agents", s: 0.3, e: 0.7, accent: true }, { w: "work.", s: 0.7, e: 1.1 }],
  beats: [{ start: 0, end: 4, section: "demo", counter: "CH 1/6", first: 0, last: 2, visual: { type: "agents", count: 6, label: "agent hq" } }],
};

export const LongFormComposition: React.FC = () => (
  <Composition
    id="LongForm"
    component={LongForm as any}
    width={1920}
    height={1080}
    fps={30}
    durationInFrames={165}
    defaultProps={demo}
    calculateMetadata={({ props }) => ({
      durationInFrames: longFormFrames(props as LongFormProps),
      fps: (props as LongFormProps).fps,
    })}
  />
);
