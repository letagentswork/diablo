import { Composition } from "remotion";
import { StillsCompositions } from "../StillsRoot";
import { ToolsDeck } from "./ToolsSlide";
import type { DeckProps } from "./types";

// The stills root plus the "10 Free Tools" editorial deck (one slide per frame, like CarouselDeck).
const demo: DeckProps = {
  theme: "dark", handle: "@letagentswork",
  slides: [
    { kind: "cover", headline: "10 free tools to automate your inbox", accent: ["free"], issue: 1 },
    { kind: "point", number: 1, headline: "n8n", body: "Connects your apps and runs the busywork for you.", replaces: "Zapier",
      repo: { repo: "n8n-io/n8n", about: "Workflow automation platform with native AI capabilities.", stars: 150000, lang: "TypeScript",
        license: "NOASSERTION", topics: ["automation", "workflow"] } },
    { kind: "cta", headline: "Want the setup guide?", keyword: "GUIDE" },
  ],
};
const frames = ({ props }: { props: Record<string, unknown> }) => ({
  durationInFrames: Math.max(1, ((props as DeckProps).slides || []).length),
});

export const StillsWithTools: React.FC = () => (
  <>
    <StillsCompositions />
    <Composition id="ToolsDeck" component={ToolsDeck as any} width={1080} height={1350} fps={1} durationInFrames={3}
      defaultProps={demo} calculateMetadata={frames} />
  </>
);
