import { theme } from "../theme";

const C = theme.colors;
const S = 6;

// Orbit: the original Let Agents Work mascot, a snowy owl in round black glasses,
// oversized black tee and a thin gold chain. Flat vector so he fits the motion-graphics style.
export const Orbit: React.FC<{ size?: number; blink?: number; look?: number; wave?: number }> = ({
  size = 300, blink = 1, look = 0, wave = 0,
}) => (
  <svg viewBox="0 0 300 380" width={size} height={(size * 380) / 300} style={{ overflow: "visible", filter: `drop-shadow(8px 8px 0 ${C.shadowColor})` }}>
    {/* feet */}
    <ellipse cx="112" cy="366" rx="30" ry="12" fill="#FF8A3D" stroke={C.ink} strokeWidth={S} />
    <ellipse cx="188" cy="366" rx="30" ry="12" fill="#FF8A3D" stroke={C.ink} strokeWidth={S} />
    {/* ear tufts */}
    <path d="M70 70 L58 10 L112 52 Z" fill="#FFFFFF" stroke={C.ink} strokeWidth={S} strokeLinejoin="round" />
    <path d="M230 70 L242 10 L188 52 Z" fill="#FFFFFF" stroke={C.ink} strokeWidth={S} strokeLinejoin="round" />
    {/* body blob */}
    <path d="M150 34 C250 34 282 110 278 200 C274 300 236 360 150 360 C64 360 26 300 22 200 C18 110 50 34 150 34 Z"
      fill="#FFFFFF" stroke={C.ink} strokeWidth={S} />
    {/* feather speckles */}
    {[[90, 175], [212, 180], [70, 220], [228, 228]].map(([x, y], i) => (
      <path key={i} d={`M${x - 8} ${y} q8 8 16 0`} stroke="#B9B4A8" strokeWidth={4} fill="none" strokeLinecap="round" />
    ))}
    {/* oversized black tee */}
    <path d="M40 248 C70 232 110 236 150 240 C190 236 230 232 260 248 C262 300 236 356 150 358 C64 356 38 300 40 248 Z"
      fill={C.ink} />
    {/* gold chain */}
    <path d="M104 246 Q150 300 196 246" stroke={C.amber} strokeWidth={6} fill="none" strokeLinecap="round" strokeDasharray="2 9" />
    <circle cx="150" cy="282" r="9" fill={C.amber} stroke={C.ink} strokeWidth={3} />
    {/* wings */}
    <path d="M28 190 C4 230 12 280 44 300" stroke={C.ink} strokeWidth={S} fill="#F0EEE8" />
    <g transform={`rotate(${-wave} 268 196)`}>
      <path d="M272 190 C296 230 288 280 256 300" stroke={C.ink} strokeWidth={S} fill="#F0EEE8" />
    </g>
    {/* face disc */}
    <ellipse cx="112" cy="140" rx="58" ry="56" fill="#F2F0EA" />
    <ellipse cx="188" cy="140" rx="58" ry="56" fill="#F2F0EA" />
    {/* eyes */}
    {[112, 188].map((x) => (
      <g key={x} transform={`translate(${x} 140) scale(1 ${blink})`}>
        <circle r="34" fill={C.amber} stroke={C.ink} strokeWidth={4} />
        <circle cx={look * 8} cy="2" r="15" fill={C.ink} />
        <circle cx={look * 8 + 6} cy="-6" r="5" fill="#FFFFFF" />
      </g>
    ))}
    {/* round black glasses */}
    <circle cx="112" cy="140" r="45" fill="none" stroke={C.ink} strokeWidth={10} />
    <circle cx="188" cy="140" r="45" fill="none" stroke={C.ink} strokeWidth={10} />
    <path d="M150 134 Q150 126 150 134" stroke={C.ink} strokeWidth={10} />
    <line x1="140" y1="132" x2="160" y2="132" stroke={C.ink} strokeWidth={8} strokeLinecap="round" />
    {/* beak */}
    <path d="M138 182 L162 182 L150 206 Z" fill="#FF8A3D" stroke={C.ink} strokeWidth={4} strokeLinejoin="round" />
  </svg>
);

// Small agent bot used for "agents at work" visuals.
export const Bot: React.FC<{ size?: number; fill?: string; blink?: number }> = ({ size = 90, fill = C.mint, blink = 1 }) => (
  <svg viewBox="0 0 100 110" width={size} height={size * 1.1} style={{ overflow: "visible", filter: `drop-shadow(4px 4px 0 ${C.shadowColor})` }}>
    <line x1="50" y1="18" x2="50" y2="4" stroke={C.ink} strokeWidth={5} />
    <circle cx="50" cy="4" r="6" fill={C.hero} stroke={C.ink} strokeWidth={3} />
    <rect x="10" y="18" width="80" height="66" rx="20" fill={fill} stroke={C.ink} strokeWidth={5} />
    <rect x="22" y="32" width="56" height="34" rx="12" fill="#FFFFFF" stroke={C.ink} strokeWidth={4} />
    {[38, 62].map((x) => (
      <ellipse key={x} cx={x} cy="49" rx="6" ry={7 * blink} fill={C.ink} />
    ))}
    <rect x="30" y="84" width="40" height="18" rx="6" fill={C.ink} />
  </svg>
);

// White card with ink outline and hard offset shadow (the reference's core building block).
export const Card: React.FC<{ style?: React.CSSProperties; children?: React.ReactNode; dark?: boolean }> = ({ style, children, dark }) => (
  <div
    style={{
      background: dark ? C.terminal : C.card, border: `${theme.stroke}px solid ${C.ink}`, borderRadius: 26,
      boxShadow: theme.shadow, ...style,
    }}
  >
    {children}
  </div>
);
