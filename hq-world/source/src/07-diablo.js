// Diablo HQ (Let Agents Work): a new file of the Diablo HQ world, which is based on Skyborne by Mirza Ishraq Yeahia (Apache-2.0, https://github.com/ishraq21/skyborne).
// =====================================================================
// Diablo: office.json in; islands, Orbits, bus messages, approvals and celebrations out
// =====================================================================
// Replaces Skyborne's live/recorded session feed. Load order: the embedded demo (default), then a saved GitHub
// read-only token (the same flow, localStorage keys and API call as the old HQ page), then ?data=<url> (wins).
// Refreshed every 60 s. office.json's schema: diablo/hq.py snapshot().
const HQ_REPO_URL = 'https://api.github.com/repos/letagentswork/diablo/contents/data/office.json?ref=main';
const hqStore = { get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }, set(k, v) { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (e) {} } };
const hq = {
  mode: 'demo', url: '', data: null, demo: null, error: '', loadedAt: 0, on: null, first: true,
  decided: new Set(), approvalsDone: 0, seenMsg: new Set(), msgLog: [], extraMsgs: [], kinds: new Map(), kindT: new Map(),
  cheered: new Set(store.get('cheered', [])), companies: [], cards: null, cardKey: '',
  nums: { shown: false, cur: { reels: 0, msgs: 0, appr: 0, fol: 0 } }, simT: 0, msgT: 4, cheerT: 14, cheerI: 0, folT: 20,
};

// ---------------- the demo office (the old HQ page's sample data, plus a few fields the world shows) ----------------
function demoData() {
  const now = Date.now(), at = (m) => new Date(now - m * 6e4).toISOString();
  const A = (key, name, role, status, task, extra = {}) => ({ key, name, role, status, built: extra.built !== false, task, goals: extra.goals || [], approvals: extra.approvals || [], messages: [], checks: extra.checks || [], commands: extra.commands || [],
    counts: { sent: 0, received: 0, open: 0, approvals: (extra.approvals || []).length, goals_open: (extra.goals || []).filter((g) => g.status === 'open').length, goals_hit: (extra.goals || []).filter((g) => g.status === 'hit').length, ...(extra.leads ? { leads: extra.leads } : {}) } });
  const G = (goal, metric, target, current, status = 'open') => ({ goal, metric, target, current, status });
  const agents = [
    A('diablo', 'Diablo', 'CEO: plans the reels, sets weekly goals, routes work between agents and asks you for approvals.', 'working', "Routing 6 requests · tonight's reel at 19:00", { goals: [G('Post 7 reels', 'reels', 7, 3)] }),
    A('senna', 'Senna', 'CFO: revenue dashboard, pipeline value, money-per-reel lessons and where to spend approvals.', 'working', 'Weekly money report: 3 sources tracked', { commands: ['money'], goals: [G('Weekly report sent', 'reports', 1, 0)] }),
    A('testarossa', 'Testarossa', "Grows Offdefault: audit leads, replies, follow-ups, service page and 'Built by Offdefault' reels.", 'waiting-setup', 'Setup: booking_url — not set', { commands: ['lead'], goals: [G('Book audit calls', 'calls', 2, 0)], approvals: [{ id: 1, title: 'Publish /audit/ page on the guides site', action: 'publish', at: at(42) }, { id: 2, title: 'Publish /ai-content-team/ page on the guides site', action: 'publish', at: at(30) }], checks: [{ check: 'booking_url', status: 'setup', detail: 'not set', fix: 'Add a free Cal.com link' }], leads: { new: 3, contacted: 1 } }),
    A('ultima', 'Ultima', 'Digital products: bundles top guides into paid kits, lists them on every store, tracks sales.', 'working', 'Bundling the top 3 guides into a starter kit', { goals: [G('Launch first kit', 'kits', 1, 0)] }),
    A('carrera', 'Carrera', 'Grows income from affiliate links, paid collabs with AI tools, a media kit and weekly income experiments.', 'working', 'Drafting pitches to 3 AI video tools', { commands: ['aff', 'deal', 'earn'], approvals: [{ id: 4, title: 'Pitch email to an AI video tool (draft)', action: 'email', at: at(18) }], goals: [G('Join affiliate programs', 'programs', 3, 1)] }),
    A('chiron', 'Chiron', 'Distribution: cross-posts each reel to Facebook, Threads, Bluesky (LinkedIn/X/Reddit drafts later)', 'problem', 'Threads token expired: cross-posts paused', { checks: [{ check: 'Threads token', status: 'red', detail: 'expired', fix: 'Make a new long-lived Threads token and update THREADS_TOKEN' }], goals: [G('Cross-post every reel', 'posts', 7, 3)] }),
    A('miura', 'Miura', 'Audience: email list (Kit), SEO blog, AI news radar and the Agent Lab community', 'working', 'Radar: 4 AI news items scored', { goals: [G('Blog posts', 'posts', 2, 1)] }),
    A('enzo', 'Enzo', 'Skills scout: finds free open-source skills/tools that improve Diablo and proposes them for a trial.', 'idle', 'Next scout run on Monday', { approvals: [{ id: 7, title: 'Trial a free caption-styling skill', action: 'trial', at: at(9) }] }),
    A('valkyrie', 'Valkyrie', 'Project doctor: watches quotas, tokens and posting, and alerts the owner early.', 'working', 'Checked 21 things: 1 red, 12 to connect', { commands: ['health', 'dms'] }),
    A('veyron', 'Veyron', 'Joining the team soon', 'waiting-setup', 'Joining the team soon', { built: false }),
    A('zonda', 'Zonda', 'Joining the team soon', 'waiting-setup', 'Joining the team soon', { built: false }),
    A('huayra', 'Huayra', 'Joining the team soon', 'waiting-setup', 'Joining the team soon', { built: false }),
    A('monza', 'Monza', 'Joining the team soon', 'waiting-setup', 'Joining the team soon', { built: false }),
  ];
  const M = [[1, 'diablo', 'chiron', 'Cross-post reel #6', 'Facebook, Threads, Bluesky', 'request', 'failed', 95, 'Threads token expired; Facebook + Bluesky done'],
    [2, 'testarossa', 'senna', 'Value of 3 new audit leads', '', 'request', 'done', 80, 'Pipeline ₹0 → ₹45,000 at 3 open leads'],
    [3, 'carrera', 'diablo', 'make reel', 'Sponsor angle: AI video tool demo', 'request', 'open', 52, ''],
    [4, 'miura', '*', 'Radar: new free Gemini model', 'Worth a same-day reel?', 'fyi', 'open', 40, ''],
    [5, 'ultima', 'miura', 'Email list size for kit launch', '', 'request', 'done', 31, '412 subscribers, 38% open rate'],
    [6, 'valkyrie', 'diablo', 'Health: 1 red', 'Chiron Threads token expired', 'fyi', 'open', 22, ''],
    [7, 'diablo', 'ultima', 'Use reel #5 guide in the kit', 'Top saves this week', 'handoff', 'open', 12, ''],
    [8, 'senna', 'diablo', 'Weekly money report ready', '', 'reply', 'done', 6, ''],
    [9, 'enzo', 'valkyrie', 'Trial result: caption skill', '3 renders, no errors', 'reply', 'done', 3, '']];
  const msgs = M.map(([id, from, to, subject, body, kind, status, m, reply]) => ({ id, from, to, subject, body, kind, status, reply, at: at(m) }));
  agents.forEach((a) => {
    a.messages = msgs.filter((m) => m.from === a.key || m.to === a.key || (m.to === '*' && m.from !== a.key)).sort((p, q) => q.id - p.id);
    a.counts.sent = a.messages.filter((m) => m.from === a.key).length; a.counts.received = a.messages.length - a.counts.sent; a.counts.open = a.messages.filter((m) => m.status === 'open' && m.from !== a.key).length;
  });
  const day = (o) => new Date(now + o * 864e5).toISOString().slice(0, 10);
  return { version: 1, generated_at: at(4), week: '2026-W49', demo: true,
    company: { followers: 37, goal: { target: 1000, deadline: '2027-01-01', days_left: 32, remaining: 963, needed_per_day: 30.1, actual_per_day: 4.2, projected: 171, status: 'far_behind', level: 3 },
      revenue_month_inr: 1240, revenue_month_usd: 14.7, approvals_pending: 4, health: { state: 'red', checked_at: at(20), red: 1, amber: 0, setup: 12 },
      ai_usage: { percent: 18, label: 'AI usage today' }, reels_posted: 6, approvals_done: 11 },
    agents, links: msgs.map(({ id, from, to, kind, at: t }) => ({ id, from, to, kind, at: t })).reverse(),
    calendar: [{ date: day(0), time: '19:00', format: 'reel', topic: 'Claude agents that run your inbox', status: 'approved' }, { date: day(0), time: '19:30', format: 'story', topic: 'Poll: which agent next?', status: 'planned' }, { date: day(1), time: '10:00', format: 'carousel', topic: '5 free AI tools for creators', status: 'planned' }],
    posts: [{ id: 6, keyword: 'AGENT', title: 'Automate Your Instagram Content with AI', views: 2140, posted_at: at(70) }, { id: 5, keyword: 'CERT', title: '4 Free AI Certifications for Your Resume', views: 1190 }, { id: 4, keyword: 'GRADE', title: 'Grade Videos Faster Using Claude AI', views: 840 }] };
}

// ---------------- reading office.json ----------------
async function hqFromGitHub(tok) {
  let r;
  try { r = await fetch(HQ_REPO_URL, { headers: { Authorization: 'Bearer ' + tok, Accept: 'application/vnd.github.raw', 'X-GitHub-Api-Version': '2022-11-28' }, cache: 'no-store' }); }
  catch (e) { throw new Error("Can't reach api.github.com from here."); }
  if (r.status === 401) throw new Error('GitHub says the token is wrong or expired. Make a new one (Connect).');
  if (r.status === 403 || r.status === 404) throw new Error('GitHub refused: check the token has access to letagentswork/diablo with Contents: Read-only, and that data/office.json is committed.');
  if (!r.ok) throw new Error('GitHub error ' + r.status);
  return r.json();
}
async function hqFromUrl(url) {
  let r;
  try { r = await fetch(new URL(url, location.href), { cache: 'no-store' }); } catch (e) { throw new Error("Couldn't load " + url); }
  if (!r.ok) throw new Error(r.status === 403 ? 'Open the world from your HQ link (it carries your key).' : `Couldn't load the data (${r.status})`);
  const j = await r.json();
  return j && j.office ? j.office : j;  // the Worker's /hq/data wraps office.json
}

// ---------------- small lookups ----------------
const hqLook = (key) => AGENT_LOOK[key] || (String(key).includes('-') ? AGENT_LOOK['role:' + String(key).split('-').pop()] : null) || null;
const hqAgent = (key) => (hq.data?.agents || []).find((a) => a.key === key) || null;
const hqName = (key) => key === '*' ? 'Everyone' : hqAgent(key)?.name || (key ? key[0].toUpperCase() + key.slice(1) : '');
function hqIslandOf(key) {
  for (const isl of LAYOUT.islands) if (isl.agents.includes(key)) return isl.id;
  const pre = String(key).split('-')[0];  // a newly switched-on officer ('stay-cto') joins its company's island
  if (String(key).includes('-') && LAYOUT.islands.some((i) => i.id === pre)) return pre;
  return LAYOUT.fallbackIsland;
}
function hqTitle(a) {
  const look = hqLook(a.key);
  if (look?.title) return look.title;
  const head = String(a.role || '').split(':')[0];
  return head && head.length <= 24 && head !== a.role ? head : String(a.role || 'Agent').split(' ').slice(0, 3).join(' ');
}
function hqAccent(key, i) { return hqLook(key)?.accent || AGENT_PALETTE[i % AGENT_PALETTE.length]; }

// ---------------- (Tempest) companies: each kingdom's CEO and its "common enemy" goal ----------------
// HQ_DEF.COMPANIES: [{ id (island id), name, ceo (agent key), ceoName, goal, unit, current, target, metric?, url?, lines[], settingUp? }]
// metric 'followers' reads office.json company.followers when connected; url: a company's own JSON ({ current, target })
const HQ_COMPANIES = HQ_DEF.COMPANIES || [];
const hqCompany = (id) => HQ_COMPANIES.find((c) => c.id === id) || null;
function hqCompanyNums(c) {
  const live = c.live || {};
  let cur = live.current ?? live.goal?.current ?? c.current, target = live.target ?? live.goal?.target ?? c.target;
  if (c.metric === 'followers' && hq.data?.company?.followers != null) { cur = hq.data.company.followers; target = hq.data.company.goal?.target || target; }
  return { cur: Number(cur) || 0, target: Number(target) || 1 };
}
const HQ_WORDS = ['Zero', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten'];
function hqFill(t, c) { const n = c ? hqCompanyNums(c) : { cur: 0, target: 0 }; return String(t).replace('{Cur}', HQ_WORDS[n.cur] || fmtInt(n.cur)).replace('{cur}', fmtInt(n.cur)).replace('{target}', fmtInt(n.target)).replace('{n}', String(asks.length)); }
function hqLine(key) {
  const look = hqLook(key), lines = look?.lines; if (!lines?.length) return '';
  const i = Math.floor((Date.now() / 1000 + (hash(key) % 7)) / 9) % lines.length;
  return hqFill(lines[i], HQ_COMPANIES.find((c) => c.ceo === key));
}
function hqCeoAgents(d) {
  const have = new Set((d.agents || []).filter((a) => a && !a.tempestCeo).map((a) => a.key));
  return HQ_COMPANIES.filter((c) => c.ceo && !have.has(c.ceo)).map((c) => {
    const n = hqCompanyNums(c);
    return { key: c.ceo, name: c.ceoName || c.ceo, role: `CEO of ${c.name}: ${c.goal}`, status: 'working', built: true, task: hqLine(c.ceo) || c.goal, tempestCeo: true,
      goals: [{ goal: c.goal, metric: c.unit || '', target: n.target, current: n.cur, status: n.cur >= n.target ? 'hit' : 'open' }], approvals: [], messages: [], checks: [], commands: [],
      counts: { sent: 0, received: 0, open: 0, approvals: 0, goals_open: 1, goals_hit: 0 } };
  });
}
async function hqLoadCompanyUrls() {
  for (const c of HQ_COMPANIES) if (c.url) { try { const r = await fetch(new URL(c.url, location.href), { cache: 'no-store' }); if (r.ok) c.live = await r.json(); } catch (e) { /* keep the demo numbers */ } }
}
// the island label: name, CEO and the goal with its progress bar (Founder's Palace: you and your butler)
function hqIslandLabelHtml(d) {
  const isl = d.island || {};
  if (isl.style === 'palace') return `<b>${esc(isl.name)}</b><span>${esc(isl.sub || '')}${asks.length ? ` · ${asks.length} approval${asks.length === 1 ? '' : 's'} on the tray` : ''}</span>`;
  const c = hqCompany(d.id); if (!c) return null;
  const ceo = c.ceo ? `CEO ${c.ceoName}` : c.note || '';
  if (!c.goal) return `<b>${esc(c.name)}</b><span>${esc(ceo)}${c.parentName ? ' · ' + esc(c.parentName) : ''}</span>`;
  const n = hqCompanyNums(c), pct = clamp(n.cur / n.target * 100, 0, 100);
  return `<b>${esc(c.name)}</b><span class="ceo">${esc(ceo)}${c.settingUp ? ' · setting up' : ''}</span><span class="goal"><em>${esc(c.goal)}</em><i><u style="width:${Math.max(2, pct).toFixed(1)}%"></u></i><strong>${fmtInt(n.cur)}/${fmtInt(n.target)}</strong></span>`;
}
function hqIslandSub(d, nBots) {
  const isl = d.island || {}, c = hqCompany(d.id);
  if (isl.style === 'palace') return `${isl.sub || ''}${asks.length ? ' · ' + asks.length + ' on the tray' : ''}`;
  if (!c) return `${nBots} agent${nBots === 1 ? '' : 's'}`;
  return [c.ceo ? 'CEO ' + c.ceoName : '', nBots > 1 ? `${nBots} agents` : '', c.parentName || '', c.settingUp ? 'setting up' : ''].filter(Boolean).join(' · ');
}
function hqIslandGoalHtml(d) {
  const c = hqCompany(d.id); if (!c || !c.goal) return '';
  const n = hqCompanyNums(c), pct = clamp(n.cur / n.target * 100, 0, 100);
  return `<div class="goal cgoal"><div class="gr"><span>${esc(c.goal)}</span><b>${fmtInt(n.cur)}/${fmtInt(n.target)}</b></div><div class="bar"><i style="width:${Math.max(2, pct).toFixed(1)}%"></i></div></div>`;
}
function hqAiUsage() {
  const u = hq.data?.company?.ai_usage ?? hq.data?.company?.usage;
  if (u == null) return { value: '—', label: 'AI usage' };
  if (typeof u === 'number') return { value: Math.round(u) + '%', label: 'AI usage' };
  return { value: u.percent != null ? Math.round(u.percent) + '%' : u.value ?? '—', label: u.label || 'AI usage' };
}
function hqSourceText(long) {
  const t = Date.parse(hq.data?.generated_at || ''), when = Number.isFinite(t) ? agoCoarse(t) : '';
  const err = hq.error ? ` · ${hq.error}` : '';
  if (hq.mode === 'demo') return long ? `<b>Demo</b>: sample data, not your live company.${esc(err)}` : 'Demo data';
  const src = hq.mode === 'github' ? 'GitHub' : 'Link';
  return long ? `<b>Live</b> from ${src}${when ? ', updated ' + esc(when) + (when === 'just now' ? '' : ' ago') : ''}. Refreshes every minute.${esc(err)}` : `Live · ${when === 'just now' ? 'updated just now' : when ? 'updated ' + when + ' ago' : 'loading'}`;
}

// ---------------- office.json -> the islands' documents (Skyborne's session doc shape) ----------------
const HQ_WORK_KINDS = ['hold', 'hold', 'hold', 'edit', 'think', 'hold', 'search'];
function hqWorkKind(key) {
  const now = clockT.now;
  if (!hq.kinds.has(key) || now > (hq.kindT.get(key) || 0)) {
    hq.kinds.set(key, hq.kinds.has(key) ? HQ_WORK_KINDS[Math.floor(Math.random() * HQ_WORK_KINDS.length)] : 'hold');
    hq.kindT.set(key, now + 9 + Math.random() * 9);
  }
  return hq.kinds.get(key);
}
function hqAgentDoc(a, i, parent, now) {
  const look = hqLook(a.key) || {}, appr = (a.approvals || []).filter((x) => !hq.decided.has(String(x.id)));
  const out = { id: a.key, agentKey: a.key, name: a.name, role: a.role, type: 'orbit', parent, accent: hqAccent(a.key, i), prop: look.prop || '', title: hqTitle(a), ceo: !!look.ink || !!look.ceo || a.key === 'diablo',
    palette: look.palette || null, scarf: look.scarf || 'full', outfit: look.outfit || '', persona: look.persona || '', speech: !!look.lines?.length, loud: !!look.loud,
    activity: (look.lines?.length ? hqLine(a.key) : '') || a.task || '', activitySince: now, tools: (a.counts?.sent || 0) + (a.counts?.received || 0) };
  if (a.built === false) Object.assign(out, { status: 'idle', kind: 'idle', sleep: true, activity: a.task || 'Joining the team soon' });
  else if (appr.length) Object.assign(out, { status: 'working', kind: 'wait', waiting: true, tool: 'Approval', activity: 'Needs you: ' + appr[0].title });
  else if (a.status === 'problem') Object.assign(out, { status: 'error', kind: 'error' });
  else if (a.status === 'working') Object.assign(out, { status: 'working', kind: look.persona ? 'hold' : hqWorkKind(a.key) }); // (Tempest) CEOs and the butler hold their props, calmly
  else if (a.status === 'waiting-setup') Object.assign(out, { status: 'idle', kind: 'idle', setup: true });
  else Object.assign(out, { status: 'idle', kind: 'idle' });
  return out;
}
const HQ_FMT = { reel: 'REEL', story: 'STORY', carousel: 'CAROUSEL', post: 'POST' };
function hqCalendarLine(c) {
  const today = new Date().toISOString().slice(0, 10), tmr = new Date(Date.now() + 864e5).toISOString().slice(0, 10);
  const day = c.date === today ? 'TODAY' : c.date === tmr ? 'TOMORROW' : c.date;
  return `${day} ${c.time || ''} · ${HQ_FMT[c.format] || String(c.format || '').toUpperCase()} · ${c.topic || 'Planned'}`;
}
function hqIslandInfo(isl, list, data) {
  const c = data.company || {};
  const leads = list.reduce((n, a) => n + Object.values(a.counts?.leads || {}).reduce((s, v) => s + (Number(v) || 0), 0), 0);
  const open = list.reduce((n, a) => n + (a.counts?.goals_open || 0), 0);
  let stat = '', board = '';
  if (isl.id === 'money') stat = c.revenue_month_inr != null ? fmtINR(c.revenue_month_inr) + ' this month' : '';
  else if (isl.id === 'content') { const next = (data.calendar || [])[0]; stat = next ? `Next ${next.format || 'post'} ${next.time || ''}`.trim() : `${(data.posts || []).length} recent posts`; }
  else if (isl.id === 'growth') stat = c.followers != null ? `${fmtInt(c.followers)} followers` : '';
  else if (isl.id === 'ops') { const h = c.health || {}; stat = h.state === 'green' ? 'All green' : h.red ? `${h.red} red` : h.amber ? `${h.amber} amber` : 'Health'; }
  else if (leads) stat = `${leads} lead${leads === 1 ? '' : 's'}`;
  if (!stat) stat = open ? `${open} open goal${open === 1 ? '' : 's'}` : '';
  if (isl.id === 'content') {
    const cal = (data.calendar || []).map(hqCalendarLine);
    const last = (data.posts || [])[0];
    board = [...cal, last ? `POSTED · ${last.title}${last.views != null ? ' · ' + fmtInt(last.views) + ' views' : ''}` : ''].filter(Boolean).join('   ✦   ');
  }
  const co = hqCompany(isl.id);
  if (co && co.goal) { const n = hqCompanyNums(co); stat = `CEO ${co.ceoName} · ${fmtInt(n.cur)}/${fmtInt(n.target)} ${co.unit || ''}`.trim(); if (isl.id !== 'content') board = `${co.goal.toUpperCase()} · ${fmtInt(n.cur)} / ${fmtInt(n.target)}   ✦   ${hqLine(co.ceo).toUpperCase()}`; }
  if (!board) board = list.filter((a) => a.built !== false).map((a) => `${a.name.toUpperCase()} · ${a.task || 'Standing by'}`).join('   ✦   ') || `${isl.name.toUpperCase()} · ${THEME.name.toUpperCase()}`;
  return { stat, board };
}
function hqDocs(data) {
  const now = Date.now(), byIsland = new Map(LAYOUT.islands.map((i) => [i.id, []]));
  const seen = new Set();  // office.json can name an agent twice: the first one counts
  for (const a of data.agents || []) { if (!a || !a.key || seen.has(a.key)) continue; seen.add(a.key); const id = hqIslandOf(a.key); (byIsland.get(id) || byIsland.get(LAYOUT.fallbackIsland) || byIsland.get(LAYOUT.islands[0].id)).push(a); }
  const docs = new Map();
  LAYOUT.islands.forEach((isl) => {
    const order = (a) => { const i = isl.agents.indexOf(a.key); return i < 0 ? 99 : i; };
    const list = byIsland.get(isl.id).sort((x, y) => order(x) - order(y));
    if (!list.length) return;
    const lead = list[0];
    const agents = list.map((a, i) => hqAgentDoc(a, (data.agents || []).indexOf(a), i === 0 ? null : lead.key, now));
    const activity = list.reduce((n, a) => n + (a.counts?.sent || 0) + (a.counts?.received || 0) + (a.counts?.goals_hit || 0) * 3 + (a.built === false ? 0 : 2), 0);
    const info = hqIslandInfo(isl, list, data);
    const w = agents.find((a) => a.waiting);
    docs.set(isl.id, { v: 2, hq: true, title: isl.name, headline: info.stat, hqStat: info.stat, hqBoard: info.board, startedAt: now - 3600e3, updatedAt: now,
      turns: 2 + activity, tokens: { total: 40_000 + activity * 45_000 }, agents, feed: [], waiting: w ? { agent: w.id, tool: 'Approval', since: now } : null });
  });
  return docs;
}
function hqAsks(data) {
  const out = [];
  for (const a of data.agents || []) for (const x of a.approvals || []) {
    if (hq.decided.has(String(x.id))) continue;
    const since = Date.parse(x.at || x.created_at || '') || Date.now() - 600e3;
    out.push({ id: 'appr-' + x.id, apprId: x.id, hq: true, session: hqIslandOf(a.key), agent: a.key, agentName: a.name, title: String(x.title || 'Approval'), action: x.action || '', since, state: 'open' });
  }
  return out;
}
// every message the data names (each agent's recent ones carry the subject; links only the ends), newest first
function hqCollectMessages(data) {
  const byId = new Map();
  for (const l of data.links || []) byId.set(String(l.id), { ...l });
  for (const a of data.agents || []) for (const m of a.messages || []) byId.set(String(m.id), { ...byId.get(String(m.id)), ...m });
  for (const m of hq.extraMsgs) byId.set(String(m.id), m);
  return [...byId.values()].sort((p, q) => (Date.parse(q.at || '') || 0) - (Date.parse(p.at || '') || 0) || (Number(q.id) || 0) - (Number(p.id) || 0));
}

// ---------------- the source the city reads (06-ui.js useSource) ----------------
function diabloSource(cfg) {
  let timer = 0, tick = 0;
  return {
    replay: false,
    start(on) {
      hq.on = on; on.names({}); on.status('connecting');
      hqLoad();
      timer = setInterval(hqLoad, 60_000);
      tick = setInterval(hqEmit, 3000);  // keeps the islands awake and lets working Orbits change what they hold
    },
    async answer(id, decision) { const a = asks.find((x) => x.id === id); return window.diabloDecide(a ? a.apprId : id, decision === 'allow'); },
    async rename() { throw Object.assign(new Error('rename'), { code: 'hq' }); },
    async detail(id) { return detailFromDoc(id, city.allDocs.get(id)); },
    async step() { return null; },
    stop() { clearInterval(timer); clearInterval(tick); hq.on = null; },
  };
}
async function hqLoad() {
  hqLoadCompanyUrls();
  try {
    let d;
    if (hq.mode === 'demo') d = hq.demo || (hq.demo = demoData());
    else if (hq.mode === 'github') d = await hqFromGitHub(hqStore.get('hq_token'));
    else d = await hqFromUrl(hq.url);
    if (!d || !Array.isArray(d.agents)) throw new Error('office.json looks wrong (no agents).');
    hq.error = '';
    hqIngest(d);
  } catch (e) {
    hq.error = e.message || String(e);
    toast(hq.error);
    if (!hq.data) { hq.mode = 'demo'; hqIngest(hq.demo || (hq.demo = demoData())); }
  }
  uiDirty = true;
}
function hqIngest(d) {
  for (const t of d.tempest || []) {  // live goal and numbers per company (Diablo's registry)
    const c = hqCompany(t.id); if (!c) continue;
    c.live = { current: t.current ?? c.current, target: t.target ?? c.target };
    if (t.goal && c.metric !== 'followers') c.goal = t.goal;
  }
  d.agents = [...(d.agents || []).filter((a) => !a?.tempestCeo), ...hqCeoAgents(d)]; // (Tempest) each kingdom's CEO
  const prev = hq.data, first = !prev;
  hq.data = d; hq.loadedAt = Date.now();
  // messages: new ones walk across the city (on the first load, only the two newest, for a little life)
  const log = hqCollectMessages(d);
  const fresh = log.filter((m) => !hq.seenMsg.has(String(m.id)));
  for (const m of log) hq.seenMsg.add(String(m.id));
  for (const m of (first ? fresh.slice(0, 2) : fresh).reverse()) msgr.queue.push({ m, at: clockT.now });
  hq.msgLog = log;
  if (!first) hqCheckCheers(prev, d);
  else hqFirstCheers(d);
  setTowerFloors(towerFloorsFor(d.company?.followers), first);
  hqEmit();
}
function hqEmit() {
  if (!hq.on || !hq.data) return;
  hq.on.docs(hqDocs(hq.data));
  hq.on.asks(hqAsks(hq.data));
  hq.on.status(hq.mode === 'demo' ? 'demo' : 'live');
}
function hqUseMode(cfg) {
  hq.mode = cfg.mode; hq.url = cfg.url || '';
  if (cfg.mode === 'github' || cfg.mode === 'demo') hqStore.set('hq_mode', cfg.mode);
  hq.data = null; hq.error = ''; hq.seenMsg.clear(); hq.msgLog = []; hq.extraMsgs = []; msgr.queue.length = 0;
  useSource(diabloSource(cfg));
  uiDirty = true;
}

// ---------------- Approve / Skip ----------------
// window.DIABLO_RELAY set: POST {id, approve} to `${DIABLO_RELAY}/decide`. Otherwise Telegram: the bot's chat when its
// username is known (window.DIABLO_TELEGRAM_BOT, office.json company.telegram_bot or THEME.telegramBot), else a toast.
window.diabloDecide = async function diabloDecide(id, approve) {
  id = String(id);
  const owner = (hq.data?.agents || []).find((a) => (a.approvals || []).some((x) => String(x.id) === id));
  const done = (word) => {
    hq.decided.add(id); hq.approvalsDone++;
    const b = owner && hqBot(owner.key);
    if (b) b.flash = { color: approve ? THEME.c.mint : STATUS_HEX.error, until: clockT.now + 1.6 };
    const butler = hqBot('diablo'); if (butler && butler.mode === 'live') butler.startMoment('bow', 2.0, { hold: true }); // (Tempest) as you wish
    if (owner && hq.mode === 'demo') owner.approvals = (owner.approvals || []).filter((x) => String(x.id) !== id);
    if (hq.data?.company) hq.data.company.approvals_pending = Math.max(0, (hq.data.company.approvals_pending || 1) - 1);
    hqEmit();
    return word;
  };
  if (hq.mode === 'demo') return done(approve ? 'Approved (demo)' : 'Skipped (demo)');
  if (window.DIABLO_RELAY) {
    const r = await fetch(String(window.DIABLO_RELAY).replace(/\/$/, '') + '/decide', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id, approve: !!approve }) });
    if (!r.ok) throw new Error('The relay said ' + r.status);
    return done(approve ? 'Approved' : 'Skipped');
  }
  const bot = window.DIABLO_TELEGRAM_BOT || hq.data?.company?.telegram_bot || THEME.telegramBot;
  if (bot) { window.open('https://t.me/' + String(bot).replace(/^@/, ''), '_blank', 'noopener'); return 'Opened Telegram: answer it there'; }
  toast('Approve in Telegram');
  return 'Approve in Telegram';
};

// ---------------- bus messages: an Orbit carries an envelope to another ----------------
const msgr = { queue: [], active: 0, gapT: 0, flights: [], n: 0, lastSend: 0 };
function hqBot(key) { for (const d of city.districts.values()) for (const b of d.robots.values()) if (b.agentKey === key && !b.visitor && !b.leaving) return b; return null; }
function hqReady(b) { return b && b.mode === 'live' && !b.courier && !b.leaving && !b.zz && b.d.rise >= 1 && !b.d.leaving; }
function hqTrySend(item) {
  const m = item.m, A = hqBot(m.from);
  let B = m.to === '*' ? null : hqBot(m.to);
  if (m.to === '*') { const leads = [...city.districts.values()].map((d) => d.lead()).filter((b) => b && b !== A && b.d !== A?.d); B = leads[Math.floor(Math.random() * leads.length)] || null; }
  if (!A || !B || A === B) return 'drop';
  if (!hqReady(A) || A.data.waiting || B.leaving || B.courier || B.mode !== 'live') return 'wait';
  let finished = false;
  const finish = () => { if (finished) return; finished = true; msgr.active = Math.max(0, msgr.active - 1); if (A.mode === 'away') A.beamBackIn(); };
  const ok = A.startCourier(B, m.kind || 'fyi', {
    onLaunch: (from, color) => hqLaunchFlight(A, B, m, from, color, finish),
    onDone: finish,
  });
  if (!ok) return 'wait';
  msgr.active++; msgr.lastSend = clockT.now;
  if (m.id != null) { const row = hq.msgLog.find((x) => String(x.id) === String(m.id)); if (row) row.fresh = true; }
  return 'sent';
}
function hqLaunchFlight(A, B, m, from, color, finish) {
  const to = new THREE.Vector3(PAD.x, 1.5, PAD.z); B.d.group.localToWorld(to);
  const arc = makeArc(from, to, color, 8 + from.distanceTo(to) * 0.22, 0.06, 2.4); scene.add(arc);
  const env = makeEnvelope(m.kind); env.scale.setScalar(2.8); env.position.copy(from); scene.add(env);
  msgr.flights.push({ arc, env, t: 0, dur: 1.7 + from.distanceTo(to) / 55, to, color, fade: 0, onLand: () => hqVisit(A, B, m, finish) });
  sfx('leave');
}
function hqVisit(A, B, m, finish) {
  if (B.gone || B.d.leaving || B.d.dead) { finish(); return; }
  const v = new Robot(B.d, { ...A.data, id: 'visit-' + (++msgr.n), visitor: true, parent: '__visit', status: 'working', kind: 'hold', waiting: false, sleep: false, setup: false });
  B.d.robots.set(v.id, v);
  v.pendingCourier = { target: B, kind: m.kind || 'fyi', opts: { onDone: finish, deadline: clockT.now + 32 } };
}
function hqUpdateMessages(dt) {
  // the envelopes in flight between islands
  for (const f of msgr.flights) {
    if (f.t < 1) {
      f.t = Math.min(1, f.t + dt / f.dur);
      const k = easeInOut(f.t), curve = f.arc.userData.curve;
      curve.getPoint(k, f.env.position); curve.getPoint(Math.min(1, k + 0.02), _v);
      f.env.lookAt(_v); f.env.rotateY(Math.PI / 2); f.env.rotateX(Math.sin(clockT.now * 6) * 0.25);
      f.arc.material.uniforms.opacity.value = 0.9;
      if (f.t >= 1) { burstGlitter(f.to, f.color, 70, 3); disposeMesh(f.env); f.env.traverse((o) => { o.geometry?.dispose(); o.material?.dispose?.(); }); f.onLand(); }
    } else { f.fade += dt / 0.6; f.arc.material.uniforms.opacity.value = Math.max(0, 0.9 - f.fade); }
  }
  for (const f of msgr.flights) if (f.t >= 1 && f.fade >= 1) disposeMesh(f.arc);
  msgr.flights = msgr.flights.filter((f) => !(f.t >= 1 && f.fade >= 1));
  // send the next one (at most two at a time, a little apart)
  msgr.gapT -= dt;
  if (msgr.queue.length && msgr.active < 2 && msgr.gapT <= 0) {
    for (let i = 0; i < msgr.queue.length; i++) {
      const r = hqTrySend(msgr.queue[i]);
      if (r === 'sent' || r === 'drop' || clockT.now - msgr.queue[i].at > 45) { msgr.queue.splice(i, 1); if (r === 'sent') { msgr.gapT = 2.5; break; } i--; }
    }
  }
  // live data is quiet between refreshes: now and then a recent message is walked again
  if (hq.mode !== 'demo' && !msgr.queue.length && msgr.active === 0 && clockT.now - msgr.lastSend > 25 && hq.msgLog.length) {
    const pool = hq.msgLog.filter((m) => m.from && m.to).slice(0, 12), m = pool[Math.floor(Math.random() * pool.length)];
    if (m) msgr.queue.push({ m: { ...m, id: null }, at: clockT.now });
    msgr.lastSend = clockT.now;
  }
}
// Robot hook: a visitor that just beamed in starts its errand
function hqStartPending(b) { if (b.pendingCourier && b.mode === 'live') { const p = b.pendingCourier; b.pendingCourier = null; b.startCourier(p.target, p.kind, p.opts); } }

// ---------------- the demo's own life: messages every ~6 s, a celebration now and then, a new follower ----------------
const DEMO_SUBJECTS = {
  diablo: ["Tonight's reel: script ready", 'Cross-post reel #7', 'Plan tomorrow\'s carousel', 'Weekly goals set'],
  senna: ['Weekly money report', 'Sale logged: starter kit', 'Pipeline update'], ultima: ['Starter kit draft ready', 'Store listing live', 'Bundle price check'],
  carrera: ['Affiliate link approved', 'Pitch draft for review', 'Media kit updated'], chiron: ['Cross-posted to Bluesky', 'Facebook post scheduled', 'Threads paused: token'],
  miura: ['Radar: new free AI model', 'Newsletter draft ready', 'Blog post outline'], valkyrie: ['Health check done', 'Token expires in 5 days', 'Quota at 40%'],
  enzo: ['Found a free caption skill', 'Trial result: 3 renders OK'], testarossa: ['New audit lead', 'Follow-up sent', 'Audit page draft'],
  veldora: ['Client call booked', 'Proposal out: 2 more', 'Pipeline: 7 warm'], milim: ['New signups!', 'Dog-park meetup idea', 'Push notification test'],
  benimaru: ['Reel plan for the week', 'Team: push followers', 'Hook review at 18:00'], shuna: ['Storefront draft', 'Pricing page outline'],
};
const DEMO_KINDS = ['request', 'reply', 'fyi', 'handoff'];
function hqDemoMessage() {
  const live = (hq.data?.agents || []).filter((a) => a.built !== false && hqReady(hqBot(a.key)) && !(a.approvals || []).length);
  if (live.length < 2) return;
  const from = live[Math.floor(Math.random() * live.length)];
  const others = (hq.data.agents || []).filter((a) => a.key !== from.key && a.built !== false);
  const to = Math.random() < 0.35 && from.key !== 'diablo' ? hqAgent('diablo') : others[Math.floor(Math.random() * others.length)];
  if (!to) return;
  const subs = DEMO_SUBJECTS[from.key] || ['Update'];
  const id = 1000 + hq.extraMsgs.length + 1;
  const m = { id, from: from.key, to: to.key, kind: DEMO_KINDS[Math.floor(Math.random() * DEMO_KINDS.length)], status: 'open', subject: subs[Math.floor(Math.random() * subs.length)], body: '', reply: '', at: new Date().toISOString() };
  hq.extraMsgs.push(m); if (hq.extraMsgs.length > 40) hq.extraMsgs.shift();
  hq.seenMsg.add(String(id)); hq.msgLog = hqCollectMessages(hq.data);
  msgr.queue.push({ m, at: clockT.now });
  uiDirty = true;
}
function hqUpdateDemo(dt) {
  if (hq.mode !== 'demo' || !hq.data) return;
  if ((hq.msgT -= dt) <= 0) { hq.msgT = 5 + Math.random() * 2.5; hqDemoMessage(); }
  if ((hq.cheerT -= dt) <= 0) {
    hq.cheerT = 34 + Math.random() * 14;
    const c = hq.data.company, i = hq.cheerI++ % 5;
    if (i === 3 && hqBot('veldora')) hqCheer('veldora', 'Sol Ventures · client call booked', 'goal');
    else if (i === 4 && hqBot('milim')) hqCheer('milim', 'SnoutSync · new signups', 'goal');
    else if (i === 0) { c.reels_posted = (c.reels_posted || 0) + 1; hqCheer('benimaru', 'Reel posted', 'reel'); }
    else if (i === 1) { c.revenue_month_inr = (c.revenue_month_inr || 0) + 499; hqCheer('senna', 'New sale · ' + fmtINR(499), 'sale'); }
    else { const g = hqAgent('miura')?.goals?.[0]; if (g) { g.current = g.target; g.status = 'hit'; } hqCheer('miura', 'Goal hit · Blog posts', 'goal'); }
  }
  if ((hq.folT -= dt) <= 0) { hq.folT = 16 + Math.random() * 10; hq.data.company.followers = (hq.data.company.followers || 0) + 1 + Math.floor(Math.random() * 2); setTowerFloors(towerFloorsFor(hq.data.company.followers)); uiDirty = true; }
}

// ---------------- celebrations: confetti and a victory dance ----------------
function hqCheer(key, text, what) {
  const b = hqBot(key);
  toast(text); hqReelCheer(text);
  _v.copy(hallTop); _v.y += 2; burstConfetti(_v, 160);
  sfx('done');
  if (!b || b.mode !== 'live' || b.zz) return;
  b.cheerT = 2.6; b.proudT = 8;
  b.root.getWorldPosition(_v).addScaledVector(b.d.n, 2.4); burstConfetti(_v, b.data.persona === 'candy' ? 320 : 180, b.d.group.quaternion);
  const cm = HQ_PERSONAS[b.data.persona]?.cheer || 'dance';
  b.startMoment(cm, cm === 'spin' ? 2.4 : 4.2, { hold: true });
  for (const o of b.d.robots.values()) if (o !== b && o.free()) o.startMoment('clap', 4, { hold: true, other: b });
  cityEvent('cheer', b);
}
function hqFirstCheers(d) {
  const p = (d.posts || [])[0], t = Date.parse(p?.posted_at || '');
  if (p && Number.isFinite(t) && Date.now() - t < 3 * 3600e3 && !hq.cheered.has('post:' + p.id) && !QS.has('shots')) {
    hq.cheered.add('post:' + p.id); store.set('cheered', [...hq.cheered].slice(-50));
    setTimeout(() => hqCheer('diablo', 'Reel posted · ' + (prefs.safe ? 'new reel' : p.title), 'reel'), 9000);
  }
}
function hqCheckCheers(prev, d) {
  const pc = prev.company || {}, c = d.company || {};
  const p = (d.posts || [])[0];
  if (p && p.id !== (prev.posts || [])[0]?.id && !hq.cheered.has('post:' + p.id)) { hq.cheered.add('post:' + p.id); store.set('cheered', [...hq.cheered].slice(-50)); hqCheer('diablo', 'Reel posted · ' + (prefs.safe ? 'new reel' : p.title), 'reel'); }
  if ((c.revenue_month_inr || 0) > (pc.revenue_month_inr || 0)) hqCheer('senna', prefs.safe ? 'New sale' : 'New sale · ' + fmtINR(c.revenue_month_inr - (pc.revenue_month_inr || 0)), 'sale');
  for (const a of d.agents || []) for (const g of a.goals || []) {
    const before = (prev.agents || []).find((x) => x.key === a.key)?.goals?.find((x) => x.goal === g.goal);
    if (g.status === 'hit' && before && before.status !== 'hit') hqCheer(a.key, 'Goal hit · ' + g.goal, 'goal');
  }
  const step = LAYOUT.tower.followersPerFloor;
  if (Math.floor((c.followers || 0) / step) > Math.floor((pc.followers || 0) / step)) hqCheer('diablo', `${fmtInt(Math.floor(c.followers / step) * step)} followers`, 'goal');
}
let reelCheerT = 0;
function hqReelCheer(text) { const el = $('reelCheer'); el.textContent = text; el.hidden = false; el.classList.remove('pop'); void el.offsetWidth; el.classList.add('pop'); reelCheerT = 4.5; }

// ---------------- the big numbers (Reel mode, N) ----------------
function hqNumTargets() {
  const c = hq.data?.company || {}, posts = hq.data?.posts || [];
  const maxId = hq.msgLog.reduce((n, m) => Math.max(n, Number(m.id) || 0), 0);
  return {
    reels: c.reels_posted ?? posts.reduce((n, p) => Math.max(n, Number(p.id) || 0), 0),
    msgs: Math.max(maxId > 999 ? 9 + (maxId - 1000) : maxId, hq.msgLog.length),
    appr: (c.approvals_done ?? 0) + hq.approvalsDone,
    fol: c.followers ?? 0,
  };
}
function hqNumsShow(on) {
  const el = $('reelNums');
  if (on && el.hidden) for (const k of Object.keys(hq.nums.cur)) hq.nums.cur[k] = 0;  // count up from zero each time they appear
  el.hidden = !on; hq.nums.shown = on;
}
function hqUpdateNums(dt) {
  if (!hq.nums.shown) return;
  const T = hqNumTargets(), ids = { reels: 'rnReels', msgs: 'rnMsgs', appr: 'rnAppr', fol: 'rnFol' };
  for (const k of Object.keys(ids)) {
    const cur = hq.nums.cur[k], tgt = Number(T[k]) || 0;
    hq.nums.cur[k] = Math.abs(tgt - cur) < 0.5 ? tgt : cur + (tgt - cur) * (1 - Math.exp(-2.6 * dt));
    const txt = fmtInt(Math.round(hq.nums.cur[k]));
    const el = $(ids[k]); if (el.textContent !== txt) el.textContent = txt;
  }
}

// ---------------- the company islands: Offdefault, StayEdge (coming soon) and an empty plot ----------------
function hqBuildCompanies() {
  for (const c of LAYOUT.companies) {
    const g = new THREE.Group(), a = (c.a || 0) * Math.PI / 180, R = c.r || LAYOUT.ringR + 4, s = c.scale || 0.72;
    g.position.set(Math.sin(a) * R, c.y ?? -1.2, Math.cos(a) * R); g.rotation.y = a + Math.PI; g.scale.setScalar(s);
    const hue = typeof c.hue === 'number' ? c.hue : new THREE.Color(c.hue || '#ffffff').getHex();
    const base = makeIslandBase(16, hash(c.id)); g.add(base);
    const plaza = new THREE.Mesh(new THREE.CylinderGeometry(9.5, 9.5, 0.14, 40), stdMat(PAVE)); plaza.position.y = 0.07; plaza.receiveShadow = true; g.add(plaza);
    const r = rng(hash(c.id) + 3);
    for (let i = 0; i < 9; i++) { const an = r() * TAU, d = 11.2 + r() * 2.8; const t = makeTree(r, 1.2 + r() * 0.5); t.position.set(Math.cos(an) * d, 0, Math.sin(an) * d); g.add(t); }
    if (c.empty) {
      // a plot marked out with stakes, a signpost and a pink flag: room for the next company
      for (let i = 0; i < 28; i++) { const t = i / 28, side = Math.floor(t * 4), u = (t * 4) % 1, x = [-5 + u * 10, 5, 5 - u * 10, -5][side], z = [-5, -5 + u * 10, 5, 5 - u * 10][side];
        const st = new THREE.Mesh(new THREE.BoxGeometry(0.55, 0.06, 0.22), stdMat(0xffffff)); st.position.set(x, 0.16, z); st.rotation.y = side % 2 ? Math.PI / 2 : 0; g.add(st); }
      for (const [x, z] of [[-5, -5], [5, -5], [5, 5], [-5, 5]]) { const p = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.09, 1.1, 6), stdMat(0xc9a27a)); p.position.set(x, 0.6, z); g.add(p); }
      const post = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.14, 4.2, 8), stdMat(0x8a6a52)); post.position.set(0, 2.1, 6.4); post.castShadow = true; g.add(post);
      const board = new THREE.Mesh(new THREE.PlaneGeometry(6.4, 1.6), new THREE.MeshBasicMaterial({ map: signTex(1024, 256, c.name.toUpperCase(), { bg: THEME.css.paper, fg: THEME.css.ink, bar: THEME.css.mint, sub: c.signSub || 'THIS PLOT IS YOURS' }), toneMapped: false }));
      board.position.set(0, 3.5, 6.55); g.add(board);
      const back = new THREE.Mesh(new THREE.BoxGeometry(6.6, 1.8, 0.12), stdMat(0x8a6a52)); back.position.set(0, 3.5, 6.45); back.castShadow = true; g.add(back);
      const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.06, 5, 6), stdMat(0xdfe3ee)); pole.position.set(4.2, 2.5, -4.2); g.add(pole);
      const flag = new THREE.Mesh(new THREE.PlaneGeometry(1.8, 1.1), stdMat(THEME.c.pink, { side: THREE.DoubleSide })); flag.position.set(5.1, 4.4, -4.2); g.add(flag);
    } else {
      // a building going up behind scaffolding, its name on the roof and COMING SOON across the front
      const body = new THREE.Mesh(new RoundedBoxGeometry(7, 7.5, 5.5, 2, 0.25), new THREE.MeshStandardMaterial({ color: new THREE.Color(hue).lerp(new THREE.Color(0xffffff), 0.55), roughness: 0.8 }));
      body.position.set(0, 3.75, -1.5); body.castShadow = true; body.receiveShadow = true; g.add(body);
      const win = glowMat(0xffe1b0, 0.05, 0.6, { base: 0x2a3140 });
      for (let fy = 0; fy < 3; fy++) for (let fx = 0; fx < 4; fx++) { const w = new THREE.Mesh(new THREE.PlaneGeometry(0.9, 1.1), win); w.position.set(-2.4 + fx * 1.6, 1.8 + fy * 2.1, 1.27); g.add(w); }
      const roofSign = new THREE.Mesh(new THREE.PlaneGeometry(6.4, 1.4), new THREE.MeshBasicMaterial({ map: signTex(1024, 224, c.name.toUpperCase(), { bar: hexCss(hue) }), toneMapped: false }));
      roofSign.position.set(0, 8.4, 1.0); g.add(roofSign);
      const rs = new THREE.Mesh(new THREE.BoxGeometry(6.6, 1.6, 0.14), stdMat(THEME.c.ink)); rs.position.set(0, 8.4, 0.9); g.add(rs);
      const banner = new THREE.Mesh(new THREE.PlaneGeometry(5.2, 0.9), new THREE.MeshBasicMaterial({ map: signTex(1024, 176, (c.note || 'Coming soon').toUpperCase(), { bg: THEME.css.pink, fg: '#ffffff', bar: '' }), toneMapped: false }));
      banner.position.set(0, 1.15, 1.32); g.add(banner);
      if (!c.office) {
      const sc = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(8, 9, 6.5, 2, 3, 2)), new THREE.LineBasicMaterial({ color: 0xffb14d, transparent: true, opacity: 0.75 }));
      sc.position.set(0, 4.5, -1.5); g.add(sc);
      const crane = makeCrane(10); crane.position.set(5.2, 0, -3.5); g.add(crane);
      }
    }
    HQ_DEF.companyBuild?.(c, g); // (Tempest) the variant's own scenery on a company island
    const el = document.createElement('div'); el.className = 'dtag soon' + (c.office ? ' office' : ''); el.innerHTML = `<b>${esc(c.name)}</b><span>${esc(c.note || '')}</span>`;
    const label = new CSS2DObject(el); label.position.set(0, c.empty ? 7.5 : 11.5, 0); g.add(label);
    base.userData.bits.userData.keep = true;
    mergeStatic(g);
    scene.add(g);
    hq.companies.push({ g, label, el, bits: base.userData.bits });
  }
}

// ---------------- Content Studio: today's reels, carousels and stories as cards floating over the island ----------------
function hqCardTex(item) {
  return canvasTex(270, 480, (g, w, h) => {
    g.fillStyle = THEME.css.ink; roundRect(g, 0, 0, w, h, 26); g.fill();
    g.strokeStyle = item.posted ? THEME.css.mint : THEME.css.pink; g.lineWidth = 6; roundRect(g, 3, 3, w - 6, h - 6, 24); g.stroke();
    g.fillStyle = item.posted ? THEME.css.mint : THEME.css.pink; roundRect(g, 22, 24, 132, 40, 20); g.fill();
    g.fillStyle = THEME.css.ink; g.font = `700 22px ${MONO_FONT}`; g.textBaseline = 'middle'; g.fillText(item.format, 36, 45);
    g.fillStyle = '#ffffff'; g.font = `700 54px ${SIGN_FONT}`; g.fillText(item.time, 22, 118);
    g.font = `600 31px ${SIGN_FONT}`; g.fillStyle = '#e9e7e0';
    const words = String(item.topic || '').split(/\s+/); let line = '', y = 186;
    for (const wd of words) { const t = line ? line + ' ' + wd : wd; if (g.measureText(t).width > w - 44 && line) { g.fillText(line, 22, y); y += 40; line = wd; if (y > 380) break; } else line = t; }
    if (line && y <= 380) g.fillText(line, 22, y);
    g.fillStyle = item.posted ? THEME.css.mint : '#9aa09c'; g.font = `600 22px ${MONO_FONT}`; g.fillText(item.status.toUpperCase(), 22, h - 40);
    // an Orbit's eyes, small, bottom right
    for (const x of [w - 70, w - 40]) { g.fillStyle = THEME.css.mint; g.beginPath(); g.arc(x, h - 42, 10, 0, TAU); g.fill(); }
  });
}
function hqUpdateCards(dt) {
  const d = city.districts.get('content');
  if (!d || d.leaving || !hq.data) return;
  const items = (hq.data.calendar || []).slice(0, 3).map((c) => ({ format: HQ_FMT[c.format] || String(c.format || 'POST').toUpperCase(), time: c.time || '', topic: c.topic || 'Planned', status: c.status || 'planned' }));
  for (const p of hq.data.posts || []) { if (items.length >= 3) break; items.push({ format: 'POSTED', time: p.views != null ? fmtInt(p.views) : '', topic: p.title, status: p.views != null ? 'views' : 'posted', posted: true }); }
  const key = JSON.stringify(items) + prefs.safe;
  if (!hq.cards || hq.cards.d !== d) {
    const group = new THREE.Group(); group.userData.keep = true; d.group.add(group);
    hq.cards = { d, group, meshes: [] }; hq.cardKey = '';
  }
  if (key !== hq.cardKey) {
    hq.cardKey = key;
    for (const m of hq.cards.meshes) { hq.cards.group.remove(m); m.material.map?.dispose(); m.material.dispose(); m.geometry.dispose(); }
    hq.cards.meshes = items.map((it, i) => {
      const m = new THREE.Mesh(new THREE.PlaneGeometry(1.45, 2.58), new THREE.MeshBasicMaterial({ map: hqCardTex(it), transparent: true, toneMapped: false, side: THREE.DoubleSide }));
      m.position.set(-6.6 + i * 1.75, 5.2 + (i % 2) * 0.5, 1.4 + i * 0.5); m.rotation.y = 0.35 - i * 0.12; m.renderOrder = 3;
      m.userData.y0 = m.position.y; m.userData.ph = i * 1.7;
      hq.cards.group.add(m); return m;
    });
  }
  for (const m of hq.cards.meshes) m.position.y = m.userData.y0 + Math.sin(clockT.now * 1.1 + m.userData.ph) * 0.18;
}

// ---------------- (Tempest) the butler's errands: Diablo walks the bridges to a CEO with his silver tray ----------------
const errand = { t: 14, i: 0, active: false };
function hqErrand(targetId) {
  const butler = hqBot('diablo'), d = city.districts.get(targetId), ceo = d && d.lead();
  if (!butler || !ceo || !HQ_DEF.trekRoute || butler.mode !== 'live' || butler.courier || errand.active || d.rise < 1 || butler.d.rise < 1) return false;
  const pts = HQ_DEF.trekRoute(butler, d, ceo); if (!pts || pts.length < 2) return false;
  const ok = butler.startTrek(pts, { target: ceo, onArrive: () => { cityEvent('deliver', butler); }, onDone: () => { errand.active = false; } });
  if (ok) errand.active = true;
  return ok;
}
function hqUpdateErrands(dt) {
  if (!HQ_DEF.trekRoute || QS.has('shots')) return;
  if ((errand.t -= dt) > 0 || errand.active) return;
  errand.t = 40 + Math.random() * 25;
  const ids = (LAYOUT.errands || []).filter((id) => city.districts.has(id));
  if (!ids.length) return;
  // an island whose agents wait on an approval goes first; otherwise each in turn
  const wait = ids.find((id) => asks.some((a) => hqIslandOf(a.agent) === id));
  hqErrand(wait || ids[errand.i++ % ids.length]);
}

// ---------------- each frame ----------------
const _hqp = new THREE.Vector3();
function hqUpdate(dt) {
  for (const d of city.districts.values()) for (const b of d.robots.values()) if (b.pendingCourier) hqStartPending(b);
  hqUpdateMessages(dt);
  hqUpdateDemo(dt);
  hqUpdateNums(dt);
  hqUpdateCards(dt);
  hqUpdateErrands(dt);
  if (HQ_DEF.frame) HQ_DEF.frame(dt);
  if (reelCheerT > 0 && (reelCheerT -= dt) <= 0) $('reelCheer').hidden = true;
  const reel = director.on;
  for (const c of hq.companies) {
    c.bits.rotation.y += dt * 0.05;
    c.label.getWorldPosition(_hqp);
    c.el.style.opacity = reel ? '0' : String(clamp(1.9 - camera.position.distanceTo(_hqp) / 260, 0, 1) * 0.85);
  }
}

// ---------------- Connect: the old page's GitHub token flow ----------------
function hqOpenConnect() { $('mErr').textContent = hq.error || ''; $('mForget').hidden = !hqStore.get('hq_token'); $('modal').hidden = false; setTimeout(() => $('mTok').focus(), 30); }
$('mGo').addEventListener('click', () => {
  const v = $('mTok').value.trim();
  if (!v && !hqStore.get('hq_token')) { $('mErr').textContent = 'Paste the token first.'; return; }
  if (v) hqStore.set('hq_token', v);
  $('mTok').value = ''; $('modal').hidden = true; toast('Connecting to GitHub…');
  hqUseMode({ mode: 'github' });
});
$('mDemo').addEventListener('click', () => { $('modal').hidden = true; hqUseMode({ mode: 'demo' }); });
$('mForget').addEventListener('click', () => { hqStore.set('hq_token', null); hqStore.set('hq_mode', null); $('mErr').textContent = 'Token removed from this browser.'; $('mForget').hidden = true; });
$('mClose').addEventListener('click', () => { $('modal').hidden = true; });
$('modal').addEventListener('click', (e) => { if (e.target.id === 'modal') $('modal').hidden = true; });
$('srcPill').addEventListener('click', hqOpenConnect);
$('aboutConnect').addEventListener('click', () => { $('about').hidden = true; hqOpenConnect(); });
setInterval(() => { const t = hq.mode === 'demo' ? 'Demo data · Connect' : hqSourceText(false); if ($('srcText').textContent !== t) $('srcText').textContent = t; }, 1000);

// ---------------- boot ----------------
if (QS.has('shots')) hq.cheerT = 1e9;  // screenshots and tests call hqCheer themselves
$('reelLeft').textContent = THEME.reelLeft; $('reelRight').textContent = THEME.reelRight;
document.querySelector('.wordmark span').textContent = THEME.name; document.querySelector('.wordmark small').textContent = THEME.company;
for (const el of document.querySelectorAll('.r-brand .wm, .boot .wm')) el.textContent = THEME.name.toUpperCase();
hqBuildCompanies();
if (HQ_DECORATE) { try { HQ_DECORATE({ THREE, scene, LAYOUT, THEME, hall, city, makeIslandBase, makeTree, makeLamp, stdMat, glowMat, canvasTex, signTex, mergeStatic, CSS2DObject, clockT }); } catch (e) { console.error('variant decorate failed', e); } }
window.__hq = { fx: { glitter, puffs, confetti }, THREE, hqErrand, errand, HQ_COMPANIES, hqBot, hq, city, director, transit, selectBot, selectDistrict, overview, camera, controls, renderer, scene, setReel, setSafe, setNums, setTime, hqCheer, hqUseMode, simulate, msgr, hall, setTowerFloors };
{
  const dataUrl = QS.get('data') || (QS.get('k') ? '/hq/data?k=' + encodeURIComponent(QS.get('k')) : '');
  const m = location.hash === '#demo' ? 'demo' : dataUrl ? 'url' : hqStore.get('hq_mode') === 'github' && hqStore.get('hq_token') ? 'github' : 'demo';
  hqUseMode({ mode: m, url: dataUrl || '' });
}
