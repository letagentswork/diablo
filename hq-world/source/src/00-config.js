// Diablo HQ (Let Agents Work): a new file of the Diablo HQ world, which is based on Skyborne by Mirza Ishraq Yeahia (Apache-2.0, https://github.com/ishraq21/skyborne).
// =====================================================================
// Diablo HQ: the knobs a variant may turn (see VARIANTS.md)
// =====================================================================
// A variant file (variants/<name>.js) is put in front of this one by build.js and defines
//   const HQ_VARIANT_DEF = { THEME: {...}, LAYOUT: {...}, AGENT_LOOK: {...}, decorate(api) {...} }
// Everything it gives is merged over the defaults below (objects deep, arrays and values replaced).
// The data adapter, the Orbit robots and the console read only these objects, so a variant can move
// islands, change the sky or the brand colours without touching their code.

function hqMerge(base, over) {
  if (!over || typeof over !== 'object' || Array.isArray(over)) return over === undefined ? base : over;
  const out = Array.isArray(base) ? [...base] : { ...base };
  for (const [k, v] of Object.entries(over)) {
    out[k] = v && typeof v === 'object' && !Array.isArray(v) && base && typeof base[k] === 'object' && !Array.isArray(base[k]) ? hqMerge(base[k], v) : v;
  }
  return out;
}
const HQ_DEF = typeof HQ_VARIANT_DEF === 'object' && HQ_VARIANT_DEF ? HQ_VARIANT_DEF : {};

// ---------------- THEME: brand, colours, sky and light ----------------
const THEME = hqMerge({
  name: 'Diablo HQ',
  company: 'Let Agents Work',
  variant: 'base',
  reelLeft: 'Let Agents Work',   // the reel watermark, bottom left and right
  reelRight: 'Diablo HQ',
  blimp: 'LET AGENTS WORK',      // painted on the blimp
  towerSign: 'LET AGENTS WORK',  // the holographic ring and the plaza sign of Diablo Tower
  // the brand (Terminal Mint) as CSS strings, and the same as numbers for the 3D
  css: { ink: '#0A0A0A', mint: '#3DFFB3', pink: '#FF3D7F', paper: '#F6F4EE', gold: '#F2C14E', amber: '#FFB547' },
  c: {
    ink: 0x0a0a0a, mint: 0x3dffb3, pink: 0xff3d7f, paper: 0xf6f4ee, gold: 0xf0c25a,
    glow: 0x3dffb3,      // holograms, pads, beams, tethers, the monorail guide
    road: 0x3dffb3,      // the dashes down the island ring roads
    sign: 0xff3d7f,      // signage: gate bands, kiosk signs, monorail stripe, blimp fins
    signBg: '#0A0A0A',   // painted signs' background
    signText: '#FFFFFF',
    board: '#3DFFB3',    // the scrolling billboards' text
    dome: 0x5ff0bd,      // Diablo Tower's dome (mint) and its ribs (gold)
    domeRib: 0xf0c25a,
  },
  // status: the robots' eyes and lights, and the dots in the console
  eye: { working: '#3DFFB3', think: '#A6FFE0', wait: '#FFC35C', error: '#FF5A5A', done: '#3DFFB3', idle: '#93A3A0', sleep: '#55605E' },
  status: { working: 0x3dffb3, done: 0x3dffb3, error: 0xff5a5a, idle: 0x8e97ad, wait: 0xffb547, asleep: 0x4b5163 },
  statusCss: { working: '#13995f', done: '#13995f', error: '#c0392f', idle: '#6e7179', wait: '#e8a54b', asleep: '#a3a5aa' },
  confetti: [0x3dffb3, 0xff3d7f, 0xf2c14e, 0xf6f4ee, 0x7ad8ff, 0xb49ae8],
  grass: 0x86c46d, grassDark: 0x5f9e55,
  // sky presets by time of day: any field of Skyborne's PRESETS (01-core.js) may be given
  sky: {},
  timeOfDay: 'auto',   // 'auto' follows the viewer's clock; or 'day', 'sunset', 'night'
  tilt: true,          // the miniature (tilt-shift) lens by default
  cloudSea: true,
  bloom: 1,            // multiplies the bloom of every preset
}, HQ_DEF.THEME);

// ---------------- LAYOUT: where the islands float ----------------
// a: angle round Diablo Tower in degrees (0 = toward the opening camera, + to its right); r: distance from the
// tower's middle. Departments are full islands with robots; companies are smaller still islands.
const LAYOUT = hqMerge({
  ringR: 56,             // the departments' ring (the monorail runs inside it)
  hallScale: 1.4,        // Diablo Tower's island, drawn this much bigger than it is built
  islands: [
    { id: 'content', name: 'Content Studio', agents: ['diablo'], hue: 0xff8fb5, a: -22.5 },
    { id: 'money', name: 'Money', agents: ['senna', 'monza', 'ultima', 'carrera'], hue: 0x6fdcb0, a: 22.5 },
    { id: 'growth', name: 'Growth', agents: ['chiron', 'miura', 'huayra', 'zonda', 'veyron'], hue: 0x8fb4f2, a: -67.5 },
    { id: 'ops', name: 'Ops', agents: ['valkyrie', 'enzo'], hue: 0xf2a65a, a: 67.5 },
    { id: 'offdesk', name: 'Offdefault Desk', agents: ['testarossa'], hue: 0xc8a2f0, a: 112.5 },
  ],
  fallbackIsland: 'ops', // agents the layout doesn't name live here
  companies: [
    { id: 'offdefault', name: 'Offdefault', note: 'Coming soon', hue: 0xff3d7f, a: 157.5, r: 60, scale: 0.72 },
    { id: 'stayedge', name: 'StayEdge', note: 'Coming soon', hue: 0x7ad8ff, a: -157.5, r: 60, scale: 0.72 },
    { id: 'next', name: 'Your next company', note: 'Empty plot', empty: true, hue: 0xf6f4ee, a: -112.5, r: 58, scale: 0.72 },
  ],
  tower: { baseFloors: 3, followersPerFloor: 100, maxExtra: 12 },
  // the opening fly-in and the overview distance (1 = Skyborne's)
  // overview: distance (1 = Skyborne's), elev: the overview's angle above the horizon (radians); portrait: phones held upright
  camera: { introFrom: [-98, 266, 420], introTo: [0, 162, 158], overview: 1.2, elev: 0.8, portrait: 1.22, portraitElev: 1.0, targetY: -4 },
}, HQ_DEF.LAYOUT);

// ---------------- AGENT_LOOK: each Orbit's accent, prop and short title ----------------
// prop: coins, calculator, box, megaphone, newsletter, plane, glass, trophy, camera, medkit, flask, briefcase, clipboard
const AGENT_LOOK = hqMerge({
  diablo: { accent: '#FF3D7F', prop: 'clipboard', title: 'CEO', ink: true },
  senna: { accent: '#3DFFB3', prop: 'coins', title: 'CFO' },
  monza: { accent: '#3DFFF0', prop: 'calculator', title: 'Accounts' },
  ultima: { accent: '#FFC83D', prop: 'box', title: 'Digital products' },
  carrera: { accent: '#3DB8FF', prop: 'megaphone', title: 'Partnerships' },
  chiron: { accent: '#B98CFF', prop: 'plane', title: 'Distribution' },
  miura: { accent: '#FF8A3D', prop: 'newsletter', title: 'Audience' },
  huayra: { accent: '#FF7AD9', prop: 'glass', title: 'Research' },
  zonda: { accent: '#C6FF3D', prop: 'trophy', title: 'Wins' },
  veyron: { accent: '#8CA0FF', prop: 'camera', title: 'Video' },
  valkyrie: { accent: '#FF5C7A', prop: 'medkit', title: 'Project doctor' },
  enzo: { accent: '#7CFFCB', prop: 'flask', title: 'Skills scout' },
  testarossa: { accent: '#FF3D7F', prop: 'briefcase', title: 'Offdefault growth' },
}, HQ_DEF.AGENT_LOOK);
const AGENT_PALETTE = ['#3DFFB3', '#FF3D7F', '#FFC83D', '#3DB8FF', '#B98CFF', '#FF8A3D', '#7CFFCB', '#FF5C7A', '#8CA0FF', '#C6FF3D'];

// a variant's own scenery: called once the world is built, with the helpers it may need
const HQ_DECORATE = typeof HQ_DEF.decorate === 'function' ? HQ_DEF.decorate : null;

// Safe to film: money amounts, e-mail addresses and phone numbers are masked wherever agent text is shown
function hqSafe(t) {
  t = String(t ?? '');
  if (!prefs.safe) return t;
  return t.replace(/[\w.+-]+@[\w-]+\.[\w.-]+/g, '[email]').replace(/(₹|Rs\.?|INR|\$|USD)\s?[\d,.]+\s?[kKmMlL]?(?:akh|n)?/g, '₹•••').replace(/\+?\d[\d \-()]{8,}\d/g, '[phone]');
}
