import { Composition, Still, useCurrentFrame } from "remotion";
import { CarouselSlide } from "./stills/CarouselSlide";
import { StorySlide } from "./stills/StorySlide";
import type { DeckProps, SlideProps } from "./stills/types";

// Instagram carousel slides (4:5) and story frames (9:16), in the reel brand style.
// *Slide = one image from props; *Deck = one slide per frame, so a whole deck renders in one
// `remotion render --sequence` call (one bundle) instead of one bundle per slide.
const demoSlide: SlideProps = {
  theme: "light", index: 1, total: 7, handle: "@letagentswork",
  slide: { kind: "cover", kicker: "agent playbook", headline: "5 agents that run my business while I sleep", accent: ["sleep"] },
};
const demoDeck: DeckProps = {
  theme: "light", handle: "@letagentswork",
  slides: [demoSlide.slide, { kind: "cta", headline: "Want the setup?", keyword: "AGENT" }],
};
const storyDemo: SlideProps = {
  theme: "light", handle: "@letagentswork",
  slide: { kind: "teaser", kicker: "new reel", headline: "My inbox answers itself now", accent: ["itself"] },
};

const deckOf = (Slide: React.FC<SlideProps>): React.FC<DeckProps> => (p) => {
  const f = useCurrentFrame();
  const slides = p.slides || [];
  const i = Math.min(slides.length - 1, Math.max(0, f));
  return <Slide slide={slides[i]} theme={p.theme} handle={p.handle} index={i + 1} total={slides.length} />;
};
const CarouselDeck = deckOf(CarouselSlide);
const StoryDeck = deckOf(StorySlide);
const frames = ({ props }: { props: Record<string, unknown> }) => ({
  durationInFrames: Math.max(1, ((props as DeckProps).slides || []).length),
});

export const StillsCompositions: React.FC = () => (
  <>
    <Still id="CarouselSlide" component={CarouselSlide as any} width={1080} height={1350} defaultProps={demoSlide} />
    <Still id="StorySlide" component={StorySlide as any} width={1080} height={1920} defaultProps={storyDemo} />
    <Composition id="CarouselDeck" component={CarouselDeck as any} width={1080} height={1350} fps={1} durationInFrames={2}
      defaultProps={demoDeck} calculateMetadata={frames} />
    <Composition id="StoryDeck" component={StoryDeck as any} width={1080} height={1920} fps={1} durationInFrames={1}
      defaultProps={{ ...demoDeck, slides: [storyDemo.slide] }} calculateMetadata={frames} />
  </>
);
