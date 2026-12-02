// Built-in demo site drawn in JSX, used when no site HTML came with the props. Same grid as the Python template:
// 1280px wide, every section exactly SECTION_H tall, so the reel's scroll maths is identical.
import { theme } from "../theme";

export const SECTION_H = 1000;

export type Biz = {
  name: string; kind: string; city: string; tagline: string; sections: string[]; items: string[];
  colors: { bg: string; ink: string; accent: string };
};

export const DEFAULT_BIZ: Biz = {
  name: "Bloom & Brew", kind: "café", city: "Pune", tagline: "Slow coffee, fresh flowers, long mornings.",
  sections: ["Home", "Menu", "Table booking", "Gallery", "Visit us"], items: ["Pour-over", "Rose latte", "Masala toast", "Cold brew tonic"],
  colors: { bg: "#FFF8F1", ink: "#2B1D14", accent: "#D9725B" },
};

const has = (s: string, keys: string[]) => keys.some((k) => s.toLowerCase().includes(k));

const Section: React.FC<{ i: number; name: string; b: Biz }> = ({ i, name, b }) => {
  const { bg, ink, accent } = b.colors;
  const base: React.CSSProperties = { height: SECTION_H, padding: "90px 110px", boxSizing: "border-box", position: "relative",
    overflow: "hidden", background: i % 2 ? "#FFFFFF" : bg, color: ink };
  const k = <div style={{ fontSize: 18, letterSpacing: 4, textTransform: "uppercase", opacity: 0.6, marginBottom: 24 }}>
    {String(i + 1).padStart(2, "0")} / {name}</div>;
  const h2 = <div style={{ fontSize: 72, fontWeight: 700, letterSpacing: -2, marginBottom: 60 }}>{name}</div>;
  const btn = (t: string, ghost = false): React.ReactNode => (
    <div style={{ display: "inline-block", background: ghost ? "transparent" : accent, color: ghost ? ink : "#fff", fontWeight: 700,
      fontSize: 24, padding: "22px 40px", borderRadius: 999, border: ghost ? `2px solid ${ink}` : "none", marginRight: 16 }}>{t}</div>
  );
  if (i === 0) {
    return (
      <div style={{ ...base, background: `radial-gradient(circle at 78% 38%, ${accent}33, transparent 46%), ${bg}` }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", fontSize: 22, marginBottom: 120 }}>
          <b style={{ fontSize: 30 }}>{b.name}</b>
          <div style={{ display: "flex", gap: 40, opacity: 0.7 }}>{b.sections.slice(1, 5).map((s) => <span key={s}>{s}</span>)}</div>
          <div style={{ background: accent, color: "#fff", fontWeight: 700, fontSize: 18, padding: "14px 26px", borderRadius: 999 }}>Book now</div>
        </div>
        <div style={{ maxWidth: 700, position: "relative", zIndex: 1 }}>
          <div style={{ fontSize: 18, letterSpacing: 4, textTransform: "uppercase", opacity: 0.6, marginBottom: 24 }}>{b.kind} · {b.city}</div>
          <div style={{ fontFamily: theme.fonts.serif, fontStyle: "italic", fontSize: 104, lineHeight: 1, marginBottom: 30 }}>{b.tagline}</div>
          <div style={{ fontSize: 28, opacity: 0.75, marginBottom: 50, lineHeight: 1.4 }}>Welcome to {b.name}. Everything you need, one tap away.</div>
          {btn("Book a visit")}{btn(`See ${(b.sections[1] || "more").toLowerCase()}`, true)}
        </div>
        <div style={{ position: "absolute", right: 90, top: 250, width: 440, height: 560, borderRadius: "220px 220px 40px 40px",
          background: `linear-gradient(140deg, ${accent}, ${ink})`, opacity: 0.9 }} />
      </div>
    );
  }
  if (has(name, ["form", "book", "appoint", "reserve", "order", "trial", "request"])) {
    const field = (l: string, v: string) => (
      <div style={{ fontSize: 20 }}>{l}<div style={{ marginTop: 10, border: `2px solid ${ink}22`, borderRadius: 16, padding: "18px 22px",
        fontSize: 24, background: "#fff" }}>{v}</div></div>
    );
    return (
      <div style={{ ...base, background: ink, color: bg }}>{k}{h2}
        <div style={{ background: bg, color: ink, borderRadius: 32, padding: 50, maxWidth: 760, display: "grid", gap: 26 }}>
          {field("Your name", "Priya")}{field("Phone", "+91 ·····")}{field("Date", "Saturday, 10:30 am")}
          <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>{b.items.map((x, j) => (
            <span key={x} style={{ border: `2px solid ${accent}`, borderRadius: 999, padding: "10px 18px", fontWeight: 600, fontSize: 20,
              background: j ? "transparent" : accent, color: j ? accent : "#fff" }}>{x}</span>))}</div>
          <div style={{ background: accent, color: "#fff", fontWeight: 700, fontSize: 24, padding: "22px 40px", borderRadius: 999, textAlign: "center" }}>Confirm booking</div>
        </div>
      </div>
    );
  }
  if (has(name, ["gallery", "lookbook", "before", "rides", "clinic", "day with", "work"])) {
    return (
      <div style={base}>{k}{h2}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 24 }}>
          {Array.from({ length: 6 }).map((_, j) => <div key={j} style={{ height: 300, borderRadius: 26,
            background: `linear-gradient(${40 + 50 * j}deg, ${accent}, ${j % 2 ? ink : bg})` }} />)}
        </div>
      </div>
    );
  }
  if (has(name, ["visit", "contact", "find"])) {
    return (
      <div style={base}>{k}{h2}
        <div style={{ display: "grid", gridTemplateColumns: "1.2fr 1fr", gap: 60, alignItems: "center", fontSize: 26 }}>
          <div style={{ height: 560, borderRadius: 30, position: "relative",
            background: `repeating-linear-gradient(45deg, ${bg}, ${bg} 22px, ${accent}22 22px, ${accent}22 44px)` }}>
            <div style={{ position: "absolute", left: "46%", top: "40%", width: 54, height: 54, borderRadius: "50% 50% 50% 0",
              transform: "rotate(-45deg)", background: accent }} />
          </div>
          <div><div style={{ fontSize: 64, fontWeight: 700, marginBottom: 20 }}>{b.city}</div>
            <p>Open daily · 8 am to 9 pm</p><p>Call or WhatsApp anytime</p>{btn("Get directions")}</div>
        </div>
      </div>
    );
  }
  return (
    <div style={base}>{k}{h2}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 34 }}>
        {b.items.slice(0, 4).map((x) => (
          <div key={x} style={{ background: "#fff", border: `1px solid ${ink}18`, borderRadius: 28, padding: 40, boxShadow: `0 20px 50px ${ink}14` }}>
            <div style={{ width: 44, height: 44, borderRadius: 22, border: `3px solid ${accent}` }} />
            <div style={{ fontSize: 32, fontWeight: 700, margin: "20px 0 10px" }}>{x}</div>
            <div style={{ fontSize: 21, opacity: 0.65 }}>Made with care, every single time.</div>
            <div style={{ color: accent, fontWeight: 700, fontSize: 20, marginTop: 18 }}>Learn more →</div>
          </div>
        ))}
      </div>
    </div>
  );
};

export const MockSite: React.FC<{ b: Biz }> = ({ b }) => (
  <div style={{ width: 1280, fontFamily: theme.fonts.display, background: b.colors.bg }}>
    {b.sections.map((s, i) => <Section key={i} i={i} name={s} b={b} />)}
  </div>
);
