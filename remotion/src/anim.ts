import { interpolate, spring } from "remotion";
import { theme } from "./theme";

// Entrance: spring progress 0..1 starting at frame `at`.
export const enter = (frame: number, fps: number, at = 0, cfg: keyof typeof theme.spring = "snappy") =>
  spring({ frame: frame - at, fps, config: theme.spring[cfg] });

// Clamped, eased interpolation (linear is never used).
export const ease = (frame: number, input: [number, number], output: [number, number], e = theme.ease.out) =>
  interpolate(frame, input, output, { easing: e, extrapolateLeft: "clamp", extrapolateRight: "clamp" });

// Standard entrance style: opacity + rise + scale together.
export const pop = (p: number, rise = 40) => ({
  opacity: Math.min(1, p * 1.4),
  transform: `translateY(${(1 - p) * rise}px) scale(${0.85 + 0.15 * p})`,
});

// Idle breathing for anything that stays on screen.
export const breathe = (frame: number, amp = 6, speed = 0.06, phase = 0) => Math.sin(frame * speed + phase) * amp;
