import { staticFile } from "remotion";

// Fonts ship with the project (OFL), so renders are identical everywhere.
export const fontCss = `
@font-face { font-family: "Space Grotesk"; src: url(${staticFile("fonts/SpaceGrotesk.ttf")}); font-weight: 300 700; }
@font-face { font-family: "Instrument Serif"; src: url(${staticFile("fonts/InstrumentSerif-Italic.ttf")}); font-style: italic; }
@font-face { font-family: "JetBrains Mono"; src: url(${staticFile("fonts/JetBrainsMono.ttf")}); font-weight: 100 800; }
`;
