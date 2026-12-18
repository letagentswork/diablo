export type Word = { w: string; s: number; e: number; accent?: boolean };
export type Visual = { type: string; [k: string]: any };
export type Beat = { start: number; end: number; section: string; counter: string; visual: Visual; first: number; last: number; label?: string };
export type ReelProps = {
  fps: number;
  audio: string | null;
  duration: number; // seconds
  words: Word[];
  beats: Beat[];
  keyword: string;
  handle: string;
  sfx: boolean;
  theme?: "light" | "dark";
  eyebrow?: string; // small series name above the words (Info style)
  title?: string; // the reel's hook title (Pipeline style keeps it on screen)
  site?: string; // Showcase style: a self-contained demo site HTML in public/ (staticFile name)
  extra?: Record<string, any>; // series-specific data (e.g. the Company Map's departments)
  music_beats?: number[]; // Countach's beat grid on the reel's clock (seconds); empty = no music bed
};
