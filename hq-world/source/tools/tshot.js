// Quick Tempest shots for iteration: node tools/tshot.js <dir> <outdir> <time> <js-per-shot...>
// each extra arg is "name::js" — js runs in the page (window.__hq as H) before the shot.
const http = require('http'), fs = require('fs'), path = require('path');
const { chromium } = require('playwright');
const DIR = path.resolve(process.argv[2]), OUT = path.resolve(process.argv[3]), TIME = process.argv[4] || 'day';
const SHOTS = process.argv.slice(5).map((a) => { const i = a.indexOf('::'); return { name: a.slice(0, i), js: a.slice(i + 2) }; });
const EXE = process.env.HQ_CHROME || '/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell';
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.svg': 'image/svg+xml', '.png': 'image/png', '.woff2': 'font/woff2', '.json': 'application/json', '.txt': 'text/plain' };
const server = http.createServer((req, res) => {
  const u = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  let f = path.join(DIR, u); if (u.endsWith('/')) f = path.join(f, 'index.html');
  if (!fs.existsSync(f)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'Content-Type': TYPES[path.extname(f)] || 'application/octet-stream' }); fs.createReadStream(f).pipe(res);
});
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const browser = await chromium.launch({ executablePath: EXE, args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const W = process.env.VP ? JSON.parse(process.env.VP) : { width: 1440, height: 900 };
  const ctx = await browser.newContext({ viewport: W, deviceScaleFactor: Number(process.env.DPR || 1) });
  const page = await ctx.newPage(); const errors = [];
  page.on('console', (m) => { if (m.type() === 'error' || m.type() === 'warning') errors.push(`[${m.type()}] ${m.text().slice(0, 300)}`); });
  page.on('pageerror', (e) => errors.push('[pageerror] ' + e.message));
  await page.goto(`http://127.0.0.1:${server.address().port}/?shots&nointro&time=${TIME}${process.env.Q || '&console=0'}`, { waitUntil: 'load' });
  await page.waitForFunction(() => window.__hqBooted && window.__hq && window.__hq.city.districts.size >= 6, null, { timeout: 90000 });
  await sleep(4000);
  await page.evaluate(() => { const H = window.__hq; H.hq.cheerT = 1e9; H.simulate(14, 0.05); H.overview(0.01); });
  await sleep(2500);
  if (process.env.CAMJS) await page.evaluate(fs.readFileSync(process.env.CAMJS, 'utf8'));
  for (const s of SHOTS) {
    const r = await page.evaluate(`(async () => { const H = window.__hq; ${s.js} })()`).catch((e) => 'ERR ' + e.message);
    if (r) console.log(s.name, JSON.stringify(r).slice(0, 600));
    await sleep(Number(process.env.WAIT || 2200));
    await page.screenshot({ path: path.join(OUT, s.name + '.png') });
  }
  console.log([...new Set(errors)].slice(0, 15).join('\n') || 'no console errors');
  await browser.close(); server.close();
})().catch((e) => { console.error(e); server.close(); process.exit(1); });
