// Single source of truth: colours, fonts, easing, springs. Never inline these in components.
import { Easing } from "remotion";

const LIGHT = {
    paper: "#F6F4EE", // cream paper background (reference style)
    dots: "#D9D4C7",
    ink: "#0A0A0A", // Terminal Mint near-black: outlines, text, hard shadows
    card: "#FFFFFF",
    cardAlt: "#EFECE4",
    dim: "#8B877D",
    hero: "#FF3D7F", // brand pink: THE accent, one element per frame
    heroSoft: "#FFD3E1",
    mint: "#3DFFB3", // brand mint: secondary fills only
    mintSoft: "#C9FFE9",
    terminal: "#111315",
    termText: "#EDEDED",
    amber: "#FFB547",
    text: "#0A0A0A", // headline text on the background
    line: "#0A0A0A", // strokes drawn straight on the background
    track: "#EFECE4", // progress bar track
    shadowColor: "#0A0A0A", // hard offset shadows
    wipe: "#0A0A0A",
    wipeAlt: "#2A2A2A",
};

// Dark Terminal Mint variant: near-black paper, light text, mint hard shadows.
const DARK: typeof LIGHT = {
  ...LIGHT,
  paper: "#0A0A0A",
  dots: "#262626",
  dim: "#8C8C8C",
  text: "#EDEDED",
  line: "#EDEDED",
  track: "#222222",
  shadowColor: "#3DFFB3",
  wipe: "#3DFFB3",
  wipeAlt: "#1B1B1B",
};

// Glow look: black space, white cards and lines, ONE orange accent, soft white glow instead of hard offset shadows.
const GLOW: typeof LIGHT = {
  ...DARK,
  paper: "#050506",
  dots: "#1A1A1D",
  hero: "#FF6B2C",
  heroSoft: "#FFDCCB",
  mint: "#FFFFFF",
  mintSoft: "#E9E9EC",
  amber: "#FF9A3D",
  text: "#F4F4F6",
  shadowColor: "rgba(255,255,255,0.10)",
  wipe: "#FFFFFF",
};

export const theme = {
  variant: "light" as "light" | "dark" | "glow",
  colors: { ...LIGHT },
  fonts: { display: "Space Grotesk", serif: "Instrument Serif", mono: "JetBrains Mono" },
  ease: {
    out: Easing.bezier(0.16, 1, 0.3, 1),
    inOut: Easing.bezier(0.83, 0, 0.17, 1),
    in: Easing.bezier(0.7, 0, 0.84, 0),
  },
  spring: {
    snappy: { damping: 14, stiffness: 160, mass: 0.6 },
    smooth: { damping: 20, stiffness: 90, mass: 1 },
    bouncy: { damping: 11, stiffness: 170, mass: 0.7 },
  },
  stroke: 5,
  shadow: "8px 8px 0 #0A0A0A",
  layout: { pad: 96, headlineY: 250, visualTop: 640, visualH: 900, barY: 1690 },
};

// Reels alternate light / dark. Called once at the top of the composition, before anything draws.
export const applyTheme = (variant: "light" | "dark" | "glow") => {
  theme.variant = variant;
  Object.assign(theme.colors, variant === "glow" ? GLOW : variant === "dark" ? DARK : LIGHT);
  theme.shadow = variant === "glow" ? "0 0 46px rgba(255,255,255,0.16)" : `8px 8px 0 ${theme.colors.shadowColor}`;
};
