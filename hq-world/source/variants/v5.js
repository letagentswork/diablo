// @title Diablo HQ · Islands at Night
// Variant 5, "Islands at Night": V1's layout (five department islands round Diablo Tower over the cloud sea) at night,
// its default and only look: a dark blue sky, a big moon, warm lit windows, lanterns along the ring roads, glowing mint
// road lines, pink neon gate signs, glowing Orbit visors and fireflies drifting over the islands. Labels turn into dark
// glass pills so they stay legible.
//
// Only knobs and decorate(): it reaches the shared code by name (the variant sits at the top of the app module), wraps
// District.prototype.build to add each island's lanterns and neon, and hqUpdate for the per-frame bits.
const V5_NIGHT = {
  top: 0x050922, bottom: 0x18225a, glow: 0x9fb4ff, fog: 0x141c4a, fogD: 0.0022,
  hemiS: 0x8ea4ff, hemiG: 0x2a1f48, hemiI: 1.0, envI: 0.05,
  sunC: 0xc4d2ff, sunI: 1.35, sunEl: 0.62, sunAz: -2.55,  // moonlight from the back left, where the moon hangs
  night: 1.0, exposure: 1.1, bloom: 0.9, stars: 1, cloud: 0x55639f,
};
const HQ_VARIANT_DEF = {
  THEME: {
    variant: 'v5-islands-at-night',
    timeOfDay: 'night',
    // night is the only look: the day and sunset presets (the T key, ?time=) are night too
    sky: { day: V5_NIGHT, sunset: V5_NIGHT, night: V5_NIGHT },
  },
  LAYOUT: {
    camera: { introFrom: [-110, 210, 400], introTo: [0, 140, 170], overview: 1.12, elev: 0.68, portrait: 1.22, portraitElev: 0.92, targetY: -2 },
  },
  decorate(api) {
    const { THREE, scene } = api;
    const MINT = THEME.c.mint, PINK = THEME.c.pink;

    // ---- labels: dark glass pills with paper text (legible over the night city) ----
    const css = document.createElement('style');
    css.textContent = `
      html body .dtag b{ background: rgba(10,14,38,.8); color: #F6F4EE; border: 1px solid rgba(61,255,179,.35); box-shadow: 0 0 14px rgba(61,255,179,.16); }
      html body .dtag span{ background: rgba(10,14,38,.74); color: #d9e4ff; border: 1px solid rgba(255,255,255,.08); }
      html body .dtag.soon b{ background: rgba(10,14,38,.62); color: #b9c3e6; border-color: rgba(255,61,127,.35); box-shadow: 0 0 14px rgba(255,61,127,.16); }
      html body .dtag.soon span{ background: #FF3D7F; color: #fff; border: 0; }
      html body .tag .n{ background: rgba(10,14,38,.86); color: #F6F4EE; border-color: rgba(61,255,179,.3); }
      html body .tag .n em{ color: #9fb0d8; }
      html body .tag .a{ background: rgba(10,14,38,.86); color: #d9e4ff; }`;
    document.head.appendChild(css);

    // a soft round dot, for fireflies, sky lanterns and the visor glow
    const dot = canvasTex(64, 64, (g, w, h) => {
      const gr = g.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, w / 2);
      gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.25, 'rgba(255,255,255,.75)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
      g.fillStyle = gr; g.fillRect(0, 0, w, h);
    });

    // ---- the moon: big, in the top left of the view, behind everything (it keeps its place on screen) ----
    const moonTex = canvasTex(512, 512, (g, w, h) => {
      const cx = w / 2, cy = h / 2;
      let gr = g.createRadialGradient(cx, cy, 60, cx, cy, 256);
      gr.addColorStop(0, 'rgba(190,205,255,.55)'); gr.addColorStop(0.35, 'rgba(150,170,255,.16)'); gr.addColorStop(1, 'rgba(120,140,255,0)');
      g.fillStyle = gr; g.fillRect(0, 0, w, h);
      gr = g.createRadialGradient(cx - 30, cy - 34, 10, cx, cy, 104);
      gr.addColorStop(0, '#fffdf3'); gr.addColorStop(0.7, '#eeebdc'); gr.addColorStop(1, '#d7d6cf');
      g.fillStyle = gr; g.beginPath(); g.arc(cx, cy, 102, 0, Math.PI * 2); g.fill();
      g.fillStyle = 'rgba(150,150,170,.22)';
      for (const [x, y, r] of [[-30, -18, 22], [28, 30, 16], [36, -36, 11], [-14, 42, 13], [-48, 22, 9], [10, -4, 8], [52, 8, 7]]) { g.beginPath(); g.arc(cx + x, cy + y, r, 0, Math.PI * 2); g.fill(); }
    });
    const moon = new THREE.Sprite(new THREE.SpriteMaterial({ map: moonTex, transparent: true, depthWrite: false, fog: false, toneMapped: false }));
    moon.renderOrder = 8; moon.scale.setScalar(150); scene.add(moon); // drawn after the cloud sea's puffs (they don't write depth); islands still hide it
    const _m = new THREE.Vector3();
    function placeMoon() {
      const tall = camera.aspect < 0.9;
      _m.set(tall ? -0.42 : -0.5, tall ? 0.6 : 0.56, 0.5).unproject(camera).sub(camera.position).normalize();
      // in front of the cloud sea's floor (it writes depth, 78 below): nearer when the view looks down
      const far = _m.y < -0.01 ? Math.min(480, (camera.position.y + 66) / -_m.y) : 480; // (and inside its 700 rim)
      moon.position.copy(camera.position).addScaledVector(_m, far);
      moon.scale.setScalar((tall ? 0.165 : 0.2) * far);
    }

    // ---- fireflies over every island, and warm sky lanterns rising out of the cloud sea ----
    const spots = [{ x: 0, z: 0, r: 15 }];
    for (const isl of LAYOUT.islands) { const a = (isl.a || 0) * Math.PI / 180, R = isl.r || LAYOUT.ringR; spots.push({ x: Math.sin(a) * R, z: Math.cos(a) * R, r: 15 }); }
    const rf = rng(505), NF = spots.length * 46, fly = [];
    const fPos = new Float32Array(NF * 3), fCol = new Float32Array(NF * 3);
    for (let i = 0; i < NF; i++) {
      const s = spots[i % spots.length], a = rf() * Math.PI * 2, d = Math.sqrt(rf()) * s.r;
      fly.push({ x: s.x + Math.cos(a) * d, y: 0.6 + rf() * 4.5, z: s.z + Math.sin(a) * d, ph: rf() * 50, sp: 0.4 + rf() * 0.8, mint: rf() < 0.35 });
    }
    const fGeo = new THREE.BufferGeometry();
    fGeo.setAttribute('position', new THREE.BufferAttribute(fPos, 3)); fGeo.setAttribute('color', new THREE.BufferAttribute(fCol, 3));
    const flies = new THREE.Points(fGeo, new THREE.PointsMaterial({ size: 0.42, map: dot, vertexColors: true, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false }));
    flies.frustumCulled = false; flies.renderOrder = 5; scene.add(flies);
    const NL = 34, lan = [], lPos = new Float32Array(NL * 3), lCol = new Float32Array(NL * 3);
    for (let i = 0; i < NL; i++) { const a = rf() * Math.PI * 2, R = 22 + rf() * 90; lan.push({ x: Math.sin(a) * R, z: Math.cos(a) * R, y: -30 + rf() * 75, v: 0.6 + rf() * 0.7, ph: rf() * 9 }); }
    const lGeo = new THREE.BufferGeometry();
    lGeo.setAttribute('position', new THREE.BufferAttribute(lPos, 3)); lGeo.setAttribute('color', new THREE.BufferAttribute(lCol, 3));
    const lanterns = new THREE.Points(lGeo, new THREE.PointsMaterial({ size: 1.5, map: dot, vertexColors: true, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false }));
    lanterns.frustumCulled = false; lanterns.renderOrder = 5; scene.add(lanterns);
    const cWarm = new THREE.Color(0xffd27a), cMint = new THREE.Color(MINT), cLan = new THREE.Color(0xffa24a);

    // ---- each island: lanterns along the ring road, mint lines on the road's edges, pink neon round the gate sign ----
    const lanternPost = (() => {
      const g = new THREE.Group(), dark = stdMat(0x1d2133);
      const post = new THREE.Mesh(new THREE.CylinderGeometry(0.045, 0.06, 1.7, 6), dark); post.position.y = 0.85; g.add(post);
      const arm = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.04, 0.04), dark); arm.position.set(0.18, 1.68, 0); g.add(arm);
      const lamp = new THREE.Mesh(new THREE.CylinderGeometry(0.15, 0.13, 0.36, 8), glowMat(0xffa54a, 0.4, 4.2, { base: 0xffe2b5 })); lamp.position.set(0.36, 1.42, 0); g.add(lamp);
      const cap = new THREE.Mesh(new THREE.ConeGeometry(0.19, 0.12, 8), dark); cap.position.set(0.36, 1.66, 0); g.add(cap);
      return g;
    })();
    const roadGlow = glowMat(MINT, 0.5, 3.2, { base: 0xbff5e2 }), neon = glowMat(PINK, 0.8, 5.0, { base: 0xffb3cc });
    const ob = District.prototype.build;
    District.prototype.build = function () {
      ob.call(this);
      const g = new THREE.Group();
      for (const R of [ROAD_IN + 0.03, ROAD_OUT - 0.03]) { const t = new THREE.Mesh(new THREE.TorusGeometry(R, 0.035, 4, 128).rotateX(Math.PI / 2), roadGlow); t.position.y = 0.13; g.add(t); }
      for (const a of [0.8, -0.8, 1.45, -1.45, 2.15, -2.15, 2.8, -2.8]) {
        const l = lanternPost.clone(); l.scale.setScalar(1.3); l.position.set(Math.sin(a) * (ROAD_OUT + 0.3), 0.12, Math.cos(a) * (ROAD_OUT + 0.3)); l.rotation.y = a + Math.PI / 2; g.add(l);
      }
      // the gate (makeGate: at -LOT_R, drawn 1.4 bigger): a neon frame round its sign, both faces
      const gate = new THREE.Group(); gate.position.set(0, 0.1, -LOT_R); gate.scale.setScalar(1.4);
      for (const s of [-1, 1]) for (const [x, y, w, h] of [[0, 3.04, 3.5, 0.05], [0, 2.46, 3.5, 0.05], [-1.75, 2.75, 0.05, 0.63], [1.75, 2.75, 0.05, 0.63]]) {
        const b = new THREE.Mesh(new THREE.BoxGeometry(w, h, 0.05), neon); b.position.set(x, y, s * 0.25); gate.add(b);
      }
      g.add(gate);
      mergeStatic(g);
      this.group.add(g);
    };

    // landing dust (a cream ring of puffs) would glare at night: a dim night-blue, and thinner
    const dust = dustRing;
    dustRing = (p, color, n = 40, r = 2, q = null) => dust(p, 0x3c4678, Math.ceil(n * 0.5), r, q);

    // ---- per frame: the moon, fireflies, sky lanterns and each Orbit's visor glow ----
    const glowMats = new Map();
    const visorMat = (hex) => { if (!glowMats.has(hex)) glowMats.set(hex, new THREE.SpriteMaterial({ map: dot, color: new THREE.Color(hex), transparent: true, opacity: 0.32, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false })); return glowMats.get(hex); };
    const statusOf = (b) => { const a = b.data; return a.waiting ? 'wait' : a.status === 'error' ? 'error' : a.sleep || b.zz ? 'sleep' : a.status === 'idle' ? 'idle' : 'working'; };
    let visT = 0;
    const hu = hqUpdate;
    hqUpdate = function (dt) {
      hu(dt);
      placeMoon();
      // close up, the lit windows and visors would bloom into a haze: less bloom the nearer the camera is
      bloom.strength *= clamp((camera.position.distanceTo(controls.target) - 8) / 60, 0.3, 1);
      const t = clockT.now;
      for (let i = 0; i < NF; i++) {
        const f = fly[i], k = t * f.sp + f.ph;
        fPos[i * 3] = f.x + Math.sin(k * 0.7) * 1.3; fPos[i * 3 + 1] = f.y + Math.sin(k * 1.1) * 0.5; fPos[i * 3 + 2] = f.z + Math.cos(k * 0.6) * 1.3;
        const tw = Math.max(0, Math.sin(k * 2.3)) ** 2 * 0.9 + 0.08, c = f.mint ? cMint : cWarm;
        fCol[i * 3] = c.r * tw; fCol[i * 3 + 1] = c.g * tw; fCol[i * 3 + 2] = c.b * tw;
      }
      fGeo.attributes.position.needsUpdate = true; fGeo.attributes.color.needsUpdate = true;
      for (let i = 0; i < NL; i++) {
        const l = lan[i]; l.y += dt * l.v; if (l.y > 48) l.y = -30;
        lPos[i * 3] = l.x + Math.sin(t * 0.3 + l.ph) * 2; lPos[i * 3 + 1] = l.y; lPos[i * 3 + 2] = l.z + Math.cos(t * 0.25 + l.ph) * 2;
        const k = clamp((l.y + 30) / 12, 0, 1) * clamp((48 - l.y) / 14, 0, 1) * (0.75 + Math.sin(t * 3 + l.ph) * 0.12);
        lCol[i * 3] = cLan.r * k; lCol[i * 3 + 1] = cLan.g * k; lCol[i * 3 + 2] = cLan.b * k;
      }
      lGeo.attributes.position.needsUpdate = true; lGeo.attributes.color.needsUpdate = true;
      if ((visT -= dt) > 0) return;
      visT = 0.25;
      for (const d of city.districts.values()) for (const b of d.robots.values()) {
        if (!b.head) continue;
        if (!b._v5glow) { b._v5glow = new THREE.Sprite(visorMat(0xffffff)); b._v5glow.position.set(0, 0.3, 0.42); b._v5glow.scale.setScalar(0.62); b.head.add(b._v5glow); }
        const st = statusOf(b), hex = new THREE.Color(THEME.eye[st] || THEME.eye.working).getHex();
        b._v5glow.material = visorMat(hex);
        b._v5glow.visible = st !== 'sleep' && b.mode !== 'home' && b.mode !== 'away';
      }
    };
  },
};
