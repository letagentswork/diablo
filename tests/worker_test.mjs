// Offline tests for diablo/worker/worker.js (run by tests/test_worker.py with Node). Everything external is faked.
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";

const mod = await import(new URL("../diablo/worker/worker.js", import.meta.url));
const W = mod.default;

class KV {
  constructor() { this.m = new Map(); this.meta = new Map(); }
  async getWithMetadata(k) { return { value: await this.get(k), metadata: this.meta.get(k) || null }; }
  async get(k) { return this.m.has(k) ? this.m.get(k) : null; }
  async put(k, v, o = {}) { this.m.set(k, String(v)); if (o.metadata) this.meta.set(k, o.metadata); }
  async list({ prefix }) { return { keys: [...this.m.keys()].filter((k) => k.startsWith(prefix)).sort().map((name) => ({ name, metadata: this.meta.get(name) })), list_complete: true }; }
}
const env = () => ({ TG: new KV(), BOT_TOKEN: "123:abc", RELAY_SECRET: "s3cret", CHAT_ID: "42", REPO: "o/r", GH_TOKEN: "gh", GEMINI_KEY: "gk" });
const ctx = () => { const p = []; return { waitUntil: (x) => p.push(x), done: () => Promise.all(p) }; };

let calls = [];
let geminiReply = { reply: "Kufufufu, as you wish, Rimuru-sama.", action: null, remember: null };
globalThis.fetch = async (url, init = {}) => {
  url = String(url);
  calls.push({ url, body: init.body ? JSON.parse(init.body) : null });
  if (url.includes("generativelanguage")) return new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: JSON.stringify(geminiReply) }] } }] }));
  if (url.includes("api.github.com")) return new Response(null, { status: 204 });
  return new Response(JSON.stringify({ ok: true }));
};
const tgReq = (u, secret = "s3cret") => new Request("https://w.dev/tg", { method: "POST", headers: { "X-Telegram-Bot-Api-Secret-Token": secret }, body: JSON.stringify(u) });
const sent = () => calls.filter((c) => c.url.endsWith("/sendMessage")).map((c) => c.body.text);
const dispatched = () => calls.filter((c) => c.url.includes("/dispatches"));

// routing
assert.equal(mod.route({ message: { text: "hey diablo, how are we doing?" } }), "chat");
assert.equal(mod.route({ message: { text: "/status" } }), "actions");
assert.equal(mod.route({ message: { text: "📅 Calendar" } }), "actions");
assert.equal(mod.route({ message: { text: "look https://www.instagram.com/reel/ABC123/?igsh=x" } }), "reel");
assert.equal(mod.route({ message: { video: { file_id: "v" } } }), "reel");
assert.equal(mod.route({ message: { voice: { file_id: "v" } } }), "actions");
assert.equal(mod.route({ message: { text: "/hq" } }), "hq");
assert.equal(mod.route({ callback_query: { id: "1" } }), "actions");

// brain output parsing: only allowed commands survive
const allowed = ["/make", "/status"];
assert.deepEqual(mod.parseBrain('{"reply":"ok","action":{"cmd":"/make","arg":"AI dentists"}}', allowed).action, { cmd: "/make", arg: "AI dentists" });
assert.equal(mod.parseBrain('{"reply":"ok","action":{"cmd":"/rm -rf","arg":"x"}}', allowed).action, null);
assert.equal(mod.parseBrain("not json at all", allowed).reply, "not json at all");
assert.equal(mod.parseBrain('{"reply":"As you wish","title":"Sanjay-san"}', allowed).title, "Sanjay-san");
assert.equal(mod.parseBrain('{"reply":"hi"}', allowed).title, null);
{
  const b = {title: "Rimuru-sama", persona: "You call the owner \"Rimuru-sama\".", reel_ack: "A reel, Rimuru-sama.", text: "facts"};
  const t = mod.titled(b, "Sanjay-san");
  assert.equal(t.reel_ack, "A reel, Sanjay-san.");
  assert.ok(t.persona.includes("Sanjay-san") && !t.persona.includes("Rimuru"));
  assert.equal(mod.titled(b, null), b);
}
assert.equal(mod.brokenPromise({reply: "Tirupati leads coming up for Offdefault.", action: null}), true);
assert.equal(mod.brokenPromise({reply: "Here's the first lead for Offdefault: X", action: null}), true);
assert.equal(mod.brokenPromise({reply: "Tirupati leads coming up.", action: {cmd: "/leads", arg: "Tirupati"}}), false);
assert.equal(mod.brokenPromise({reply: "Noted, I'll keep that in mind.", action: null}), false);
assert.equal(mod.brokenPromise({reply: "Fetching fresh Tirupati leads for Offdefault right now, Sanjay-san.", action: null}), true);  // 10 Dec
assert.deepEqual(mod.leadAsk("Give me 3 more offdefault leads in tirupati"), {cmd: "/leads", arg: "tirupati"});
assert.deepEqual(mod.leadAsk("Give me leads to message for offdefault"), {cmd: "/lead", arg: ""});
assert.equal(mod.leadAsk("How is Diablo doing?"), null);
assert.equal(mod.leadAsk("/leads Tirupati"), null);
assert.match(mod.leadReply("They asked to share the details").arg, /^reply:They asked/);  // 15 Dec: got a new lead instead
assert.match(mod.leadReply("(no words, just the picture)\n[What his picture shows: a WhatsApp chat. Reply: Share me the details]").arg, /^reply:/);
assert.equal(mod.leadReply("Give me the next lead"), null);
// 19 Dec: an open LinkedIn ask takes his long points (or an address) as written; short chat still goes to the brain
const pts = "- Send email to ravi@kumarfoods.in\n- Address Ravi and his co-founder\n- Ask whether they are open to a studio";
assert.equal(mod.askPoints(pts, "x\nOPEN ASK POINTS: he is reading").arg, "points " + pts);
assert.equal(mod.askPoints("ravi@kumarfoods.in", "OPEN ASK POINTS").cmd, "/mail");
assert.equal(mod.askPoints("how are the reels doing?", "OPEN ASK POINTS"), null);
assert.equal(mod.askPoints(pts, "no ask open"), null);
assert.equal(mod.askPoints("/lead list", "OPEN ASK POINTS"), null);
assert.equal(mod.leadReply("/lead"), null);
assert.equal(mod.parseBrain('```json\n{"reply":"hi","action":null}\n```', allowed).reply, "hi");

// Telegram Mini App sign-in check (same algorithm Telegram documents)
{
  const e = env();
  const fields = { auth_date: String(Math.floor(Date.now() / 1000)), query_id: "q", user: JSON.stringify({ id: 42, first_name: "R" }) };
  const dcs = Object.keys(fields).sort().map((k) => `${k}=${fields[k]}`).join("\n");
  const secret = createHmac("sha256", "WebAppData").update(e.BOT_TOKEN).digest();
  const hash = createHmac("sha256", secret).update(dcs).digest("hex");
  const good = new URLSearchParams({ ...fields, hash }).toString();
  assert.equal(await mod.initDataOk(e, good), true);
  const other = new URLSearchParams({ ...fields, user: JSON.stringify({ id: 7 }), hash }).toString();
  assert.equal(await mod.initDataOk(e, other), false);
  assert.equal(await mod.initDataOk(e, good.replace("query_id=q", "query_id=z")), false);
}

// webhook: strangers and bad secrets are ignored
{
  const e = env(); calls = [];
  assert.equal((await W.fetch(tgReq({ update_id: 1, message: { chat: { id: 99 }, text: "hi" } }), e, ctx())).status, 200);
  assert.equal((await W.fetch(tgReq({ update_id: 1, message: { chat: { id: 42 }, text: "hi" } }, "wrong"), e, ctx())).status, 403);
  assert.equal(calls.length, 0);
}

// chat: instant in-persona reply, no GitHub run, history kept
{
  const e = env(); calls = [];
  await e.TG.put("brief", JSON.stringify({ persona: "You are Diablo.", text: "Followers 5.", actions: [{ cmd: "/make", arg: "<topic>", does: "make a reel" }] }));
  const c = ctx();
  await W.fetch(tgReq({ update_id: 10, message: { chat: { id: 42 }, from: { id: 42 }, text: "how are we doing?" } }), e, c);
  await c.done();
  assert.deepEqual(sent(), ["Kufufufu, as you wish, Rimuru-sama."]);
  assert.equal(dispatched().length, 0);
  const prompt = calls.find((x) => x.url.includes("generativelanguage")).body.contents[0].parts[0].text;
  assert.match(prompt, /Followers 5\./); assert.match(prompt, /OWNER NOW: how are we doing\?/);
  assert.equal(JSON.parse(await e.TG.get("chat")).length, 2);
}

// chat that asks for real work: reply now + the command handed to the tap workflow
{
  const e = env(); calls = [];
  await e.TG.put("brief", JSON.stringify({ actions: [{ cmd: "/make", does: "make a reel" }] }));
  geminiReply = { reply: "At once.", action: { cmd: "/make", arg: "AI receptionists for dentists" }, remember: "He likes dental niches" };
  const c = ctx();
  await W.fetch(tgReq({ update_id: 11, message: { chat: { id: 42 }, text: "make a reel on AI receptionists for dentists" } }), e, c);
  await c.done();
  assert.deepEqual(sent(), ["At once."]);
  const d = dispatched();
  assert.equal(d.length, 1);
  assert.deepEqual(JSON.parse(d[0].body.inputs.update), { update_id: 11 });   // only the number goes to GitHub (public)
  const synth = JSON.parse(await e.TG.get("u:" + String(11).padStart(14, "0")));
  assert.equal(synth.message.text, "/make AI receptionists for dentists");
  assert.equal(synth.update_id, 11);                 // Telegram's own number: Diablo's offset stays in step
  assert.deepEqual(JSON.parse(await e.TG.get("notes")), ["He likes dental niches"]);
}

// brain down: Gemini fails and no Workers AI -> polite fallback line, error noted
{
  const e = env(); calls = [];
  const real = globalThis.fetch;
  globalThis.fetch = async (url, init) => (String(url).includes("generativelanguage") ? new Response("busy", { status: 429 }) : real(url, init));
  const c = ctx();
  await W.fetch(tgReq({ update_id: 12, message: { chat: { id: 42 }, text: "hello" } }), e, c);
  await c.done();
  globalThis.fetch = real;
  assert.equal(sent().length, 1); assert.match(sent()[0], /tangled/);
  assert.match(await e.TG.get("last_error"), /chat/);
}

// Workers AI backup answers when Gemini is down
{
  const e = { ...env(), AI: { run: async () => ({ response: '{"reply":"Backup brain here.","action":null}' }) } };
  calls = [];
  const real = globalThis.fetch;
  globalThis.fetch = async (url, init) => (String(url).includes("generativelanguage") ? new Response("x", { status: 500 }) : real(url, init));
  const c = ctx();
  await W.fetch(tgReq({ update_id: 13, message: { chat: { id: 42 }, text: "hello" } }), e, c);
  await c.done();
  globalThis.fetch = real;
  assert.deepEqual(sent(), ["Backup brain here."]);
}

// a shared reel: instant ack + handed to GitHub
{
  const e = env(); calls = [];
  const c = ctx();
  await W.fetch(tgReq({ update_id: 14, message: { chat: { id: 42 }, text: "https://www.instagram.com/reel/XYZ/" } }), e, c);
  await c.done();
  assert.equal(sent().length, 1);
  assert.equal(dispatched().length, 1);
  assert.ok(await e.TG.get("u:00000000000014"));
}

// HQ data: owner only; brief push stamps last_run and returns the private link
{
  const e = env(); calls = [];
  const bearer = { authorization: "Bearer s3cret" };
  const r = await W.fetch(new Request("https://w.dev/brief", { method: "POST", headers: bearer, body: JSON.stringify({ brief: { text: "x" }, office: { company: { followers: 5 } } }) }), e, ctx());
  const { link } = await r.json();
  assert.match(link, /\/hq\?k=[0-9a-f]{32}$/);
  assert.equal((await W.fetch(new Request("https://w.dev/hq/data"), e, ctx())).status, 403);
  const ok = await W.fetch(new Request(link.replace("/hq?", "/hq/data?")), e, ctx());
  assert.equal((await ok.json()).office.company.followers, 5);
  assert.equal((await W.fetch(new Request("https://w.dev/brief", { method: "POST", body: "{}" }), e, ctx())).status, 403);
  const page = await W.fetch(new Request("https://w.dev/hq"), e, ctx());
  assert.equal(page.status, 200);
}

// heartbeat: silent for 6 h -> restart the 2-hourly job and tell the owner, once
{
  const e = env(); calls = [];
  await e.TG.put("last_run", String(Date.now() - 6 * 3600 * 1000));
  await W.scheduled({}, e, ctx());
  await W.scheduled({}, e, ctx());
  assert.equal(dispatched().length, 1);
  assert.match(dispatched()[0].url, /hourly\.yml/);
  assert.equal(sent().length, 1);
  calls = [];
  await e.TG.put("last_run", String(Date.now()));
  await e.TG.put("hb_alert", "");
  await W.scheduled({}, e, ctx());
  assert.equal(calls.length, 0);
}

// /chat from a GitHub run (voice note): reply sent, action returned to the run, nothing dispatched
{
  const e = env(); calls = [];
  await e.TG.put("brief", JSON.stringify({ actions: [{ cmd: "/status", does: "status" }] }));
  geminiReply = { reply: "Here it comes.", action: { cmd: "/status", arg: "" } };
  const r = await W.fetch(new Request("https://w.dev/chat", { method: "POST", headers: { authorization: "Bearer s3cret" }, body: JSON.stringify({ text: "status please" }) }), e, ctx());
  assert.deepEqual((await r.json()).action, { cmd: "/status", arg: "" });
  assert.equal(dispatched().length, 0);
  assert.deepEqual(sent(), ["Here it comes."]);
}

// Gemini 400 on the extra settings: asked again plainly, and that answer is used
{
  const e = env(); calls = [];
  const real = globalThis.fetch;
  let n = 0;
  globalThis.fetch = async (url, init) => {
    if (String(url).includes("generativelanguage")) {
      n += 1;
      const cfg = JSON.parse(init.body).generationConfig;
      if (cfg.thinkingConfig) return new Response("bad", { status: 400 });
      return new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: '{"reply":"Second try."}' }] } }] }));
    }
    return real(url, init);
  };
  const c = ctx();
  await W.fetch(tgReq({ update_id: 20, message: { chat: { id: 42 }, text: "hi" } }), e, c);
  await c.done();
  globalThis.fetch = real;
  assert.equal(n, 2); assert.deepEqual(sent(), ["Second try."]);
}

// OpenAI-style backup brain for GitHub runs
{
  const e = { ...env(), AI: { run: async (m, x) => ({ response: `answer to ${x.messages.at(-1).content}` }) } };
  const r = await W.fetch(new Request("https://w.dev/v1/chat/completions", { method: "POST", headers: { authorization: "Bearer s3cret" },
    body: JSON.stringify({ messages: [{ role: "user", content: "hi" }], max_tokens: 50 }) }), e, ctx());
  assert.equal((await r.json()).choices[0].message.content, "answer to hi");
  assert.equal(r.headers.get("x-routed-via"), "workers-ai");
  const no = await W.fetch(new Request("https://w.dev/v1/chat/completions", { method: "POST", body: "{}" }), e, ctx());
  assert.equal(no.status, 403);
}

console.log("worker tests passed");

// Studio / Sales bots (21 Dec): own webhook path, own update queue, answers through their own token
{
  const e = { ...env(), BOT_TOKEN_SALES: "999:sales" };
  calls = [];
  const c = ctx();
  const req = (u) => new Request("https://w.dev/tg/sales", { method: "POST", headers: { "X-Telegram-Bot-Api-Secret-Token": "s3cret" }, body: JSON.stringify(u) });
  await W.fetch(req({ update_id: 7, callback_query: { id: "cq", from: { id: 42 }, data: "lead:sent:1" } }), e, c);
  await c.done();
  assert.ok(calls.some((x) => x.url.includes("/bot999:sales/answerCallbackQuery")));
  assert.ok(e.TG.m.has("b:sales:00000000000007") && ![...e.TG.m.keys()].some((k) => k.startsWith("u:")));
  const bearer = { authorization: "Bearer s3cret" };
  const main = await (await W.fetch(new Request("https://w.dev/updates?after=0", { headers: bearer }), e, ctx())).json();
  const sales = await (await W.fetch(new Request("https://w.dev/updates?after=7&bot=sales", { headers: bearer }), e, ctx())).json();
  assert.equal(main.updates.length, 0);
  assert.equal(sales.updates[0].update_id, 7);
  // no Sales token: the update is ignored, nothing breaks
  const e2 = env();
  assert.equal((await W.fetch(req({ update_id: 8, message: { chat: { id: 42 }, text: "hi" } }), e2, ctx())).status, 200);
  assert.equal(e2.TG.m.size, 0);
}
console.log("bots ok");
assert.equal(mod.leadReply("Ravi Kumar replied on LinkedIn: send me your rates").arg, "reply:Ravi Kumar replied on LinkedIn: send me your rates");
assert.equal(mod.leadReply("post something on LinkedIn today"), null);
console.log("linkedin replies ok");
{
  const paste = "Meera Rao\n10:32 AM\nThanks for connecting!\nSanjay Stephen\n10:40 AM\nHappy to help";
  assert.ok(mod.liChat(paste).arg.startsWith("reply:Meera Rao\n10:32 AM"));
  assert.ok(mod.liChat("I sent you 1 image.\n[What his picture shows: a LinkedIn chat where Ravi asked for pricing]"));
  assert.equal(mod.liChat("write a LinkedIn post about our new app"), null);
  assert.equal(mod.liChat("/lead list"), null);
}
console.log("linkedin chats ok");
assert.ok(mod.liPaste("Amit T (He/Him)\n1st degree connection\nBuilding a fund\nSanjay Stephen sent the following message at 6:30 PM"));
assert.equal(mod.liPaste("- Address Bharat directly.\n- Reference his LinkedIn post\n- Offer end-to-end ownership"), false);
console.log("paste vs points ok");

// 29 Dec: WhatsApp chats and chat screenshots go to the answer writer, never to an ask's points
{
  const wa = "[6:41 pm, 24/12/2026] +91 90000 81234: How much you charge for this";
  const pic = "(no words, just the picture)\n[What his picture shows: A WhatsApp chat screenshot. +91 90000 81234 sent (6:41 PM): How much]";
  assert(mod.liPaste(wa) && mod.liPaste(pic) && mod.liChat(wa).cmd === "/lead", "whatsapp chat is a chat");
  assert(!mod.liPaste("1. site is slow\n2. no booking\n3. call at 5:30 pm"), "his notes are not a chat");
  console.log("whatsapp chats ok");
}

// demo sites: only known ids count, no spam writes, the counts come back with /brief
{
  const e = env();
  const hit = (d, method = "POST") => W.fetch(new Request(`https://w.dev/seen?d=${d}`, { method }), e, ctx());
  const brief = (demos) => W.fetch(new Request("https://w.dev/brief", { method: "POST", headers: { authorization: "Bearer s3cret" }, body: JSON.stringify({ demos }) }), e, ctx()).then((r) => r.json());
  assert.deepEqual((await brief(["ab12cd34"])).seen, {});
  for (const bad of ["ffffffff", "../../x", "AB12CD34", ""]) assert.equal((await hit(bad)).status, 204);
  assert.equal((await hit("ab12cd34", "OPTIONS")).headers.get("access-control-allow-origin"), "*");
  await hit("ab12cd34", "GET");
  assert.deepEqual((await brief(["ab12cd34"])).seen, {});
  await hit("ab12cd34");
  await hit("ab12cd34");
  const { seen } = await brief(["ab12cd34"]);
  assert.equal(seen.ab12cd34.n, 1);
  assert.ok(Date.now() - seen.ab12cd34.last < 5000 && Object.keys(seen).length === 1);
  const real = Date.now;
  for (let i = 1; i < 9; i++) { Date.now = () => real() + i * 200000; await hit("ab12cd34"); }
  Date.now = real;
  assert.ok((await brief(["ab12cd34"])).seen.ab12cd34.n <= 8);
}
