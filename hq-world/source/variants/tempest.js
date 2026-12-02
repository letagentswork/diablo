// @title Tempest · Diablo HQ
// Variant "Tempest": the owner's sky-kingdom of agent-run companies. An original fantasy look (banners, lanterns, little
// castle towers, arched gates, flags) over the floating islands. The Founder's Palace stands in the middle (Diablo the
// butler works there); each company is its own island kingdom with its CEO's office tower, a goal banner ("... or die")
// and its CEO Orbit in an original outfit (src/04-robot.js HQ_OUTFITS). Arched bridges join the islands; Diablo walks
// them with his silver tray (07-diablo.js errands, Robot.startTrek). Everything here is original: no characters,
// designs, logos or settings of any existing work.
//
// Real numbers per company: COMPANIES[].url may point to a JSON ({ current, target }); the Let Agents Work island reads
// office.json (followers) like before.

// ---- desks: Let Agents Work's command desk in front, the team in three pods of four ----
const TEMPEST_LAW_DESKS = [[0, 5.5],
  [-4.9, 3.2], [-3.3, 3.2], [-0.8, 3.2], [0.8, 3.2], [3.3, 3.2], [4.9, 3.2],
  [-4.9, 1.0], [-3.3, 1.0], [-0.8, 1.0], [0.8, 1.0], [3.3, 1.0], [4.9, 1.0]];
const TEMPEST_ONE_DESK = [[0, 3.9]];
// a company office: the CEO's desk in front, the officers in two rows of three (more join the spare spots)
const TEMPEST_TEAM_DESKS = [[0, 5.5], [-3.3, 3.2], [0, 3.2], [3.3, 3.2], [-3.3, 1.0], [0, 1.0], [3.3, 1.0]];
const TEMPEST_PALACE_R = 20;   // the palace island, with its outer garden ring
const TEMPEST_PROM_R = 12.6;   // the palace promenade the butler walks round

const HQ_VARIANT_DEF = {
  THEME: {
    name: 'Tempest',
    company: 'Diablo HQ',
    variant: 'tempest',
    reelLeft: 'Tempest',
    reelRight: 'Diablo HQ',
    blimp: 'TEMPEST',
    towerSign: 'TEMPEST',
    confetti: [0x3dffb3, 0xff7ab8, 0xf2c14e, 0xf6f4ee, 0xb98cff, 0xffd23d],
    tilt: false,   // (city) sharp all over, no miniature blur
    // a real city on the ground: pale, soft sky and haze (the clean low-poly city look); night stays deep blue
    sky: {
      day: { top: 0xd3dbe5, bottom: 0xeeede9, glow: 0xfffaf0, fog: 0xe6e5e0, fogD: 0.0012, cloud: 0xffffff, exposure: 0.84, bloom: 0.12, hemiI: 0.8, sunI: 2.3 },
      sunset: { fog: 0xe6c9bd, fogD: 0.0022 },
    },
  },
  LAYOUT: {
    ground: { campus: 0xc6dcb9, kerb: 0xffffff, floor: 0xe3e1dc, road: 0xb9b7b1 },  // (city) islands sit on the ground
    ringR: 64,
    noHall: true,
    companiesTitle: 'More of Tempest',
    reelWord: 'islands',
    islands: [
      { id: 'palace', name: "Founder's Palace · You", sub: 'Diablo, your butler', agents: ['diablo'], hue: 0x3dffb3, a: 0, r: 0.01, style: 'palace', desks: TEMPEST_ONE_DESK, floors: 2, labelY: 34, noStation: true, outer: TEMPEST_PALACE_R },
      { id: 'sol', name: 'SOL Ventures', agents: ['veldora', 'sol-cfo', 'sol-clo', 'sol-fundraising'], hue: 0xf2c14e, a: -68, r: 72, desks: TEMPEST_TEAM_DESKS, seatAll: true, floors: 8, outer: 23 },
      { id: 'content', name: 'Let Agents Work', agents: ['benimaru', 'senna', 'monza', 'ultima', 'carrera', 'chiron', 'miura', 'huayra', 'zonda', 'veyron', 'enzo', 'valkyrie'], hue: 0x5fd6a8, a: 58, r: 68, desks: TEMPEST_LAW_DESKS, seatAll: true, floors: 5, noKiosk: true },
      { id: 'snout', name: 'SnoutSync', agents: ['milim', 'snout-fundraising', 'snout-cfo', 'snout-cpo', 'snout-cmo', 'snout-partnerships', 'snout-clo'], hue: 0xff8fc0, a: 124, r: 68, desks: TEMPEST_TEAM_DESKS, seatAll: true, floors: 4 },
      { id: 'stay', name: 'StayEdge', agents: ['shuna', 'stay-cro', 'stay-cmo', 'stay-cco', 'stay-customer', 'stay-cfo'], hue: 0xb7a2ec, a: -128, r: 68, desks: TEMPEST_TEAM_DESKS, seatAll: true, floors: 3 },
      { id: 'socialhouse', name: 'Social House', agents: ['guycrimson', 'socialhouse-cro', 'socialhouse-cmo', 'socialhouse-cco', 'socialhouse-coo', 'socialhouse-customer', 'socialhouse-cfo'], hue: 0x7ad8ff, a: -96, r: 120, scale: 0.8, desks: TEMPEST_TEAM_DESKS, seatAll: true, floors: 3, noHomes: true, parent: 'sol' },
      { id: 'offdefault', name: 'Offdefault', agents: ['luminous', 'testarossa', 'offdefault-cro', 'offdefault-cmo', 'offdefault-cpo', 'offdefault-cto', 'offdefault-cfo'], hue: 0xff6f9f, a: -40, r: 122, scale: 0.8, desks: TEMPEST_TEAM_DESKS, seatAll: true, floors: 2, noStation: true, noHomes: true, parent: 'sol' },
    ],
    fallbackIsland: 'content',
    companies: [
      { id: 'next', name: 'Your next company', note: 'CEO to be chosen', empty: true, signSub: 'CEO TO BE CHOSEN', hue: 0xf6f4ee, a: 180, r: 64, scale: 0.72, y: 0 },
    ],
    errands: ['sol', 'content', 'snout', 'stay', 'socialhouse', 'offdefault'],
    camera: { introFrom: [-160, 300, 470], introTo: [-22, 200, 200], overview: 1.42, elev: 0.86, portrait: 1.6, portraitElev: 1.0, targetY: -4, targetX: -22, targetZ: 10 },
  },
  COMPANIES: [  // numbers and goals are replaced by Diablo's live data (office.json tempest[]) when connected
    { id: 'sol', name: 'SOL Ventures', ceo: 'veldora', ceoName: 'Veldora', goal: 'Group structure, registrations, grants', unit: '', current: 0, target: 1 },
    { id: 'content', name: 'Let Agents Work', ceo: 'benimaru', ceoName: 'Benimaru', goal: '1,000 followers or die', unit: 'followers', current: 37, target: 1000, metric: 'followers' },
    { id: 'snout', name: 'SnoutSync', ceo: 'milim', ceoName: 'Milim', goal: 'Launch in 5 cities, Jan 2027', unit: 'verified businesses', current: 0, target: 500 },
    { id: 'stay', name: 'StayEdge', ceo: 'shuna', ceoName: 'Shuna', goal: 'First 10 paying hosts', unit: 'customers', current: 0, target: 10 },
    { id: 'socialhouse', name: 'Social House', ceo: 'guycrimson', ceoName: 'Guy Crimson', goal: 'Monthly retainers', unit: 'clients', current: 0, target: 10, parentName: 'part of SOL Ventures' },
    { id: 'offdefault', name: 'Offdefault', ceo: 'luminous', ceoName: 'Luminous', goal: 'First client projects', unit: 'clients', current: 0, target: 5, parentName: 'part of SOL Ventures' },
  ],
  AGENT_LOOK: {
    guycrimson: { accent: '#D9324A', prop: 'megaphone', title: 'CEO · Social House', ceo: true, outfit: 'commander', persona: 'commander', scarf: 'collar',
      palette: { shell: 0x2b1d22, belly: 0xb3263c, joint: 0x1d1418, beak: 0xf2b43c, speck: 0xb3263c, tuft: 0x2b1d22, glove: 0xb3263c, scarf: 0xb3263c },
      lines: ['Ideas with direction.', 'Retainers, not one-offs.', 'Make it bold. Ship it today.'] },
    luminous: { accent: '#7AD8FF', prop: 'tablet', title: 'CEO · Offdefault', ceo: true, outfit: 'elegant', persona: 'elegant', scarf: 'collar',
      palette: { shell: 0x14161c, belly: 0x2b3340, joint: 0x0d0f13, beak: 0xc6ff3d, speck: 0x7ad8ff, tuft: 0x14161c, scarf: 0xc6ff3d },
      lines: ['Off by default. On by design.', 'Ship the build, then the next.', 'First client: soon.'] },
    // officers (keys '<company>-<role>' take the look of their role)
    'role:cro': { accent: '#F2B93C', prop: 'briefcase', title: 'CRO · Sales' },
    'role:cmo': { accent: '#FF7AB8', prop: 'megaphone', title: 'CMO · Marketing' },
    'role:cco': { accent: '#B98CFF', prop: 'camera', title: 'CCO · Creative' },
    'role:cfo': { accent: '#3DFFB3', prop: 'coins', title: 'CFO · Finance' },
    'role:customer': { accent: '#7AD8FF', prop: 'clipboard', title: 'Customer Officer' },
    'role:coo': { accent: '#FFD23D', prop: 'clipboard', title: 'COO · Operations' },
    'role:cpo': { accent: '#FF9F5A', prop: 'box', title: 'CPO · Product' },
    'role:cto': { accent: '#5AD1FF', prop: 'calculator', title: 'CTO · Technology' },
    'role:cso': { accent: '#C6FF3D', prop: 'glass', title: 'CSO · Strategy' },
    'role:cdo': { accent: '#9AD0FF', prop: 'calculator', title: 'CDO · Data' },
    'role:clo': { accent: '#E8E2D0', prop: 'newsletter', title: 'CLO · Legal' },
    'role:chro': { accent: '#FFB3C7', prop: 'clipboard', title: 'CHRO · People' },
    'role:ciso': { accent: '#FF5A6E', prop: 'medkit', title: 'CISO · Security' },
    'role:fundraising': { accent: '#F2C14E', prop: 'trophy', title: 'Fundraising · Investors' },
    'role:partnerships': { accent: '#9DF2C4', prop: 'plane', title: 'Partnerships' },
    'role:risk': { accent: '#FF8A5A', prop: 'glass', title: 'Risk Officer' },
    diablo: { accent: '#F4F3EF', prop: 'tray', title: 'Butler · PA', ceo: true, outfit: 'butler', persona: 'butler', scarf: 'collar',
      palette: { shell: 0x23242b, belly: 0x3a3c47, joint: 0x15161a, beak: 0xf2b43c, speck: 0x3a3c47, tuft: 0x23242b, scarf: 0xf4f3ef, glove: 0xffffff },
      lines: ['Your approval, as you wish.', '{n} approvals on my tray.', 'Everything is in order.', 'Reports, tea and approvals: served.'] },
    veldora: { accent: '#F2B93C', prop: 'trophy', title: 'CEO · Sol Ventures', ceo: true, outfit: 'sun', persona: 'king', loud: true, scarf: 'collar',
      palette: { shell: 0xfbf7ec, belly: 0xfff0c8, joint: 0xe6d6b0, beak: 0xf2b43c, speck: 0xfbf7ec },
      lines: ['HAHA! {Cur} clients down!', 'Bring me the next client!', '{cur} of {target}. HAHA!', 'Ten clients or die. I pick ten!'] },
    milim: { accent: '#B98CFF', prop: 'ball', title: 'CEO · SnoutSync', ceo: true, outfit: 'candy', persona: 'candy', scarf: 'none',
      palette: { shell: 0xffbfdc, belly: 0xfff3c4, joint: 0xd7b3f2, beak: 0xffcf3a, speck: 0xb98cff },
      lines: ['Yay! {cur} users!!', 'Wheee! A new signup!', 'Who wants to play fetch?!', 'More pups, more users!!'] },
    benimaru: { accent: '#D4313F', prop: 'baton', title: 'CEO · Let Agents Work', ceo: true, outfit: 'commander', persona: 'commander', scarf: 'collar',
      palette: { shell: 0x2a2228, belly: 0x8f1d2c, joint: 0x1c1719, beak: 0xf2b43c, speck: 0x8f1d2c, tuft: 0x2a2228, glove: 0x8f1d2c, scarf: 0x8f1d2c },
      lines: ['Team, {cur} followers. Push.', 'One reel a day. No excuses.', 'Hooks at 18:00. Be sharp.', 'Hold the line. Post tonight.'] },
    shuna: { accent: '#9D86DB', prop: 'tablet', title: 'CEO · StayEdge', ceo: true, outfit: 'elegant', persona: 'elegant', scarf: 'collar',
      palette: { shell: 0xfbfaff, belly: 0xe7e0f7, joint: 0xd6cdee, beak: 0xf2b43c, speck: 0xfbfaff, tuft: 0xfbfaff },
      lines: ['First ten hosts. One audit at a time.', 'Every listing can earn more.', 'Polishing the details…'] },
  },

  // ---- each island's own scenery, built with it (and baked with it); d: the District, G: its group ----
  islandBuild(d, G, r) {
    const isl = d.island; if (!isl) return;
    if (isl.outer) { const ob = makeIslandBase(isl.outer, d.seed + 7); ob.position.y = -0.04; ob.userData.bits.userData.keep = true; G.add(ob); }
    if (isl.style === 'palace') return tempestPalace(d, G, r);
    tempestKingdom(d, G, r);
    if (isl.id === 'sol') tempestSol(d, G, r);
    if (isl.id === 'snout') tempestSnout(d, G, r);
    if (isl.id === 'stay') tempestStay(d, G, r);
    if (isl.id === 'content') tempestLaw(d, G, r);
  },
  // the CEO tower's roof: battlements, little turrets with flags, the goal banner hanging down its front
  roofBuild(d, roof) {
    const hue = d.hue, stone = stdMat(0xf1ebe0), roofM = stdMat(shiftHue(hue, 0, -0.05, -0.12));
    d.dish.visible = false;
    for (let x = -2.25; x <= 2.26; x += 0.75) for (const z of [-1.52, 1.52]) tPart(roof, new THREE.BoxGeometry(0.34, 0.36, 0.3), stone, x, 0.4, z);
    for (let z = -0.9; z <= 0.91; z += 0.6) for (const x of [-2.32, 2.32]) tPart(roof, new THREE.BoxGeometry(0.3, 0.36, 0.34), stone, x, 0.4, z);
    for (const [x, z] of [[-2.25, -1.45], [2.25, -1.45], [-2.25, 1.45], [2.25, 1.45]]) {
      tPart(roof, new THREE.CylinderGeometry(0.42, 0.42, 1.5, 12), stone, x, 0.95, z);
      tPart(roof, new THREE.ConeGeometry(0.56, 1.15, 12), roofM, x, 2.27, z);
      tPart(roof, new THREE.SphereGeometry(0.08, 8, 6), tGold(), x, 2.9, z);
    }
    tFlag(roof, 2.25, 2.9, -1.45, hue, 1.0);
    const c = hqCompany(d.id);
    if (c && c.goal) {
      const tex = canvasTex(512, 320, () => {}); d.goalTex = tex; d.goalKey = ''; tempestDrawGoal(d);
      const ban = new THREE.Mesh(new THREE.PlaneGeometry(2.7, 1.68), new THREE.MeshStandardMaterial({ map: tex, roughness: 0.75, emissive: 0xffffff, emissiveMap: tex, emissiveIntensity: 0.12 }));
      ban.position.set(0, -0.95, 1.535); ban.userData.keep = true; roof.add(ban);
      nightLit.push({ m: ban.material, dayI: 0.1, nightI: 0.55, dim: 1 });
      tPart(roof, new THREE.CylinderGeometry(0.035, 0.035, 2.95, 8), tGold(), 0, -0.1, 1.56, 0, 0, Math.PI / 2);
    }
  },
  // the Diablo-tray desk, the executive desk, the command desk, a playful desk, a clean modern desk
  desk(d, i, g) {
    const id = d.island?.id;
    if (i !== 0 || !['palace', 'sol', 'content', 'snout', 'stay'].includes(id)) return false;
    return tempestDesk(id, g, d);
  },
  companyBuild(c, g) {
    if (c.office) { tFlag(g, -4.2, 5, 3.2, c.hue, 1.6); const pole = tPart(g, new THREE.CylinderGeometry(0.07, 0.07, 5, 6), stdMat(0xdfe3ee), -4.2, 2.5, 3.2); pole.castShadow = true; }
  },
  // Diablo's way from his desk to a CEO: round the palace promenade, over the bridge, through the island's gate
  trekRoute(butler, d, ceo) {
    const B = TEMPEST_BRIDGES[d.id]; if (!B) return null;
    const P = butler.d.group; P.updateMatrixWorld(true); d.group.updateMatrixWorld(true);
    const wp = (grp, x, z, y = 0.12) => new THREE.Vector3(x, y, z).applyMatrix4(grp.matrixWorld);
    const pts = [wp(P, butler.pos.x, butler.pos.z), wp(P, 1.3, 2.9), wp(P, 1.3, 6.2)];
    const th = d.slotAngle, a0 = Math.atan2(1.3, 10.4);
    let da = ((th - a0 + Math.PI) % TAU + TAU) % TAU - Math.PI;
    const n = Math.max(1, Math.ceil(Math.abs(da) / 0.12));
    for (let k = 0; k <= n; k++) { const a = a0 + da * k / n; pts.push(wp(P, Math.sin(a) * TEMPEST_PROM_R, Math.cos(a) * TEMPEST_PROM_R)); }
    for (const p of B.pts) pts.push(p.clone());
    const app = d.id === 'content' ? [[0, -14.6], [0, -12.4], [0, -8.6], [-3.6, -7.0], [-3.6, -1.6], [-2.05, -1.2], [-2.05, 4.3]]
      : [[0, -14.6], [0, -12.4], [0, -8.6], [-3.6, -7.0], [-3.6, -1.6], [-1.5, 2.0]];
    if (d.island.outer) app.unshift([0, -d.island.outer + 0.6], [0, -17]);
    for (const [x, z] of app) pts.push(wp(d.group, x, z));
    const [lx, lz] = app[app.length - 1], cx = ceo.pos.x, cz = ceo.pos.z, L = Math.hypot(cx - lx, cz - lz) || 1;
    if (L > 1.3) pts.push(wp(d.group, cx - (cx - lx) / L * 1.15, cz - (cz - lz) / L * 1.15));
    return pts;
  },
  frame(dt) { tempestFrame(dt); },
  decorate(api) { tempestDecorate(api); },
};

// =====================================================================
// helpers (hoisted: they run once the world exists)
// =====================================================================
const TEMPEST_BRIDGES = {};
const tempest = { emblem: null, star: null, halo: null, goalT: 0, palace: null };
function tGold() { return stdMat(0xf2c14e, { metalness: 0.75, roughness: 0.3, emissive: 0x3a2400, emissiveIntensity: 0.25 }); }
function tPart(parent, geo, mat, x = 0, y = 0, z = 0, rx = 0, ry = 0, rz = 0) { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.rotation.set(rx, ry, rz); m.castShadow = true; m.receiveShadow = true; parent.add(m); return m; }
function tArch(w, h) { const s = new THREE.Shape(), r = w / 2; s.moveTo(-r, 0); s.lineTo(-r, h - r); s.absarc(0, h - r, r, Math.PI, 0, true); s.lineTo(r, 0); s.closePath(); return new THREE.ShapeGeometry(s, 10); }
function tFlag(parent, x, y, z, hue, s = 1) {
  tPart(parent, new THREE.CylinderGeometry(0.03 * s, 0.03 * s, 1.1 * s, 6), stdMat(0xdfe3ee), x, y + 0.55 * s, z);
  const sh = new THREE.Shape(); sh.moveTo(0, 0); sh.lineTo(0.75 * s, -0.16 * s); sh.lineTo(0, -0.34 * s); sh.closePath();
  tPart(parent, new THREE.ShapeGeometry(sh), stdMat(hue, { side: THREE.DoubleSide, emissive: hue, emissiveIntensity: 0.15 }), x + 0.03, y + 1.05 * s, z);
}
function tLantern(parent, x, z, h = 2.1, color = 0xffb35c, y0 = 0) {
  tPart(parent, new THREE.CylinderGeometry(0.06, 0.08, h, 6), stdMat(0x2f2a33), x, y0 + h / 2 + 0.1, z);
  tPart(parent, new THREE.BoxGeometry(0.5, 0.05, 0.08), stdMat(0x2f2a33), x + 0.2, y0 + h + 0.08, z);
  const l = tPart(parent, new THREE.SphereGeometry(0.22, 12, 10), glowMat(color, 0.55, 2.8, { base: 0xffe9c8 }), x + 0.4, y0 + h - 0.22, z); l.scale.set(1, 1.25, 1);
  tPart(parent, new THREE.CylinderGeometry(0.12, 0.16, 0.08, 8), stdMat(0x2f2a33), x + 0.4, y0 + h + 0.06, z);
}
function tCastleTower(parent, x, z, hue, rad = 0.75, h = 4.4, flag = true) {
  const stone = stdMat(0xf1ebe0);
  tPart(parent, new THREE.CylinderGeometry(rad, rad * 1.08, h, 14), stone, x, h / 2 + 0.05, z);
  for (let i = 0; i < 8; i++) { const a = (i / 8) * TAU; tPart(parent, new THREE.BoxGeometry(0.26, 0.3, 0.26), stone, x + Math.sin(a) * rad * 0.92, h + 0.15, z + Math.cos(a) * rad * 0.92, 0, a, 0); }
  tPart(parent, new THREE.ConeGeometry(rad * 1.12, rad * 2.4, 14), stdMat(shiftHue(hue, 0, -0.05, -0.1)), x, h + rad * 1.2 + 0.05, z);
  tPart(parent, new THREE.SphereGeometry(0.1, 8, 6), tGold(), x, h + rad * 2.45, z);
  const ang = Math.atan2(x, z), w = tPart(parent, tArch(0.32, 0.6), glowMat(0xffd59a, 0.2, 2.4, { base: 0x2b2f45, side: THREE.DoubleSide }), x + Math.sin(ang) * (rad + 0.02), h * 0.55, z + Math.cos(ang) * (rad + 0.02), 0, ang, 0);
  if (flag) tFlag(parent, x, h + rad * 2.5, z, hue, 1.1);
}
function tGoalNums(d) { const c = hqCompany(d.id); return c && c.goal ? { c, ...hqCompanyNums(c) } : null; }
function tempestDrawGoal(d) {
  const G = tGoalNums(d); if (!G || !d.goalTex) return;
  const key = G.cur + '/' + G.target; if (key === d.goalKey) return; d.goalKey = key;
  const g = d.goalTex.userData.ctx, w = 512, h = 320, hue = hexCss(d.hue);
  g.clearRect(0, 0, w, h);
  g.fillStyle = '#16171d'; g.fillRect(0, 0, w, h);
  g.fillStyle = hue; g.fillRect(0, 0, w, 14); g.fillRect(0, h - 10, w, 10);
  for (let x = 0; x < w; x += 64) { g.beginPath(); g.moveTo(x, h - 10); g.lineTo(x + 32, h + 18); g.lineTo(x + 64, h - 10); g.fill(); }
  g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillStyle = '#ffffff';
  const words = G.c.goal.toUpperCase().replace(' OR DIE', '');
  let size = 66; g.font = `700 ${size}px ${SIGN_FONT}`; while (g.measureText(words).width > w - 50 && size > 26) { size -= 2; g.font = `700 ${size}px ${SIGN_FONT}`; }
  g.fillText(words, w / 2, 86);
  g.fillStyle = hue; g.font = `800 40px ${SIGN_FONT}`; g.fillText('OR DIE', w / 2, 146);
  const bx = 46, by = 196, bw = w - 92, bh = 30, pct = clamp(G.cur / G.target, 0, 1);
  g.fillStyle = 'rgba(255,255,255,.16)'; roundRect(g, bx, by, bw, bh, 15); g.fill();
  const gr = g.createLinearGradient(bx, 0, bx + bw, 0); gr.addColorStop(0, '#F2C14E'); gr.addColorStop(1, '#3DFFB3'); g.fillStyle = gr;
  roundRect(g, bx, by, Math.max(bh, bw * pct), bh, 15); g.fill();
  g.fillStyle = '#ffffff'; g.font = `600 34px ${MONO_FONT}`; g.fillText(`${fmtInt(G.cur)} / ${fmtInt(G.target)}${G.c.settingUp ? ' · SETTING UP' : ''}`, w / 2, 262);
  d.goalTex.needsUpdate = true;
}

// ---- the Founder's Palace ----
function tempestPalace(d, G, r) {
  const wall = stdMat(0xf7f2e8), wall2 = stdMat(0xece4d4), teal = stdMat(0x2fae8c, { roughness: 0.5, metalness: 0.15 }), gold = tGold();
  const win = glowMat(0xffd59a, 0.18, 2.6, { base: 0x2b2f45, side: THREE.DoubleSide });
  const Z = -5.72;
  // promenade, carpet, hedges
  const prom = new THREE.Mesh(new THREE.RingGeometry(TEMPEST_PROM_R - 0.95, TEMPEST_PROM_R + 0.95, 80).rotateX(-Math.PI / 2), stdMat(PAVE)); prom.position.y = 0.1; prom.receiveShadow = true; G.add(prom);
  for (const rr of [TEMPEST_PROM_R - 0.95, TEMPEST_PROM_R + 0.95]) { const e = new THREE.Mesh(new THREE.TorusGeometry(rr, 0.05, 4, 96).rotateX(Math.PI / 2), gold); e.position.y = 0.11; G.add(e); }
  const carpet = new THREE.Mesh(new THREE.PlaneGeometry(1.5, 6.0).rotateX(-Math.PI / 2), stdMat(0x1f8f73)); carpet.position.set(0, 0.13, 0.3); G.add(carpet);
  for (const sx of [-1, 1]) { const t = new THREE.Mesh(new THREE.PlaneGeometry(0.1, 6.0).rotateX(-Math.PI / 2), gold); t.position.set(sx * 0.75, 0.131, 0.3); G.add(t); }
  const PS = 1.3, PG = new THREE.Group(); PG.position.set(0, 0, Z); PG.scale.setScalar(PS); G.add(PG); // the palace, a size up
  // the base hall
  tPart(PG, new THREE.BoxGeometry(8.8, 0.3, 5.6), wall2, 0, 0.2, 0);
  tPart(PG, new THREE.BoxGeometry(8.0, 4.4, 4.8), wall, 0, 2.32, 0);
  tPart(PG, new THREE.BoxGeometry(8.4, 0.32, 5.2), wall2, 0, 4.66, 0);
  tPart(PG, new THREE.BoxGeometry(8.42, 0.08, 5.22), gold, 0, 4.48, 0);
  for (let x = -3.8; x <= 3.81; x += 0.38) tPart(PG, new THREE.CylinderGeometry(0.06, 0.07, 0.42, 6), wall, x, 5.03, 2.5);
  tPart(PG, new THREE.BoxGeometry(8.0, 0.1, 0.16), wall2, 0, 5.28, 2.5);
  const door = tPart(PG, tArch(1.6, 2.7), glowMat(0xffc878, 0.4, 2.2, { base: 0x1b1f30 }), 0, 0.15, 2.41);
  tPart(PG, new THREE.TorusGeometry(0.86, 0.09, 8, 24, Math.PI), gold, 0, 0.15 + 2.7 - 0.8, 2.43);
  for (const sx of [-1, 1]) {
    tPart(PG, new THREE.BoxGeometry(0.16, 1.9, 0.16), gold, sx * 0.86, 1.1, 2.43);
    for (const [y, h] of [[0.75, 1.55], [2.85, 1.25]]) tPart(PG, tArch(0.8, h), win, sx * 2.35, y, 2.415);
    // the hanging banners: mint and gold with the founder's emblem
    const ban = tPart(PG, new THREE.PlaneGeometry(0.78, 2.0), new THREE.MeshStandardMaterial({ map: tempestBannerTex(), roughness: 0.8, side: THREE.DoubleSide }), sx * 1.33, 3.15, 2.44);
    ban.castShadow = false;
    tPart(PG, new THREE.CylinderGeometry(0.03, 0.03, 0.95, 6), gold, sx * 1.33, 4.17, 2.46, 0, 0, Math.PI / 2);
  }
  // corner turrets
  for (const [x, z] of [[-4.0, 2.1], [4.0, 2.1], [-4.0, -2.1], [4.0, -2.1]]) {
    tPart(PG, new THREE.CylinderGeometry(0.85, 0.92, 6.7, 16), wall, x, 3.45, z);
    tPart(PG, new THREE.TorusGeometry(0.88, 0.07, 6, 20).rotateX(Math.PI / 2), gold, x, 6.75, z);
    tPart(PG, new THREE.ConeGeometry(1.12, 2.6, 16), teal, x, 8.1, z);
    tPart(PG, new THREE.SphereGeometry(0.13, 10, 8), gold, x, 9.45, z);
    for (const y of [2.2, 4.6]) { const w = tPart(PG, tArch(0.36, 0.8), win, x, y, z + 0.9 * (z > 0 ? 1 : -1)); if (z < 0) w.rotation.y = Math.PI; }
    if (z > 0) tFlag(G, x, 9.5, z, 0x3dffb3, 1.3);
    d.walkExtra.push({ x: x * PS, z: Z + z * PS, r: 0.95 * PS });
  }
  d.walkExtra.push({ x: 0, z: Z, hw: 4.4 * PS, hd: 2.7 * PS, rot: 0 });
  // the keep and its upper tower
  tPart(PG, new THREE.BoxGeometry(5.2, 6.4, 3.8), wall, 0, 4.5 + 3.2, -0.5);
  tPart(PG, new THREE.BoxGeometry(5.4, 0.25, 4.0), gold, 0, 10.95, -0.5);
  for (const x of [-1.6, 0, 1.6]) for (const [y, h] of [[5.4, 1.5], [7.6, 1.5]]) tPart(PG, tArch(0.75, h), win, x, y, -0.5 + 1.91);
  for (const [x, z] of [[-2.5, 1.3], [2.5, 1.3], [-2.5, -2.3], [2.5, -2.3]]) { tPart(PG, new THREE.CylinderGeometry(0.22, 0.26, 1.0, 8), wall, x, 11.5, z); tPart(PG, new THREE.ConeGeometry(0.32, 0.9, 8), teal, x, 12.45, z); }
  const em = tPart(PG, new THREE.CircleGeometry(1.0, 40), new THREE.MeshStandardMaterial({ map: tempestEmblemTex(), transparent: true, roughness: 0.5, emissive: 0xffffff, emissiveMap: tempestEmblemTex(), emissiveIntensity: 0.2 }), 0, 9.75, -0.5 + 1.92);
  nightLit.push({ m: em.material, dayI: 0.2, nightI: 0.9, dim: 1 });
  tPart(PG, new THREE.CylinderGeometry(1.95, 2.25, 3.6, 8), wall, 0, 10.95 + 1.8, -0.5);
  const band = tPart(PG, new THREE.CylinderGeometry(1.98, 2.2, 1.1, 8, 1, true), win, 0, 12.9, -0.5); band.castShadow = false;
  // the throne room at the top: an open colonnade under a mint dome, a golden throne, the emblem above
  const TY = 14.55, TZ = -0.5;
  tPart(PG, new THREE.CylinderGeometry(2.8, 2.4, 0.32, 28), wall2, 0, TY + 0.16, TZ);
  tPart(PG, new THREE.TorusGeometry(2.8, 0.07, 6, 40).rotateX(Math.PI / 2), gold, 0, TY + 0.33, TZ);
  const glowFloor = new THREE.Mesh(new THREE.RingGeometry(1.4, 1.6, 40).rotateX(-Math.PI / 2), glowMat(0x3dffb3, 0.8, 2.6)); glowFloor.position.set(0, TY + 0.34, TZ); PG.add(glowFloor);
  for (let i = 0; i < 10; i++) { const a = (i / 10) * TAU; tPart(PG, new THREE.CylinderGeometry(0.11, 0.13, 2.6, 8), wall, Math.sin(a) * 2.4, TY + 1.6, TZ + Math.cos(a) * 2.4); tPart(PG, new THREE.BoxGeometry(0.3, 0.12, 0.3), gold, Math.sin(a) * 2.4, TY + 2.95, TZ + Math.cos(a) * 2.4); }
  tPart(PG, new THREE.CylinderGeometry(2.65, 2.65, 0.25, 28), wall2, 0, TY + 3.12, TZ);
  tPart(PG, new THREE.SphereGeometry(2.6, 32, 14, 0, TAU, 0, Math.PI / 2), new THREE.MeshStandardMaterial({ color: 0x5ff0bd, metalness: 0.55, roughness: 0.26, emissive: 0x0b4a35, emissiveIntensity: 0.3 }), 0, TY + 3.24, TZ);
  for (let k = 0; k < 4; k++) tPart(PG, new THREE.TorusGeometry(2.62, 0.05, 6, 28, Math.PI), gold, 0, TY + 3.24, TZ, 0, k * Math.PI / 4, 0);
  tPart(PG, new THREE.CylinderGeometry(0.34, 0.42, 0.8, 10), wall, 0, TY + 6.2, TZ);
  tPart(PG, new THREE.ConeGeometry(0.16, 1.4, 8), gold, 0, TY + 7.3, TZ);
  // the throne
  const th = new THREE.Group(); th.position.set(0, TY + 0.34, TZ - 0.5); PG.add(th);
  tPart(th, new THREE.BoxGeometry(1.0, 0.42, 0.85), gold, 0, 0.21, 0);
  tPart(th, new THREE.BoxGeometry(0.8, 0.1, 0.7), stdMat(0x1f8f73), 0, 0.47, 0.04);
  tPart(th, new THREE.BoxGeometry(1.0, 1.55, 0.16), gold, 0, 1.0, -0.36);
  tPart(th, new THREE.BoxGeometry(0.72, 1.2, 0.04), stdMat(0x1f8f73), 0, 1.0, -0.27);
  for (const sx of [-1, 1]) tPart(th, new THREE.BoxGeometry(0.12, 0.3, 0.8), gold, sx * 0.5, 0.6, 0);
  tPart(th, new THREE.ConeGeometry(0.18, 0.3, 5), gold, 0, 1.92, -0.36);
  // the founder's emblem: a crown and a star, turning slowly above the dome (kept: it moves)
  const E = new THREE.Group(); E.position.set(0, TY + 9.4, TZ); E.userData.keep = true; PG.add(E);
  const crown = new THREE.Group(); E.add(crown);
  const cg = tGold();
  tPart(crown, new THREE.CylinderGeometry(0.62, 0.68, 0.36, 24, 1, true), cg).material.side = THREE.DoubleSide;
  for (let i = 0; i < 7; i++) { const a = (i / 7) * TAU; tPart(crown, new THREE.ConeGeometry(0.13, 0.42, 6), cg, Math.sin(a) * 0.64, 0.38, Math.cos(a) * 0.64); tPart(crown, new THREE.SphereGeometry(0.07, 8, 6), cg, Math.sin(a) * 0.66, 0.62, Math.cos(a) * 0.66); }
  for (let i = 0; i < 7; i++) { const a = (i / 7 + 0.07) * TAU; tPart(crown, new THREE.SphereGeometry(0.075, 8, 6), glowMat(i % 2 ? 0x3dffb3 : 0xff7ab8, 0.8, 2.4, { base: 0xffffff }), Math.sin(a) * 0.69, 0, Math.cos(a) * 0.69); }
  const st = new THREE.Shape(); for (let i = 0; i < 10; i++) { const a = -Math.PI / 2 + i * Math.PI / 5, rr = i % 2 ? 0.26 : 0.62; st[i ? 'lineTo' : 'moveTo'](Math.cos(a) * rr, -Math.sin(a) * rr); } st.closePath();
  const starMat = new THREE.MeshStandardMaterial({ color: 0xc8fff0, emissive: 0x3dffb3, emissiveIntensity: 1.4, roughness: 0.3, metalness: 0.2 });
  const star = tPart(E, new THREE.ExtrudeGeometry(st, { depth: 0.16, bevelEnabled: true, bevelThickness: 0.05, bevelSize: 0.04, bevelSegments: 2 }).translate(0, 0, -0.08), starMat, 0, 1.55, 0);
  const halo = tPart(E, new THREE.TorusGeometry(1.15, 0.035, 6, 48), glowMat(0x3dffb3, 1.0, 2.8, { own: true }), 0, 0.7, 0, Math.PI / 2, 0, 0);
  tempest.emblem = E; tempest.star = star; tempest.starMat = starMat; tempest.palace = d; tempest.throneY = TY + 9.4; tempest.PS = PS;
  // lanterns round the promenade and gardens beyond it (clear of the bridges)
  const bridgeA = tempestBridgeAngles();
  const clear = (a, w) => bridgeA.every((b) => Math.abs(((a - b + Math.PI) % TAU + TAU) % TAU - Math.PI) > w);
  for (let i = 0; i < 18; i++) { const a = (i / 18) * TAU + 0.17; if (!clear(a, 0.16)) continue; tLantern(G, Math.sin(a) * (TEMPEST_PROM_R + 1.35), Math.cos(a) * (TEMPEST_PROM_R + 1.35), 2.2); }
  for (let i = 0; i < 26; i++) { const a = r() * TAU, rr = 13.5 + r() * 5.2; if (!clear(a, 0.2)) continue; const t = makeTree(r, 1.0 + r() * 0.5); t.position.set(Math.sin(a) * rr, 0, Math.cos(a) * rr); G.add(t); }
  for (let i = 0; i < 24; i++) { const a = (i / 24) * TAU; if (!clear(a, 0.2)) continue; tPart(G, new RoundedBoxGeometry(1.8, 0.7, 0.7, 2, 0.25), stdMat(0x4f9a4c), Math.sin(a) * 12.9, 0.38, Math.cos(a) * 12.9, 0, a, 0); }
  for (let i = 0; i < 8; i++) { const a = (i / 8) * TAU + 0.39; if (!clear(a, 0.25)) continue; const f = tPart(G, new THREE.CylinderGeometry(0.9, 0.9, 0.25, 16), stdMat(0x8a6143), Math.sin(a) * 16.2, 0.12, Math.cos(a) * 16.2);
    for (let k = 0; k < 7; k++) tPart(G, new THREE.SphereGeometry(0.16, 6, 5), stdMat([0xff7ab8, 0xffd23d, 0xb98cff, 0xffffff][k % 4]), f.position.x + Math.cos(k) * 0.5, 0.35, f.position.z + Math.sin(k) * 0.5); }
}
function tempestEmblemTex() {
  return tempest.emblemTex ||= canvasTex(256, 256, (g, w, h) => {
    g.fillStyle = '#16171d'; g.beginPath(); g.arc(128, 128, 124, 0, TAU); g.fill();
    g.strokeStyle = '#F2C14E'; g.lineWidth = 8; g.beginPath(); g.arc(128, 128, 112, 0, TAU); g.stroke();
    g.fillStyle = '#F2C14E'; g.beginPath(); g.moveTo(62, 168); g.lineTo(62, 108); g.lineTo(92, 136); g.lineTo(128, 92); g.lineTo(164, 136); g.lineTo(194, 108); g.lineTo(194, 168); g.closePath(); g.fill();
    g.fillRect(62, 172, 132, 16);
    g.fillStyle = '#3DFFB3'; g.beginPath(); for (let i = 0; i < 10; i++) { const a = -Math.PI / 2 + i * Math.PI / 5, rr = i % 2 ? 11 : 26; g.lineTo(128 + Math.cos(a) * rr, 58 + Math.sin(a) * rr); } g.closePath(); g.fill();
  });
}
function tempestBannerTex() {
  return tempest.bannerTex ||= canvasTex(128, 320, (g, w, h) => {
    g.fillStyle = '#1f8f73'; g.fillRect(0, 0, w, h - 30); g.beginPath(); g.moveTo(0, h - 30); g.lineTo(w / 2, h); g.lineTo(w, h - 30); g.fill();
    g.fillStyle = '#F2C14E'; g.fillRect(0, 0, w, 10); g.fillRect(8, 0, 6, h - 34); g.fillRect(w - 14, 0, 6, h - 34);
    g.drawImage(tempestEmblemTex().image, 14, 60, 100, 100);
    g.fillStyle = '#F2C14E'; g.font = `700 20px ${SIGN_FONT}`; g.textAlign = 'center'; g.fillText('TEMPEST', w / 2, 200);
  });
}
function tempestBridgeAngles() { return ['sol', 'content', 'snout', 'stay'].map((id) => LAYOUT.islands.find((x) => x.id === id).a * Math.PI / 180).concat(LAYOUT.companies.filter((c) => !c.parent).map((c) => c.a * Math.PI / 180)); }

// ---- every company island: an arched gate with towers, rim towers with flags, lanterns round the plaza ----
function tempestKingdom(d, G, r) {
  const hue = d.hue, stone = stdMat(0xf1ebe0);
  {
    const gate = new THREE.Group(); gate.position.set(0, 0.1, -LOT_R); gate.scale.setScalar(1.4); G.add(gate);
    for (const sx of [-1, 1]) { tPart(gate, new THREE.CylinderGeometry(0.42, 0.46, 3.7, 12), stone, sx * 2.0, 1.85, 0); tPart(gate, new THREE.ConeGeometry(0.58, 1.3, 12), stdMat(shiftHue(hue, 0, -0.05, -0.1)), sx * 2.0, 4.35, 0); tFlag(gate, sx * 2.0, 4.95, 0, hue, 0.8); }
    tPart(gate, new THREE.TorusGeometry(1.62, 0.2, 8, 22, Math.PI), stone, 0, 3.0, 0);
    tPart(gate, new THREE.TorusGeometry(1.62, 0.06, 6, 22, Math.PI), tGold(), 0, 3.0, 0.2);
  }
  for (const a of [2.84, -2.84, 1.72, -1.72]) tCastleTower(G, Math.sin(a) * 14.7, Math.cos(a) * 14.7, hue, 0.72, 4.2);
  for (const a of [0.62, -0.62, 1.32, -1.32]) { const x = Math.sin(a) * 7.55, z = 1.4 + Math.cos(a) * 7.55; tLantern(G, x, z, 2.0, a > 0 ? 0xffb35c : 0xff8fa8); d.walkExtra.push({ x: x + 0.2, z, r: 0.35 }); }
}
// ---- the desks of the CEOs and the butler ----
function tempestDesk(id, g, d) {
  const gold = tGold();
  if (id === 'palace') { // a writing desk in dark wood and gold, letters and a quill
    tPart(g, new RoundedBoxGeometry(1.5, 0.08, 0.66, 2, 0.03), stdMat(0x3b2a24, { roughness: 0.45 }), 0, 0.76, 0);
    tPart(g, new THREE.BoxGeometry(1.52, 0.03, 0.68), gold, 0, 0.71, 0);
    for (const [x, z] of [[-0.66, -0.26], [0.66, -0.26], [-0.66, 0.26], [0.66, 0.26]]) tPart(g, new THREE.CylinderGeometry(0.035, 0.025, 0.7, 6), gold, x, 0.36, z);
    for (let i = 0; i < 3; i++) tPart(g, new THREE.BoxGeometry(0.3, 0.012, 0.22), stdMat(0xfbfaf5), 0.4, 0.81 + i * 0.013, 0.05, 0, 0.1 * i, 0);
    tPart(g, new THREE.ConeGeometry(0.03, 0.4, 5), stdMat(0xffffff), -0.42, 0.95, 0.05, 0.3, 0, 0.5);
    return true;
  }
  if (id === 'sol') { // the big executive desk: walnut and gold, a sun on its front
    tPart(g, new RoundedBoxGeometry(2.4, 0.1, 0.95, 2, 0.04), stdMat(0x5a3a26, { roughness: 0.4 }), 0, 0.8, 0.05);
    tPart(g, new THREE.BoxGeometry(2.42, 0.05, 0.97), gold, 0, 0.74, 0.05);
    tPart(g, new THREE.BoxGeometry(2.2, 0.68, 0.08), stdMat(0x4a2f1f), 0, 0.38, 0.45);
    const sun = tPart(g, new THREE.CircleGeometry(0.26, 24), new THREE.MeshStandardMaterial({ map: tempestSunTex(), transparent: true, emissive: 0xffffff, emissiveMap: tempestSunTex(), emissiveIntensity: 0.25 }), 0, 0.42, 0.5);
    for (const sx of [-1, 1]) tPart(g, new THREE.BoxGeometry(0.12, 0.72, 0.85), stdMat(0x4a2f1f), sx * 1.05, 0.38, 0.05);
    tPart(g, new THREE.SphereGeometry(0.14, 14, 10), gold, -0.85, 0.99, -0.1);
    tPart(g, new THREE.CylinderGeometry(0.1, 0.12, 0.06, 12), stdMat(0x4a2f1f), -0.85, 0.86, -0.1);
    d.walkExtra.push({ x: 0, z: 3.95, hw: 1.25, hd: 0.5, rot: 0 });
    return true;
  }
  if (id === 'content') { // the command desk: black and red, a glowing campaign map, two little flags
    tPart(g, new RoundedBoxGeometry(2.1, 0.09, 0.85, 2, 0.03), stdMat(0x1f1b20, { roughness: 0.4 }), 0, 0.8, 0);
    tPart(g, new THREE.BoxGeometry(2.12, 0.04, 0.87), stdMat(0xc8243a), 0, 0.745, 0);
    tPart(g, new THREE.BoxGeometry(1.9, 0.7, 0.1), stdMat(0x2a2228), 0, 0.38, 0.34);
    for (const sx of [-1, 1]) tPart(g, new THREE.BoxGeometry(0.1, 0.72, 0.75), stdMat(0x2a2228), sx * 0.95, 0.38, 0);
    const map = new THREE.Mesh(new THREE.PlaneGeometry(1.3, 0.6).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ map: tempestMapTex(), transparent: true, opacity: 0.9, toneMapped: false })); map.position.set(0, 0.85, 0.0); map.renderOrder = 0; g.add(map);
    for (const sx of [-1, 1]) tFlag(g, sx * 0.85, 0.85, -0.25, sx < 0 ? 0xc8243a : 0x3dffb3, 0.45);
    d.walkExtra.push({ x: 0, z: 5.5, hw: 1.05, hd: 0.42, rot: 0 });
    return true;
  }
  if (id === 'snout') { // a playful desk: pink top, yellow legs, a paw sticker, a bone
    tPart(g, new RoundedBoxGeometry(1.6, 0.1, 0.7, 2, 0.05), stdMat(0xff9cc8), 0, 0.78, 0);
    for (const [x, z] of [[-0.66, -0.25], [0.66, -0.25], [-0.66, 0.25], [0.66, 0.25]]) tPart(g, new THREE.CylinderGeometry(0.06, 0.06, 0.74, 8), stdMat(0xffd23d), x, 0.37, z);
    tPart(g, new THREE.CircleGeometry(0.16, 20), new THREE.MeshStandardMaterial({ map: tempestPawTex(), transparent: true }), 0.5, 0.835, 0.1, -Math.PI / 2);
    tempestBone(g, -0.45, 0.86, 0.05, 0.5);
    return true;
  }
  if (id === 'stay') { // a clean modern desk: white top, slim lavender light, a monitor and a plant
    tPart(g, new RoundedBoxGeometry(1.8, 0.05, 0.72, 2, 0.02), stdMat(0xfbfbfd, { roughness: 0.25 }), 0, 0.78, 0);
    tPart(g, new THREE.BoxGeometry(1.8, 0.02, 0.03), glowMat(0xb7a2ec, 0.8, 2.4), 0, 0.75, 0.36);
    for (const sx of [-1, 1]) tPart(g, new THREE.BoxGeometry(0.05, 0.75, 0.6), stdMat(0xd6d8e0, { metalness: 0.6, roughness: 0.3 }), sx * 0.8, 0.38, 0);
    tPart(g, new RoundedBoxGeometry(0.75, 0.45, 0.03, 2, 0.01), stdMat(0x2a2a36), 0.35, 1.12, 0.22, 0.1, -0.25, 0);
    tPart(g, new THREE.BoxGeometry(0.04, 0.3, 0.04), stdMat(0xd6d8e0), 0.35, 0.9, 0.24);
    tPart(g, new THREE.CylinderGeometry(0.11, 0.08, 0.18, 10), stdMat(0xf4f3ef), -0.65, 0.9, 0.15);
    tPart(g, new THREE.IcosahedronGeometry(0.17, 0), stdMat(0x5fae5a, { flat: true }), -0.65, 1.1, 0.15);
    return true;
  }
  return false;
}
function tempestSunTex() {
  return tempest.sunTex ||= canvasTex(256, 256, (g, w, h) => {
    g.translate(128, 128); g.fillStyle = '#F2B93C';
    for (let i = 0; i < 16; i++) { g.rotate(TAU / 16); g.beginPath(); g.moveTo(-14, -60); g.lineTo(0, i % 2 ? -100 : -124); g.lineTo(14, -60); g.fill(); }
    g.beginPath(); g.arc(0, 0, 62, 0, TAU); g.fill(); g.fillStyle = '#FFE6A0'; g.beginPath(); g.arc(0, 0, 44, 0, TAU); g.fill();
  });
}
function tempestPawTex() {
  return tempest.pawTex ||= canvasTex(128, 128, (g) => {
    g.fillStyle = '#FF5FA2'; g.beginPath(); g.ellipse(64, 80, 26, 21, 0, 0, TAU); g.fill();
    for (const [x, y] of [[30, 48], [50, 30], [78, 30], [98, 48]]) { g.beginPath(); g.ellipse(x, y, 11, 14, 0, 0, TAU); g.fill(); }
  });
}
function tempestMapTex() {
  return canvasTex(256, 128, (g, w, h) => {
    g.fillStyle = 'rgba(10,20,18,.85)'; g.fillRect(0, 0, w, h);
    g.strokeStyle = 'rgba(61,255,179,.35)'; g.lineWidth = 1; for (let x = 0; x < w; x += 16) { g.beginPath(); g.moveTo(x, 0); g.lineTo(x, h); g.stroke(); } for (let y = 0; y < h; y += 16) { g.beginPath(); g.moveTo(0, y); g.lineTo(w, y); g.stroke(); }
    g.strokeStyle = '#3DFFB3'; g.lineWidth = 3; g.beginPath(); g.moveTo(20, 100); g.lineTo(80, 80); g.lineTo(130, 88); g.lineTo(190, 40); g.lineTo(236, 22); g.stroke();
    g.fillStyle = '#FF4D5E'; for (const [x, y] of [[80, 80], [190, 40]]) { g.beginPath(); g.arc(x, y, 6, 0, TAU); g.fill(); }
  });
}
function tempestBone(parent, x, y, z, s = 1) {
  const m = stdMat(0xfbf6ea);
  tPart(parent, new THREE.CylinderGeometry(0.05 * s, 0.05 * s, 0.5 * s, 8), m, x, y, z, 0, 0, Math.PI / 2);
  for (const sx of [-1, 1]) for (const sz of [-1, 1]) tPart(parent, new THREE.SphereGeometry(0.075 * s, 8, 6), m, x + sx * 0.26 * s, y, z + sz * 0.06 * s);
}
// ---- Sol Ventures: the outer ring's castle wall and towers, a sun mosaic, gold-and-white sun banners ----
function tempestSol(d, G, r) {
  const stone = stdMat(0xf3eadb), R = 20.6, hue = d.hue;
  const gaps = [Math.PI]; // the gate, toward the palace; and the bridges to the satellites
  for (const c of [...LAYOUT.islands, ...LAYOUT.companies]) if (c.parent === 'sol') {
    const a = c.a * Math.PI / 180, wx = Math.sin(a) * c.r - d.home.x, wz = Math.cos(a) * c.r - d.home.z;
    gaps.push(Math.atan2(wx, wz) - d.slotAngle);
  }
  const open = (a) => gaps.every((g) => Math.abs(((a - g + Math.PI) % TAU + TAU) % TAU - Math.PI) > 0.2);
  const N = 72;
  for (let i = 0; i < N; i++) {
    const a = (i + 0.5) / N * TAU; if (!open(a)) continue;
    tPart(G, new THREE.BoxGeometry(1.86, 1.5, 0.6), stone, Math.sin(a) * R, 0.75, Math.cos(a) * R, 0, a, 0);
    tPart(G, new THREE.BoxGeometry(0.5, 0.36, 0.62), stone, Math.sin(a) * R, 1.68, Math.cos(a) * R, 0, a, 0);
  }
  for (let i = 0; i < 8; i++) { const a = (i / 8) * TAU + 0.2; if (!open(a)) continue; tCastleTower(G, Math.sin(a) * R, Math.cos(a) * R, hue, 1.0, 3.6, i % 2 === 0); }
  for (const g of gaps) for (const s of [-1, 1]) { const a = g + s * 0.24; tCastleTower(G, Math.sin(a) * R, Math.cos(a) * R, hue, 0.9, 4.2, true); }
  const mos = new THREE.Mesh(new THREE.CircleGeometry(3.0, 48).rotateX(-Math.PI / 2), new THREE.MeshStandardMaterial({ map: tempestSunTex(), transparent: true, roughness: 0.6 })); mos.position.set(0, 0.125, 0.2); mos.receiveShadow = true; G.add(mos);
  for (const [x, z] of [[-5.6, 4.3], [5.6, 4.3]]) { tPart(G, new THREE.CylinderGeometry(0.07, 0.08, 5.2, 8), stdMat(0xdfe3ee), x, 2.7, z); const b = tPart(G, new THREE.PlaneGeometry(1.1, 2.6), new THREE.MeshStandardMaterial({ map: tempestSunBannerTex(), side: THREE.DoubleSide, roughness: 0.8 }), x + 0.6, 3.75, z); b.castShadow = false; d.walkExtra.push({ x, z, r: 0.3 }); }
}
function tempestSunBannerTex() {
  return tempest.sunBan ||= canvasTex(128, 300, (g, w, h) => {
    g.fillStyle = '#FFFDF6'; g.fillRect(0, 0, w, h - 40); g.beginPath(); g.moveTo(0, h - 40); g.lineTo(w / 2, h); g.lineTo(w, h - 40); g.fill();
    g.fillStyle = '#F2B93C'; g.fillRect(0, 0, w, 14); g.fillRect(0, h - 56, w, 10);
    g.drawImage(tempestSunTex().image, 14, 60, 100, 100);
  });
}
// ---- SnoutSync: a dog park on the plaza, kennels, hurdles, a hydrant, paw-print signs ----
function tempestSnout(d, G, r) {
  const lawn = new THREE.Mesh(new THREE.CircleGeometry(6.7, 48).rotateX(-Math.PI / 2), stdMat(0x8fd17a)); lawn.position.set(0, 0.123, PLAZA_Z); lawn.receiveShadow = true; G.add(lawn);
  const paws = new THREE.Mesh(new THREE.CircleGeometry(6.7, 48).rotateX(-Math.PI / 2), new THREE.MeshStandardMaterial({ map: canvasTex(512, 512, (g, w, h) => {
    const rr = rng(77); g.fillStyle = 'rgba(255,255,255,.55)';
    for (let i = 0; i < 26; i++) { const x = 40 + rr() * 430, y = 40 + rr() * 430, a = rr() * TAU, s = 0.5 + rr() * 0.3; g.save(); g.translate(x, y); g.rotate(a); g.scale(s, s); g.beginPath(); g.ellipse(0, 10, 16, 13, 0, 0, TAU); g.fill(); for (const [px, py] of [[-18, -10], [-6, -20], [6, -20], [18, -10]]) { g.beginPath(); g.ellipse(px, py, 6, 8, 0, 0, TAU); g.fill(); } g.restore(); }
  }), transparent: true })); paws.position.set(0, 0.126, PLAZA_Z); G.add(paws);
  const kennel = (x, z, rot, color) => {
    const k = new THREE.Group(); k.position.set(x, 0.12, z); k.rotation.y = rot; G.add(k);
    tPart(k, new THREE.BoxGeometry(1.3, 0.95, 1.1), stdMat(color), 0, 0.48, 0);
    const sh = new THREE.Shape(); sh.moveTo(-0.8, 0); sh.lineTo(0.8, 0); sh.lineTo(0, 0.62); sh.closePath();
    tPart(k, new THREE.ExtrudeGeometry(sh, { depth: 1.26, bevelEnabled: false }).translate(0, 0, -0.63), stdMat(0xd9534f), 0, 0.95, 0);
    tPart(k, tArch(0.5, 0.65), stdMat(0x2a1f24), 0, 0.02, 0.556);
    const sign = tPart(k, new THREE.CircleGeometry(0.15, 16), new THREE.MeshStandardMaterial({ map: tempestPawTex(), transparent: true }), 0, 1.22, 0.64); sign.castShadow = false;
    tempestBone(k, 0.45, 0.06, 0.85, 0.6);
    d.walkExtra.push({ x, z, hw: 0.85, hd: 0.75, rot });
  };
  kennel(4.6, 0.4, -0.9, 0xfff3c4); kennel(5.0, 3.9, -1.5, 0xc9b8ff); kennel(-5.3, 3.8, 1.4, 0xffc1dc);
  const hurdle = (x, z, rot) => { const h = new THREE.Group(); h.position.set(x, 0.12, z); h.rotation.y = rot; G.add(h);
    for (const sx of [-0.6, 0.6]) tPart(h, new THREE.CylinderGeometry(0.05, 0.05, 0.8, 8), stdMat(0xffffff), sx, 0.4, 0);
    tPart(h, new THREE.CylinderGeometry(0.04, 0.04, 1.2, 8), stdMat(0xff5fa2), 0, 0.5, 0, 0, 0, Math.PI / 2);
    d.walkExtra.push({ x, z, hw: 0.7, hd: 0.15, rot }); };
  hurdle(-2.6, 6.4, 0.3); hurdle(2.6, 6.4, -0.3); hurdle(0, 7.4, 0);
  tPart(G, new THREE.CylinderGeometry(0.16, 0.2, 0.6, 10), stdMat(0xe0394f), -4.2, 0.42, 5.9); tPart(G, new THREE.SphereGeometry(0.16, 10, 8), stdMat(0xe0394f), -4.2, 0.74, 5.9);
  for (const sx of [-1, 1]) tPart(G, new THREE.CylinderGeometry(0.06, 0.06, 0.18, 6), stdMat(0xc0c4cc), -4.2 + sx * 0.18, 0.5, 5.9, 0, 0, Math.PI / 2);
  d.walkExtra.push({ x: -4.2, z: 5.9, r: 0.3 });
  const sign = (x, z, rot, text) => { const s = new THREE.Group(); s.position.set(x, 0.12, z); s.rotation.y = rot; G.add(s);
    tPart(s, new THREE.CylinderGeometry(0.06, 0.07, 2.0, 6), stdMat(0x8a6a52), 0, 1.0, 0);
    tPart(s, new THREE.PlaneGeometry(1.5, 0.75), new THREE.MeshStandardMaterial({ map: canvasTex(256, 128, (g, w, h) => { g.fillStyle = '#FFF3C4'; roundRect(g, 0, 0, w, h, 18); g.fill(); g.drawImage(tempestPawTex().image, 10, 18, 92, 92); g.fillStyle = '#5a2340'; g.font = `700 30px ${SIGN_FONT}`; g.textBaseline = 'middle'; g.fillText(text, 108, 64); }), transparent: true, side: THREE.DoubleSide }), 0, 1.95, 0.05);
    d.walkExtra.push({ x, z, r: 0.25 }); };
  sign(-6.6, 0.4, 1.2, 'DOG PARK'); sign(6.7, 1.6, -1.25, 'PAWS IN');
  for (let i = 0; i < 6; i++) { const a = 0.55 + i * 0.13; for (const s of [-1, 1]) tPart(G, new THREE.BoxGeometry(0.1, 0.55, 0.06), stdMat(0xffffff), s * Math.sin(a) * 6.95, 0.38, PLAZA_Z + Math.cos(a) * 6.95, 0, s * a, 0); }
  tPart(G, new THREE.SphereGeometry(0.22, 14, 10), stdMat(0xffd23d), 1.9, 0.34, 5.2); tPart(G, new THREE.SphereGeometry(0.2, 14, 10), stdMat(0x7ad8ff), -1.6, 0.32, 4.6);
}
// ---- StayEdge: open for business: a "LISTING AUDITS" sign and the day's audit folders by the desks ----
function tempestStay(d, G, r) {
  for (const [x, z, s] of [[-4.6, 4.2, 0.5], [4.8, 4.6, 0.45]]) { tPart(G, new THREE.BoxGeometry(s, s * 0.6, s * 0.8), stdMat(0xb7a2ec), x, 0.12 + s * 0.3, z, 0, x * 0.3, 0); d.walkExtra.push({ x, z, r: s * 0.75 }); }
  const sign = new THREE.Group(); sign.position.set(-2.6, 0.12, 6.2); sign.rotation.y = 0.25; G.add(sign);
  for (const sx of [-0.8, 0.8]) tPart(sign, new THREE.BoxGeometry(0.08, 1.2, 0.08), stdMat(0x2c3142), sx, 0.6, 0);
  tPart(sign, new THREE.PlaneGeometry(2.0, 0.6), new THREE.MeshBasicMaterial({ map: signTex(512, 160, 'LISTING AUDITS', { bg: '#2b2540', fg: '#ffffff', bar: '#B7A2EC' }), toneMapped: false, side: THREE.DoubleSide }), 0, 1.15, 0.05);
  d.walkExtra.push({ x: -2.6, z: 6.2, hw: 1.0, hd: 0.2, rot: 0.25 });
}
// ---- Let Agents Work: red-and-mint pennants over the pods ----
function tempestLaw(d, G, r) {
  for (const [x, z] of [[-6.9, 2.1], [6.9, 2.1]]) { tPart(G, new THREE.CylinderGeometry(0.06, 0.07, 4.6, 8), stdMat(0x2c3142), x, 2.4, z); tFlag(G, x, 4.4, z, x < 0 ? 0xc8243a : 0x3dffb3, 1.4); d.walkExtra.push({ x, z, r: 0.25 }); }
}

// ---- the bridges: arched wooden decks with rope rails and lanterns ----
function tempestBridge(scene, p0, p1, hue) {
  const span = p0.distanceTo(p1), h = 2.0 + span * 0.06, n = Math.max(8, Math.round(span / 0.9));
  const at = (s, out) => out.lerpVectors(p0, p1, s).setY(lerp(p0.y, p1.y, s) + h * Math.sin(Math.PI * s));
  const dir = new THREE.Vector3().subVectors(p1, p0).setY(0).normalize(), side = new THREE.Vector3(-dir.z, 0, dir.x);
  const g = new THREE.Group(), wood = stdMat(0xb98a5e), dark = stdMat(0x6e4a32), rope = stdMat(0xe7d6b4), pts = [];
  const a = new THREE.Vector3(), b = new THREE.Vector3();
  for (let i = 0; i < n; i++) {
    at(i / n, a); at((i + 1) / n, b);
    const m = new THREE.Mesh(new THREE.BoxGeometry(2.3, 0.16, a.distanceTo(b) + 0.04), i % 2 ? wood : stdMat(0xc69a6c)); m.position.copy(a).add(b).multiplyScalar(0.5); m.lookAt(b.x, b.y, b.z); m.position.y -= 0.08; m.castShadow = true; m.receiveShadow = true; g.add(m);
  }
  for (let i = 0; i <= n * 2; i++) { const s = i / (n * 2); at(s, a); pts.push(a.clone().setY(a.y + 0.0)); }
  for (const sd of [-1, 1]) {
    const railPts = [];
    for (let i = 0; i <= n; i += 2) { at(i / n, a); const p = a.clone().addScaledVector(side, sd * 1.08); const post = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.07, 1.0, 6), dark); post.position.copy(p).setY(p.y + 0.42); post.castShadow = true; g.add(post); }
    for (let i = 0; i <= 24; i++) { at(i / 24, a); railPts.push(a.clone().addScaledVector(side, sd * 1.08).setY(a.y + 0.9)); }
    const tube = new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(railPts), 48, 0.05, 5), rope); g.add(tube);
    for (const s of [0.25, 0.75]) { at(s, a); const p = a.clone().addScaledVector(side, sd * 1.32); tLantern(g, p.x, p.z, 1.7, hue, p.y); }
  }
  scene.add(g);
  return { g, pts, at };
}
function tempestDecorate(api) {
  const { scene } = api;
  // labels on the night sky, a little warmer; the cards in the console
  const css = document.createElement('style');
  css.textContent = `.cgoal .bar i{ background: linear-gradient(90deg, #F2C14E, #13995f); }
    .dtag.office span{ background: #7AD8FF; color: #0a2a3a; }
    @media (max-width: 760px){ html body .dtag span.goal{ display: none !important; } html body .dtag.hall span{ display: none !important; } }`;
  document.head.appendChild(css);
  const isl = (id) => LAYOUT.islands.find((x) => x.id === id) || LAYOUT.companies.find((x) => x.id === id);
  const posOf = (c) => { const a = c.a * Math.PI / 180, R = c.r ?? LAYOUT.ringR; return new THREE.Vector3(Math.sin(a) * R, 0, Math.cos(a) * R); };
  const radOf = (c) => c.outer || 16 * (c.scale || 1) * (c.style === 'palace' ? 1 : 1);
  const link = (fromId, toId) => {
    const A = isl(fromId), B = isl(toId), pa = posOf(A), pb = posOf(B), dir = pb.clone().sub(pa).normalize();
    const p0 = pa.clone().addScaledVector(dir, radOf(A) - 0.4).setY(0.14), p1 = pb.clone().addScaledVector(dir, -(radOf(B) - 0.4)).setY(0.14 + (B.y ?? 0) * 0);
    const br = LAYOUT.ground ? tempestRoad(scene, p0.setY(0.03), p1.setY(0.03)) : tempestBridge(scene, p0, p1, typeof B.hue === 'number' ? B.hue : 0xffb35c);
    TEMPEST_BRIDGES[toId] = { pts: br.pts, from: fromId };
    mergeStatic(br.g);
  };
  for (const id of ['sol', 'content', 'snout', 'stay', 'next']) link('palace', id);
  link('sol', 'offdefault'); link('sol', 'socialhouse');
  hall.fixedTop = true;
  if (LAYOUT.ground) tempestCity(api);
}
function tempestFrame(dt) {
  const t = clockT.now;
  if (tempest.emblem) {
    tempest.emblem.rotation.y += dt * 0.5;
    tempest.emblem.position.y = (tempest.throneY || 24) + Math.sin(t * 1.3) * 0.25;
    const wait = asks.length > 0, pulse = 0.5 + 0.5 * Math.sin(t * 5);
    tempest.starMat.emissive.setHex(wait ? 0xffb547 : 0x3dffb3);
    tempest.starMat.emissiveIntensity = wait ? 1.6 + pulse * 2.4 : 1.2 + night.k * 1.2;
    const d = tempest.palace; if (d) { tempest.emblem.getWorldPosition(hallTop); hallTop.y += 1.2; }
  }
  for (const m of TEMPEST_CITY.mixers) m.update(dt);
  for (const c of TEMPEST_CITY.cars) {  // little red cars driving the roads, there and back
    c.t += dt * c.speed / c.len; if (c.t > 1) { c.t = 0; c.dir *= -1; }
    const k = c.dir > 0 ? c.t : 1 - c.t; c.mesh.position.lerpVectors(c.a, c.b, k);
    c.mesh.position.addScaledVector(c.side, c.dir > 0 ? 0.6 : -0.6); c.mesh.rotation.y = c.dir > 0 ? c.yaw : c.yaw + Math.PI;
  }
  if ((tempest.goalT -= dt) <= 0) { tempest.goalT = 1.5; for (const d of city.districts.values()) tempestDrawGoal(d); }
}


// =====================================================================
// (City) Tempest on the ground: a real low-poly city round the company campuses
// =====================================================================
// Pale ground, roads between the campuses, blocks of dark buildings with lit windows, round white trees, red cars,
// and the city's landmarks (modelled in Blender: hq-world/blender/city_models.py), each with an icon pin and the
// agent who works there. Everything static is merged so the whole city is a few draw calls.
const TEMPEST_CITY = { mixers: [], cars: [], roads: [] };
const TEMPEST_LANDMARKS = [
  { model: 'hospital', name: 'Hospital', who: 'Valkyrie · keeps every agent healthy', icon: '🏥', a: 14, r: 112 },
  { model: 'bank', name: 'Bank', who: 'Senna & Monza · money', icon: '🏦', a: 92, r: 104 },
  { model: 'courthouse', name: "Founder's Court", who: 'judges your company ideas · /brief', icon: '⚖️', a: 162, r: 112 },
  { model: 'police', name: 'Police station', who: 'Security · Strix', icon: '🚓', a: -162, r: 110 },
  { model: 'workshop', name: "Engineer's workshop", who: "Diablo's engineer · builds and fixes", icon: '🛠️', a: -8, r: 100 },
];
const TEMPEST_HOMES = [[30, 158], [38, 160], [46, 158], [54, 160], [132, 152], [140, 154], [148, 152], [-150, 154], [-142, 156], [-112, 168], [-104, 170]];

function tempestRoad(scene, p0, p1) {
  const G = LAYOUT.ground, len = p0.distanceTo(p1), mid = p0.clone().add(p1).multiplyScalar(0.5), yaw = Math.atan2(p1.x - p0.x, p1.z - p0.z);
  const g = new THREE.Group();
  const road = new THREE.Mesh(new THREE.BoxGeometry(3.6, 0.06, len), stdMat(G.road)); road.position.copy(mid); road.rotation.y = yaw; road.receiveShadow = true; g.add(road);
  for (let d = 1; d < len - 1; d += 2.4) {  // the dashed centre line
    const dash = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.07, 1.1), stdMat(0xffffff)); dash.position.lerpVectors(p0, p1, d / len).setY(0.04); dash.rotation.y = yaw; g.add(dash);
  }
  scene.add(g);
  const pts = []; for (let i = 0, n = Math.max(2, Math.ceil(len)); i <= n; i++) pts.push(new THREE.Vector3().lerpVectors(p0, p1, i / n).setY(0.12));
  TEMPEST_CITY.roads.push({ a: p0.clone(), b: p1.clone() });
  return { g, pts, at: null };
}

function tempestWindowTex(seed) {
  return canvasTex(64, 64, (g, w, h) => {
    g.fillStyle = '#34363d'; g.fillRect(0, 0, w, h);
    const r = rng(seed);
    for (let y = 0; y < 4; y++) for (let x = 0; x < 4; x++) {
      const lit = r() < 0.55; g.fillStyle = lit ? (r() < 0.8 ? '#ffd98a' : '#bfe6ff') : '#4a4e58';
      g.fillRect(x * 16 + 4, y * 16 + 4, 8, 9);
    }
  });
}

function tempestCity(api) {
  const { scene } = api, G = LAYOUT.ground;
  // clouds and the cloud sea belong to the sky world; the city stands on the ground
  try { for (const c of clouds) c.visible = false; cloudSea.visible = false; } catch (e) { /* older engine */ }
  const floor = new THREE.Mesh(new THREE.CircleGeometry(300, 72).rotateX(-Math.PI / 2), stdMat(G.floor));
  floor.position.y = -0.3; floor.receiveShadow = true; scene.add(floor);

  // what to keep clear: campuses, the palace, roads, landmarks, homes
  const keep = [];
  for (const isl of [...LAYOUT.islands, ...LAYOUT.companies]) {
    const a = isl.a * Math.PI / 180, R = isl.r ?? LAYOUT.ringR, rad = (isl.outer || 16 * (isl.scale || 1)) + 6;
    keep.push({ x: Math.sin(a) * R, z: Math.cos(a) * R, r: isl.id === 'palace' ? TEMPEST_PALACE_R + 14 : rad + 6 });
  }
  const at = (a, r) => ({ x: Math.sin(a * Math.PI / 180) * r, z: Math.cos(a * Math.PI / 180) * r });
  for (const L of TEMPEST_LANDMARKS) keep.push({ ...at(L.a, L.r), r: 11 });
  for (const [a, r] of TEMPEST_HOMES) keep.push({ ...at(a, r), r: 4.5 });
  const nearRoad = (x, z, m) => TEMPEST_CITY.roads.some(({ a, b }) => {
    const abx = b.x - a.x, abz = b.z - a.z, t = clamp(((x - a.x) * abx + (z - a.z) * abz) / (abx * abx + abz * abz || 1), 0, 1);
    return Math.hypot(a.x + abx * t - x, a.z + abz * t - z) < m;
  });
  const free = (x, z, m) => !keep.some((k) => Math.hypot(k.x - x, k.z - z) < k.r + m) && !nearRoad(x, z, m + 2);

  // city blocks: dark towers with lit windows (UVs scaled so every window is the same size), merged per texture
  const r = rng(4242), towers = [[], [], []], trees = [], trunks = [];
  for (let gx = -250; gx <= 250; gx += 13) for (let gz = -250; gz <= 250; gz += 13) {
    const x = gx + (r() - 0.5) * 3, z = gz + (r() - 0.5) * 3, d = Math.hypot(x, z);
    if (d > 270 || d < 30) continue;
    if (!free(x, z, 3)) { if (free(x, z, 0.5) && r() < 0.5) trees.push([x, z, 0.8 + r() * 0.7]); continue; }
    if (r() < 0.3) { trees.push([x, z, 1 + r() * 0.9], [x + 2.5, z - 1.5, 0.8 + r() * 0.6]); continue; } // a little park
    // low near the campuses so the offices stay in view, a taller skyline on the outer ring
    const w = 4 + r() * 3.5, dd = 4 + r() * 3.5, h = d < 150 ? 2.5 + Math.pow(r(), 1.4) * 6 : 5 + Math.pow(r(), 1.5) * 22;
    const geo = new THREE.BoxGeometry(w, h, dd).translate(x, h / 2 - 0.3, z);
    const uv = geo.attributes.uv;
    for (let i = 0; i < uv.count; i++) {
      const face = Math.floor(i / 4);  // +x -x +y -y +z -z
      if (face === 2 || face === 3) { uv.setXY(i, 0.02, 0.02); continue; }
      const span = face < 2 ? dd : w;
      uv.setXY(i, uv.getX(i) * span / 2.2, uv.getY(i) * h / 2.2);
    }
    towers[Math.floor(r() * 3)].push(geo);
    if (r() < 0.35) { const rh = 0.6 + r(); towers[0].push(new THREE.BoxGeometry(w * 0.4, rh, dd * 0.4).translate(x, h - 0.3 + rh / 2, z)); } // roof box
  }
  towers.forEach((list, i) => {
    if (!list.length) return;
    const tex = tempestWindowTex(11 + i); tex.wrapS = tex.wrapT = THREE.RepeatWrapping; tex.magFilter = THREE.NearestFilter;
    const m = new THREE.MeshStandardMaterial({ color: 0xffffff, map: tex, emissive: 0xffffff, emissiveMap: tex, emissiveIntensity: 0.35, roughness: 0.85 });
    const mesh = new THREE.Mesh(mergeGeometries(list, false), m); mesh.castShadow = true; mesh.receiveShadow = true; scene.add(mesh);
    list.forEach((g) => g.dispose());
  });
  // round white trees along the roads and in the parks
  for (const { a, b } of TEMPEST_CITY.roads) {
    const len = a.distanceTo(b), side = new THREE.Vector3(b.z - a.z, 0, -(b.x - a.x)).normalize();
    for (let d = 3; d < len - 3; d += 4.5) for (const s of [-1, 1]) { const p = new THREE.Vector3().lerpVectors(a, b, d / len).addScaledVector(side, s * 3.2); trees.push([p.x, p.z, 0.75]); }
  }
  for (const [x, z, k] of trees) {
    trees.geos = trees.geos || [];
    trees.geos.push(new THREE.IcosahedronGeometry(1.05 * k, 1).translate(x, 1.5 * k + 0.2, z));
    trunks.push(new THREE.CylinderGeometry(0.1 * k, 0.12 * k, 1.0 * k, 5).translate(x, 0.5 * k - 0.3, z));
  }
  if (trees.geos?.length) { const t = new THREE.Mesh(mergeGeometries(trees.geos, false), stdMat(0xfbfaf6, { flat: true })); t.castShadow = true; scene.add(t); }
  if (trunks.length) scene.add(new THREE.Mesh(mergeGeometries(trunks, false), stdMat(0x55575e)));

  // little red cars on every road
  const carMat = stdMat(0xe0394f), glass = stdMat(0x2b2d33);
  TEMPEST_CITY.roads.forEach(({ a, b }, i) => {
    for (let k = 0; k < 2; k++) {
      const car = new THREE.Group();
      const body = new THREE.Mesh(new RoundedBoxGeometry(0.9, 0.42, 1.7, 2, 0.12), k ? stdMat(0xf4f2ec) : carMat); body.position.y = 0.34; body.castShadow = true; car.add(body);
      const top = new THREE.Mesh(new RoundedBoxGeometry(0.75, 0.32, 0.9, 2, 0.1), glass); top.position.set(0, 0.68, -0.1); car.add(top);
      scene.add(car);
      const len = a.distanceTo(b);
      TEMPEST_CITY.cars.push({ mesh: car, a, b, len, t: (i * 0.37 + k * 0.5) % 1, dir: k ? -1 : 1, speed: 6 + k * 2,
        side: new THREE.Vector3(b.z - a.z, 0, -(b.x - a.x)).normalize(), yaw: Math.atan2(b.x - a.x, b.z - a.z) });
    }
  });

  // the landmarks (Blender models, animated) with their icon pins
  const place = (name, x, z, scale, pin) => hqModel(name).then((gltf) => {
    const o = gltf.scene; o.position.set(x, -0.3, z); o.scale.setScalar(scale); o.rotation.y = Math.atan2(-x, -z);
    o.traverse((m) => { if (m.isMesh) { m.castShadow = true; m.receiveShadow = true; } });
    scene.add(o);
    if (gltf.animations?.length) { const mx = new THREE.AnimationMixer(o); for (const c of gltf.animations) mx.clipAction(c).play(); TEMPEST_CITY.mixers.push(mx); }
    if (pin) {
      const el = document.createElement('div'); el.className = 'dtag landmark';
      el.innerHTML = `<b>${pin.icon} ${pin.name}</b><span>${pin.who}</span>`;
      const tag = new CSS2DObject(el); tag.position.set(x, 11 * scale, z); scene.add(tag);
    }
  }).catch((e) => console.warn('landmark', name, e));
  for (const L of TEMPEST_LANDMARKS) { const { x, z } = at(L.a, L.r); place(L.model, x, z, 1.25, L); }
  for (const [a, rr] of TEMPEST_HOMES) { const { x, z } = at(a, rr); place('house', x, z, 1.0, null); }
  const homes = at(42, 166), el = document.createElement('div'); el.className = 'dtag landmark';
  el.innerHTML = '<b>🏠 Homes</b><span>where the team lives</span>';
  const tag = new CSS2DObject(el); tag.position.set(homes.x, 6, homes.z); scene.add(tag);
  const css = document.createElement('style');
  css.textContent = '.dtag.landmark b{ background:#2b2d33; color:#fff; } .dtag.landmark span{ background:#ffffffee; color:#2b2d33; }';
  document.head.appendChild(css);
}
