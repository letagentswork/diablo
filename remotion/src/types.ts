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
  music?: string | null; // a track in public/music: dips under the voice
  theme?: "light" | "dark";
  title?: string; // the reel's hook title (Pipeline style keeps it on screen)
};
