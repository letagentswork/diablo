// Screenshots of a built variant, the way GitHub Pages serves it (under /guides/hq/), in headless Chromium with
// software WebGL. Usage: node tools/shots.js <variant folder> [only]   (only: desktop, phone, zoom, reel)
// Writes shot_desktop.png (1440x900), shot_phone.png (390x844 @2x), shot_zoom.png and shot_reel.png (9:16).
const http = require('http'), fs = require('fs'), path = require('path');
const { chromium } = require('playwright');
const DIR = path.resolve(process.argv[2] || path.join(__dirname, '..', '..', 'v1'));
const ONLY = process.argv[3] || '';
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
(async () => {
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}/guides/hq/`;
  const browser = await chromium.launch({ executablePath: EXE, args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const errors = [];
  async function open(viewport, opts = {}, q = '') {
    const ctx = await browser.newContext({ viewport, deviceScaleFactor: opts.dpr || 1, isMobile: !!opts.mobile, hasTouch: !!opts.mobile });
    const page = await ctx.newPage();
    page.on('console', (m) => { if (m.type() === 'error' || m.type() === 'warning') errors.push(`[${m.type()}] ${m.text()}`); });
    page.on('pageerror', (e) => errors.push('[pageerror] ' + e.message));
    await page.goto(base + '?shots&nointro&time=day' + q, { waitUntil: 'load' });
    await page.waitForFunction(() => window.__hqBooted && window.__hq && window.__hq.city.districts.size >= 5, null, { timeout: 90000 });
    // let the islands rise and the Orbits reach their desks (logic runs without drawing, then a few real frames)
    await sleep(4000);
    await page.evaluate(() => { window.__hq.simulate(14, 0.05); window.__hq.overview(0.01); });
    await sleep(2500);
    return { ctx, page };
  }
  const out = (n) => path.join(DIR, n);
  if (!ONLY || ONLY === 'desktop') {
    const { ctx, page } = await open({ width: 1440, height: 900 });
    await page.evaluate(() => window.__hq.simulate(3, 0.05)); await sleep(1500);
    await page.screenshot({ path: out('shot_desktop.png') }); await ctx.close(); console.log('desktop');
  }
  if (!ONLY || ONLY === 'phone') {
    const { ctx, page } = await open({ width: 390, height: 844 }, { dpr: 2, mobile: true }, '&console=1');
    await sleep(1500);
    await page.screenshot({ path: out('shot_phone.png') }); await ctx.close(); console.log('phone');
  }
  if (!ONLY || ONLY === 'zoom') {
    const { ctx, page } = await open({ width: 1440, height: 900 }, {}, '&console=0');
    await page.evaluate((who) => {
      const H = window.__hq; let pick = null;
      H.hq.cheerT = 999; H.hq.msgT = 999; H.msgr.queue.length = 0;
      H.simulate(12, 0.05);
      for (const d of H.city.districts.values()) for (const b of d.robots.values()) if (!pick && !b.visitor && b.mode === 'live' && b.agentKey === who) pick = b;
      if (pick) { H.hq.kinds.set(who, 'hold'); H.hq.kindT.set(who, 1e9); pick.data.kind = 'hold'; H.selectBot(pick); }
    }, process.env.HQ_BOT || 'diablo');
    await sleep(3500); await page.evaluate(() => window.__hq.simulate(1, 0.05)); await sleep(1500);
    await page.screenshot({ path: out('shot_zoom.png') }); await ctx.close(); console.log('zoom');
  }
  if (!ONLY || ONLY === 'reel') {
    const { ctx, page } = await open({ width: 540, height: 960 }, { dpr: 2 }, '&console=0');
    await page.evaluate(() => { window.__hq.setNums(true); window.__hq.setReel(true); window.__hq.director.shot = { type: 'orbit', dur: 60 }; window.__hq.director.t = 0; });
    await sleep(2500); await page.evaluate(() => window.__hq.hqCheer('diablo', 'Reel posted', 'reel')); await sleep(4500);
    await page.screenshot({ path: out('shot_reel.png') }); await ctx.close(); console.log('reel');
  }
  await browser.close(); server.close();
  const uniq = [...new Set(errors)];
  if (uniq.length) console.log('console:\n' + uniq.slice(0, 30).join('\n')); else console.log('no console errors');
})().catch((e) => { console.error(e); server.close(); process.exit(1); });
