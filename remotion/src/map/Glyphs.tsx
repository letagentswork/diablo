// Line-drawn glyphs for the Company Map (original, blueprint style: stroke only, round caps).
const P: Record<string, string[]> = {
  sales: ["M3 17l6-6 4 4 8-8", "M14 7h7v7"],
  support: ["M4 5h16v11H10l-6 4z", "M8 10h8"],
  bookings: ["M4 6h16v14H4z", "M4 10h16", "M8 3v5", "M16 3v5", "M8 14h3"],
  invoices: ["M6 3h9l4 4v14H6z", "M15 3v4h4", "M9 12h7", "M9 16h5"],
  marketing: ["M3 10v4l3 1 9 5V4L6 9z", "M18 9.5a3 3 0 0 1 0 5", "M6 15l1 5"],
  ops: ["M4 6h16", "M4 12h16", "M4 18h16", "M9 4v4", "M15 10v4", "M7 16v4"],
  inbox: ["M3 13l3-8h12l3 8v6H3z", "M3 13h5l1 3h6l1-3h5"],
  star: ["M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"],
  bell: ["M6 16V11a6 6 0 0 1 12 0v5l2 2H4z", "M10 21h4"],
  up: ["M12 20V5", "M6 11l6-6 6 6", "M5 20h14"],
  list: ["M9 6h11", "M9 12h11", "M9 18h11", "M4 6h1", "M4 12h1", "M4 18h1"],
  box: ["M3 7l9-4 9 4v10l-9 4-9-4z", "M3 7l9 4 9-4", "M12 11v10"],
  chart: ["M4 20V4", "M4 20h16", "M8 16v-4", "M12 16V8", "M16 16v-6"],
  bulb: ["M9 18h6", "M10 21h4", "M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z"],
  pen: ["M4 20l4-1 11-11-3-3L5 16z", "M14 6l3 3"],
  bolt: ["M13 3L5 13h6l-1 8 8-10h-6z"],
  doc: ["M6 3h9l4 4v14H6z", "M9 12h7", "M9 16h7"],
};

const AGENT_KEYS: [RegExp, string][] = [
  [/catch|lead|inbox|sort|intake/i, "inbox"], [/qualif|score|review|rate/i, "star"],
  [/quote|invoice|receipt|contract|proposal/i, "doc"], [/follow|remind|chase|nudge|alert/i, "bell"],
  [/answer|reply|bot|chat|support|dm/i, "support"], [/escalat|hand/i, "up"],
  [/slot|schedul|calendar|shift|rota|book/i, "bookings"], [/wait|list|queue/i, "list"],
  [/stock|order|supply|inventory/i, "box"], [/brief|report|month|summary|analyt/i, "chart"],
  [/idea|research|find/i, "bulb"], [/post|draft|write|copy/i, "pen"],
];
const CYCLE = ["bolt", "support", "doc", "bell", "chart"];

export const deptGlyph = (icon: string, name: string) => {
  const k = (icon || name || "").toLowerCase();
  if (P[k]) return k;
  const hit = Object.keys(P).find((g) => k.includes(g) || (name || "").toLowerCase().includes(g));
  if (hit) return hit;
  const m = AGENT_KEYS.find(([re]) => re.test(`${icon} ${name}`));
  return m ? m[1] : "";
};

export const agentGlyph = (name: string, job: string, i: number) => {
  const m = AGENT_KEYS.find(([re]) => re.test(name)) || AGENT_KEYS.find(([re]) => re.test(job));
  return m ? m[1] : CYCLE[i % CYCLE.length];
};

export const Glyph: React.FC<{ g: string; size: number; color: string; label?: string; w?: number }> = ({ g, size, color, label, w = 1.8 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={w} strokeLinecap="round" strokeLinejoin="round">
    {P[g] ? P[g].map((d, i) => <path key={i} d={d} />) : (
      <>
        <circle cx={12} cy={12} r={9} />
        <text x={12} y={16.2} textAnchor="middle" fontSize={11} fill={color} stroke="none" fontFamily="Space Grotesk" fontWeight={700}>
          {(label || "?").slice(0, 1).toUpperCase()}
        </text>
      </>
    )}
  </svg>
);
