// Veyron's own Remotion entry point (keeps src/Root.tsx untouched): `npx remotion render src/longform/entry.ts LongForm ...`
import { registerRoot } from "remotion";
import { LongFormComposition } from "./Composition";

registerRoot(LongFormComposition);
