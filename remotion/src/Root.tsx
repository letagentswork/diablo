import { Composition } from "remotion";
import { CompanyMap } from "./CompanyMap";
import { Glow } from "./Glow";
import { Info } from "./Info";
import { Pipeline } from "./Pipeline";
import { Reel } from "./Reel";
import { Showcase } from "./Showcase";
import type { ReelProps } from "./types";

const demo: ReelProps = {
  fps: 30, audio: null, duration: 4, keyword: "AGENT", handle: "@letagentswork", sfx: false,
  words: [{ w: "Your", s: 0.1, e: 0.3 }, { w: "agents", s: 0.3, e: 0.7, accent: true }, { w: "work.", s: 0.7, e: 1.1 }],
  beats: [{ start: 0, end: 4, section: "demo", counter: "AGENTS 6", first: 0, last: 2, visual: { type: "agents", count: 6, label: "agent hq" } }],
};

const meta = ({ props }: { props: any }) => ({
  durationInFrames: Math.max(30, Math.ceil((props as ReelProps).duration * (props as ReelProps).fps)),
  fps: (props as ReelProps).fps,
});

export const Root: React.FC = () => (
  <>
  <Composition
    id="Pipeline"
    component={Pipeline as any}
    width={1080}
    height={1920}
    fps={30}
    durationInFrames={120}
    defaultProps={{ ...demo, title: "Your agents work while you sleep" }}
    calculateMetadata={meta}
  />
  <Composition
    id="Glow"
    component={Glow as any}
    width={1080}
    height={1920}
    fps={30}
    durationInFrames={120}
    defaultProps={{ ...demo, title: "Your agents work while you sleep" }}
    calculateMetadata={meta}
  />
  <Composition
    id="Info"
    component={Info as any}
    width={1080}
    height={1920}
    fps={30}
    durationInFrames={120}
    defaultProps={{ ...demo, eyebrow: "Free Repo Friday" }}
    calculateMetadata={meta}
  />
  <Composition
    id="Showcase"
    component={Showcase as any}
    width={1080}
    height={1920}
    fps={30}
    durationInFrames={120}
    defaultProps={{ ...demo, eyebrow: "We Built This", title: "We built this site in a day" }}
    calculateMetadata={meta}
  />
  <Composition
    id="CompanyMap"
    component={CompanyMap as any}
    width={1080}
    height={1920}
    fps={30}
    durationInFrames={120}
    defaultProps={{ ...demo, eyebrow: "Company Map", title: "How a 5-person agency runs sales on agents" }}
    calculateMetadata={meta}
  />
  <Composition
    id="Reel"
    component={Reel as any}
    width={1080}
    height={1920}
    fps={30}
    durationInFrames={120}
    defaultProps={demo}
    calculateMetadata={({ props }) => ({
      durationInFrames: Math.max(30, Math.ceil((props as ReelProps).duration * (props as ReelProps).fps)),
      fps: (props as ReelProps).fps,
    })}
  />
  </>
);
