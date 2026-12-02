// Company Map data: props.extra, cleaned; if it's empty, a sensible map from the beats so a render never breaks.
import type { Beat, ReelProps } from "../types";

export type Dept = { name: string; icon: string };
export type Agent = { name: string; job: string; metric: string };
export type MapData = { company: string; kind: string; departments: Dept[]; focus: number; agents: Agent[]; total: string };

const s = (x: any, n: number) => (x === undefined || x === null ? "" : String(x)).replace(/\s+/g, " ").trim().slice(0, n);
const FALLBACK = ["Sales", "Support", "Bookings", "Invoices", "Marketing", "Ops"];
const words = (x: string, n: number) => (x.length <= n ? x : x.slice(0, n).replace(/\s+\S*$/, ""));

export const mapData = (props: ReelProps): MapData => {
  const e = props.extra && typeof props.extra === "object" ? props.extra : {};
  const beats: Beat[] = props.beats || [];
  let departments: Dept[] = (Array.isArray(e.departments) ? e.departments : [])
    .map((d: any) => (typeof d === "string" ? { name: s(d, 16), icon: "" } : { name: s(d?.name, 16), icon: s(d?.icon, 16) }))
    .filter((d: Dept) => d.name);
  let focusName = s(e.focus, 16);
  if (!departments.length) {
    // derive: a generic small-business map; the focus is the department the reel talks about (else the first)
    departments = FALLBACK.map((n) => ({ name: n, icon: n.toLowerCase() }));
    const text = `${props.title || ""} ${props.keyword || ""} ${beats.map((b) => b.section).join(" ")}`.toLowerCase();
    focusName = focusName || FALLBACK.find((n) => text.includes(n.toLowerCase().replace(/s$/, ""))) || FALLBACK[0];
  }
  if (focusName && !departments.slice(0, 6).some((d) => d.name === focusName)) departments = [...departments.filter((d) => d.name !== focusName).slice(0, 5), { name: focusName, icon: "" }];
  departments = departments.slice(0, 6);
  const focus = Math.max(0, departments.findIndex((d) => d.name === focusName));

  let agents: Agent[] = (Array.isArray(e.agents) ? e.agents : [])
    .map((a: any) => ({ name: s(a?.name, 22), job: s(a?.job, 60), metric: s(a?.metric, 24) }))
    .filter((a: Agent) => a.name)
    .slice(0, 5);
  if (!agents.length) {
    const mid = beats.length > 2 ? beats.slice(1, -1) : beats;
    agents = mid.slice(0, 5).map((b, i) => ({ name: s(b.label || b.section || `Agent ${i + 1}`, 22), job: s(b.section, 60), metric: s(b.counter, 24) }));
    if (!agents.length) agents = [{ name: "Agent", job: "", metric: "" }];
  }
  return {
    company: s(e.company, 40) || words(s(props.title, 200), 36) || s(props.keyword, 40), kind: s(e.kind, 40),
    departments, focus, agents, total: s(e.total, 28),
  };
};
