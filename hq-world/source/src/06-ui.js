// Diablo HQ: modified by Let Agents Work from Skyborne by Mirza Ishraq Yeahia (Apache-2.0, https://github.com/ishraq21/skyborne).
// =====================================================================
// the console, HUD, reel overlay (Diablo HQ; Skyborne's console reshaped)
// =====================================================================
let uiDirty = true, uiT = 0, tab = 'city';
const STATUS_WORD = { working: 'Working', done: 'Done', error: 'Problem', idle: 'Idle', wait: 'Needs you', asleep: 'Asleep' };
const STATUS_RANK = { wait: 0, error: 1, working: 2, done: 3, idle: 4, asleep: 5 };

function cityStats() {
  let work = 0, wait = 0, agents = 0, districts = 0;
  const waiting = [];
  for (const d of city.districts.values()) {
    if (d.leaving) continue; districts++;
    for (const b of d.robots.values()) {
      if (b.leaving || b.visitor) continue;
      agents++;
      if (!b.zz && b.data.status === 'working') work++;
      if (b.data.waiting) { wait++; waiting.push(b); }
    }
  }
  return { work, wait, agents, districts, waiting };
}

const htmlCache = new WeakMap();
function setHTML(el, html) { if (htmlCache.get(el) === html) return; htmlCache.set(el, html); el.innerHTML = html; }
const fmtInt = (n) => (Number(n) || 0).toLocaleString('en-IN');
const fmtINR = (n) => n == null ? '—' : '₹' + fmtInt(Math.round(Number(n) || 0));
function agoText(iso) { const t = Date.parse(iso || ''); return Number.isFinite(t) ? agoCoarse(t) : ''; }

function setTab(t) {
  tab = t;
  for (const b of document.querySelectorAll('.tab')) b.setAttribute('aria-selected', String(b.dataset.tab === t));
  $('paneCity').hidden = t !== 'city'; $('paneLog').hidden = t !== 'log'; $('paneSet').hidden = t !== 'set';
  uiDirty = true;
}
function setConsole(open) {
  prefs.console = open; store.set('console', open);
  $('console').dataset.open = String(open); $('btnConsole').setAttribute('aria-pressed', String(open));
}

// ---------------- Agents: one card per island, its Orbits under it; a selected Orbit's own view on top ----------------
function islandOrder(d) { const i = LAYOUT.islands.findIndex((x) => x.id === d.id); return i < 0 ? 99 : i; }
function agentRow(b) {
  const st = b.statusKey(), task = b.activityText();
  return `<button type="button" class="arow${selection.bot === b ? ' sel' : ''}" data-bot="${esc(b.key)}"><i style="background:${STATUS_CSS[st] || STATUS_CSS.idle}"></i>`
    + `<span class="an"><b>${esc(b.displayName())}</b><em>${esc(roleWord(b))}</em></span><span class="at">${esc(task)}</span></button>`;
}
function renderCity() {
  const sel = selection.bot && !selection.bot.gone && !selection.bot.visitor ? selection.bot : null;
  $('agentView').hidden = !sel; $('sessList').hidden = !!sel;
  if (sel) { setHTML($('agentView'), agentViewHtml(sel)); return; }
  const ds = [...city.districts.values()].filter((d) => !d.leaving).sort((a, b) => islandOrder(a) - islandOrder(b));
  const agents = ds.reduce((n, d) => n + [...d.robots.values()].filter((b) => !b.leaving && !b.visitor).length, 0);
  $('cntCity').textContent = agents ? String(agents) : '';
  if (!ds.length) { setHTML($('sessList'), `<div class="empty-note">${hq.error ? '<b>' + esc(hq.error) + '</b>' : '<b>Opening the office…</b>'}</div>`); return; }
  const cards = ds.map((d) => {
    const st = d.status(), bots = [...d.robots.values()].filter((b) => !b.leaving && !b.visitor);
    bots.sort((a, b) => (a.isLead ? -1 : 0) - (b.isLead ? -1 : 0));
    const stat = d.doc?.hqStat ? hqSafe(d.doc.hqStat) : '';
    return `<div class="dwrap"><button type="button" class="dcard${selection.district === d ? ' sel' : ''}" data-d="${esc(d.id)}">`
      + `<div class="drow"><span class="swatch" style="background:${hexCss(d.hue)}"></span><span class="dname">${esc(d.displayName())}</span>`
      + `<span class="dsub">${typeof hqIslandSub === 'function' ? esc(hqIslandSub(d, bots.length)) : `${bots.length} agent${bots.length === 1 ? '' : 's'}${stat ? ' · ' + esc(stat) : ''}`}</span><span class="pill ${st}">${STATUS_WORD[st]}</span></div>${typeof hqIslandGoalHtml === 'function' ? hqIslandGoalHtml(d) : ''}</button>`
      + `<div class="arows">${bots.map(agentRow).join('')}</div></div>`;
  }).join('');
  const soon = LAYOUT.companies.map((c) => `<div class="crow"><span class="swatch" style="background:${typeof c.hue === 'number' ? hexCss(c.hue) : c.hue}"></span><b>${esc(c.name)}</b><span>${esc(c.note || '')}</span></div>`).join('');
  setHTML($('sessList'), `<div class="dlist">${cards}</div>${soon ? `<div class="sect">${esc(LAYOUT.companiesTitle || 'Companies')}</div><div class="clist">${soon}</div>` : ''}`);
}
function agentViewHtml(b) {
  const a = hqAgent(b.agentKey) || {}, st = b.statusKey(), d = b.d;
  const goals = (a.goals || []).map((g) => {
    const pct = g.target ? clamp(Math.round((Number(g.current) || 0) / Number(g.target) * 100), 0, 100) : 0;
    return `<div class="goal"><div class="gr"><span>${esc(hqSafe(g.goal))}</span><b>${g.current ?? 0}/${g.target ?? '—'}</b></div><div class="bar${g.status === 'hit' ? ' hit' : ''}"><i style="width:${Math.max(2, pct)}%"></i></div></div>`;
  }).join('');
  const appr = (a.approvals || []).filter((x) => !hq.decided.has(String(x.id))).map((x) => `<div class="mini"><span class="dot warn"></span>${esc(prefs.safe ? 'An approval' : x.title)}</div>`).join('');
  const msgs = (a.messages || []).slice(0, 5).map((m) => `<div class="mini"><span class="t">${esc(agoText(m.at))}</span>${esc(m.from === b.agentKey ? '→ ' + hqName(m.to) : '← ' + hqName(m.from))} · ${esc(hqSafe(m.subject))}</div>`).join('');
  const cmds = (a.commands || []).map((c) => `<span class="cmd">/${esc(c)}</span>`).join('');
  return `<div class="bview"><button type="button" class="chipbtn back" data-act="skyline">← All agents</button>
    <div class="who"><div class="avatar" style="background:${hexCss(b.color)}"></div><div><h3>${esc(b.displayName())}</h3><p>${esc(roleWord(b))} · ${esc(d.displayName())}</p></div><span class="pill ${st}">${STATUS_WORD[st]}</span></div>
    <div class="now${st === 'wait' ? ' wait' : ''}"><small>Right now</small><div>${esc(b.activityText())}</div></div>
    ${a.role ? `<div class="role">${esc(a.role)}</div>` : ''}
    <div class="actions"><button type="button" class="chipbtn" data-act="follow" aria-pressed="${selection.follow}">Follow</button><button type="button" class="chipbtn" data-act="district">Whole island</button><button type="button" class="chipbtn" data-act="skyline">Skyline</button></div>
    ${goals ? `<div class="sect">Goals this week</div>${goals}` : ''}
    ${appr ? `<div class="sect">Waiting for you</div>${appr}` : ''}
    ${msgs ? `<div class="sect">Recent messages</div>${msgs}` : ''}
    ${cmds ? `<div class="sect">Telegram commands</div><div class="cmds">${cmds}</div>` : ''}</div>`;
}

// ---------------- Messages: the bus log ----------------
function renderLog() {
  const list = hq.msgLog;
  $('cntLog').textContent = list.length ? String(list.length) : '';
  if (!list.length) { setHTML($('logList'), '<div class="empty-note">No messages between agents yet.</div>'); return; }
  setHTML($('logList'), list.slice(0, 60).map((m) => {
    const body = !prefs.safe && m.body ? `<div class="mb">${esc(hqSafe(m.body))}</div>` : '';
    const reply = !prefs.safe && m.reply ? `<div class="mr">↩ ${esc(hqSafe(m.reply))}</div>` : '';
    return `<div class="msg k-${esc(m.kind || 'fyi')}${m.fresh ? ' fresh' : ''}"><div class="mh"><span class="t">${esc(agoText(m.at) || 'now')}</span><b>${esc(hqName(m.from))}</b><span class="arr">→</span><b>${esc(m.to === '*' ? 'Everyone' : hqName(m.to))}</b>`
      + `<span class="kind">${esc(m.kind || '')}</span>${m.status ? `<span class="st ${esc(m.status)}">${esc(m.status)}</span>` : ''}</div>`
      + `${m.subject ? `<div class="ms">${esc(hqSafe(m.subject))}</div>` : ''}${body}${reply}</div>`;
  }).join(''));
}

// ---------------- Settings ----------------
function renderSettings() {
  for (const b of $('segTime').children) b.setAttribute('aria-pressed', String(b.dataset.v === prefs.time));
  $('swTilt').setAttribute('aria-checked', String(prefs.tilt));
  $('swLabels').setAttribute('aria-checked', String(prefs.labels));
  $('swSafe').setAttribute('aria-checked', String(prefs.safe));
  $('swSound').setAttribute('aria-checked', String(prefs.sound));
  $('swNums').setAttribute('aria-checked', String(prefs.nums));
  setHTML($('srcNote'), hqSourceText(true));
  $('btnForget').hidden = !hqStore.get('hq_token');
}

// ---------------- the top numbers, the ring on Diablo Tower, the owner's alert ----------------
let ringKey = '';
function renderHud(stats) {
  const c = hq.data?.company || {}, goal = c.goal?.target || 1000;
  $('sFol').textContent = c.followers == null ? '—' : fmtInt(c.followers);
  $('sFolGoal').textContent = '/ ' + fmtInt(goal);
  $('sFolBar').style.width = Math.max(1, Math.min(100, (Number(c.followers) || 0) / goal * 100)) + '%';
  $('sMoney').textContent = prefs.safe ? '₹•••' : fmtINR(c.revenue_month_inr);
  const need = asks.length;
  $('sNeed').textContent = need; $('sNeedBox').classList.toggle('warn', need > 0);
  const h = c.health || {}, hs = h.state || 'unknown';
  $('sHealth').textContent = { green: 'Green', amber: 'Amber', red: 'Red', unknown: '—' }[hs] || hs;
  $('sHealthBox').className = 'stat health h-' + hs;
  $('sHealthSub').textContent = h.red || h.amber || h.setup ? [h.red ? h.red + ' red' : '', h.amber ? h.amber + ' amber' : '', h.setup ? h.setup + ' to set up' : ''].filter(Boolean).join(' · ') : 'Health';
  const ai = hqAiUsage();
  $('sAi').textContent = ai.value; $('sAiLabel').textContent = ai.label;
  $('sWork').textContent = stats.work;
  const hs2 = document.getElementById('hallSub'); if (hs2) hs2.textContent = c.followers == null ? 'CEO' : `CEO · ${fmtInt(c.followers)} followers`;
  $('cUpdated').textContent = hqSourceText(false);
  const rk = [c.followers, prefs.safe ? '' : c.revenue_month_inr, need, stats.work].join('|');
  if (rk !== ringKey) {
    ringKey = rk;
    drawRing([THEME.towerSign, c.followers != null ? `${fmtInt(c.followers)} / ${fmtInt(goal)} FOLLOWERS` : '', !prefs.safe && c.revenue_month_inr != null ? `${fmtINR(c.revenue_month_inr)} THIS MONTH` : '',
      `${stats.work} AGENTS WORKING`].filter(Boolean).join('   ✦   '));
  }
  // the owner's alert: an approval waits
  const al = $('alert');
  if (stats.waiting.length && !director.on) {
    const b = stats.waiting[0], ask = asks.find((x) => x.agent === b.agentKey);
    $('alertText').textContent = stats.waiting.length === 1
      ? (prefs.safe || !ask ? `${b.displayName()} needs you` : `${b.displayName()} needs you: ${ask.title}`)
      : `${asks.length} approvals wait for you`;
    al.hidden = false; al.dataset.key = b.key;
  } else al.hidden = true;
  $('reelStats').textContent = `${stats.districts} ${LAYOUT.reelWord || 'departments'}  ·  ${stats.work} agents working`;
}
function setLive(status) {
  city.status = status;
  $('reelLiveText').textContent = status === 'live' ? 'LIVE · ' + THEME.company.toUpperCase() : status === 'demo' ? 'DEMO · ' + THEME.company.toUpperCase()
    : status === 'offline' ? 'OFFLINE' : 'CONNECTING';
  $('reelLive').className = 'live' + (status === 'live' || status === 'demo' ? ' on' : ' warn');
  uiDirty = true;
}

// ---------------- "Needs you": approvals, answered with Approve or Skip ----------------
// The cards come from office.json's approvals (each agent's `approvals`). A card is kept by its id and changed in
// place. Approve and Skip call window.diabloDecide(id, approve) (07-diablo.js).
let asks = [];
const askUI = new Map();  // ask id -> { a, el, shown, busy, note, key, leaveAt }
const ASK_LINGER_MS = 2600;
function askCard(a) {
  const el = document.createElement('div');
  el.className = 'ask'; el.tabIndex = 0; el.dataset.ask = a.id; el.setAttribute('role', 'group');
  el.innerHTML = '<div class="ask-h"><span class="ask-who"></span></div><div class="ask-time"></div>'
    + '<div class="ask-label"><span class="ask-what"></span><button type="button" data-show hidden></button></div><div class="ask-detail"></div>'
    + '<div class="ask-act"><button type="button" class="yes" data-ans="allow"></button><button type="button" data-ans="deny"></button><span class="ask-note"></span></div>';
  return { a, el, shown: false, busy: null, note: '', key: '' };
}
function updateAskCard(ui) {
  const a = ui.a, d = city.districts.get(a.session);
  const where = d ? d.displayName() : '';
  const hide = prefs.safe && !ui.shown, open = !ui.leaveAt;
  const key = JSON.stringify([a.agentName, where, a.title, hide, prefs.safe, ui.shown, open, ui.busy, ui.note]);
  if (key === ui.key) return;
  ui.key = key;
  const q = (s) => ui.el.querySelector(s);
  ui.el.classList.toggle('terminal', !open);
  ui.el.setAttribute('aria-label', `${a.agentName} needs you`);
  q('.ask-who').innerHTML = `<strong>${esc(a.agentName)}</strong>${where ? ' · ' + esc(where) : ''}`;
  q('.ask-what').textContent = a.action ? 'Approval · ' + a.action : 'Approval';
  q('[data-show]').hidden = !prefs.safe; q('[data-show]').textContent = ui.shown ? 'Hide' : 'Show';
  q('.ask-detail').hidden = hide; q('.ask-detail').textContent = hide ? '' : a.title;
  const yes = q('[data-ans="allow"]'), no = q('[data-ans="deny"]');
  yes.hidden = no.hidden = !open; yes.disabled = no.disabled = !!ui.busy;
  yes.innerHTML = (ui.busy === 'allow' ? 'Approving…' : 'Approve') + '<kbd>A</kbd>';
  no.innerHTML = (ui.busy === 'deny' ? 'Skipping…' : 'Skip') + '<kbd>D</kbd>';
  q('.ask-note').textContent = ui.note || '';
}
function closeAskSaying(ui, note) {
  ui.note = note; ui.busy = null; ui.leaveAt = Date.now() + ASK_LINGER_MS; updateAskCard(ui);
  setTimeout(() => { uiDirty = true; renderAsks(); }, ASK_LINGER_MS + 50);
}
function renderAsks() {
  const box = $('askList'), here = new Set(asks.map((a) => a.id)), now = Date.now();
  for (const [id, ui] of askUI) {
    if (ui.leaveAt ? now < ui.leaveAt : here.has(id) || ui.busy) continue;
    ui.el.remove(); askUI.delete(id);
  }
  const byAge = [...asks].sort((x, y) => ((Number(x.since) || 0) - (Number(y.since) || 0)) || (x.id < y.id ? -1 : 1));
  for (const a of byAge) {
    let ui = askUI.get(a.id);
    if (!ui) { ui = askCard(a); askUI.set(a.id, ui); }
    ui.a = a; updateAskCard(ui);
  }
  const order = [...askUI.values()].filter((ui) => !ui.leaveAt && here.has(ui.a.id)).sort((x, y) => byAge.indexOf(x.a) - byAge.indexOf(y.a))
    .concat([...askUI.values()].filter((ui) => ui.leaveAt || !here.has(ui.a.id)));
  order.forEach((ui, i) => { if (box.children[i] !== ui.el) box.insertBefore(ui.el, box.children[i] || null); });
  $('asksHead').textContent = asks.length ? 'Needs you · ' + asks.length : 'Needs you';
  $('asks').hidden = !askUI.size;
  tickAsks();
}
function tickAsks() {
  const now = Date.now();
  for (const ui of askUI.values()) {
    const a = ui.a, el = ui.el.querySelector('.ask-time');
    const t = ui.leaveAt || !a.since ? '' : 'Waiting ' + fmtDur(now - a.since);
    if (el && el.textContent !== t) el.textContent = t;
  }
}
async function answerAsk(id, decision) {
  const ui = askUI.get(id);
  if (!ui || ui.busy || ui.leaveAt) return;
  ui.busy = decision; ui.note = ''; updateAskCard(ui);
  try {
    const note = await source.answer(id, decision);
    closeAskSaying(ui, note || (decision === 'allow' ? 'Approved' : 'Skipped'));
  } catch (e) {
    ui.busy = null; ui.note = (e && e.message) || "Couldn't send that. Try again."; updateAskCard(ui);
  }
}
$('asks').addEventListener('click', (e) => {
  const card = e.target.closest('[data-ask]'); if (!card) return;
  const ans = e.target.closest('[data-ans]');
  if (ans) { answerAsk(card.dataset.ask, ans.dataset.ans); return; }
  const ui = askUI.get(card.dataset.ask);
  if (ui && e.target.closest('[data-show]')) { ui.shown = !ui.shown; updateAskCard(ui); }
});
$('asks').addEventListener('keydown', (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  const k = e.key.toLowerCase(), card = e.target.closest('[data-ask]');
  if ((k !== 'a' && k !== 'd') || !card) return;
  e.preventDefault(); e.stopPropagation();
  answerAsk(card.dataset.ask, k === 'a' ? 'allow' : 'deny');
});

let consolePointer = false;
$('console').addEventListener('pointerdown', () => { consolePointer = true; });
const pointerDone = () => { setTimeout(() => { consolePointer = false; uiDirty = true; }, 0); };
for (const type of ['pointerup', 'pointercancel', 'blur']) window.addEventListener(type, pointerDone);

function renderUI() {
  const stats = cityStats();
  renderHud(stats);
  if (!prefs.console || director.on || consolePointer) return stats;
  renderAsks();
  if (tab === 'city') renderCity(); else if (tab === 'log') renderLog(); else renderSettings();
  return stats;
}

// ---------------- controls ----------------
function toast(msg) { const t = $('toast'); t.textContent = msg; t.classList.add('show'); clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove('show'), 2800); }
function ensureAudio() {
  if (!prefs.sound || actx) return;
  try { actx = new (window.AudioContext || window.webkitAudioContext)(); } catch (e) { actx = null; }
}
function setSound(on) { prefs.sound = on; $('btnSound').setAttribute('aria-pressed', String(on)); if (on) { ensureAudio(); actx?.resume?.(); sfx('deliver'); } uiDirty = true; }
function setSafe(on, quiet = false) { if (on) for (const ui of askUI.values()) ui.shown = false; prefs.safe = on; store.set('safe', on); $('btnSafe').setAttribute('aria-pressed', String(on)); for (const d of city.districts.values()) d.updateLabel(); ringKey = ''; if (!quiet) toast(on ? 'Safe to film: money, lead details and message bodies are hidden' : 'Safe to film is off'); uiDirty = true; }
function setTime(v) { prefs.time = v; store.set('time', v); $('tipTime').textContent = 'Time: ' + (v === 'sunset' ? 'dusk' : v) + ' (T)'; uiDirty = true; }
function cycleTime() { const order = ['auto', 'day', 'sunset', 'night']; setTime(order[(order.indexOf(prefs.time) + 1) % order.length]); toast('Time of day: ' + (prefs.time === 'sunset' ? 'dusk' : prefs.time)); }
function setNums(on) { prefs.nums = on; store.set('nums', on); $('btnNums').setAttribute('aria-pressed', String(on)); hqNumsShow(on && director.on); uiDirty = true; }
function setReel(on) {
  if (on === director.on) return;
  document.body.classList.toggle('reel', on);
  $('reelHud').hidden = !on;
  $('btnReel').setAttribute('aria-pressed', String(on));
  if (on) { if (selection.bot) selection.bot.selected = false; selection.bot = null; selection.district = null; director.start(); toast('Reel mode: R or Esc to leave · N for big numbers'); }
  else { director.stop(); overview(1.2); }
  hqNumsShow(on && prefs.nums);
  setTimeout(resize, 30);
  uiDirty = true;
}
async function toggleFull() {
  try { if (document.fullscreenElement) await document.exitFullscreen(); else await document.documentElement.requestFullscreen({ navigationUI: 'hide' }); }
  catch (e) { toast('Full screen is blocked in this frame. Open the page in its own tab, then press F.'); }
}

const sheetQuery = matchMedia('(width <= 760px) and (orientation: portrait), (width < 460px)');  // the console is a bottom sheet on upright phones
$('btnConsole').addEventListener('click', () => setConsole(!prefs.console));
$('btnConsoleClose').addEventListener('click', () => {
  const had = document.activeElement === $('btnConsoleClose');
  setConsole(false);
  if (had) $('btnConsole').focus({ preventScroll: true });
});
$('btnTime').addEventListener('click', cycleTime);
$('btnSafe').addEventListener('click', () => setSafe(!prefs.safe));
$('btnReel').addEventListener('click', () => setReel(!director.on));
$('btnNums').addEventListener('click', () => setNums(!prefs.nums));
$('btnSound').addEventListener('click', () => setSound(!prefs.sound));
$('btnFull').addEventListener('click', toggleFull);
$('btnInfo').addEventListener('click', (e) => { e.stopPropagation(); $('about').hidden = !$('about').hidden; });
document.addEventListener('pointerdown', (e) => { if (!$('about').hidden && !e.target.closest('#about, #btnInfo')) $('about').hidden = true; });
$('alertGo').addEventListener('click', () => { const b = findBot($('alert').dataset.key); if (b) { selectBot(b); if (tab !== 'city') setTab('city'); } });
for (const b of document.querySelectorAll('.tab')) b.addEventListener('click', () => setTab(b.dataset.tab));
$('segTime').addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) setTime(b.dataset.v); });
$('swTilt').addEventListener('click', () => { prefs.tilt = !prefs.tilt; store.set('tilt', prefs.tilt); applyTilt(); uiDirty = true; });
$('swLabels').addEventListener('click', () => { prefs.labels = !prefs.labels; store.set('labels', prefs.labels); uiDirty = true; });
$('swSafe').addEventListener('click', () => setSafe(!prefs.safe));
$('swSound').addEventListener('click', () => setSound(!prefs.sound));
$('swNums').addEventListener('click', () => setNums(!prefs.nums));
function findBot(key) { for (const d of city.districts.values()) for (const b of d.robots.values()) if (b.key === key) return b; return null; }
document.querySelector('.c-body').addEventListener('click', (e) => {
  const chip = e.target.closest('[data-bot]');
  if (chip) { const b = findBot(chip.dataset.bot); if (b) selectBot(b); e.stopPropagation(); return; }
  const card = e.target.closest('[data-d]');
  if (card) { const d = city.districts.get(card.dataset.d); if (d) selectDistrict(d); return; }
  const act = e.target.closest('[data-act]')?.dataset.act;
  if (act === 'follow') { selection.follow = !selection.follow; uiDirty = true; }
  else if (act === 'district' && selection.bot) selectDistrict(selection.bot.d);
  else if (act === 'skyline') clearSelection();
  else if (act === 'connect') hqOpenConnect();
  else if (act === 'demo') hqUseMode({ mode: 'demo' });
  else if (act === 'forget') { hqStore.set('hq_token', null); if (hq.mode === 'github') hqUseMode({ mode: 'demo' }); toast('Token removed from this browser'); uiDirty = true; }
});
document.addEventListener('keydown', (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  if (/input|textarea|select/i.test(e.target?.tagName || '')) return;
  const k = e.key.toLowerCase();
  if (k === 'r') setReel(!director.on);
  else if (k === 's') setSafe(!prefs.safe);
  else if (k === 'f') toggleFull();
  else if (k === 'c') setConsole(!prefs.console);
  else if (k === 't') cycleTime();
  else if (k === 'm') setSound(!prefs.sound);
  else if (k === 'n') setNums(!prefs.nums);
  else if (k === 'escape') { if (!$('modal').hidden) $('modal').hidden = true; else if (director.on) setReel(false); else clearSelection(); }
  else return;
  e.preventDefault();
});

// =====================================================================
// main loop
// =====================================================================
let last = performance.now(), perfAcc = 0, perfN = 0, perfT = 0, firstFrame = true;
let lastStats = { wait: 0 };
const intro = { t: 0, on: !QS.has('nointro'), start: 0 };
let frameErrors = 0, shadowTick = 0;
function frame(now) {
  requestAnimationFrame(frame);
  try { step(now); }
  catch (e) { if (frameErrors++ < 3) { console.error('Diablo HQ frame error:', e); } if (frameErrors === 3) toast('Something went wrong drawing the city. Reload the page if it stops moving.'); last = now; }
}
function step(now) {
  const dt = Math.min(0.05, Math.max(0.001, (now - last) / 1000)); last = now;
  clockT.now += dt;
  updateTimeOfDay(dt); updateNightLit(); animateScreens(dt); updateClouds(dt);
  for (const [id, d] of city.districts) { d.update(dt); if (d.dead) { city.districts.delete(id); city.freeSlots.push(d.slot); if (selection.district === d) selection.district = null; uiDirty = true; } }
  updateHall(dt, lastStats.waiting ? lastStats.waiting.length : 0);
  updateTransit(dt);
  hqUpdate(dt);
  glitter.update(dt); confetti.update(dt); puffs.update(dt);
  if (intro.on) {
    if (!intro.start) intro.start = now;
    intro.t = (now - intro.start) / 4200; const k = easeInOut(Math.min(1, intro.t));
    const pf = camera.aspect < 0.9 ? LAYOUT.camera.portrait * 1.1 : 1, A = LAYOUT.camera.introFrom, B = LAYOUT.camera.introTo;
    camera.position.set(lerp(A[0], B[0], k), lerp(A[1], B[1] * pf, k), lerp(A[2], B[2] * pf, k)); controls.target.set(0, lerp(-10, LAYOUT.camera.targetY, k), 0);
    if (intro.t >= 1 || performance.now() - lastInput < 50) intro.on = false;
    camera.lookAt(controls.target);
  } else updateCamera(dt);
  viewShift.target = prefs.console && !director.on && !sheetQuery.matches ? Math.min(200, ($('console').offsetWidth + 32) / 2) : 0;
  viewShift.targetY = prefs.console && !director.on && sheetQuery.matches
    ? Math.max(0, Math.min(viewH * 0.4, viewH / 2 - (document.querySelector('.hud').getBoundingClientRect().bottom + $('console').offsetTop) / 2)) : 0;
  if (Math.abs(viewShift.target - viewShift.cur) > 0.3 || Math.abs(viewShift.targetY - viewShift.curY) > 0.3) {
    viewShift.cur = damp(viewShift.cur, viewShift.target, 5, dt); viewShift.curY = damp(viewShift.curY, viewShift.targetY, 5, dt); applyViewOffset();
  }
  updateHover(dt);
  uiT += dt;
  if (uiDirty || uiT > 1) { uiT = 0; uiDirty = false; lastStats = renderUI(); }
  updateLabels();
  shadowTick = (shadowTick + 1) % 2; if (shadowTick === 0 || firstFrame) renderer.shadowMap.needsUpdate = true;
  composer.render();
  labelRenderer.render(scene, camera);
  if (firstFrame) { firstFrame = false; window.__hqBooted = true; setTimeout(() => $('boot').classList.add('gone'), 250); }
  perfAcc += dt; perfN++; perfT += dt;
  if (perfT > 2 && !QS.has('shots')) {  // (?shots: screenshots keep full resolution on a slow software renderer)
    const avg = perfAcc / perfN; perfAcc = 0; perfN = 0; perfT = 0;
    if (avg > 0.034 && dprScale > 0.42) { dprScale *= 0.8; resize(); }
    else if (avg > 0.034 && renderer.shadowMap.enabled && sun.shadow.mapSize.x > 1024) { sun.shadow.mapSize.set(1024, 1024); sun.shadow.map?.dispose(); sun.shadow.map = null; }
    else if (avg < 0.013 && dprScale < 1) { dprScale = Math.min(1, dprScale * 1.1); resize(); }
  }
}

// ---------------- data in: one source at a time (07-diablo.js makes it) ----------------
// A source calls on.docs(Map id -> doc), on.asks(list), on.names({}) and on.status(status).
const SHOWN = 60;
let source = null;
function view(doc) { return doc; }
function needsNow() { return new Set(asks.map((a) => a.session)); }
function showDocs() {
  const all = [...city.allDocs.entries()].slice(0, SHOWN).map(([id, doc]) => ({ id, doc }));
  city.needs = needsNow();
  city.hiddenPast = 0;
  city.liveDocs = all.map(({ id, doc }) => ({ id, exists: true, data: () => view(doc) }));
  refreshDocs();
}
const handlers = {
  docs(map) { city.allDocs = map; showDocs(); },
  names(names) { city.names = new Map(Object.entries(names || {})); for (const d of city.districts.values()) d.updateLabel(); uiDirty = true; },
  status(s) { setLive(s); },
  asks(list) {
    asks = Array.isArray(list) ? list : []; uiDirty = true;
    city.needs = needsNow();
    if (prefs.console && !director.on && !consolePointer) renderAsks();
  },
  answer() {},
};
function useSource(next) {
  try { source?.stop(); } catch (e) {}
  city.allDocs = new Map(); city.liveDocs = []; refreshDocs(); handlers.asks([]);
  source = next;
  const begin = () => {
    if (source !== next) return;
    if ([...city.districts.values()].some((d) => d.leaving)) { setTimeout(begin, 150); return; }
    next.start(handlers);
  };
  begin();
}
// for tests: run every island for `seconds` in steps of dt, without drawing
function simulate(seconds, dt = 0.05, each = null) {
  for (let t = 0; t < seconds - 1e-9; t += dt) {
    clockT.now += dt;
    for (const d of city.districts.values()) if (!d.dead) d.update(dt);
    hqUpdate(dt);
    if (each) each();
  }
}
renderer.domElement.addEventListener('webglcontextlost', (e) => { e.preventDefault(); toast('The graphics card reset. Rebuilding the city…'); });
renderer.domElement.addEventListener('webglcontextrestored', () => { resize(); });

prefs.nums = store.get('nums', true);
applyTilt();
setConsole(prefs.console);
setSafe(prefs.safe, true); $('toast').classList.remove('show');
setTime(prefs.time);
$('btnSafe').setAttribute('aria-pressed', String(prefs.safe));
$('btnNums').setAttribute('aria-pressed', String(prefs.nums));
resize();
setInterval(() => { if (askUI.size && prefs.console) tickAsks(); }, 1000);
ensureLoop(1); buildSkyTraffic();
requestAnimationFrame(frame);
