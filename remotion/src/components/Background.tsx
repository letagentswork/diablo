import { AbsoluteFill, useCurrentFrame } from "remotion";
import { theme } from "../theme";

// Paper + dot grid + scattered pink "+" marks that drift slowly. Never a flat background.
const MARKS = Array.from({ length: 26 }, (_, i) => ({
  x: (i * 389) % 1040 + 20,
  y: (i * 613) % 1880 + 20,
  s: 18 + ((i * 7) % 10),
  o: 0.25 + ((i * 13) % 10) / 30,
}));

export const Background: React.FC = () => {
  const f = useCurrentFrame();
  const drift = (f * 0.15) % 36;
  return (
    <AbsoluteFill style={{ backgroundColor: theme.colors.paper }}>
      <AbsoluteFill
        style={{
          backgroundImage: `radial-gradient(${theme.colors.dots} 2.2px, transparent 2.4px)`,
          backgroundSize: "36px 36px",
          backgroundPosition: `${drift}px ${drift}px`,
          opacity: 0.9,
        }}
      />
      {MARKS.map((m, i) => (
        <div
          key={i}
          style={{
            position: "absolute",
            left: m.x,
            top: m.y + Math.sin(f * 0.03 + i) * 6,
            color: theme.colors.hero,
            opacity: m.o,
            fontFamily: theme.fonts.mono,
            fontSize: m.s,
            fontWeight: 700,
          }}
        >
          +
        </div>
      ))}
    </AbsoluteFill>
  );
};

// Top layer: fine grain + soft vignette (grade and texture).
export const Grain: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <svg width="100%" height="100%" style={{ position: "absolute", opacity: 0.09, mixBlendMode: "multiply" }}>
        <filter id="g">
          <feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves="2" seed={f % 8} />
          <feColorMatrix type="saturate" values="0" />
        </filter>
        <rect width="100%" height="100%" filter="url(#g)" />
      </svg>
      <AbsoluteFill style={{ background: "radial-gradient(ellipse at center, transparent 60%, rgba(60,50,30,0.16) 100%)" }} />
    </AbsoluteFill>
  );
};
