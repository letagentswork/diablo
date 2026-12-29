// Diablo's Cloudflare Worker ("diablo-tg"). Free plan, no build step. Deployed by `python -m diablo relay-setup`.
//
// 1. Telegram webhook (/tg): only the owner (CHAT_ID) is heard.
//    - plain messages: Diablo answers AT ONCE here (Gemini Flash-Lite, Workers AI as backup), in persona,
//      with the latest company brief that every GitHub run pushes to KV. No GitHub minutes are spent on chat.
//      When the owner asks for real work, the model picks one allowed command and the Worker hands it to the
//      "Diablo tap" workflow as if the owner had typed it.
//    - commands, buttons, voice notes, videos and reel links go straight to the tap workflow (as before).
// 2. /updates, /brief, /chat, /asset: Diablo's runs read pending updates and push the brief, chat and assets.
// 3. /hq: the live Tempest HQ page (also the Telegram menu button). Data only for the owner: Telegram
//    Mini App sign-in, or the private link key.
// 4. Cron every 30 min: if no GitHub run reported in 2 h, start the regular job and tell the owner.

const TG = (env, method, body) => fetch(`https://api.telegram.org/bot${env.BOT_TOKEN}/${method}`, {
  method: "POST", headers: {"content-type": "application/json"}, body: JSON.stringify(body)});

const REEL_LINK = /(instagram\.com\/(reel|reels|p|tv)\/|tiktok\.com\/|youtube\.com\/shorts\/|youtu\.be\/)/i;
const MENU_WORDS = /^[^\p{L}\p{N}]*\s*(calendar|approvals|health|money|team|help|where i left off|hot leads|undo last tap|undo|search)\s*$/iu;
const enc = new TextEncoder();

async function hmac(key, msg) {
  const k = await crypto.subtle.importKey("raw", typeof key === "string" ? enc.encode(key) : key,
    {name: "HMAC", hash: "SHA-256"}, false, ["sign"]);
  return new Uint8Array(await crypto.subtle.sign("HMAC", k, enc.encode(msg)));
}
const hex = (b) => [...b].map((x) => x.toString(16).padStart(2, "0")).join("");

export async function linkKey(env) { return hex(await hmac(env.RELAY_SECRET, "hq-link")).slice(0, 32); }

export async function initDataOk(env, initData, now = Date.now()) {
  if (!initData) return false;
  const p = new URLSearchParams(initData);
  const hash = p.get("hash");
  if (!hash) return false;
  p.delete("hash");
  const dcs = [...p.entries()].sort(([a], [b]) => (a < b ? -1 : 1)).map(([k, v]) => `${k}=${v}`).join("\n");
  const secret = await hmac("WebAppData", env.BOT_TOKEN);
  if (hex(await hmac(secret, dcs)) !== hash) return false;
  if (now / 1000 - Number(p.get("auth_date") || 0) > 7 * 86400) return false;
  try { return String(JSON.parse(p.get("user") || "{}").id) === String(env.CHAT_ID); } catch { return false; }
}

async function authed(request, env) {
  const url = new URL(request.url);
  const k = url.searchParams.get("k") || request.headers.get("x-hq-key");
  if (k && k === await linkKey(env)) return true;
  return initDataOk(env, request.headers.get("x-tg-init"));
}

async function dispatch(env, workflow, inputs) {
  const r = await fetch(`https://api.github.com/repos/${env.REPO}/actions/workflows/${workflow}/dispatches`, {
    method: "POST",
    headers: {"authorization": `Bearer ${env.GH_TOKEN}`, "accept": "application/vnd.github+json",
              "user-agent": "diablo-tg", "content-type": "application/json"},
    body: JSON.stringify({ref: "main", inputs})});
  if (r.status === 401 && !(await env.TG.get("key_told"))) {  // the key ended: taps can't start anything, so say it now
    await env.TG.put("key_told", "1", {expirationTtl: 86400});
    await say(env, "🔑 My instant-tap key has ended, so buttons are slow now: I pick them up at the 30-minute check. " +
      "Renew RELAY_GH_TOKEN here: https://github.com/settings/personal-access-tokens and save it in the repo's secrets.");
  }
  if (!r.ok) await env.TG.put("last_error", `${workflow} ${r.status} ${await r.text()}`, {expirationTtl: 604800});
  return r.ok;
}

// When the instant-tap key ends (GitHub sends the date with every answer), checked every 6 hours. Never the key itself.
async function keyHealth(env) {
  const old = await getJSON(env, "gh_key", null);
  if (old && old.ok && Date.now() - old.at < 6 * 3600 * 1000) return old;
  try {
    const r = await fetch("https://api.github.com/rate_limit", {headers: {"authorization": `Bearer ${env.GH_TOKEN}`,
      "accept": "application/vnd.github+json", "user-agent": "diablo-tg"}});
    const k = {ok: r.status === 401 ? false : r.ok ? true : null, at: Date.now(),
               expires: r.headers.get("github-authentication-token-expiration") || ""};
    await env.TG.put("gh_key", JSON.stringify(k));
    return k;
  } catch { return old; }
}

async function toActions(env, u) {
  // each bot counts its own update ids: the Studio/Sales bots keep theirs apart (b:<bot>:<id>)
  const key = (env.BOT && env.BOT !== "main" ? `b:${env.BOT}:` : "u:") + String(u.update_id).padStart(14, "0");
  await env.TG.put(key, JSON.stringify(u), {expirationTtl: 604800});
  // Only the number: workflow inputs are public on a public repo. The run reads the update from /updates.
  return dispatch(env, "tap.yml", {update: JSON.stringify({update_id: u.update_id})});
}

async function say(env, text, extra = {}) {
  const parts = [];
  for (let t = String(text || "").trim(); t; t = t.slice(3900)) parts.push(t.slice(0, 3900));
  for (const p of parts) await TG(env, "sendMessage", {chat_id: env.CHAT_ID, text: p, disable_web_page_preview: true, ...extra});
}

const getJSON = async (env, key, dflt) => { try { return JSON.parse((await env.TG.get(key)) || "") ?? dflt; } catch { return dflt; } };

// The owner can rename himself in chat ("call me X"): that title wins over the one in the pushed brief.
export function titled(brief, t) {
  if (!t || !brief.title || t === brief.title) return brief;
  const out = {...brief, title: t};
  for (const k of ["persona", "reel_ack", "offline_line"]) if (typeof out[k] === "string") out[k] = out[k].split(brief.title).join(t);
  return out;
}
const getBrief = async (env) => titled(await getJSON(env, "brief", {}), await env.TG.get("owner_title"));

// ------------------------------------------------------------------ the brain

export function buildPrompt(brief, history, notes, text) {
  const hist = history.map((h) => `${h.r === "u" ? "OWNER" : "DIABLO"}: ${h.t}`).join("\n");
  return [
    brief.persona || "You are Diablo, the owner's devoted, witty demon-butler PA.",
    "",
    "WHAT YOU CAN DO FOR REAL (pick at most ONE per reply, only when the owner wants it done):",
    (brief.actions || []).map((a) => `- ${a.cmd}${a.arg ? " " + a.arg : ""}: ${a.does}`).join("\n"),
    "Anything that needs a change to your own code (a bug, a new feature, a new integration, a free loophole, an",
    "upgrade): use /fix with a clear description. Your engineer builds it, the tests must pass, safe changes ship",
    "on their own and risky ones come back for his tap. Do NOT send him to Claude Code for these.",
    "Only when it truly needs HIS hands (creating an account, a password or API key, a payment, a phone/email",
    "confirmation), tell him the exact steps himself. Mention Claude Code only if your engineer already failed twice.",
    "Never invent numbers. Only use the facts below. If a fact is missing, say you don't know yet.",
    "NEVER say you did, started or will do something (\"I shall instruct X\", \"I'll build it\") unless your action",
    "below does exactly that now. If no command fits, say plainly what you can't do yet and use /fix to get it built.",
    "Never say \"I have updated/configured/paused/switched/set up X\" for a change in how Diablo works (which companies,",
    "how often a job runs, alerts, message style, what a report shows) unless a command below does exactly that. If none",
    "does: put his rule in remember AND use /fix with his request in his words; say it went to your engineer to build",
    "(you'll tell him when it's live), never that it's done. Running a command once is not a standing change.",
    "/leads takes a CITY (e.g. Tirupati). For a company's clients (StayEdge, Offdefault) use /clients <company>.",
    "\"Leads for <company> in <city>\" (or just a city after you asked which city): action /leads <city>, now. Leads with",
    "no city (\"give me leads\", \"next lead\", \"leads to message\"): action /lead, now (one at a time, message ready).",
    "A lead ANSWERED him (\"they asked to share the details\", their pasted words, a screenshot of a WhatsApp chat): action",
    "/lead reply:<name if known> said <their words>. Who is next / how are leads going: /lead list. Never",
    "type lead names, numbers or messages yourself: only the command's own message has real, checked leads.",
    "If there is an OPEN REEL LAB in the facts and his message reacts to it (answers, corrections, what he wants from",
    "that reel), your action is /reelbuild with his words: that turns them into real builds.",
    "When he states a rule, preference or way of working (\"remember this\", \"always\", \"I don't want\"), put it in",
    "remember, in his words, complete (it is shared with all of Diablo's agents).",
    "Anything public, any money and any first contact with a person needs the owner's tap: offer, don't assume.",
    "HE READS ON HIS PHONE: at most 3 short lines (about 60 words). One idea per line. No lists of more than 3.",
    "Never repeat a line, greeting or sign-off you already used in RECENT CHAT; say it fresh, or skip the courtesy.",
    "Your laugh (Kufufu) is rare: only when something is truly amusing, never in two replies in a row.",
    "If he asks something you already answered, answer it again plainly and briefly; don't remark that he repeated himself.",
    "",
    "THINGS THE OWNER ASKED YOU TO REMEMBER:", notes.length ? notes.map((n) => "- " + n).join("\n") : "- (nothing yet)",
    "",
    "LIVE FACTS (" + (brief.generated_at || "unknown time") + "):", brief.text || "(no brief yet)",
    "",
    "RECENT CHAT:", hist || "(new conversation)",
    "",
    "OWNER NOW: " + text,
    "",
    'Reply with JSON only: {"reply": "what you say, plain text, short like a chat, no markdown", ' +
      '"action": null or {"cmd": "/one-of-the-commands", "arg": "text"}, "remember": null or "a fact or standing instruction to keep, max 300 chars", "title": null or "what he now wants to be called, ONLY when he asks for a new name"}',
  ].join("\n");
}

// A reply that promises work ("coming up", "I'll send", "here's the first lead") with no action is a broken promise:
// the owner waits for something that never comes (8 Dec: "Didn't get any leads").
const PROMISE = /\b(coming up|on (its|the) way|i['’]?ll (now )?(provide|send|get|share|build|make|start|find|run|prepare|fetch|deliver)|i (will|shall) (now )?(provide|send|get|share|build|make|start|find|run|prepare|fetch|deliver)|here['’]?s the (first|next)|let me (try|get|find|send|pull|fetch)|starting (it|now)|working on it)\b|\b(fetching|getting|pulling|preparing|building|finding|sending|scanning|searching|generating|gathering|staging|launching|weaving|logging|updating)\b[^.!?]{0,80}\b(now|right now|right away|this instant|immediately)\b/i;

// "leads" in his message but no action: the command, not a promise (7 and 10 Dec: he got nothing twice).
export function leadAsk(text) {
  const t = String(text || "");
  if (!/\bleads?\b/i.test(t) || /^\s*\//.test(t)) return null;
  const m = t.match(/\bin\s+([A-Za-z][A-Za-z .-]{2,30}?)\s*[.!?]*\s*$/i);
  return m ? {cmd: "/leads", arg: m[1].trim()} : {cmd: "/lead", arg: ""};
}

// A lead answered him: never serve a new lead then (15 Dec: "They asked to share the details" got him an unrelated one).
export function leadReply(text) {
  const t = String(text || "");
  if (/^\s*\//.test(t)) return null;
  const said = /\b(they|he|she|client|customer|lead|hotel|owner)\b[^.!?\n]{0,60}\b(replied|answered|responded|asked|asking|wants?|said|says|interested)\b/i.test(t);
  const chat = /whats\s?app/i.test(t) && /\b(chat|conversation|repl(y|ied)|message)\b/i.test(t) && /picture|image|screenshot/i.test(t);
  // 21 Dec: "Ravi Kumar replied on LinkedIn: ..." (a reply to his connection note)
  const li = /linked\s?in/i.test(t) && /\b(repl(y|ied|ies)|answered|responded|said|says|wrote|asked|messaged)\b/i.test(t);
  return said || chat || li ? {cmd: "/lead", arg: ("reply:" + t.replace(/\s+/g, " ").trim()).slice(0, 1200)} : null;
}

// 23 Dec: a whole LinkedIn chat pasted in, or a screenshot's description, or "<name> replied on LinkedIn: ...":
// it all goes to the answer writer as written (newlines kept, the newest part if it is long).
export function liPaste(text) {
  const t = String(text || "");
  const times = (t.match(/^\s*\d{1,2}:\d{2}\s?(am|pm)?\s*$/gim) || []).length;
  const stamp = "\\d{1,2}[:.]\\d{2}\\s?(?:am|pm)?";
  // 29 Dec: WhatsApp's copy format, "(6:41 PM)" stamps and descriptions of chat screenshots are chats too
  const wa = new RegExp(`^\\s*\\[(?:${stamp},\\s*[\\d/.-]+|[\\d/.-]+,\\s*${stamp})\\][^\\n:]{1,60}:`, "im").test(t) ||
    new RegExp(`^\\s*\\d{1,2}/\\d{1,2}/\\d{2,4},\\s*${stamp}\\s*-\\s*[^\\n:]{1,60}:`, "im").test(t) ||
    (t.match(/\(\s*\d{1,2}:\d{2}\s?(am|pm)\s*\)/gi) || []).length >= 2 ||
    /\[What his picture shows:[\s\S]{0,400}\b(whats\s?app|linked\s?in|instagram|telegram|chat|conversation|messag\w+)\b[\s\S]{0,200}\b(chat|conversation|messag\w+|sent|from|replied|said)\b/i.test(t);
  return !/^\s*\//.test(t) && (wa || /sent the following messages?|view [^\n]{2,40}['’]s profile|\b\d(st|nd|rd|th) degree connection/i.test(t) || times >= 2);
}

export function liChat(text) {
  const t = String(text || "");
  if (/^\s*\//.test(t)) return null;
  const paste = liPaste(t);
  const li = /linked\s?in/i.test(t) && /\b(repl\w*|answer\w*|respond\w*|said|says|wrote|asked|messag\w*|conversation|chat)\b/i.test(t);
  return paste || li ? {cmd: "/lead", arg: "reply:" + t.trim().slice(-3000)} : null;
}

// A LinkedIn ask is open and he sends its points (19 Dec: the brain passed only the email address on and lost them).
export function askPoints(text, briefText) {
  const t = String(text || "");
  if (!String(briefText || "").includes("OPEN ASK POINTS") || /^\s*\//.test(t)) return null;
  const long = t.split(/\n/).filter((l) => l.trim()).length >= 3 || t.split(/\s+/).length >= 25;
  return long || /[\w.+-]+@[\w-]+\.[\w.]+/.test(t) ? {cmd: "/mail", arg: ("points " + t.trim()).slice(0, 3800)} : null;
}

export function brokenPromise(out) {
  return !!(out && !out.action && PROMISE.test(out.reply || ""));
}

export function parseBrain(raw, allowed) {
  let j;
  try { j = JSON.parse(raw); } catch {
    const m = String(raw || "").match(/\{[\s\S]*\}/);
    try { j = m ? JSON.parse(m[0]) : null; } catch { j = null; }
  }
  if (!j || typeof j.reply !== "string") return {reply: String(raw || "").trim().slice(0, 3000), action: null, remember: null, title: null};
  let action = null;
  if (j.action && typeof j.action.cmd === "string") {
    const cmd = j.action.cmd.trim().split(/\s+/)[0].toLowerCase();
    if (allowed.includes(cmd)) action = {cmd, arg: String(j.action.arg || "").slice(0, 1500)};
  }
  return {reply: j.reply.trim(), action, remember: typeof j.remember === "string" && j.remember.trim() ? j.remember.trim().slice(0, 300) : null,
          title: typeof j.title === "string" && j.title.trim() ? j.title.trim().slice(0, 40) : null};
}

async function gemini(env, model, prompt) {
  // Some models refuse a thinking budget or JSON mode: on a 400, ask again plainly.
  const base = {temperature: 0.8, maxOutputTokens: 1200};
  const tries = [{...base, responseMimeType: "application/json", thinkingConfig: {thinkingBudget: 0}},
                 {...base, responseMimeType: "application/json"}, base];
  let last = "";
  for (const generationConfig of tries) {
    const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`, {
      method: "POST", headers: {"content-type": "application/json", "x-goog-api-key": env.GEMINI_KEY}, signal: AbortSignal.timeout(20000),
      body: JSON.stringify({contents: [{role: "user", parts: [{text: prompt}]}], generationConfig})});
    if (r.ok) {
      const j = await r.json();
      return ((j.candidates || [])[0]?.content?.parts || []).map((p) => p.text || "").join("");
    }
    last = `gemini ${model} ${r.status}: ${(await r.text()).slice(0, 200)}`;
    if (r.status !== 400) break;
  }
  throw new Error(last);
}

async function think(env, prompt, brief, log = []) {
  const models = brief.models || ["gemini-flash-lite-latest", "gemini-flash-latest"];
  for (const m of models) {
    if (!env.GEMINI_KEY) break;
    const t0 = Date.now();
    try { const out = await gemini(env, m, prompt); log.push({brain: m, ms: Date.now() - t0, ok: true}); return out; }
    catch (e) { log.push({brain: m, ms: Date.now() - t0, ok: false, error: String(e).slice(0, 300)}); }
  }
  if (env.AI) {
    const t0 = Date.now();
    try {
      const out = await Promise.race([
        env.AI.run(brief.cf_model || "@cf/meta/llama-3.3-70b-instruct-fp8-fast", {messages: [{role: "user", content: prompt}], max_tokens: 900}),
        new Promise((_, no) => setTimeout(() => no(new Error("workers ai timeout")), 25000))]);
      log.push({brain: "workers-ai", ms: Date.now() - t0, ok: true});
      return typeof out.response === "string" ? out.response : JSON.stringify(out.response || "");
    } catch (e) { log.push({brain: "workers-ai", ms: Date.now() - t0, ok: false, error: String(e).slice(0, 300)}); }
  }
  throw new Error("no brain answered: " + JSON.stringify(log));
}

export async function chat(env, text, {updateId = null} = {}) {
  const brief = await getBrief(env);
  const history = await getJSON(env, "chat", []);
  const notes = await getJSON(env, "notes", []);
  await TG(env, "sendChatAction", {chat_id: env.CHAT_ID, action: "typing"});
  let out;
  try {
    const allowed = (brief.actions || []).map((a) => a.cmd);
    const prompt = buildPrompt(brief, history.slice(-16), notes, text);
    // a pasted LinkedIn chat is never an ask's points (23 Dec: Amit's chat landed in Bharat's points)
    const pts = allowed.includes("/mail") && !liPaste(text) ? askPoints(text, brief.text) : null;  // his points go as written, no brain
    // a LinkedIn reply goes to the answer writer as he wrote it, no brain (21 Dec)
    const liRep = !pts && allowed.includes("/lead") ? liChat(text) : null;
    out = pts ? {reply: "Got your points. Writing the email now; it comes for your OK.", action: pts, remember: null, title: null}
      : liRep ? {reply: "Got it. Writing your answer to them now.", action: liRep, remember: null, title: null}
      : parseBrain(await think(env, prompt, brief), allowed);
    if (brokenPromise(out)) {  // once: pick the command that does it, or say plainly it can't be done yet
      const again = parseBrain(await think(env, prompt + "\n\nYOUR LAST DRAFT promised work but had NO action: \"" +
        out.reply.slice(0, 300) + "\". Either set the action that does it now, or say plainly you can't yet (and /fix it).", brief), allowed);
      out = brokenPromise(again) ? {...again, reply: again.reply + " (Nothing started yet: tell me which command to run, or send /help.)"} : again;
    }
    // the brain chose "a new lead" (or nothing) for a lead's answer: draft that answer instead
    const answered = out.action && out.action.cmd === "/lead" && !out.action.arg || (brief.text || "").includes("OPEN LEAD REPLY") && !out.action
      ? leadReply(text) : null;
    if (answered && allowed.includes("/lead")) out = {...out, action: answered, reply: "They answered. Writing your reply now."};
    const ask = !out.action && allowed.includes("/lead") ? leadAsk(text) : null;
    if (ask) out = {...out, action: ask, reply: ask.cmd === "/lead" ? "Here's the next lead, message ready." : `Leads in ${ask.arg}: on it.`};
  } catch (e) {
    out = {reply: brief.offline_line || "My apologies, my lord. My thoughts are tangled for a moment. Try me again shortly, or use the buttons.", action: null};
    await env.TG.put("last_error", `chat: ${e}`, {expirationTtl: 604800});
  }
  if (out.reply) await say(env, out.reply);
  if (out.remember) await env.TG.put("notes", JSON.stringify([...notes, out.remember].slice(-30)));
  if (out.title) await env.TG.put("owner_title", out.title);
  if (out.action && updateId != null) {
    // same update_id as the owner's message (which itself is never queued), so Diablo's offset stays in step
    const synth = {update_id: updateId, message: {chat: {id: Number(env.CHAT_ID)}, from: {id: Number(env.CHAT_ID)},
      date: Math.floor(Date.now() / 1000), text: `${out.action.cmd} ${out.action.arg}`.trim(), via_pa: true}};
    await toActions(env, synth);
  }
  const turn = [{r: "u", t: text.slice(0, 1500), at: Date.now()},
    {r: "d", t: (out.reply || "").slice(0, 1500) + (out.action ? ` [did ${out.action.cmd} ${out.action.arg}]` : ""), at: Date.now()}];
  await env.TG.put("chat", JSON.stringify([...history, ...turn].slice(-40)));
  return out;
}

export function route(u) {
  if (u.callback_query) return "actions";
  const m = u.message || {};
  const text = (m.text || m.caption || "").trim();
  if (/^\/hq\b/i.test(text)) return "hq";
  if (m.video || m.video_note || m.animation || (m.document && /^video\//.test(m.document.mime_type || ""))) return "reel";
  if (REEL_LINK.test(text)) return "reel";
  if (m.voice || m.audio || m.photo || m.document) return "actions";
  if (text.startsWith("/") || MENU_WORDS.test(text)) return "actions";
  return text ? "chat" : "ignore";
}

async function hqButton(env, origin) {
  const k = await linkKey(env);
  await TG(env, "sendMessage", {chat_id: env.CHAT_ID,
    text: "Tempest HQ, live. Inside Telegram tap the button; anywhere else use the private link (keep it to yourself):\n" + `${origin}/hq?k=${k}`,
    disable_web_page_preview: true,
    reply_markup: {inline_keyboard: [[{text: "🏰 Open Tempest HQ", web_app: {url: `${origin}/hq`}}]]}});
}

// Demo sites (29 Dec): a lead opened their sample page. Only the page's own random id arrives (POST /seen?d=<8 hex>);
// nothing about the visitor is read or kept. Ids Diablo didn't send with the brief are ignored, and one id writes at
// most 4 times a day with 2 min between, so nobody can use up the free KV writes the instant taps need.
async function demoSeen(request, env, url) {
  const done = () => new Response(null, {status: 204, headers: {"access-control-allow-origin": "*",
    "access-control-allow-methods": "POST, OPTIONS", "cache-control": "no-store"}});
  const id = url.searchParams.get("d") || "";
  if (request.method !== "POST" || !/^[0-9a-f]{8}$/.test(id)) return done();
  if (!(await getJSON(env, "demos", [])).includes(id)) return done();
  const was = (await env.TG.getWithMetadata("seen:" + id)).metadata || {n: 0, first: Date.now(), last: 0, day: "", today: 0};
  const now = Date.now(), day = new Date(now).toISOString().slice(0, 10), today = was.day === day ? was.today : 0;
  if (now - was.last < 120000 || today >= 4) return done();
  await env.TG.put("seen:" + id, "1", {expirationTtl: 120 * 86400,
    metadata: {n: was.n + 1, first: was.first, last: now, day, today: today + 1}});
  return done();
}

// ------------------------------------------------------------------ HTTP

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const bearer = request.headers.get("authorization") === `Bearer ${env.RELAY_SECRET}`;

    const hook = url.pathname.match(/^\/tg(?:\/(studio|sales))?$/);
    if (hook && request.method === "POST") {
      if (request.headers.get("X-Telegram-Bot-Api-Secret-Token") !== env.RELAY_SECRET) return new Response("no", {status: 403});
      const main = env;
      if (hook[1]) {  // the Studio or Sales chat: answer through that bot (owner, 21 Dec)
        const tok = env[`BOT_TOKEN_${hook[1].toUpperCase()}`];
        if (!tok) return new Response("ok");
        env = {...env, BOT_TOKEN: tok, BOT: hook[1]};
      }
      const u = await request.json();
      const chatId = String((u.callback_query && u.callback_query.from && u.callback_query.from.id) ||
                          (u.message && u.message.chat && u.message.chat.id) || "");
      if (chatId !== String(env.CHAT_ID)) return new Response("ok");
      const kind = route(u);
      if (kind === "chat") {
        ctx.waitUntil(chat(env, (u.message.text || u.message.caption || "").trim(), {updateId: u.update_id}));
      } else if (kind === "hq") {
        ctx.waitUntil(hqButton(main, url.origin));
      } else if (kind !== "ignore") {
        if (u.callback_query) {
          ctx.waitUntil(TG(env, "answerCallbackQuery", {callback_query_id: u.callback_query.id, text: "Got it ⏳ working on it"}));
        } else if (kind === "reel") {
          const brief = await getBrief(env);
          ctx.waitUntil(say(env, brief.reel_ack || "A reel? Let me take it apart for you, my lord. Give me two or three minutes."));
        }
        ctx.waitUntil(toActions(env, u));
      }
      return new Response("ok");
    }
    if (url.pathname === "/seen") return demoSeen(request, env, url);
    if (url.pathname === "/updates") {
      if (!bearer) return new Response("no", {status: 403});
      const after = Number(url.searchParams.get("after") || "0");
      const bot = url.searchParams.get("bot");
      const prefix = /^(studio|sales)$/.test(bot || "") ? `b:${bot}:` : "u:";
      const out = [];
      let cursor;
      do {
        const page = await env.TG.list({prefix, cursor});
        for (const k of page.keys) {
          if (Number(k.name.slice(prefix.length)) >= after) {
            const v = await env.TG.get(k.name);
            if (v) out.push(JSON.parse(v));
          }
        }
        cursor = page.list_complete ? undefined : page.cursor;
      } while (cursor);
      return Response.json({updates: out, last_error: await env.TG.get("last_error")});
    }
    if (url.pathname === "/brief" && request.method === "POST") {
      if (!bearer) return new Response("no", {status: 403});
      const b = await request.json();
      if (b.brief) await env.TG.put("brief", JSON.stringify(b.brief));
      if (b.office) await env.TG.put("office", JSON.stringify(b.office));
      await env.TG.put("last_run", String(Date.now()));
      if (Array.isArray(b.demos) && JSON.stringify(b.demos) !== (await env.TG.get("demos"))) {
        await env.TG.put("demos", JSON.stringify(b.demos));
      }
      const seen = Object.fromEntries((await env.TG.list({prefix: "seen:"})).keys.map((k) => [k.name.slice(5), k.metadata]));
      // the owner's standing instructions go back to GitHub, so the reel lab, strategist and agents follow them too
      return Response.json({ok: true, link: `${url.origin}/hq?k=${await linkKey(env)}`, title: await env.TG.get("owner_title"),
                            key: await keyHealth(env), seen,
                            notes: await getJSON(env, "notes", []),
                            chat: (await getJSON(env, "chat", [])).slice(-40)});  // into the encrypted memory only
    }
    if (url.pathname === "/chat" && request.method === "POST") {
      if (!bearer) return new Response("no", {status: 403});
      const b = await request.json();
      return Response.json(await chat(env, String(b.text || "")));  // the run itself does the action
    }
    if (url.pathname === "/debug" && request.method === "POST") {  // which brain answers, and how fast
      if (!bearer) return new Response("no", {status: 403});
      const brief = await getJSON(env, "brief", {});
      const log = [];
      let answer = null;
      try { answer = await think(env, 'Reply with JSON only: {"reply": "pong"}', brief, log); } catch (e) { answer = String(e); }
      return Response.json({log, answer: String(answer).slice(0, 300), ai_bound: !!env.AI, gemini_key: !!env.GEMINI_KEY,
        last_error: await env.TG.get("last_error"), brief_at: brief.generated_at || null});
    }
    if (url.pathname === "/v1/chat/completions" && request.method === "POST") {
      // OpenAI-style backup brain for Diablo's GitHub runs (Cloudflare Workers AI free tier) until FreeLLMAPI has keys
      if (!bearer) return new Response("no", {status: 403});
      if (!env.AI) return Response.json({error: "Workers AI not bound"}, {status: 503});
      const b = await request.json();
      const brief = await getJSON(env, "brief", {});
      const model = brief.cf_model || "@cf/meta/llama-3.3-70b-instruct-fp8-fast";
      try {
        const out = await env.AI.run(model, {messages: b.messages || [], max_tokens: Math.min(Number(b.max_tokens) || 1024, 2048),
                                             temperature: b.temperature ?? 0.7});
        const content = typeof out.response === "string" ? out.response : JSON.stringify(out.response || "");
        return Response.json({choices: [{message: {role: "assistant", content}}]}, {headers: {"x-routed-via": "workers-ai"}});
      } catch (e) {
        return Response.json({error: String(e).slice(0, 300)}, {status: 503});
      }
    }
    if (url.pathname === "/asset" && request.method === "PUT") {
      if (!bearer) return new Response("no", {status: 403});
      const name = url.searchParams.get("name") || "";
      if (!/^[a-z_]+$/.test(name)) return new Response("bad name", {status: 400});
      await env.TG.put("asset:" + name, await request.text());
      return Response.json({ok: true});
    }
    if (url.pathname === "/hq" || url.pathname === "/hq/") {
      return new Response(HQ_HTML, {headers: {"content-type": "text/html; charset=utf-8", "cache-control": "no-store",
        "x-robots-tag": "noindex"}});
    }
    if (url.pathname === "/hq/data") {
      if (!(await authed(request, env))) return Response.json({error: "not allowed"}, {status: 403});
      const lastRun = Number((await env.TG.get("last_run")) || 0);
      // k: the owner's private world link key, so the 3D world opened from Telegram (signed in by Telegram, no
      // ?k= in the URL) also loads live data instead of the demo
      return Response.json({office: await getJSON(env, "office", {}), last_run: lastRun, now: Date.now(), k: await linkKey(env)},
        {headers: {"cache-control": "no-store"}});
    }
    if (url.pathname === "/hq/world") {
      const html = await env.TG.get("asset:world");
      return new Response(html || "The 3D world is not uploaded yet.", {headers: {
        "content-type": "text/html; charset=utf-8", "x-robots-tag": "noindex"}});
    }
    return new Response("Diablo relay");
  },

  async scheduled(event, env, ctx) {
    const last = Number((await env.TG.get("last_run")) || 0);
    const quiet = Date.now() - last;
    // the 30-min check runs at :05/:35; 40 min of silence means GitHub skipped one: restart it quietly (the run
    // also catches up a missed daily reel run). Only a 2 h silence is worth a message to the owner.
    if (!last || quiet < 40 * 60 * 1000) return;
    if (quiet < 2 * 3600 * 1000) {
      if (await env.TG.get("hb_kick")) return;
      await env.TG.put("hb_kick", "1", {expirationTtl: 40 * 60});
      await dispatch(env, "hourly.yml", {});
      return;
    }
    if (await env.TG.get("hb_alert")) return;
    await env.TG.put("hb_alert", "1", {expirationTtl: 6 * 3600});
    const ok = await dispatch(env, "hourly.yml", {});
    const hours = Math.round((Date.now() - last) / 3600000);
    await say(env, `⚠️ My lord, no Diablo run has reported in ${hours} hours. ` +
      (ok ? "I've started the 30-minute check myself; I'll stay on it." :
            "I couldn't restart it from here. Please open GitHub Actions, or Claude Code, when you can."));
  },
};

const HQ_HTML = "__HQ_HTML__";
