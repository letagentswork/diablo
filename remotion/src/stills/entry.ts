// Stand-alone entry for the Instagram stills, so carousel.py can render them without touching
// the reel bundle (src/index.ts). The same compositions can also be added to Root.tsx for Studio.
import { registerRoot } from "remotion";
import { StillsCompositions } from "../StillsRoot";

registerRoot(StillsCompositions);
