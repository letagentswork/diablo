// @title Diablo HQ · One Big Island
// Variant 4, "One Big Island": the whole Let Agents Work company on one large floating island. Diablo Tower stands at
// the far end; in front of it an open-air office floor holds the five departments as desk clusters (Content, Money,
// Growth, Ops, Offdefault Desk) with name plates on the desks and a sign on each department's building. A plaza with
// a fountain sits in the middle, a ring road with hover-cars runs round the island, and a helipad and a garden sit
// beside the tower. For a bus message to another department the Orbit gets up, walks to the edge of its cluster and
// across the floor to the other one, and walks back afterwards. Offdefault and StayEdge float in the distance.
//
// Only knobs and decorate(): the variant sits at the top of the app module, so decorate() reaches the shared code by
// name. It turns each department district into a "pod" (no island of its own, no ring road, cottages, gate or outer
// lamps; District.prototype.build wrapped), walks couriers across the floor (Robot.prototype goalFor /
// courierLaunch / beamOut / beamBackIn / update wrapped), points the overview and the reel's orbit at the big island
// (overview, director.update), drops the monorail (ensureLoop) and draws the island, floor, road and cars.
const V4C = { x: 0, z: 28 };                         // the big island's middle; Diablo Tower is at 0,0 (its far end)
const V4_ISL = { rx: 48, rz: 56 };                   // its grass
const V4_ROAD = { rx: 42, rz: 50, w: 3.2 };          // the ring road's centre line and width
const v4Pod = (id, name, agents, hue, x, z) => ({ id, name, agents, hue, a: Math.atan2(x, z) * 180 / Math.PI, r: Math.hypot(x, z) });
const HQ_VARIANT_DEF = {
  THEME: { variant: 'v4-one-big-island' },
  LAYOUT: {
    islands: [
      v4Pod('content', 'Content Studio', ['diablo'], 0xff8fb5, 0, 24),
      v4Pod('money', 'Money', ['senna', 'monza', 'ultima', 'carrera'], 0x6fdcb0, -21, 33),
      v4Pod('growth', 'Growth', ['chiron', 'miura', 'huayra', 'zonda', 'veyron'], 0x8fb4f2, 21, 33),
      v4Pod('ops', 'Ops', ['valkyrie', 'enzo'], 0xf2a65a, -12, 53),
      v4Pod('offdesk', 'Offdefault Desk', ['testarossa'], 0xc8a2f0, 12, 53),
    ],
    companies: [
      { id: 'offdefault', name: 'Offdefault', note: 'Coming soon', hue: 0xff3d7f, a: -138, r: 84, scale: 0.6 },
      { id: 'stayedge', name: 'StayEdge', note: 'Coming soon', hue: 0x7ad8ff, a: 138, r: 84, scale: 0.6 },
      { id: 'next', name: 'Your next company', note: 'Empty plot', empty: true, hue: 0xf6f4ee, a: 180, r: 64, scale: 0.55 },
    ],
    // overview: the distance to the island's middle; elev: its angle (radians); portrait: phones held upright
    camera: { introFrom: [-90, 210, 360], introTo: [0, 110, 150], overview: 1, view: 118, elev: 0.74, portrait: 1.5, portraitElev: 0.98, targetY: 0 },
  },
  decorate(api) {
    const { THREE, scene } = api;
    const C = V4C, V = (x, y, z) => new THREE.Vector3(x, y, z);

    // ================= the big island: rock, grass, office floor, ring road =================
    const G = new THREE.Group();
    const under = makeIslandBase(16, 4242);
    for (const c of [...under.children]) if (c !== under.userData.bits && c.material !== EARTH_MAT) under.remove(c); // just the rock
    under.scale.set(3.0, 1.7, 3.45); under.position.set(C.x, 0, C.z); under.userData.bits.userData.keep = true;
    scene.add(under);
    const grass = new THREE.Mesh(jitter(new THREE.CylinderGeometry(1, 0.97, 1.6, 44, 1), 0.012, 77).translate(0, -0.8, 0), stdMat(GRASS, { flat: true }));
    grass.scale.set(V4_ISL.rx, 1, V4_ISL.rz); grass.position.set(C.x, 0, C.z); grass.receiveShadow = true; G.add(grass);
    // shapes lie in x,y; turned flat, (x, y) lands on (x, -z)
    const ellipse = (p, rx, rz, hole) => { p.absellipse(C.x, -C.z, rx, rz, 0, Math.PI * 2, !!hole); return p; };
    const ring = (rIn, rOut, y, mat) => {
      const s = ellipse(new THREE.Shape(), V4_ROAD.rx + rOut, V4_ROAD.rz + rOut); s.holes.push(ellipse(new THREE.Path(), V4_ROAD.rx + rIn, V4_ROAD.rz + rIn, true));
      const m = new THREE.Mesh(new THREE.ShapeGeometry(s, 160).rotateX(-Math.PI / 2), mat); m.position.y = y; m.receiveShadow = true; return m;
    };
    const hw = V4_ROAD.w / 2;
    // the office floor: pale tiles inside the road, round the tower's lawn
    const tiles = canvasTex(128, 128, (g, w, h) => {
      g.fillStyle = '#ece6da'; g.fillRect(0, 0, w, h);
      g.fillStyle = 'rgba(90,80,60,.10)'; g.fillRect(0, 0, w, 3); g.fillRect(0, 0, 3, h);
      g.fillStyle = 'rgba(255,255,255,.35)'; g.fillRect(3, 3, w - 3, 2);
    }, { repeat: true });
    tiles.repeat.set(1 / 3.2, 1 / 3.2);
    const fs = ellipse(new THREE.Shape(), V4_ROAD.rx - hw - 0.4, V4_ROAD.rz - hw - 0.4);
    const lawn = new THREE.Path(); lawn.absarc(0, 0, 17.4, 0, Math.PI * 2, true); fs.holes.push(lawn);
    const floor = new THREE.Mesh(new THREE.ShapeGeometry(fs, 160).rotateX(-Math.PI / 2), new THREE.MeshStandardMaterial({ map: tiles, roughness: 0.92 }));
    floor.position.y = 0.025; floor.receiveShadow = true; G.add(floor);
    G.add(ring(-hw - 0.4, -hw, 0.05, stdMat(CURB)));
    G.add(ring(-hw, hw, 0.04, stdMat(ASPHALT, { roughness: 0.95 })));
    G.add(ring(hw, hw + 0.8, 0.05, stdMat(CURB)));
    const dashes = [];
    for (let i = 0; i < 96; i++) {
      const t = (i / 96) * Math.PI * 2, x = C.x + Math.sin(t) * V4_ROAD.rx, z = C.z + Math.cos(t) * V4_ROAD.rz;
      dashes.push(new THREE.BoxGeometry(0.1, 0.02, 0.9).rotateY(Math.atan2(Math.cos(t) * V4_ROAD.rx, -Math.sin(t) * V4_ROAD.rz)).translate(x, 0.06, z));
    }
    G.add(new THREE.Mesh(mergeGeometries(dashes), glowMat(THEME.c.road, 0.35, 1.8, { base: 0xbff5e2 }))); dashes.forEach((d) => d.dispose());
    // lamps along the outer sidewalk, trees on the rim and on the floor
    const r = rng(404);
    for (let i = 0; i < 22; i++) {
      const t = (i / 22) * Math.PI * 2 + 0.07, l = makeLamp(); l.scale.setScalar(1.45);
      l.position.set(C.x + Math.sin(t) * (V4_ROAD.rx + hw + 0.45), 0.05, C.z + Math.cos(t) * (V4_ROAD.rz + hw + 0.45)); G.add(l);
    }
    for (let i = 0; i < 30; i++) {
      const t = (i / 30) * Math.PI * 2 + r() * 0.12, k = 0.35 + r() * 0.5, tr = makeTree(r, 1.15 + r() * 0.6);
      tr.position.set(C.x + Math.sin(t) * (V4_ROAD.rx + hw + 1.6 + k * 1.4), 0, C.z + Math.cos(t) * (V4_ROAD.rz + hw + 1.6 + k * 1.4)); G.add(tr);
    }
    const planter = (x, z, s = 1.2) => {
      const p = new THREE.Mesh(new RoundedBoxGeometry(1.5, 0.55, 1.5, 2, 0.12), stdMat(0xd8cfbf)); p.position.set(x, 0.3, z); p.castShadow = true; G.add(p);
      const t = makeTree(r, s, 0.56); t.position.set(x, 0.55, z); G.add(t);
    };
    for (const [x, z] of [[-11, 28], [11, 28], [-31, 21], [31, 21], [-24, 47], [24, 47], [0, 62], [-30, 44], [30, 44], [-6, 67], [6, 67]]) planter(x, z);

    // ---- the plaza in the middle: paving, a mint ring, a fountain and benches ----
    const PZ = V(0, 0, 40.5);
    const pave = new THREE.Mesh(new THREE.CylinderGeometry(4.6, 4.6, 0.1, 48), stdMat(PAVE_DARK)); pave.position.set(PZ.x, 0.06, PZ.z); pave.receiveShadow = true; G.add(pave);
    const inlay = new THREE.Mesh(new THREE.TorusGeometry(4.2, 0.06, 4, 64).rotateX(Math.PI / 2), glowMat(THEME.c.mint, 0.5, 2.2)); inlay.position.set(PZ.x, 0.12, PZ.z); G.add(inlay);
    const basin = new THREE.Mesh(new THREE.CylinderGeometry(1.5, 1.6, 0.45, 32), stdMat(0xf3ede2)); basin.position.set(PZ.x, 0.3, PZ.z); basin.castShadow = true; G.add(basin);
    const water = new THREE.Mesh(new THREE.CircleGeometry(1.32, 32).rotateX(-Math.PI / 2), glowMat(0x7fe8ff, 0.35, 1.6, { base: 0x5fc8e8, roughness: 0.15 })); water.position.set(PZ.x, 0.5, PZ.z); G.add(water);
    for (const a of [0.6, 2.2, 3.8, 5.4]) {
      const b = new THREE.Mesh(new RoundedBoxGeometry(1.5, 0.16, 0.48, 2, 0.06), stdMat(0xa8754f)); b.position.set(PZ.x + Math.sin(a) * 3.3, 0.45, PZ.z + Math.cos(a) * 3.3); b.rotation.y = a + Math.PI / 2; b.castShadow = true; G.add(b);
    }
    // ---- the helipad beside the tower, with a hover-car parked on it ----
    const HP = V(27, 0, 6);
    const pad = new THREE.Mesh(new THREE.CylinderGeometry(3.4, 3.6, 0.2, 40), stdMat(0x2a3044, { metalness: 0.4, roughness: 0.5 })); pad.position.set(HP.x, 0.1, HP.z); pad.receiveShadow = true; G.add(pad);
    const padRing = new THREE.Mesh(new THREE.TorusGeometry(3.0, 0.07, 4, 64).rotateX(Math.PI / 2), glowMat(THEME.c.glow, 0.9, 2.6)); padRing.position.set(HP.x, 0.22, HP.z); G.add(padRing);
    for (const [x, z, w, d] of [[-0.75, 0, 0.32, 2.2], [0.75, 0, 0.32, 2.2], [0, 0, 1.2, 0.32]]) { const h = new THREE.Mesh(new THREE.BoxGeometry(w, 0.03, d), stdMat(0xf6f4ee)); h.position.set(HP.x + x, 0.22, HP.z + z); G.add(h); }
    for (let i = 0; i < 6; i++) { const a = (i / 6) * Math.PI * 2, l = new THREE.Mesh(new THREE.SphereGeometry(0.1, 8, 6), glowMat(0xffd08a, 0.6, 3)); l.position.set(HP.x + Math.sin(a) * 3.45, 0.24, HP.z + Math.cos(a) * 3.45); G.add(l); }
    const parked = makeHoverCar(THEME.c.pink); parked.position.set(HP.x + 0.4, 0.7, HP.z - 0.6); parked.rotation.y = -0.6; scene.add(parked);
    // ---- the garden on the other side: trees round two benches ----
    for (let i = 0; i < 8; i++) { const a = (i / 8) * Math.PI * 2 + r() * 0.3, d = 2.6 + r() * 2.2, t = makeTree(r, 1.0 + r() * 0.5); t.position.set(-27 + Math.sin(a) * d, 0, 6 + Math.cos(a) * d); G.add(t); }
    for (const [x, z, a] of [[-28.2, 5.2, 0.4], [-25.6, 7.4, -1.1]]) { const b = new THREE.Mesh(new RoundedBoxGeometry(1.5, 0.16, 0.48, 2, 0.06), stdMat(0xa8754f)); b.position.set(x, 0.45, z); b.rotation.y = a; b.castShadow = true; G.add(b); }
    mergeStatic(G); scene.add(G);

    // ---- hover-cars on the ring road (two lanes, opposite ways) ----
    const cars = [0xff6b6b, 0x4dabf7, 0xffd43b, 0x69db7c, 0xf783ac, 0x9775fa, 0x38d9a9].map((col, i) => {
      const g = makeHoverCar(col); scene.add(g);
      return { g, lane: i % 2 ? hw * 0.5 : -hw * 0.5, dir: i % 2 ? -1 : 1, t: (i / 7) * Math.PI * 2, v: 4.6 + (i % 3) * 0.7, bob: i * 1.3 };
    });

    // ================= departments as pods on the floor =================
    const keep = { makeIslandBase, makeRoadRing, makeGate, buildHouse, makeLamp, makeTree };
    const ob = District.prototype.build;
    District.prototype.build = function () {
      let trees = 0;
      makeIslandBase = () => { const g = new THREE.Group(), bits = new THREE.Group(); g.add(bits); g.userData.bits = bits; return g; };
      makeRoadRing = () => new THREE.Group();
      makeGate = () => new THREE.Group();
      buildHouse = () => new THREE.Group();
      makeLamp = () => new THREE.Group();
      makeTree = (rr, s, y) => (trees++ < 2 ? keep.makeTree(rr, s, y) : new THREE.Group()); // the two behind the building stay
      try { ob.call(this); } finally { ({ makeIslandBase, makeRoadRing, makeGate, buildHouse, makeLamp, makeTree } = keep); }
      this.homeLights.mesh.visible = false;
      this.pickMesh.scale.set(0.55, 1, 0.55);
      this.riseStart = performance.now() - 9000; // they stand on the floor from the start (no rising out of the clouds)
      // the department's sign over its building's door
      const isl = this.island, sign = new THREE.Mesh(new THREE.PlaneGeometry(3.9, 0.66), new THREE.MeshBasicMaterial({ map: signTex(1024, 172, (isl?.name || this.title).toUpperCase(), { bg: THEME.css.ink, fg: '#ffffff', bar: hexCss(this.hue), size: 92 }), toneMapped: false }));
      sign.position.set(0, 3.05, TOWER_Z + HQ_D / 2 + 0.04); this.group.add(sign);
    };
    District.prototype.claimHome = () => null;                 // no cottages: helpers beam in at the pod's pad
    const od = District.prototype.develop;
    District.prototype.develop = function (doc) { od.call(this, doc); return 0; }; // no extra buildings round the pods
    freeLaneAngle = () => null;                                 // no cars on (missing) pod roads
    const noLoop = { addStation() {}, removeStation() {} };
    ensureLoop = () => noLoop;                                  // no monorail: it would cut through the floor

    // ================= couriers walk across the floor =================
    const _w = new THREE.Vector3();
    // a point on a pod's walkable edge, the one nearest world point (wx, wz)
    function podEdge(d, wx, wz) {
      d.group.updateMatrixWorld(); const p = d.group.worldToLocal(_w.set(wx, 0, wz));
      let best = null, bd = Infinity;
      for (let i = 0; i < 40; i++) {
        const a = (i / 40) * Math.PI * 2, x = Math.sin(a) * 7.6, z = Math.cos(a) * 7.6;
        if (!walkable(d, x, z)) continue;
        const dd = Math.hypot(p.x - x, p.z - z); if (dd < bd) { bd = dd; best = { x, z }; }
      }
      return best || { x: PAD.x, z: PAD.z };
    }
    const toWorld = (d, p) => { d.group.updateMatrixWorld(); return d.group.localToWorld(new THREE.Vector3(p.x, 0, p.z)); };
    // walk bot straight from world point a to b (in its own district's frame), drawing the route on the floor; the
    // route rides msgr.flights, whose landing calls onLand
    function startCross(bot, a, b, color, onLand) {
      bot.d.group.updateMatrixWorld();
      const la = bot.d.group.worldToLocal(a.clone()), lb = bot.d.group.worldToLocal(b.clone());
      const len = Math.hypot(lb.x - la.x, lb.z - la.z);
      const arc = makeArc(a.clone().setY(0.3), b.clone().setY(0.3), color, 0.5, 0.05, 2.4); scene.add(arc);
      const flight = { arc, env: new THREE.Object3D(), t: 0, dur: Math.max(1.2, len / 2.5), to: b.clone().setY(1.1), color, fade: 0, onLand };
      msgr.flights.push(flight);
      bot.d.releaseDesk(bot); bot.d.releaseSpots(bot);
      bot.mode = 'cross'; bot.path = bot.pathTo = bot.moment = null; bot.atDesk = false; // (goal stays: update() still reads it this frame)
      bot._x = { a: la, b: lb, flight, face: Math.atan2(lb.x - la.x, lb.z - la.z) };
    }
    const og = Robot.prototype.goalFor;
    Robot.prototype.goalFor = function () {
      if (this._v4out) return { x: this._v4out.x, z: this._v4out.z, face: this._v4out.face };
      const c = this.courier;
      if (c && !this.leaving && c.phase === 'toPad' && !this.visitor && c.target && c.target.d !== this.d && !this.moment?.hold) {
        this.d.releaseDesk(this); this.d.releaseSpots(this);
        if (!c.exit) { const t = toWorld(c.target.d, { x: 0, z: 0 }); c.exit = podEdge(this.d, t.x, t.z); }
        return { x: c.exit.x, z: c.exit.z, face: 0, launch: true };
      }
      return og.call(this);
    };
    const ol = Robot.prototype.courierLaunch;
    Robot.prototype.courierLaunch = function () {
      const c = this.courier;
      if (!c || this.visitor || !c.target || c.target.d === this.d || c.target.d.dead) return ol.call(this);
      const B = c.target.d, from = toWorld(this.d, this.pos), entry = podEdge(B, from.x, from.z), to = toWorld(B, entry);
      c.phase = 'crossing'; c.deadline = clockT.now + 60;
      const exit = { x: this.pos.x, z: this.pos.z };
      startCross(this, from, to, this.carry?.userData.color || THEME.c.glow, () => {
        // at the other pod's edge: this one waits out of sight, a copy carries on to the agent (as a visitor would)
        this.dropCarry(); this.mode = 'away'; this.scale = 0; this.walking = false;
        this._v4away = { until: clockT.now + 75, exit };
        if (B.dead || B.leaving || c.target.gone) { v4Home(this); return; }
        const v = new Robot(B, { ...this.data, id: 'visit-' + (++msgr.n), visitor: true, parent: '__visit', status: 'working', kind: 'hold', waiting: false, sleep: false, setup: false });
        if (v.beam) { disposeMesh(v.beam); v.beam = null; }
        v.mode = 'live'; v.scale = 1; v.pos.set(entry.x, 0, entry.z); v.groundY = groundAt(entry.x, entry.z); v.heading = Math.atan2(-entry.x, -entry.z);
        v._v4home = this; B.robots.set(v.id, v);
        v.pendingCourier = { target: c.target, kind: c.kind || 'fyi', opts: { onDone: c.onDone, deadline: clockT.now + 32 } };
      });
    };
    // the sender back on its own floor, where it left, and on to its desk
    function v4Home(A) {
      const aw = A._v4away; if (!aw || A.gone) return;
      A._v4away = null; A.courier = null; A.mode = 'live'; A.scale = 1; A.pos.set(aw.exit.x, 0, aw.exit.z); A.path = A.pathTo = A.goal = null;
    }
    // a visitor done with its errand walks back to its pod's edge (not a beam) ...
    const obo = Robot.prototype.beamOut;
    Robot.prototype.beamOut = function () {
      const A = this._v4home;
      if (!A || this._v4out || this.mode !== 'live' || A.gone || A.d.dead || !A._v4away) return obo.call(this);
      const home = toWorld(A.d, A._v4away.exit), e = podEdge(this.d, home.x, home.z);
      this._v4out = { x: e.x, z: e.z, face: Math.atan2(e.x, e.z) };
    };
    // ... and the sender waits for it (its own beam home is the fallback when the walk can't happen)
    const obb = Robot.prototype.beamBackIn;
    Robot.prototype.beamBackIn = function () { if (this._v4away && clockT.now < this._v4away.until) return; this._v4away = null; return obb.call(this); };
    const os = Robot.prototype.solid;
    Robot.prototype.solid = function () { return this.mode !== 'cross' && os.call(this); };
    const ou = Robot.prototype.update;
    Robot.prototype.update = function (dt) {
      if (this.mode !== 'cross') {
        ou.call(this, dt);
        if (this._v4out && this.mode === 'live' && !this.gone && Math.hypot(this.pos.x - this._v4out.x, this.pos.z - this._v4out.z) < 0.12) {
          const A = this._v4home; this._v4out = null;
          if (!A || !A._v4away || A.gone) { this.gone = true; return; }
          const from = toWorld(this.d, this.pos), to = toWorld(A.d, A._v4away.exit);
          startCross(this, from, to, THEME.c.glow, () => { this.gone = true; this.root.visible = false; v4Home(A); });
        }
        if (this._v4away && this.mode === 'away' && clockT.now > this._v4away.until) this.beamBackIn();
        return;
      }
      // across the floor, legs going
      const x = this._x, k = Math.min(1, x.flight.t);
      this.t += dt; this.tickMoment(dt);
      this.pos.set(x.a.x + (x.b.x - x.a.x) * k, 0, x.a.z + (x.b.z - x.a.z) * k);
      this.heading = angleDamp(this.heading, x.face, 10, dt);
      this.stepT = 0.25; this.walking = true;
      this.groundY = damp(this.groundY, groundAt(this.pos.x, this.pos.z), 14, dt);
      this.root.visible = true;
      this.root.position.copy(this.pos).setY(this.groundY + BOT_FEET);
      this.root.rotation.y = this.heading;
      this.root.scale.setScalar(BOT_SCALE);
      this.animate(dt); this.effects(dt);
    };

    // a celebration finds a crossing Orbit too: it dances on as it walks
    const hc = hqCheer;
    hqCheer = function (key, text, what) {
      const b = hqBot(key);
      if (!b || b.mode !== 'cross') return hc(key, text, what);
      b.mode = 'live'; try { hc(key, text, what); } finally { b.mode = 'cross'; }
    };

    // ================= camera: closer, office views of the big island =================
    overview = function (dur = 1.6) {
      const tall = camera.aspect < 0.9, cam = LAYOUT.camera, dist = cam.view * cam.overview * (tall ? cam.portrait : 1), el = tall ? cam.portraitElev : cam.elev;
      const az = Math.atan2(camera.position.x - controls.target.x, camera.position.z - controls.target.z);
      flyTo(V(C.x + Math.sin(az) * dist * Math.cos(el), dist * Math.sin(el), C.z + Math.cos(az) * dist * Math.cos(el)), V(C.x, cam.targetY, C.z), dur);
    };
    const du = director.update, _P = new THREE.Vector3(), _T = new THREE.Vector3();
    director.update = function (dt) {
      const s = this.shot;
      if (!s || s.type !== 'orbit' || this.t + dt > s.dur) return du.call(this, dt);
      this.t += dt; this.ang += dt * 0.09;
      const k = this.t / s.dur, R = 74, H = 40 + Math.sin(k * Math.PI) * 6;
      _P.set(C.x + Math.sin(this.ang) * R, H, C.z + Math.cos(this.ang) * R); _T.set(C.x, 1, C.z + 2);
      this.pos.x = damp(this.pos.x, _P.x, 1.8, dt); this.pos.y = damp(this.pos.y, _P.y, 1.8, dt); this.pos.z = damp(this.pos.z, _P.z, 1.8, dt);
      this.tgt.x = damp(this.tgt.x, _T.x, 2.5, dt); this.tgt.y = damp(this.tgt.y, _T.y, 2.5, dt); this.tgt.z = damp(this.tgt.z, _T.z, 2.5, dt);
      camera.position.copy(this.pos); controls.target.copy(this.tgt); camera.lookAt(this.tgt);
    };

    // ================= each frame: cars, island bits, desk name plates, the first overview =================
    const plates = new Map();
    const plateMat = (bot) => {
      const key = bot.agentKey;
      if (!plates.has(key)) {
        const look = AGENT_LOOK[key] || {}, name = bot.displayName ? bot.displayName() : key;
        plates.set(key, new THREE.MeshBasicMaterial({ toneMapped: false, map: canvasTex(320, 72, (g, w, h) => {
          g.fillStyle = THEME.css.ink; g.fillRect(0, 0, w, h);
          g.fillStyle = look.accent || THEME.css.mint; g.fillRect(0, 0, 14, h);
          g.fillStyle = '#ffffff'; g.font = `700 40px ${SIGN_FONT}`; g.textBaseline = 'middle'; g.fillText(name, 30, h / 2 + 2);
          if (look.title) { g.fillStyle = '#9aa09c'; g.font = `500 22px ${SIGN_FONT}`; g.textAlign = 'right'; g.fillText(look.title, w - 14, h / 2 + 3); }
        }) }));
      }
      return plates.get(key);
    };
    const plateGeo = new THREE.PlaneGeometry(1.12, 0.25);
    let plateT = 0, first = true;
    const hu = hqUpdate;
    hqUpdate = function (dt) {
      hu(dt);
      for (const c of cars) {
        c.t += (dt * c.v * c.dir) / ((V4_ROAD.rx + V4_ROAD.rz) / 2);
        const rx = V4_ROAD.rx + c.lane, rz = V4_ROAD.rz + c.lane, s = Math.sin(c.t), co = Math.cos(c.t);
        c.g.position.set(C.x + s * rx, 0.85 + Math.sin(clockT.now * 1.6 + c.bob) * 0.08, C.z + co * rz);
        c.g.rotation.set(0, Math.atan2(c.dir * co * rx, -c.dir * s * rz), 0);
      }
      under.userData.bits.rotation.y += dt * 0.02;
      if (first && !intro.on) { first = false; if (!selection.bot && !selection.district && !director.on) overview(1.4); }
      if ((plateT -= dt) > 0) return;
      plateT = 0.4;
      for (const d of city.districts.values()) for (const desk of d.desks) {
        const o = desk.occupant;
        if (!o || o.visitor || desk.plateKey === o.agentKey) continue;
        if (!desk.plate) { desk.plate = new THREE.Mesh(plateGeo, plateMat(o)); desk.plate.position.set(0, 0.6, 0.335); desk.group.add(desk.plate); }
        desk.plate.material = plateMat(o); desk.plateKey = o.agentKey;
      }
    };
  },
};
