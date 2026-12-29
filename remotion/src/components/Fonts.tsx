import { staticFile } from "remotion";

// Fonts ship with the project (OFL), so renders are identical everywhere. The Telugu file is not here yet (see
// diablo/production/telugu.py); its unicode-range means it is only asked for when a reel has Telugu letters.
// Its weight and style must equal the face above it, or the browser would pick it for English text too.
const telugu = staticFile("fonts/NotoSansTelugu.ttf");
export const fontCss = `
@font-face { font-family: "Space Grotesk"; src: url(${staticFile("fonts/SpaceGrotesk.ttf")}); font-weight: 300 700; }
@font-face { font-family: "Instrument Serif"; src: url(${staticFile("fonts/InstrumentSerif-Italic.ttf")}); font-style: italic; }
@font-face { font-family: "JetBrains Mono"; src: url(${staticFile("fonts/JetBrainsMono.ttf")}); font-weight: 100 800; }
@font-face { font-family: "Space Grotesk"; src: url(${telugu}); font-weight: 300 700; unicode-range: U+0C00-0C7F; }
@font-face { font-family: "Instrument Serif"; src: url(${telugu}); font-style: italic; unicode-range: U+0C00-0C7F; }
@font-face { font-family: "JetBrains Mono"; src: url(${telugu}); font-weight: 100 800; unicode-range: U+0C00-0C7F; }
`;
