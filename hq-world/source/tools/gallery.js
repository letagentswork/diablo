// Tempest picture sheets: node tools/gallery.js <built folder> <out folder> [only]
// world at morning/dusk/night, the console, each island up close, a character lineup (CEOs + team), Diablo on a bridge,
// phone console and Reel mode. Adapted from the base gallery (served under /guides/hq/ like GitHub Pages).
const http = require('http'), fs = require('fs'), path = require('path');
const { chromium } = require('playwright');
const DIR = path.resolve(process.argv[2] || path.join(__dirname, '..', '..', 'tempest'));
const OUT = path.resolve(process.argv[3] || path.join(__dirname, '..', '..', 'tempest_gallery'));
const ONLY = process.argv[4] || '';
const EXE = process.env.HQ_CHROME || '/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell';
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.svg': 'image/svg+xml', '.png': 'image/png', '.woff2': 'font/woff2', '.json': 'application/json', '.txt': 'text/plain' };
const server = http.createServer((req, res) => {
  const u = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  if (!u.startsWith('/guides/hq/')) { res.writeHead(404); return res.end(); }
  let f = path.join(DIR, u.slice('/guides/hq/'.length)); if (f.endsWith(path.sep) || u.endsWith('/')) f = path.join(f, 'index.html');
  if (!f.startsWith(DIR) || !fs.existsSync(f)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'Content-Type': TYPES[path.extname(f)] || 'application/octet-stream' }); fs.createReadStream(f).pipe(res);
});
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// in the page: quiet the demo (no messages walking about), and a camera that frames one Orbit clear of walls
const HELPERS = `
window.__clearfx = function () { for (const P of Object.values(window.__hq.fx)) P.n = 0; }; // simulate() emits particles without ageing them
window.__quiet = function () { const H = window.__hq; H.hq.msgT = 1e9; H.hq.cheerT = 1e9; H.msgr.queue.length = 0; H.errand.t = 1e9; };
window.__bot = function (key) { const H = window.__hq; for (const d of H.city.districts.values()) for (const b of d.robots.values()) if (!b.visitor && b.agentKey === key) return b; return null; };
window.__still = function (b) { b.moment = null; b.lookAt = null; b.pose.yaw = 0; b.momentT = 30; };
window.__look = function (P, T) { const H = window.__hq; H.controls.target.copy(T); H.camera.position.copy(P); H.camera.lookAt(T); };
window.__close = function (key, dist = 3.6, up = 0.35) {
  const H = window.__hq, THREE = H.THREE, b = window.__bot(key); if (!b) return 'no bot ' + key;
  window.__still(b); if (!b._sm) { b._sm = b.startMoment; b.startMoment = () => {}; }
  if (b.desk && b.desk.screen) b.desk.screen.scale.setScalar(0.001);
  document.querySelectorAll('.tag').forEach((e) => e.classList.remove('focus')); b.labelEl.classList.add('focus'); b.label.position.y = b.data.speech ? 1.78 : 1.9;
  const ws = b.root.getWorldScale(new THREE.Vector3()).y / 1.3;
  const T = new THREE.Vector3(); b.head.getWorldPosition(T); T.y -= 0.22 * ws;
  const q = b.root.getWorldQuaternion(new THREE.Quaternion());
  const ray = new THREE.Raycaster(), mine = new Set(); b.root.traverse((o) => mine.add(o));
  const meshes = []; H.scene.traverse((o) => { if (o.isMesh && o.visible && !mine.has(o) && !(o.material && o.material.transparent)) meshes.push(o); });
  let best = null;
  for (const side of [0, 0.3, -0.3, 0.6, -0.6, 0.9, -0.9, 1.2, -1.2]) {
    const dir = new THREE.Vector3(Math.sin(side), 0, Math.cos(side)).applyQuaternion(q).normalize();
    const P = T.clone().addScaledVector(dir, dist * ws); P.y += up * ws;
    const right = new THREE.Vector3().crossVectors(dir, new THREE.Vector3(0, 1, 0)).normalize();
    let blocked = false;
    for (const [ox, oy] of [[0, 0], [0.8, 0.1], [-0.8, 0.1], [0, 0.9], [0.7, 0.6], [-0.7, 0.6]]) {
      const S = T.clone().addScaledVector(right, ox * ws); S.y += oy * ws;
      const E = P.clone().addScaledVector(right, ox * ws * 0.4); E.y += oy * ws * 0.4;
      const v = E.clone().sub(S), len = v.length(); ray.set(S, v.normalize()); ray.far = len;
      if (ray.intersectObjects(meshes, false).some((h) => h.distance > 0.15)) { blocked = true; break; }
    }
    if (!blocked) { best = { P, side }; break; }
  }
  if (!best) { const dir = new THREE.Vector3(0, 0, 1).applyQuaternion(q); best = { P: T.clone().addScaledVector(dir, dist * ws).setY(T.y + up * ws), side: 'blocked' }; }
  window.__look(best.P, T);
  return { key, side: best.side };
};
window.__chrome = function (on) { let st = document.getElementById('gstyle'); if (!st) { st = document.createElement('style'); st.id = 'gstyle'; document.head.appendChild(st); }
  st.textContent = on === 'island' ? '.dtag.soon{ visibility: hidden !important; }' : on ? '' : '.tag:not(.focus){ visibility: hidden !important; } .tag.focus .a{ font-size: 21px !important; padding: 7px 14px !important; max-width: 420px !important; } .tag.focus .n{ font-size: 16px; } .dtag{ visibility: hidden !important; } #alert, .toolbar, #srcPill{ visibility: hidden !important; }'; };
window.__island = function (id, dist = 40, h = 24, ang = 0, ty = 3.5) {
  const H = window.__hq, THREE = H.THREE, d = H.city.districts.get(id); if (!d) return 'no island ' + id;
  H.selectDistrict(null);
  const s = d.group.scale.x, P = d.framePos(ang, dist * s, h * s, new THREE.Vector3()), T = d.frameTarget(new THREE.Vector3(), ty * s);
  window.__look(P, T); return id;
};`;
(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}/guides/hq/`;
  const browser = await chromium.launch({ executablePath: EXE, args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const errors = [];
  async function open(viewport, opts = {}, q = '', time = 'day') {
    const ctx = await browser.newContext({ viewport, deviceScaleFactor: opts.dpr || 1, isMobile: !!opts.mobile, hasTouch: !!opts.mobile });
    const page = await ctx.newPage();
    page.on('console', (m) => { if (m.type() === 'error') errors.push(`[${m.type()}] ${m.text()}`); });
    page.on('pageerror', (e) => errors.push('[pageerror] ' + e.message));
    await page.goto(base + '?shots&nointro&time=' + time + q, { waitUntil: 'load' });
    await page.waitForFunction(() => window.__hqBooted && window.__hq && window.__hq.city.districts.size >= 6, null, { timeout: 90000 });
    await page.evaluate(HELPERS);
    await sleep(3500);
    await page.evaluate(() => { window.__quiet(); window.__hq.simulate(16, 0.05); window.__clearfx(); window.__hq.overview(0.01); });
    await sleep(2500);
    return { ctx, page };
  }
  const out = (n) => path.join(OUT, n);
  const W = { width: 1440, height: 900 };
  const want = (k) => !ONLY || ONLY.split(',').includes(k);
  if (want('world')) for (const t of ['day', 'sunset', 'night']) {
    const { ctx, page } = await open(W, {}, '&console=0', t);
    await page.evaluate(() => { window.__hq.simulate(3, 0.05); window.__clearfx(); }); await sleep(1500);
    await page.screenshot({ path: out(`world_${t}.png`) }); await ctx.close(); console.log('world', t);
  }
  if (want('console')) {
    const { ctx, page } = await open(W, {}, '&console=1', 'day');
    await sleep(1500); await page.screenshot({ path: out('world_console.png') }); await ctx.close(); console.log('console');
  }
  if (want('islands')) {
    const { ctx, page } = await open(W, {}, '&console=0', 'day');
    const views = [['palace', 54, 30, 0, 13], ['sol', 46, 24, 0.15, 3.5], ['content', 40, 22, 0, 3.5], ['snout', 38, 21, 0, 3.0], ['stay', 38, 21, 0, 3.0], ['offdefault', 42, 24, 0, 3.0]];
    for (const [id, dist, h, ang, ty] of views) {
      await page.evaluate(([id, dist, h, ang, ty]) => { window.__chrome(id === 'palace' || id === 'sol' ? 'island' : true); return window.__island(id, dist, h, ang, ty); }, [id, dist, h, ang, ty]);
      await sleep(2600); await page.evaluate(() => { window.__hq.simulate(0.5, 0.05); window.__clearfx(); }); await sleep(700);
      await page.screenshot({ path: out(`island_${id}.png`) }); console.log('island', id);
    }
    // the satellites from the Sol Ventures side, and Diablo on a bridge with his tray
    const tr = await page.evaluate(() => { const H = window.__hq; const bt = window.__bot('diablo'); if (bt.courier) bt.abortCourier(); H.simulate(3, 0.05); const ok = H.hqErrand('content'); const b = window.__bot('diablo'); H.simulate(9.5, 0.05); window.__clearfx(); return { ok, mode: b.mode }; });
    await page.evaluate(() => { const H = window.__hq, THREE = H.THREE, b = window.__bot('diablo'); const T = new THREE.Vector3(); b.root.getWorldPosition(T); T.y += 1.2;
      const q = b.root.getWorldQuaternion(new THREE.Quaternion()); const dir = new THREE.Vector3(0.8, 0, 1).applyQuaternion(q).normalize(); const P = T.clone().addScaledVector(dir, 9.5); P.y += 3.4; window.__chrome(true); window.__look(P, T); });
    await sleep(1600); await page.screenshot({ path: out('diablo_bridge.png') }); console.log('bridge', JSON.stringify(tr));
    await ctx.close();
  }
  if (want('chars')) {
    const { ctx, page } = await open(W, {}, '&console=0', 'day');
    // the team: four awake agents at the outer desks of the pods (the clearest views)
    const team = await page.evaluate(() => { const d = window.__hq.city.districts.get('content');
      return [...d.robots.values()].filter((b) => !b.visitor && !b.isLead && !b.zz && b.desk).sort((p, q) => Math.abs(q.desk.x) - Math.abs(p.desk.x) || p.desk.z - q.desk.z).slice(0, 4).map((b) => b.agentKey); });
    const who = (process.env.HQ_BOTS || ['diablo', 'veldora', 'milim', 'benimaru', 'shuna', ...team].join(',')).split(',');
    for (const w of who) {
      const team = !['diablo', 'veldora', 'milim', 'benimaru', 'shuna'].includes(w);
      await page.evaluate(() => window.__chrome(false));
      const r = await page.evaluate(([w, team]) => window.__close(w, w === 'veldora' ? 3.9 : team ? 3.0 : 3.6, team ? 1.6 : 0.35), [w, team]);
      await sleep(1900); await page.evaluate((w) => { const b = window.__bot(w); if (b) window.__still(b); window.__hq.simulate(0.2, 0.05); window.__clearfx(); }, w); await sleep(500);
      await page.screenshot({ path: out(`char_${w}.png`) }); console.log('char', w, JSON.stringify(r));
    }
    await ctx.close();
  }
  if (want('phone')) {
    const { ctx, page } = await open({ width: 390, height: 844 }, { dpr: 2, mobile: true }, '&console=1', 'sunset');
    await sleep(1500); await page.screenshot({ path: out('phone_console.png') }); await ctx.close(); console.log('phone');
    const r = await open({ width: 540, height: 960 }, { dpr: 2 }, '&console=0', 'night');
    await r.page.evaluate(() => { window.__hq.setNums(true); window.__hq.setReel(true); window.__hq.director.shot = { type: 'orbit', dur: 60 }; window.__hq.director.t = 0; });
    await sleep(2500); await r.page.evaluate(() => window.__hq.hqCheer('veldora', 'New client signed', 'goal')); await sleep(4500);
    await r.page.screenshot({ path: out('reel_mode_night.png') }); await r.ctx.close(); console.log('reel');
  }
  await browser.close(); server.close();
  const uniq = [...new Set(errors)].filter((e) => !/GPU stall/.test(e));
  if (uniq.length) console.log('console:\n' + uniq.slice(0, 20).join('\n')); else console.log('no console errors');
})().catch((e) => { console.error(e); server.close(); process.exit(1); });
