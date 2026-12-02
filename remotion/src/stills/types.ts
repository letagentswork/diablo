// Props for Instagram carousel slides (1080x1350) and story frames (1080x1920).
export type Mini =
  | { type: "checklist"; title?: string; items: string[] }
  | { type: "terminal"; command: string; lines?: string[]; result?: string }
  | { type: "compare"; left: { label: string; value: string }; right: { label: string; value: string } }
  | { type: "stat"; value: string; label?: string }
  | { type: "flow"; nodes: string[] }
  | { type: "none" };

export type Slide = {
  kind: "cover" | "point" | "cta" | "teaser" | "poll" | "link";
  kicker?: string; // small mono label above the headline
  headline: string;
  accent?: string[]; // words drawn in pink italic serif (max 2)
  body?: string;
  number?: number; // point slides
  visual?: Mini;
  options?: [string, string]; // poll
  keyword?: string; // cta / link: comment keyword
  action?: "comment" | "dm"; // link: comment the keyword or DM it
  // ToolsDeck (series tools): real GitHub facts for the drawn repo card, the paid tool it replaces, the issue number
  repo?: { repo?: string; about?: string; stars?: number; lang?: string; license?: string; topics?: string[] };
  replaces?: string;
  issue?: number;
};

export type SlideProps = {
  slide: Slide;
  theme?: "light" | "dark";
  handle?: string;
  index?: number; // 1-based position in the deck
  total?: number;
};

export type DeckProps = { slides: Slide[]; theme?: "light" | "dark"; handle?: string };
