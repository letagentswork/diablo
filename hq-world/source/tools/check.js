// Smoke test of a built variant: boots it from disk (file://), runs the city for a few simulated minutes, and checks
// the data adapter, the Orbits, bus messages, approvals, the console tabs, Safe to film and Reel mode.
// Usage: node tools/check.js <variant folder>      Exit code 1 on any failure.
const path = require('path');
const { chromium } = require('playwright');
const DIR = path.resolve(process.argv[2] || path.join(__dirname, '..', '..', 'v1'));
const EXE = process.env.HQ_CHROME || '/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  const browser = await chromium.launch({ executablePath: EXE, args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const page = await browser.newPage({ viewport: { width: 1200, height: 800 } });
  const errors = [], fails = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text().slice(0, 300)); });
  const ok = (cond, what) => { console.log((cond ? 'ok   ' : 'FAIL ') + what); if (!cond) fails.push(what); };
  await page.goto('file://' + path.join(DIR, 'index.html') + '?shots&nointro&time=day');
  await page.waitForFunction(() => window.__hqBooted && window.__hq && window.__hq.city.districts.size >= 5, null, { timeout: 90000 });
  await sleep(3000);
  const s1 = await page.evaluate(() => {
    const H = window.__hq, bots = [];
    for (const d of H.city.districts.values()) for (const b of d.robots.values()) if (!b.visitor) bots.push(b);
    return { islands: [...H.city.districts.keys()], bots: bots.length, names: bots.map((b) => b.displayName()), asks: document.querySelectorAll('#askList .ask').length,
      floors: H.hall.floors.length, title: document.title, brand: document.querySelector('.wordmark').textContent };
  });
  ok(s1.islands.join() === 'content,money,growth,ops,offdesk', 'islands from LAYOUT: ' + s1.islands.join());
  ok(s1.bots === 13, '13 Orbits, one per agent (' + s1.bots + ')');
  ok(s1.names.includes('Diablo') && s1.names.includes('Testarossa'), 'Orbits go by agent names');
  ok(s1.asks === 4, '4 approval cards (' + s1.asks + ')');
  ok(s1.floors >= 3, 'Diablo Tower has its floors (' + s1.floors + ')');
  ok(!/skyborne/i.test(s1.title + s1.brand), 'no Skyborne name in title/brand');
  // run the city: messages walk and beam between islands, visitors come and go
  const s2 = await page.evaluate(() => {
    const H = window.__hq; let visitors = 0, away = 0, flights = 0;
    for (let i = 0; i < 60; i++) {
      H.simulate(2, 0.05);
      for (const d of H.city.districts.values()) for (const b of d.robots.values()) { if (b.visitor) visitors++; if (b.mode === 'away') away++; }
      flights += H.msgr.flights.length;
    }
    let left = 0; for (const d of H.city.districts.values()) for (const b of d.robots.values()) if (b.visitor) left++;
    return { visitors, away, flights, msgs: H.hq.msgLog.length, active: H.msgr.active, left };
  });
  ok(s2.msgs > 9, 'demo adds bus messages (' + s2.msgs + ')');
  ok(s2.flights > 0 && s2.visitors > 0 && s2.away > 0, `envelopes fly between islands (flights ${s2.flights}, visitor frames ${s2.visitors}, away frames ${s2.away})`);
  ok(s2.active <= 2, 'at most two messages at a time (' + s2.active + ')');
  // Approve in the demo
  const before = await page.evaluate(() => document.querySelectorAll('#askList .ask').length);
  await page.click('#askList .ask button.yes');
  await sleep(3500);
  const after = await page.evaluate(() => ({ cards: document.querySelectorAll('#askList .ask').length, need: document.getElementById('sNeed').textContent, done: window.__hq.hq.approvalsDone }));
  ok(after.cards === before - 1 && after.need === String(before - 1) && after.done === 1, `Approve removes the card (${before} -> ${after.cards}, need ${after.need})`);
  ok(await page.evaluate(() => typeof window.diabloDecide === 'function'), 'window.diabloDecide exists');
  // tabs
  await page.click('#tabLog'); await sleep(400);
  ok(await page.evaluate(() => document.querySelectorAll('#logList .msg').length > 5), 'Messages tab lists the bus');
  await page.click('#tabSet'); await sleep(400);
  ok(await page.evaluate(() => /Demo/.test(document.getElementById('srcNote').textContent)), 'Settings shows the data source');
  await page.click('#tabCity'); await sleep(400);
  await page.click('#sessList [data-bot$=":senna"]'); await sleep(800);
  ok(await page.evaluate(() => /Senna/.test(document.getElementById('agentView').textContent) && !document.getElementById('agentView').hidden), 'clicking an agent opens its view');
  await page.evaluate(() => window.__hq.city && document.querySelector('[data-act="skyline"]').click()); await sleep(400);
  // safe to film
  await page.keyboard.press('s'); await sleep(700);
  const safe = await page.evaluate(() => ({ money: document.getElementById('sMoney').textContent, labels: [...document.querySelectorAll('.dtag span')].map((e) => e.textContent).join('|'), body: document.body.innerText }));
  ok(safe.money === '₹•••' && !/₹\s?1,240/.test(safe.labels), 'Safe to film hides ₹ amounts');
  await page.keyboard.press('s'); await sleep(300);
  // connect dialog
  await page.click('#srcPill'); await sleep(300);
  ok(await page.evaluate(() => !document.getElementById('modal').hidden), 'Connect dialog opens');
  await page.click('#mClose');
  // reel mode and big numbers
  await page.keyboard.press('r'); await sleep(800);
  const reel = await page.evaluate(() => ({ reel: document.body.classList.contains('reel'), nums: !document.getElementById('reelNums').hidden }));
  ok(reel.reel && reel.nums, 'Reel mode shows the big numbers');
  await page.keyboard.press('n'); await sleep(300);
  ok(await page.evaluate(() => document.getElementById('reelNums').hidden), 'N hides them');
  await page.keyboard.press('r'); await sleep(300);
  // celebrations
  const cheer = await page.evaluate(() => { window.__hq.hqCheer('senna', 'New sale', 'sale'); let b; for (const d of window.__hq.city.districts.values()) for (const x of d.robots.values()) if (x.agentKey === 'senna' && !x.visitor) b = x; return b && (b.moment ? b.moment.name : b.mode); });
  ok(cheer === 'dance' || cheer === 'away', 'a sale makes Senna dance (' + cheer + ')');
  // the tower grows with followers
  const fl = await page.evaluate(() => { const H = window.__hq; H.hq.data.company.followers = 640; H.setTowerFloors(3 + 6); H.simulate(0.1); return H.hall.floorsWant; });
  ok(fl === 9, 'Diablo Tower: one more floor per 100 followers');
  ok(!errors.length, 'no page errors' + (errors.length ? ': ' + [...new Set(errors)].slice(0, 5).join(' / ') : ''));
  await browser.close();
  console.log(fails.length ? `${fails.length} failed` : 'all passed');
  process.exit(fails.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
