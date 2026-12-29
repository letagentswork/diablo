# Diablo — handoff for Claude Code

Diablo is the owner's AI-agent company system for **Let Agents Work** (@letagentswork on Instagram,
@LetAgentsWork on YouTube) and **Offdefault** (offdefault.in, AI agents/app development). It makes and posts
faceless reels, runs a team of business agents, and talks to the owner on Telegram. Budget: **$0**.

Repo: `letagentswork/diablo` (**PUBLIC** since 1 Dec 2026, for unlimited free Actions minutes; history restarted
that day). Everything runs on **GitHub Actions**, not on the owner's PC. Because it is public: never commit
personal data, never print secrets or owner/lead data in logs (`DIABLO_PUBLIC_LOGS=1` keeps CLI output to an
outline; full output in kv `last_out:<cmd>`), workflow inputs carry no private text (tap gets only update_id).
The owner is non-technical and busy: do as much as possible yourself, keep their input minimal, explain in
simple English, and never make them paste secrets in chat.

## House rules (do not break)
- **Secrets** only go in GitHub → Settings → Secrets. Never in code, chat, Telegram, logs or commits.
- **$0**: free tiers only. Ask before anything that costs money.
- **The owner taps first** for anything public, anything involving money, and any first contact with a person:
  `ledger.queue_approval(...)` + `@ledger.register_action`. Agents never move money.
- Diablo only obeys `TELEGRAM_CHAT_ID` (the owner).
- Ask before installing newly found skills/tools.
- Use Firecrawl for external research when available.
- Copyright: original designs only (the robots are original "Orbit" designs; no anime-character likeness).
- Run `python -m pytest -q` before every push (350+ tests, all must pass; locally test_sfx_kit and
  test_stuck_agent_is_stopped fail on Windows only).

## How it runs
| Workflow | When | What |
|---|---|---|
| `daily.yml` | 06:00 IST | research → script → render reels → Telegram approval |
| `hourly.yml` | every 30 min | handle taps/commands, post at peak time, team agents tick, engineer audit (daily) |
| `tap.yml` | on demand | started by the Cloudflare Worker the moment the owner taps a Telegram button |
| `manual.yml` | by hand | `job` input: team, health, relay-setup, approve-later, site-files, … |
| `longform.yml` | nightly | Veyron's long YouTube video |
| `security.yml` | Sunday | Strix security check of this code (report on Telegram) |

Each workflow has its own concurrency group (GitHub cancels an older *waiting* run in a group, which used to
drop the 2-hourly check or the daily reels when a tap came in); `manual.yml` has none. Runs may save at the same
time: the memory merges row by row, so keep state one row per item (e.g. engineer jobs `eng_job:<id>`), not one
big JSON row. The 30-minute check leaves messages younger than 3 min to the tap run.

State lives in **`data/diablo.db`** (SQLite) but only **`data/diablo.db.enc`** is committed (`diablo/vault.py`,
Fernet, key = secret `DIABLO_DB_KEY`; owner's backup copy at `~/.diablo/db.key`). Workflows run
`python -m diablo.vault open` first and `seal` in "Save Diablo's memory". Merge driver `diablovault` decrypts and
merges row by row (`diablo/dbmerge.py`). Locally: `python -m diablo.vault open` to read the memory; tests write
to the plain file, which is git-ignored. Don't hand-edit; `git pull --rebase` before pushing.

LLM: Gemini free tier (`diablo/llm.py`); key sent as header `x-goog-api-key` (never in URLs: errors print URLs).
`_gemini(chain=)` hands busy/missing/limited models to the next. Reels get Gemini Flash first; the team uses the
**free brain pool** (`models.pool`: Workers AI via the relay or FreeLLMAPI, then Gemma 4 on the Gemini key).
Check every brain live with manual job `pa-test` (`llm.probe()`, kv `brain_status`). Retired on 1 Dec: gemma-3,
gemini-2.5-*; GitHub Models didn't answer.

## The team (`diablo/team.py`)
Agents are modules with `NAME, ROLE, tick(), morning(), sheet_tab(s)(), health(), command(), on_message()`.
They talk through `diablo/bus.py` (messages + goals). Diablo can hire more (`agents/factory.py`, owner approves).
- **Diablo** (orchestrator, CEO/butler) · **Senna** CFO · **Monza** treasurer (weekly budget, subscriptions)
- **Testarossa** Offdefault leads + scenario reels for 50 industries (`testarossa.industries`) · Calendly link set
- **Ultima** digital products (Gumroad only) · **Carrera** collabs, sponsors, affiliates (`money/affdesk.py`:
  one affiliate form a day on Telegram, inbox watch for approvals/links/payouts)
- **Chiron** cross-posting · **Miura** newsletter (Kit), Telegram/Discord community, SEO blog, news radar
- **Zonda** monetisation · **Huayra** SEO/AEO/GEO · **Veyron** long-form video
- **Enzo** skills scout · **Valkyrie** doctor/monitor (`/health`)

Shared tools every agent can use: `diablo/reach.py` (Agent Reach, no-login channels), `diablo/security.py`
(Strix), the backup brain via `llm.ask`.

## Telegram
`diablo/telegram.py` + `diablo/fmt.py` (phone-friendly HTML). Instant taps: Cloudflare Worker `diablo-tg`
(`diablo/relay.py`) at `https://diablo-tg.letagentswork.workers.dev` (also in `config/settings.yaml` →
`telegram.relay_url`). While the webhook is on, Telegram refuses `getUpdates`; updates come from the Worker.

## Diablo as the owner's Telegram PA (built 1 Dec 2026)
- **Chat runs in the Cloudflare Worker** (`diablo/worker/worker.js`, deployed by manual job `relay-setup`):
  plain messages get an instant in-persona reply (Gemini Flash-Lite, Workers AI backup), using the brief that
  every `python -m diablo ...` run pushes at the end (`relay.push_brief()` -> `pa.brief()` / `pa.office()`).
  Asked-for work -> one allowed command from `pa.ACTIONS`, handed to `tap.yml` with the owner's update_id.
  Commands, buttons, voice notes, videos and reel links still go to `tap.yml`. Persona/companies: `settings.yaml`
  `pa:` and `tempest:`. Owner preferences the brain was told to remember live in Worker KV `notes`.
- **Tempest HQ**: `<worker>/hq` (Telegram menu button; owner-only via Mini App sign-in or private `?k=` link,
  `/hq` in chat sends it). Page: `diablo/worker/hq.html`. 3D world uploaded to `/hq/world` (static, not live).
- **Heartbeat**: Worker cron every 30 min; no run reported for 40 min -> quietly dispatches `hourly.yml` (kv `hb_kick`);
  2 h of silence -> also tells the owner. Changes to worker.js go live only after the manual `relay-setup` job.
- **Self-healing (2 Dec)**: daily catch-up (`python -m diablo.catchup check` in hourly.yml starts daily.yml once,
  07:00-21:00 IST, if kv `daily_done:<IST date>` is missing and no daily run today; `catchup guard` in daily.yml stops a
  second set of reels); a reel that fails to post 3 times -> `post_failed`, the queue moves on (kv `post_tries:<id>`);
  a failed slot gets one retry from hourly (`retry_slots`, kv `slot_tries:<id>`); Gemini daily voice quota spent ->
  kv `tts_spent:<UTC date>`, Kokoro for the rest of the day; music errors never fail a reel; `media.prune` (Sundays)
  deletes assets of reels posted 30+ days ago; paused -> one Telegram reminder a day. ffmpeg is a cached static build
  in every workflow (apt only as a fallback); memory saves abort a stuck rebase and merge row by row on retry.
- **Owner's standing instructions**: what he tells the chat brain to remember (Worker KV `notes`) comes back with
  every `push_brief` into kv `owner_notes`; `pa.notes_text()` is in `pa._facts()`, so the strategist, standing work
  and reel lab follow it. The brain must never promise work without the action that does it.
- **Reel lab is for LEARNING, not re-making reels** (owner's rule, 1 Dec): plan = the skill/agent/plugin/tool/workflow
  behind the reel, which company + agent, do we have it (`pa.capabilities()`), impact, how at $0; his answers ->
  `/reelbuild` -> engineer jobs (a reel only if he explicitly asks).
- **Reel lab** (`diablo/reel_lab.py`): shared reel -> yt-dlp/Telegram file -> Gemini watches it -> ideas +
  questions; owner's answers -> `/reelbuild` -> queued + `make-next` started at once (`ceo.start_make_now`).
  Never fails on a busy Gemini: `reel_lab.VIDEO_MODELS` chain (5xx/404/429 hand over, `llm._gemini(chain=)`);
  if all are down, a first take from the reel's speech (Whisper) + caption via the backup brain, and kv
  `reel_lab_retry` gets a silent second look in the next 2-hourly run. Manual job `reel-lab` (topic = link).
- **Owner's title**: set in chat ("call me X") -> Worker KV `owner_title` (brain JSON `title`), synced back by
  `push_brief` to kv `owner_title`; `pa.title()` everywhere. Default `pa.owner_title` (Sanjay-san).
- **Strategist** (`diablo/strategist.py`): daily growth moves (after 10:00 IST, max 3 pending) with Approve/Skip;
  kinds reel / agent / owner / build. "build" items + agent code bugs go to the **Claude Code backlog**:
  `python -m diablo backlog` (manual job `backlog`). When the owner says "check Diablo's backlog", read it.
- **Watchdog** (`team.watchdog`): per-agent vitals in kv `agent_vitals`; 1-2 fails at risk, 3+ about to die;
  alerts per level, recovery announced, code bugs -> backlog.
- **Backup brain**: FreeLLMAPI when `FREELLMAPI_KEYS` exists, else the Worker's `/v1/chat/completions`
  (Workers AI). Debug the brains: manual job `pa-test` (shows `/debug`: which brain answered, errors).
- Worker tests: `node tests/worker_test.mjs` (also run by pytest).

## Diablo improves himself (built 1 Dec 2026)
- **Standing work** (`diablo/standing.py`): an agent whose own schedule gave it nothing today gets one useful
  draft job (`team.standing_work` or `DEFAULT_WORK`), on the free pool. Drafts in kv `standing_work`, fed to
  proposals; nothing public/money without a tap.
- **Engineer** (`diablo/engineer.py` + `.github/workflows/fix.yml`): jobs from `/fix <what>` in chat, approved
  "build" proposals, watchdog code bugs, reel-lab non-reel builds, and a daily rule-based `audit()` (failing/slow
  agents, dead brains, failed runs). fix.yml runs Claude Code if secret `CLAUDE_CODE_OAUTH_TOKEN` exists (owner's
  subscription, `claude setup-token`), else Gemini CLI; full tests must pass; `risk()` decides: safe -> auto-merge,
  risky (money, posting, Telegram/relay/worker, workflows, requirements, settings, >250 lines) -> Telegram
  Ship/Drop. Fails twice -> owner told, it's for Claude Code (`engineer.backlog()`). The Actions token can't edit
  workflow files, so those still need Claude Code. Manual jobs: `fix` (topic), `engineer-audit`.
- The chat brain sends work that needs code to `/fix`, and only sends the owner to Claude Code for his own
  manual steps (accounts, keys, payments) or after the engineer failed twice.

## Fixed late on 1 Dec 2026 (messages handled twice, repeats)
- A queued workflow run checks out the commit from when it was *queued*: every workflow now
  `git pull --ff-only` before opening the memory, and `dbmerge` keeps the highest `telegram_offset`.
  (Before this, the owner's "Build all three" was handled by two tap runs → duplicate jobs and replies.)
- `tests/conftest.py` strips live keys: the engineer's CI test run had dispatched a real fix run.
- Sent messages are kept in kv `tg_out:<ts>` (last 150, encrypted); `telegram.send` skips an automatic
  word-for-word repeat (numbers aside) within 6 h (tap replies and messages with buttons always go).
  `telegram.vary(key, options)` rotates stock lines; `fmt.gist()` folds long detail on the phone.
- The Worker returns its chat log in `/brief` → kv `owner_chat` (read it to see what the owner said).
- Reel lab keeps every open reel (kv `reel_lab:<ts>`); `/reelbuild` picks the one he means, never re-queues.
  Engineer `same_work()` dedupes rephrased jobs; `tidy()` cancels duplicates and retired-brain jobs.
- `/voices` (manual job `voices`): Kokoro samples with a Use-this-voice button → kv `reel_voice`.
- Owner's Claude token for the engineer: `scripts/claude-token.ps1` (setup-token → gh secret, hidden).

## Tempest companies: AI CEO per company (Phase 1, built 2 Dec 2026)
The owner approved the "Tempest AI Company Operating System" doc (https://claude.ai/artifact/9hXJVjYzeUqJQHGgWfmrzY):
CEO agent per company -> officers (COO, CMO, CCO, CRO, CFO, CTO, ...) -> specialists; Diablo = group chairman +
shared services. Phases: 1 core (done) · 2 officers (StayEdge + Social House first) · 3 specialists + company
repos via engineer PRs (needs COMPANY_GH_TOKEN from the StayEdge-06 account) · 4 scale.
- `diablo/companies.py`: registry = settings `tempest.companies` (public: id, name, CEO, short goal) merged with
  the private record kv `company:<id>` (kb = knowledge, website, repos, projects, CEO log). Company facts from
  the owner's ChatGPT export were loaded into kb (business facts only). Never put private details in settings.
- `tick()` from the 30-min check: one CEO per run, each once a day after 09:00 IST, order stay, socialhouse,
  snout, offdefault, sol. One Telegram message per company (status, today's priorities, up to 2 moves with
  ✅/❌ n buttons = ledger approvals under strategist.ACTION). Move kinds: draft (CEO writes it on approve),
  agent (shared team), owner (steps), code (only when COMPANY_GH_TOKEN exists: PR on the company repo, always
  the owner's Ship tap).
- Telegram: `/company [name|add …]`, `/ceo <company>: <question>` (CEO answers, may add a project or remember a
  fact), `/project <company>: <work>` / `/project <company> done <n>`. Chat brain knows these actions.
- **Officers (Phase 2, built 2 Dec)**: `diablo/officers.py` CATALOG (16 roles: charter, judged on, specialists,
  daily/weekly cadence) + STARTING_TEAMS; StayEdge and Social House live, SnoutSync/Offdefault/SOL seeded but
  off (`/officer <company> on <role>`). One kv row per officer `officer:<co>:<role>` (status, inbox, week target);
  work products `co_work:<co>:<ts>`; today's proposals `co_props:<co>:<day>`. `companies.tick()` does 3 units per
  30-min run: officers first (from 06:00 IST), then the CEO (after all are done, or from 12:00) reads their
  reports, picks up to 3 proposals + 1 own move for the owner's taps, assigns next tasks into inboxes; Monday
  week_plan sets each officer's weekly target, Friday adds a review. `/officer <company> [role: task | on|off role]`.
- **Phase 3 (built 2 Dec)**: `diablo/webtools.py` free research (Agent Reach, then Bing/DuckDuckGo HTML; read via
  Agent Reach, r.jina.ai or the raw page). Officers `delegate` to their specialists (max 2 each, 4 per company a
  day): kv `spec_job:<co>:<ts>`; specialists run searches, write cited results into `co_work` (with sources),
  and notify the officer's inbox; they run after officers and before the CEO. `diablo/board.py`: on the 1st,
  each company's monthly board report (Chrome PDF via guide_pdf._print, text fallback); manual job
  `board-report`. Company repos: engineer jobs with `repo` run fix.yml in that repo (clone/push with
  COMPANY_GH_TOKEN as an http header, never stored), the repo's own tests, always a PR + Ship/Drop tap; CEO
  "code" moves only appear once the secret exists. Owner creates the token with `scripts/company-token.ps1`.
- Manual job `ceo-run` (topic = company) runs that company's officers, specialists and CEO now.
- **Tempest HQ is live (2 Dec)**: `/hq/world?k=<key>` (the HQ page's button) loads the Worker's `/hq/data` (no more
  demo). Every company island is an office: CEO + officers (`officers.office_agents()` in `pa.office()`; keys
  `<ceo>` and `<company>-<role>`, officers' inbox requests walk as messages). World source: `hq-world/source`
  (`variants/tempest.js` islands/desks/looks `role:<role>`, `src/07-diablo.js` adapter); build with
  `cd hq-world/source && node build.js tempest`, copy `hq-world/tempest/index.html` to `hq-world/built/`,
  then manual job `relay-setup` uploads it. HQ page: "Company teams" + "Work done today" (`pa.work_today()`).
- **Tempest is a city on the ground (2 Dec)**: `LAYOUT.ground` in `variants/tempest.js` (campus discs instead of
  floating rocks, no clouds, roads instead of bridges, pale sky, no tilt blur) and `tempestCity()` (city blocks with
  lit windows, white trees, red cars, landmarks with icon pins). Landmarks are Blender models:
  `hq-world/blender/city_models.py` (run headless: `blender -b -P city_models.py -- hq-world/blender/out`), then
  `python hq-world/blender/embed.py` writes `source/src/02c-models.js` (base64 GLBs, GLTFLoader, animations via
  AnimationMixer in tempestFrame). Blender 5.3 is installed on the owner's PC (winget).
- **Shared knowledge (2 Dec, owner's installs)**: `.claude/skills/` now also holds founder-* (founder-skill), li-*
  (linkedin-agent-skill), sp-* (obra/superpowers, for the engineer), trader-* (day-trader-skill), taste-skill,
  ui-ux-pro-max, design-motion-principles, design-md-library (awesome-claude-design), hf-* (hyperframes); each keeps
  its LICENSE. `diablo/knowledge.py`: ROLE_SKILLS puts each officer's playbooks into its prompt; `/skills`.
  Tools: `diablo/maps.py` (gosom/google-maps-scraper Docker image, small polite runs), `diablo/emailcheck.py`
  (reacherhq Docker when port 25 works, else syntax + MX + throwaway), yt-dlp, claude-video, hyperframes (npx),
  OpenMontage (AGPL: only ever cloned at run time, never vendored). Enzo's queries cover similar skills/tools.
- **Courthouse** (`diablo/courthouse.py`): `/brief <idea>` -> idea file, competitor scout (web research), board of
  three lenses (founder-board/lenses.md), CFO, 12-buyer panel -> rule-based verdict (2+ backers, avg >= 6.5,
  panel >= 30%, margin > 0). GO opens the company (CEO + cro/cmo/cco/cfo/customer, first project: 10 customers);
  else kv `idea:<n>` vault; `/ideas`, `/ideas <n> rejudge`. 3D world: "Founder's Court".
- **Offdefault AI website agency** (`diablo/website_agency.py`): Mondays (or `/agency run`): Maps prospecting
  (no-website businesses) -> kv `agency_lead:*` -> 2 demo homepages (website skills) sent to the owner with a pitch
  he sends himself -> a reel idea for Let Agents Work for his tap. Offdefault's team is switched on for it.
- **AI Trading Lab**: company record `trading`, `paused` (no daily CEO run) until the owner sends the brief.
  Research/paper only: agents never trade, move money or give personal investment advice.
- **Paper trading lab (built 4 Dec, owner picked NSE)**: `diablo/paperlab.py`. Nifty 50, daily Yahoo chart API (no
  yfinance), written rules only (200-day trend + 20-day breakout, next-day-open fill, 3/6 ATR stop/target, 40 days
  max, 1% risk, 5 positions, Indian delivery charges + slippage as constants). `ceo.hourly` -> `paperlab.tick()`
  replays every closed bar since kv `paper:state.last_day` (today only after 16:00 IST), Telegram note on buys/sells,
  Saturday scorecard with the "before any real money" gate. `/paper`, `/paper backtest` (manual job `paper`, topic
  backtest). Backtest Oct 2021-Dec 2026: every rule tried lost to Nifty buy-and-hold (chosen rule: earlier years
  +5% vs Nifty +30%, later -0% vs +9%). Don't tune rules on the whole history (data snooping): pick on the earlier
  60%, judge on the later 40%. Never real orders; real trades only ever placed by the owner.
  Learning (4 Dec, owner: "let Diablo handle it, learn from mistakes"): the rule lives in kv `paper:state.rule`
  (+ `rule_id`, `rule_start`); each position keeps its own `hold`/`rule`, each trade a `tag` (mistake log on the
  scorecard, report only). `research()` (manual job `paper` topic research, dispatched by `tick` in the first week of
  each quarter, `/paper research`): fixed 32-rule `CANDIDATES`, choose on earlier years only, grade the one winner on
  later years (must beat Nifty by `MARGIN`, 30+ trades, drop <= 15%); pass -> switch the paper rule (max once a
  quarter, kv `paper:rule_switched`; gate's 63 days restart). First run (4 Dec): best earlier rule failed later years.
  Vembit AI (owner's tool, vembit.com/mcp, key `vbk_...`): leveraged crypto/forex/CFD app with real-money AI desk, no
  NSE; not connected (agents never trade real money).
- **WhatsApp ($0, 2 Dec)**: no unofficial gateway (OpenWA = reverse-engineered WhatsApp Web, ban risk, and agents
  must not make first contact). Instead `telegram.wa_link()` + url buttons: "Send on WhatsApp" opens the owner's
  own WhatsApp with the message ready (agency pitches, client-room leads). Official API/ChatDesq charge per
  business-started message (~Rs 1.22 marketing); fine for inbound bots and client projects.
- **graphify + ponytail (2 Dec)**: graphify CLI installed on the owner's PC (`pipx install graphifyy`; no hooks
  installed); `.graphifyignore` keeps the graph to Diablo's own code (graphify-out/ is git-ignored, ~17 MB);
  fix.yml builds it before the coder (AST only) and lets it run `graphify query/explain/path`. Ponytail's skills
  (MIT, markdown only, no hooks) in `.claude/skills/ponytail*` and the owner's `~/.claude/skills`.
  Headroom (token compressor) is NOT installed: Diablo's limit is requests per day, not tokens.
- **claude-video (watch)**: `diablo/vendor/watch` (MIT, unchanged) + `diablo/watch.py`: key frames + Whisper ->
  Gemini looks at the frames; the reel lab uses it when every video model is busy; manual job `watch` (topic=link).
- **Reel + instruction**: a shared reel whose text asks for something (`reel_lab.is_instruction`) is built at once
  (engineer jobs), no questions; a bare link still gets the learn-and-ask plan.
- Engineer job statuses: queued, working, review, merged, failed, cancelled, **parked** (waiting on the owner).
- **Saving the owner's Claude subscription (2 Dec)**: fix.yml's first try is always free: Claude Code pointed at
  FreeLLMAPI (started in the runner when secret `FREELLMAPI_KEYS` exists; `/v1/messages` speaks Anthropic's
  format) else Gemini CLI. Only a retry uses `CLAUDE_CODE_OAUTH_TOKEN`, at most `engineer.claude_runs_per_day`
  (3) a day (`engineer.coder_for`, kv `claude_runs:<day>`). The owner also runs FreeLLMAPI locally (Docker,
  `D:\Claude code\Projectsreellmapi`, dashboard http://localhost:3001; folder holds its .env key, never
  commit it). Docker Desktop on this PC can crash on stale socket files: move `%LOCALAPPDATA%\Docker
un` and
  `%LOCALAPPDATA%\docker-secrets-engine` aside, `wsl --shutdown`, start Docker once. CEO names: Veldora (SOL), Guy Crimson (Social House),
  Luminous (Offdefault), Milim (SnoutSync), Shuna (StayEdge), Benimaru (Let Agents Work); new companies take
  the next free name from `companies.RESERVE`.

## Reel look + sound upgrade (2 Dec 2026, from the owner's reference reels)
- **Voices**: `production/tts_gemini.py` (Gemini speech, free key; models listed by the key, 429 retry). Voice ids
  `gemini:<Name>` in `/voices` (`/voices gemini` = only those). The script writer adds `delivery` (how to say each
  line); one voice per reel (Gemini fails on any scene -> whole reel in Kokoro).
- **Styles**: `motion.STYLES` (explainer = `Reel.tsx`, pipeline = `Pipeline.tsx`: agent nodes on a dark canvas, camera
  glides node to node, the scene visual as a UI card above, green finished wires, coral title + caption pills).
  Picked by kv `reel_style` (owner's "Use this style" tap, `style_test.pick`) else settings `production.reel_style`.
  Manual job `style-test` (topic = reel id) sends a PREVIEW, never the posting approval. Every render gets an ffmpeg
  loudnorm pass (-14 LUFS, like the references).
- **Music (owner's rule: YouTube/Instagram-allowed music only)**: `production/music.py`. YouTube Audio Library tracks
  ("Attribution not required") are encrypted with the memory key onto the media release (never in git); list in kv
  `music_tracks`; add with `python -m diablo.production.music add <folder>` on the owner's PC (needs GITHUB_TOKEN from
  `gh auth token` + GITHUB_REPOSITORY). `produce_motion` mixes a YouTube copy (`production_json.yt_video`, music ducks
  under the voice) that `_post_youtube` prefers; Instagram gets voice + SFX only (its API can't add library music).
  Reference reels are studied in the scratchpad only, never committed (public repo).
- **Voices rotate** reel by reel (owner, 2 Dec): Charon, Orus, Zephyr, Kore (`produce.pick_voice`, kv `reel_voices`
  overrides, kv `voice_turn`); re-renders and hook variants keep theirs.
- **Weekly series** (`diablo/series.py`, owner approved 2 Dec): Mon Agent Pipelines, Tue Company Map, Wed We Built This
  (never a real unsigned lead), Thu 10 Free Tools carousel (`carousel.plan_tools`: names/stars from GitHub search, never
  the model; anchored to Wednesday's reel only for posting time), Fri Free Repo Friday. The planner tags slots
  (`calendar.series`), the brief rides in the reel's plan angle, style = kv `style:<series>` else the owner's reel
  style, "Part N" is counted when posted (Instagram caption, same number in the YouTube title).
- **Veyron long videos also go to the Instagram feed** (`veyron.instagram` on; re-encoded under 290 MB; owner told
  on Telegram either way).
- **Info style** (`Info.tsx`, built 2 Dec for Free Repo Friday): words blur in at the top, accent words in blue
  selection boxes (every 2nd in italic serif), numbered part pill, one card (`repo` visual = repo card, `stat` = star
  ring, else the catalogue visual), canvas flips dark/light per story part, series name as eyebrow. Repo facts are
  never the model's: `series.pick_repo()` picks a real repo (kv `repo_done`, `repo_turn`) into the plan, and
  `motion.fill_repo` fills repo cards from it or the live GitHub API. Series style tests: manual job `style-test`
  with topic `repo` writes a throwaway sample reel (status `style_test`) and the tap (`style:info:repo`) sets only
  kv `style:repo`.
- **Series looks (built 2 Dec, owner approves each with a series-scoped style test)**: `series.prepare(sid)` fills the
  plan (repo -> real GitHub repo, `built` -> `showcase.pick()` made-up sample business, `company_map` ->
  `company_map.pick()` made-up business + focus department; None = make a normal reel, no series label);
  `series.render_extras` adds eyebrow, repo, `site_html` (Showcase) and `extra` (map/site data) at render time.
  Looks: `info` (Free Repo Friday), `showcase` = `Showcase.tsx` (our self-contained demo site HTML in an IFrame inside a
  drawn monitor, scrolls section by section, callout pills from `on_screen_text`; never a real business), `map` =
  `CompanyMap.tsx` (navy blueprint map of departments, camera dives into the focus department's agents, zooms out to a
  total stamp). `style_test.SERIES_LOOK` maps series -> look; buttons are `style:<look>:<sid>` / `style:keep:<sid>`
  (sets only kv `style:<sid>`); a style test never uses up a repo (`pick_repo(record=False)`).
- **Free Tools Thursday** carousel (`carousel.plan_tools`, `ToolsDeck` in `remotion/src/stills/ToolsSlide.tsx`):
  editorial cover + 8 tools (`TOOLS_N`, Instagram takes max 10 images) + CTA; each tool slide is our drawn repo card
  with real GitHub facts. ToolsDeck render fails -> classic CarouselDeck; plan_tools fails -> normal carousel.
- **Never lose a reel to a new look**: `motion.render` re-renders in the classic `Reel` look (Telegram note) if any
  other composition fails, except on a timeout (render limit 1200 s). `planner.tag_series` tags days planned before
  the series existed (no replan needed).
- Still to build as styles: AI-systems presenter + diagram (optional).
- **Glow look (19 Dec 2026, from the owner's reference reels)**: `motion.STYLES["glow"]` = `remotion/src/Glow.tsx`.
  Black space (stars, perspective floor), the catalogue visuals in `applyTheme("glow")` (white cards, one orange
  accent, soft glow instead of hard mint shadows), hook title big for the first part of scene 1, then each scene's
  `on_screen_text` as a fitted headline (`fitLines`: shrinks and wraps, never cuts), counting mono counter + section,
  captions with the spoken word in a white box, chapter bar (numbered flags per section, next chapter as a teaser
  under the bar), Orbit + handle. Labels are now cut only at a word (`motion._whole_words`, 30 chars): the old
  `[:26]` made "Stop payin"-style QC flags; Pipeline nodes wrap labels instead of "...". Preview: manual job
  `style-test` topic `<reel id> glow` (any word in `motion.STYLES` picks the look); every style test now runs
  Huracan's picture check and puts "🔍 QC" on the preview. Fallback to `Reel` as for every look.
- **Countach, sound (19 Dec 2026, owner: "add music and beat sync them, a new agent for VFX sounds and bg music")**:
  `diablo/agents/countach.py` on the team. Music library intake = the owner sends YouTube Audio Library mp3s
  ("Attribution not required") in the Telegram chat (`countach.is_music` before voice notes; `music.add_bytes`
  encrypts onto the media release, max 20 MB). `music.plan_for` picks the bed BEFORE the render: numpy beat map
  (low-band spectral flux + tempo comb, cached kv `beatmap:<file>`, ~15 ms on click tracks), `align` starts the
  track on a downbeat with the most scene cuts on a beat/half-beat; `script["music_beats"]` -> props -> Glow
  breathes on each beat and lands whoosh/hit on the nearest beat or half-beat (<=160 ms; the cut stays on the voice).
  `with_bed(bed=)` seeks to that offset. Same path in `produce_motion` and `style_test` (preview = what posts).
  New code-drawn SFX: riser (into a new section), hit (each cut), tick (terminal typing), ding (CTA).
  Music stays YouTube-only: Google's Audio Library help says nothing about use off YouTube. Empty library ->
  one Telegram ask every 3 days; style-test topic word `beat` = a code-made test loop, PREVIEW ONLY.
- **Instagram collaborators**: settings `brand.collaborators` (max 3 usernames, default []) go on regular reel
  containers (never trial reels); the invited account accepts in its app. A refused invite re-makes the
  container without it; call limits/spam block are not retried.

## Google logins (two, because Google won't mix YouTube with Drive/Gmail)
- `YT_REFRESH_TOKEN`: YouTube (working).
- `GOOGLE_REFRESH_TOKEN`: Drive + Gmail send/read (saved 1 Dec 2026). To redo it, from this folder:
  `python -m diablo.publish.youtube_auth --google` (the old `Diablo` folder's copy has no `--google`).
  `youtube.google_access_token()` falls back to the YouTube token if the secret is missing.

## GitHub CLI on the owner's PC
`gh` has two accounts: **letagentswork** (owns this repo, keep it active here) and StayEdge-06 (other work).
A 404 from `gh` on this repo means the wrong one is active: `gh auth switch`.

## Fixed on 5 Dec 2026 (owner: "he doesn't respond well")
- The chat brain confirmed standing changes that no code made ("client room 24/7", "paused SnoutSync", "rule
  recorded"). worker.js now: no "I have updated/configured" without a command that does it; else remember + /fix.
- Owner notes were saved but the client room never read them: first messages kept quoting bad reviews after 3
  requests. `client_room`: prompts carry `pa.notes_text()`, `FIRST_MESSAGE` is gain-first with WhatsApp *bold*,
  `clean_message()` drops any review/rating sentence. Runs DAILY for `DAILY` = stay, offdefault only (others only
  on /clients); businesses already sent are skipped (kv `client_room_sent:<co>`); the count says candidates.
- `/leads Offdefault` searched Maps for a town called Offdefault (got Seattle): `leadlist.start` refuses company
  names; `leadlist.wa()` = Indian mobiles only (telegram.wa_link); photo URLs aren't websites.
- Approved reels without a calendar slot posted one per DAY (#12, #21, #23 waited days): now one every 3 h
  (`UNSLOTTED_GAP_H`, kv `last_post_at`) from the post time until 23:00.
- Paper trade notes and the scorecard show profit in rupees (each sale, account total, holdings so far).

## LinkedIn AI Agent (built 7 Dec 2026, owner's confidential brief)
- Company `linkedin` (settings: public line only; CEO **Shion**, Chief LinkedIn Officer). The brief is encrypted with
  the memory key in `config/linkedin_brief.enc` (`# NN.` sections, `## ` sub-headings per identity); NEVER commit it
  as text (repo is public). The private record is `paused` so the generic CEO tick skips it: `linkedin.tick()` (in
  `ceo.hourly`) is Shion's work.
- `diablo/linkedin.py`: 6 identities (founder profile + OFFDEFAULT, Social House, StayEdge, SnoutSync, SOL pages),
  calibration volume ~16/week. Sunday 17:00 IST (or `/li plan`, manual job `linkedin` topic plan): week of drafts
  (kv `li:post:<MMDD><code>`), `check()` flags numbers not in the brief, stories, prices, guarantees, SnoutSync
  "available". Drafts for today (+ tomorrow after 18:00) go to Telegram with `li:ok`/`li:skip`; Approve all only
  for unflagged. Publish at the slot time: profile via `growth/platforms/linkedin.post` when `LINKEDIN_TOKEN` works,
  else and ALWAYS for pages (Community Management API needs LinkedIn's review) a ready-to-paste message + `li:done`.
  Text changed after approval -> back to draft (`approved_hash`). 401 -> owner told once (kv `li:token_bad`).
  Expiry reminders from `LINKEDIN_TOKEN_EXPIRES` (10 and 3 days). `/li pause|resume` stops everything.
- Prospects Mon/Wed/Fri 11:00 (manual job `linkedin` topic prospects): public web research only (webtools), never
  LinkedIn scraping/bots/cookies; a company + ROLE (no guessed names), signal + source, connection note, LinkedIn
  search button; owner sends it himself; follow-up reminders day 5 and 14, then closed. Deduped against
  `client_room_sent:*`. `/li for offdefault,stay,socialhouse` picks companies (default offdefault,stay).
- Owner's login: `python scripts/linkedin-auth.py` (localhost:8765 callback, scopes openid profile w_member_social,
  sets secrets LINKEDIN_TOKEN, LINKEDIN_PERSON_URN, LINKEDIN_TOKEN_EXPIRES via gh; app id/secret only in
  `~/.diablo/linkedin_app.json`). Tokens last 60 days, no refresh for normal apps.
- Setup guide for the owner: `data/linkedin-setup-guide.md` (git-ignored: confidential).

## Fixed on 8 Dec 2026 (owner: "check everything, make sure he doesn't stop")
- Reels: Instagram failed 11 of 20 with `ProcessingFailedError` (renders had 96 kHz audio from loudnorm, sRGB tags).
  `instagram.conform()` re-encodes to the Reels spec before every upload (H.264 High yuv420p bt709, 30 fps, AAC
  48 kHz, faststart; falls back to the original without ffmpeg); loudnorm/music now output 48 kHz. Carousels hit
  Instagram's anti-spam limit (Graph 403 code 4 / 2207051 "Action is blocked"): don't flood retries.
  `/repost new3|all|<id>` (button offered once, kv `repost_offer`) puts post_failed reels back in the queue.
- Taps: `telegram._call` retries connection drops, 429 and 5xx; `ceo.handle_action` contains a failure
  (`_handle_action` does the work) so the other taps polled in the same batch still run (one Telegram reset used to
  crash the run after poll() had marked them read).
- Test rows leaked into live memory (fix.yml opens the memory, runs pytest, seals): conftest `_scratch_memory` gives
  every test a scratch DB; `team.watchdog` drops vitals of agents not on the team ("a", "b", "slow").
- GitHub Models dropped from `models.pool` (dead since 1 Dec); `engineer.audit` ignores a pa-test `brain_status`
  older than 2 days (a stale one re-filed the same failing job daily, using Claude retries).
- DUPLICATE POSTS (owner's screenshot, 8 Dec): carousels #9 and #12 went up 3 times each. Instagram's media_publish
  answered 403 "Action is blocked" (code 4 / 2207051) but had published, so every retry posted another copy.
  `instagram.publish_container()` looks at the profile (`recent_post`: caption match since the attempt) before
  raising; carousels and reels check `recent_post` before every try; a block error sets kv `ig_blocked_until`
  (24 h, owner told once) and every Instagram post waits (`check_not_blocked`, not counted as a failed try). The
  Graph API can't delete posts: the owner removes duplicates by hand.
- Chat brain (worker.js): `brokenPromise()` - a reply that promises work ("coming up", "here's the first lead")
  with no action is re-asked once; "leads for <company> in <city>" -> `/leads <city>`.

## Fixed on 12 Dec 2026 (health check)
- Instagram was paused ~23 h a day since 9 Dec: each day's first carousel got a media_publish error while going live,
  and every block error paused 24 h. Now only the anti-spam block (subcode 2207051/2207042 or "Action is blocked")
  pauses 24 h; a plain call limit (code 4/17/32/613 alone) pauses 1 h, quietly. `err_brief()` logs code/subcode/message
  on the block and "post is live" lines: read them to see which it is.
- `carousel.post_due` posts ONE extra per run (10 Dec: 11 story frames in 3 min, then the block).
- Reels still fail at upload with rupload `ProcessingFailedError` even after `conform()`: reel 43 (96 kHz) posted, 46
  (48 kHz) didn't, so it is not the file format. Likely the account's posting restriction; unproven.
- Guides failed every run ("list index out of range"): a list dedented past its first item (reel 36's guide).

## Client-finding audit (12 Dec 2026)
- Funnel was blind: ~126 agency leads, a 194-lead Tirupati pool, ~34 client-room picks, 17 LinkedIn prospects, but no
  record of who the owner messaged, replies or wins (0 deals, 0 revenue). `prospects` = Carrera's sponsors, not clients.
- The chat brain could never run `/leads`: it wasn't in `pa.ACTIONS`, so `parseBrain` dropped it (7 and 10 Dec the
  owner asked for Tirupati leads and got nothing / an invented lead). Now `/lead` and `/leads` are allowed; worker.js
  `leadAsk()` turns any "leads" message without an action into `/leads <city>` (if "in <city>") or `/lead`;
  `PROMISE` also catches "fetching ... right now".
- **`diablo/outreach.py`** (owner's 5 Dec ask, never built till now): `/lead [city|stats]` serves ONE lead from the
  existing pools (kv `leadlist:<city>` + `agency_lead:*` status new; WhatsApp mobiles only; skips client-room picks)
  with a gain-first message in the WhatsApp link and buttons `lead:sent|nowa|skip:<id>`, then `lead:replied|won|lost`.
  One `leads` row per lead (agent `outreach`, stage new/contacted/replied/won/lost/no_wa/skipped); an untapped lead
  comes back first. `/leads <city>` with a pool serves at once (no scrape). `outreach.funnel()` is in Diablo's morning
  line, with a nudge after 3 days of nothing sent. Never log lead names/phones.
- Follow-ups (12 Dec): `outreach.tick()` in `ceo.hourly`, once a day after 10:00 IST: a lead still `contacted` gets a
  ready follow-up (WhatsApp link + `lead:fu|replied|won|lost`) on day 3 and day 7 (detail `sent_at`, `reminded`),
  max 5 a day; day 14 with no answer -> `no_reply`.
- `telegram.wa_link` rejects landlines written with an STD code ("+91 877 222 3333", "+91 80 ...").
- Website agency demos off (`website_agency.demos_per_run: 0`, owner: "no need of the demo"); its leads go to /lead.
- Brief push crashed from 11 Dec (a calendar slot with no topic), so the chat brain ran on a stale brief: fixed.

## Health check 12 Dec 2026 (afternoon)
- The 12 Dec block log proved it: `code=4 subcode=2207051 Action is blocked` on every carousel media_publish (the post
  still goes live), so it is Instagram's anti-spam restriction on the account. Reels: direct (rupload) uploads keep
  failing with `ProcessingFailedError`; `publish_reel` now falls back to `video_url` = a short-lived public copy
  (`media.public_put`, deleted after), like Threads.
- LinkedIn, owner 12 Dec: pages not connected -> company posts on HIS profile, intros first, then client acquisition,
  tag the page. `linkedin.pages_on_profile()` (kv `li:pages_on_profile`, default ON; `/li pages on|off`):
  `_plan_profile` writes one post a weekday (`profile_slots`: each company's intro once, then `clients` posts in
  turn; posts carry `on_profile`, `focus`), replaces unapproved old page drafts, goes out as ready-to-paste "on your
  profile, type @ to tag the page". `get_post("1")` = the n-th open draft ("draft one" used to fail).

## LinkedIn carousels + 100 invites a week (12 Dec 2026, owner)
- Every profile draft gets a PDF carousel (`linkedin.make_creative`: LLM deck from the post -> `carousel._render_deck`
  CarouselDeck, handle "Sanjay Stephen" -> Pillow multi-page PDF, media store; "Comment KEYWORD" appended if the
  post lacks it). Sent with the review card and again with the ready-to-paste message (Add a document). Renders run
  in the manual `linkedin` job (Remotion is there); a failed render just leaves the post as text.
- Invites: LinkedIn has NO API for connection requests or InMail and bots break its rules + the brief, so he sends
  them; Diablo paces his 100/week (`WEEKLY_INVITES`, 20 a weekday from 10:00 IST, one card at a time, kv
  `li:inv:<monday>`): client prospects first (`CLIENT_INVITES` 60; note + InMail draft; `li:sent|pskip`), then
  network invites (`GROWTH` role+place LinkedIn searches, `li:gsent|gskip:<turn>`, kv `li:growth_turn`, page
  rotates). `/li connect` = next card. Prospect research now runs every weekday, 5 per company, cities rotate, and
  QUEUES prospects instead of sending them at once.

## More free brains (12 Dec 2026)
- 12 Dec a reel failed: "No free brain answered" (Gemini busy AND FreeLLMAPI 502). `llm.DIRECT`: the providers in the
  owner's FREELLMAPI_KEYS (groq, cerebras, nvidia, openrouter, mistral, sambanova, ovh) are ALSO called directly
  (`direct:<provider>[:<model>]`; backup_brain exports masked `FREE_KEY_<PROVIDER>`), plus `relay` (Workers AI via our
  Worker). `models.pool` order: direct:groq, direct:cerebras, fallback (router), the other directs, relay, Gemma.
  Brains without a key are skipped; a failing one rests 10 min. Default models are in `DIRECT`; check with pa-test.

## Quality control + useful hires (12 Dec 2026, owner: "many editing errors")
- **Huracan** (`diablo/qc.py`) checks everything public before the owner sees it, redoes ONCE, and puts what is still
  wrong on the approval card ("🔍 QC still sees"). Real misses it targets: reel 61 promised 4 styles and showed 3,
  reel 60 "four tools" never named, reel 58 said one line twice. Words: rules (placeholders, encoding junk, "the
  the", near-duplicate lines, CTA keyword mismatch) + strict-editor LLM, redo = `fix_script`/`check_text`. Pictures:
  `review_images` (Gemini vision on ffmpeg frames at scene middles / carousel slides: cut-off, overlap, misspelt,
  broken words, blank), redo = corrected text + re-render (reels reuse the recorded voice; the redo renders beside
  the first and the first is kept if it fails). Wired into `script.write` (after the humanizer), `produce_motion`,
  `carousel.make` (+ caption), `linkedin.make_creative` (post text + deck). Brain down -> rule checks only, never
  blocks. Stats kv `qc_stats:<day>`, line in Diablo's morning message. Text QC asks the free pool first (`qc._ask`),
  only vision uses Gemini. The vision answer is a COMPLETE new text per field (`field`, `text`); code never trims
  words, slides go back through `carousel._slide`; reel frames are judged against on-screen text AND the spoken
  caption words. A LinkedIn rewrite re-runs the brief `check()`. Manual job `qc` (`qc.audit()`): checks reels
  already waiting to post (report) and fixes open LinkedIn drafts.
- Hiring (owner: "give him instruction on how to create useful agents"): in 12 days Diablo hired one agent (Murcielago,
  weekly transcript curator) and never a QC. `factory.HIRING_RULES` (gap with evidence, no overlap, a concrete
  deliverable every run, a numeric weekly goal, what it must not do) is in the spec prompt and Diablo's weekly plan.
  Diablo's own proposals that overlap an agent / fail the rules / have no number are dropped (the owner's /hire still
  goes up, with ⚠️). `factory.review_hires()` (weekly plan): 14+ days old and mostly rejected or <3 useful actions ->
  "Retire?" approval.

## Instagram blocked != everything blocked (12 Dec 2026, owner)
- "Even though instagram blocks reels, let the videos still upload in multiple socials": while `ig_blocked_until` is
  set (or a post attempt hits the block), `ceo._post_elsewhere` sends the due approved reel to YouTube (`_post_youtube`)
  and Chiron (`chiron._queue`: Facebook/Threads/Bluesky, owner's digest tap as usual) once (kv `elsewhere:<id>`), keeps
  it `approved` so Instagram posts it after the block, and sets `chiron:queued:<id>` so it is never cross-posted twice.
  Paced like unslotted reels (3 h, `last_post_at`) so the backlog doesn't flood YouTube. Manual job `reject` (reel ids)
  = tapping Reject (extras too).

## Client-room leads for every company + demo sites (12 Dec 2026, owner)
- Client room runs DAILY for stay, offdefault, socialhouse, snout (`client_room.DAILY`; SOL = holding company, only
  /clients). Its picks no longer arrive as one summary: `outreach.add_room_lead` (kv `room_lead:<co>:<ref>`) and
  `outreach.serve(<company id>)` = the same one-by-one card as /lead ("Lead · SnoutSync · Chennai", Sent/No
  WhatsApp/Skip, follow-ups). A room lead without a checked mobile shows its proof link and the message to copy.
- No prices in first messages (owner: "some messages are mentioning pricing"): FIRST_MESSAGE forbids them and
  `client_room.clean_message` drops any sentence matching `PRICE` (Rs/₹/$/per month/pricing/fee...).
- Offdefault leads with no website get a personal demo homepage when served (`outreach._make_demo`: website
  agency's designer -> guides Pages repo `demo/<name>-<random>.html`, noindex), its link in the WhatsApp message and a
  "See the demo" button; made once per lead (lead detail `demo`). No Pages token -> plain message.
  `website_agency.broken_tags` checks the HTML structure (12 Dec: a missing </div> collapsed a demo on phones):
  one rebuild with the faults named, still broken -> no demo (plain message).

## Owner's pictures (13 Dec 2026)
- Photos, albums and image files went from the Worker to tap.yml, but `telegram.poll` only read text, voice and reels:
  they were dropped without a word. Now `telegram._picture` + `seen_text`: "🖼 Got your picture, looking now...",
  Gemini vision (`watch.IMAGE_MODELS` chain) describes them (text copied exactly), and caption + description go to the
  PA brain as a `chat` action (an album = one action). Vision down -> the brain asks him to say it in words.

## Build requests + Trial Reels hook tests (13 Dec 2026)
- The engineer merged nothing after 2 Dec: free coders hit max turns or broke tests, and PRs got 403 because the repo
  setting "Allow GitHub Actions to create and approve pull requests" was off (turned on 13 Dec, owner's OK). Manual job
  `fix` with topic `cancel <id> <id> ...` cancels several jobs. Many reel-lab "builds" duplicate what exists: check
  `pa.capabilities()` and grep before building.
- Trial Reels ARE in the Instagram API (`trial_params.graduation_strategy` MANUAL | SS_PERFORMANCE) and Diablo had a
  full hook tester (`agents/hooktest.py`) that nothing ever started (the morning line claimed it was on).
  `hooktest.tick()` (ceo.hourly, Wednesdays 11:00 IST, kv `hooktest:week`, setting `hook_testing.auto`): a
  sends-per-reach note (shares / reach, last 14 days) + plan_variants on the most-viewed untested reel of 21 days ->
  approval `hooktest.run` (his tap; trial reels are public) -> manual job `hooktest` (topic = parent id) renders and
  posts them -> `evaluate()` after 48 h as before. Never while `ig_blocked_until` is set. Trial reels always upload
  by hosted link (`media.public_put` + video_url): resumable uploads were reported to post a NORMAL reel.

## Status on 1 Dec 2026 and what's next
Done: all agents live, instant taps on, Calendly in, Ultima on (Gumroad), Search Console verified, affiliate
desk built (Make, ElevenLabs, beehiiv joined; n8n, Descript, Lovable applied), plugins added (FreeLLMAPI backup
brain, Strix, Agent Reach), DB merge fix, Google Drive + Gmail login (`GOOGLE_REFRESH_TOKEN`, proven by
the manual `gmail-check` job on 1 Dec).

Fixed on 1 Dec (verify in the next health checks):
- Gemini 429s: `llm._gemini` now switches Flash → Flash-Lite at once (separate free quotas) and stops on a
  spent daily quota instead of sleeping. Watch the "Gemini free quota" health line.
- Actions minutes (was on pace for ~2409/2000): `team.tick_budget_s` 150 → 75; per-agent tick times are
  logged ("Team: X tick took Ns"). Tune from those. If still over, run `hourly.yml` every 3 h.
- Threads: Meta can't fetch Instagram CDN urls ("Blocked by fwdproxy destination filter"). Threads now gets
  the reel from a short-lived asset on the public guides repo's `crosspost` release (`media.public_put`,
  deleted after publishing), else text + link. Manual job `crosspost-retry` re-runs failed cross-posts.
  Reels 4-8 are on Threads; Facebook reel 4 skipped (its video was never saved).
- Bluesky posts links, not video, until the owner confirms the account email ("unconfirmed_email").

Waiting on the owner:
1. Optional: FreeLLMAPI keys for more backup models (FreeLLMAPI calls itself "personal experimentation only"; some free tiers forbid
   business use) → secret `FREELLMAPI_KEYS`, one `provider=key` per line, never the Gemini key.
2. Agent Reach login channels (Reddit/X) only with a separate account; never the main Instagram.
3. Confirm the Bluesky account email (Bluesky → Settings → Account) so reels go up as videos.
4. Later: Meta App Review (no business verification needed), `COMMUNITY_CHAT_ID`, Discord webhook.
   (Threads, Bluesky, Facebook and the Kit API key are already configured.)

Ideas in progress:
- **Tempest HQ world** (`hq-world/`): 3D world, Founder's Palace + one island per company with its CEO.
  CEO names: Sol Ventures → Veldora, SnoutSync → Milim, Let Agents Work → Benimaru, StayEdge → Shuna,
  Diablo = butler. Reserve names for new companies: Guy Crimson, Luminous, Leon, Shion, Souei, Zegion, Geld,
  Kaijin, Gabiru, Hakurou, Ramiris, Treyni, Ranga, Rigurd (assign automatically to new companies).
  Next: connect it to live data (`diablo/hq.py` writes `data/office.json`) and publish it.
- **Second brain per company** from the owner's ChatGPT/Claude chats (owner exports them first).

Owner setup guide (living doc): https://claude.ai/artifact/Vo1F4zVGsgH1dC7Fjrr62A

## Leads, one clear system (owner, 16 Dec: "there is no clarity in the leads system")
- `/lead list` = the one screen: who replied (answer first), follow-ups due, new ones ready per company. `/lead <company id>`
  = next card for that company. `lead:board`, `lead:fudue`, `lead:next:<id>`, `lead:details:<id>` are its buttons.
- A lead answered him: `/lead reply:<words>` (worker.js `leadReply`, brief line OPEN LEAD REPLY) drafts his answer with a
  WhatsApp button, never a new lead. No price, no reviews; a no is logged as lost.
- Every card has a WhatsApp mobile (`telegram.wa_link`: Indian, or UAE 971 5x) and names its company; one business once
  (same phone). After a tap the next card stays in the same company. Client room doesn't re-send an untapped card.
- Reels: any two 3 h apart and max `MAX_REELS_DAY` (4) in 24 h, or Instagram blocks us again (14-15 Dec).
- CEOs/officers don't propose outreach or lead reviews, and never invent reference numbers.

## LinkedIn client finding, every company (owner, 16 Dec)
- `linkedin.find_prospects`: PEOPLE (ideal clients) + ASKS (fresh public posts asking for our services, `ASK_DAYS`) through
  the public search index, never a login, bot, cookie or feed crawl. The card has a named profile, why them, why they'd buy,
  copy-note button. The model picks by number; the link and the name must come from the result.
- He presses Connect himself (no API for invites/InMail; bots are banned). "Request sent" -> each evening "who accepted?"
  -> `outreach.add_linkedin`: same pipeline as every lead (`/lead list`, follow-ups, `/lead reply:`), detail.li = profile.

## Cold email desk, OFFDEFAULT + Social House (owner, 18 Dec 2026: free version, he approves each day's batch)
- `diablo/coldmail.py` (agent **Veneno**), `coldmail.tick()` in `ceo.hourly`. Weekdays 07:00 IST (only once a company has
  a mailbox) manual job `coldmail` topic `find`: Google Maps (`maps.search`, busiest local businesses with a website,
  20+ reviews; web search only without Docker) -> home/contact/about pages -> addresses on the site's own domain ->
  the model writes first email + 2 follow-ups, picking an address BY NUMBER from the site's list (a name not on the
  site is dropped) -> `qc.check_text` + rule flags (price, reviews/faults, invented experiences, links, placeholders).
  09:00 card per company: Approve all (clean only) / one by one / not today. `/mail [setup|review <co>|find|pause|resume]`,
  buttons `cm:ok|skip|all|next|later|send|self:<id|co>`.
- Sending: secret `COLD_MAIL_<COMPANY>` = `address|app password[|smtp|imap]` (a separate free Gmail with an app
  password; never the owner's main account; hourly/manual/tap workflows pass it). Mon-Fri 10:00-17:30 IST, spread
  over the 30-minute runs, 20-45 s apart; warm-up 10 on the first sending day +3 a day to 25 (`cm:days:<co>`),
  follow-ups (day 3, day 7, same thread) count too. Plain text, signature, opt-out line on every cold email.
- `find` writes only what tomorrow can send (`room_for_new`: cap - approved/waiting - follow-ups due): each business
  takes up to 3 sends, so ~8 new businesses a day per company at the 25 cap. Addresses: the site's own domain first,
  else a free-mail address printed on the site; a business = its WEBSITE domain (`p["dom"]`), never gmail.com.
- Opt-out = a bare "no"/"stop" as the whole reply or a clear phrase ("not interested", "remove me"); "No problem..."
  is a reply. Every opt-out is told on Telegram with "Not a no: move to my leads" (`cm:undo`).
- One business once: kv `cm:dom:<domain>` across both companies. Replies (IMAP, read-only, last 4 days, `cm:seen:*`):
  a reply from anyone at the domain stops everything there, becomes a `leads` row (`mailto:<address>`, stage replied)
  and a Telegram card with a drafted answer (`cm:send` sends it in the thread); "no/stop/unsubscribe/not interested"
  (quoted text ignored) -> `cm:stop:<address>` forever; out-of-office ignored; 3 bounces in the last 40 sends ->
  `cm:hold:<co>` + owner told (`/mail resume <co>`). Saturday 18:00 status. Never log names or addresses.
- Stage 2 (paid mailboxes/domains toward 1,000 a day) only if 2%+ reply over 200+ companies; that costs money: ask.
- **Hot LinkedIn asks** (owner, 18 Dec, after the Chaioz lead): `diablo/asks.py`. Every day 10:00 and 15:00 IST (manual job
  `coldmail` topic `asks`) public-search posts from people asking to hire what OFFDEFAULT (website, CRM, app, MVP,
  automation) or Social House sells (`HOT`, posts <= `HOT_DAYS` 14 old by the LinkedIn activity id) -> model keeps real
  requests (name must be in the result, email only if written in the post) -> 🔥 card with the post at once (`cm:pts`,
  `cm:askno`). He reads the post, taps ✍️ and sends his points (chat brain: brief line OPEN ASK POINTS -> `/mail points
  <his words>`; worker passes args up to 1500 chars) -> email from his points + portfolio links (`cm:portfolio:<co>`,
  default offdefault.in; `/mail portfolio <co> <links>`) as a cold email desk prospect (`ask`, `points`, `links`), his ✅,
  sent before cold emails, follow-ups/replies as usual. His own prices/claims and the portfolio links pass the checks;
  anything else is flagged. No Social House mailbox -> approved emails wait (owner's choice). LinkedIn connection cards no
  longer search asks for these two companies.
- **Asks like leads + both channels + where-I-left-off (owner, 19 Dec)**: asks are queued and served ONE at a time
  (`asks.serve`, freshest post first, "(N more waiting)", post link in the TEXT so he can forward it to his team). The open
  card waits for his points with no tap; ⏭ Later / ❌ Not a fit move on; the next post comes after he approves or skips the
  email. His points reach `/mail points` without the brain (worker `askPoints`: brief OPEN ASK POINTS + 3+ lines, 25+
  words or an address); `/mail <anything>` while an ask is open is also taken as points (19 Dec the brain sent only the
  address and the points were lost). After the FIRST email to any lead (ask or cold) goes out, `linkedin.add_emailed`
  queues a LinkedIn request card (profile, or a people search for cold leads; note under 200 chars) near the front of the
  invite queue: emailed asks, asks, emailed leads, rest. Same limits: `DAILY_INVITES` 20 a weekday, `WEEKLY_INVITES` 100;
  emailed leads may pass the weekly client share (60) but never the totals. An email opt-out drops it (`drop_emailed`).
  `/now` + phone-menu button "📍 Where I left off" (`diablo/leftoff.py`): open card + last done + counts for asks, WhatsApp
  leads, cold emails and LinkedIn invites, each with a button that brings the card back.

## Three Telegram chats (owner, 21 Dec 2026)
- Main Diablo bot (`TELEGRAM_BOT_TOKEN`) + **Studio** (`TELEGRAM_STUDIO_TOKEN`, @letagentswork_studio_bot: reels, carousels,
  style tests, music, LinkedIn post drafts) + **Sales** (`TELEGRAM_SALES_TOKEN`: asks, cold emails, WhatsApp leads, client
  room, LinkedIn invites, /now). Same owner chat id in all three. No secret, or the bot refuses to send (he hasn't pressed
  Start: 403/chat not found) -> the message goes to the main chat (`telegram._call`, `_DEAD` for the run, told once kv
  `tg_dead_told:<bot>`). Without the two secrets everything behaves exactly as before.
- Routing: `telegram.channel(bot)` / `@telegram.via(bot)` / `send(..., to=)`; inner wins. Taps and commands:
  `ceo.chat_for` (kind: `SALES_TAPS`, `STUDIO_TAPS`, `li` post words `LI_STUDIO`; else the chat it came from). Jobs:
  `__main__.JOB_CHAT`. Proactive: decorated ticks (coldmail, outreach, linkedin invites, client room, agency = sales;
  reel approval/make/post/repost, hook tests, LinkedIn review/publish = studio).
- Each bot counts its own update ids: kv `telegram_offset` (main) and `telegram_offset:<bot>`; dbmerge keeps the max of
  every `telegram_offset*`. Worker: webhooks `/tg/studio`, `/tg/sales` (same secret token), queue keys `b:<bot>:<id>`,
  `/updates?bot=`; bindings `BOT_TOKEN_STUDIO/SALES` only when the secrets exist. A file id only works with its bot:
  `telegram.download` tries each bot. After adding either secret, run manual job `relay-setup` (sets their webhooks).
- **Replies to his LinkedIn notes (owner, 23 Dec)**: he says "<Name> replied on LinkedIn: <their words>" in any chat. worker.js
  sends any LinkedIn + replied/said/asked message straight to `/lead reply:` (no brain); `outreach.reply` matches a Diablo
  LinkedIn card by name (prospect -> accepted) or makes a lead from the name he gives (company from his words, default
  OFFDEFAULT; profile link if pasted, else a people search) and writes his answer with an Open LinkedIn button.
  Accepted (stage new) LinkedIn leads are matched too.
  Also a whole pasted LinkedIn chat (worker `liChat`: "View X's profile", "sent the following message", or 2+ time-stamp
  lines) and chat screenshots (the picture description, SEE asks for app + every message with its sender): `_li_extract`
  asks the model who the other person is; the name must be in the text and not Sanjay's. Unknown -> "Who is this chat
  with?", never pinned on another lead.
  23 Dec: his pasted chat with an investor went into the open ask's points (askPoints ran first). Now a LinkedIn paste
  (`liPaste`: degree line, "sent the following message", profile line, time stamps) never counts as points (worker and
  `asks.points` -> `outreach.reply`), `asks.drop_chat` cuts an earlier paste out of saved points, askPoints keeps up to
  3800 chars (was 1500: his long points were cut). `ANSWER` handles partners/investors (no pitch); company `sol`. A chat that holds the opening note Diablo wrote (first 60
  chars of `note`) matches that card even if the name differs, so the card's company (`for`) is kept.

## Ten urgent fixes (29 Dec 2026, from the owner's list of 50)
- Chats: `outreach.chat_paste` (worker `liPaste`) also knows WhatsApp's copy format, "(6:41 PM)" stamps and Diablo's own description
  of a chat screenshot. Such a text never becomes an ask's points. A lead is matched by name, then phone; an unknown
  number makes a new lead (`wa:<digits>`), never the lead he marked last.
- Offers: `diablo/offers.py`, `/offer <co> until <date> <words>`. Added to follow-ups at SEND time while it runs, never
  written into stored text by a model. `offers.clean` takes December's Christmas offer out of stored follow-ups.
- Double taps: `outreach.command` answers "Already logged" when the stage is already that; the same button twice in one poll = one tap.
- Keys: `diablo/keys.py` (daily, in `ceo.hourly`) warns 7/3/1 days before a GitHub key ends and every 2nd day after. The
  instant-tap key lives in the Worker, which reports it in `/brief` (kv `relay_key`); once ended, relay-setup is restarted daily.
- Asks: `asks.unstick` parks a card after 24 h without points/address (points kept; naming the person brings it back);
  posts older than `HOT_DAYS` drop out.
- Cold email: `coldmail.shaky` drops info@-type boxes unless Google or Zoho hosts the domain's mail (December: 4 of 8 of those
  bounced, 0 of 36 others). `coldmail.refix` rewrites a flagged email once or twice before he sees it (never an ask's email).
  `flags` ignores QC notes about words that aren't in the text.
- Reels: `planner.max_waiting_reels` (10) and `max_reels_day` (1) in settings; checked in `due_to_make`, so catch-up and retries obey too.
- Claims: `diablo/claims.py`: "signed / LOI / partnered / paying customers..." must be in the company's knowledge, else the
  status says "not confirmed by you", the approval shows ⚠️ and Approve all leaves it out.
- Memory: `vault.decrypt_bytes` reads packed memory (`DZ1` + zlib); writing it packed is a later push (old runs must be able to read).

## The 50 improvements (29 Dec 2026, owner: "build all 50, make diablo stronger and more intelligent")
Built by five agents in parallel worktrees. What each new module is for; the docstrings hold the rules.
- **Messages**: `digest.py` (`note(slot)`, `task()` = parts of ONE morning/evening message, kv `dig:*`), `today.py` (top 3 tasks +
  "Also today"; 20:00 results), `undo.py` (`/undo`, one step), `finder.py` (`/find`), quiet hours 22-08 (`telegram.quiet_hours`,
  silent, not held back), one CEO message a day for all companies (`companies.py`, 13:00 at the latest). New work that wants his
  attention uses `digest.task`, not its own message. A reply is unanswered until he taps "I answered" (`outreach.unanswered`).
- **Sales**: `prices.py` (`/price`: only prices he set are ever quoted), `proposal.py` (`/proposal`, PDF), `callbrief.py`, `deals.py`
  (`/deals`, stuck deals), `abtest.py` (first message with/without a free sample; no winner before the sample is big enough),
  `leadstats.py`, `bestleads.py` (10 a day), `angles.py` (follow-ups), `outreach.alert_tick` (a lead waiting 3 h),
  `referrals.py`, `connections.py` (his LinkedIn Connections.csv export; no scraping), demo pages report "opened" to the
  Worker's `/seen` (id only, no visitor data). Calendly bookings can't be read (no token).
- **Reels**: one a day (`planner.max_posts_day`), best first (`agents/pick.py`), between the post time and 23:00.
  `agents/reel_desk.py` = one door for its buttons (`rl:*`) and daily/weekly ticks: `retire.py` (status `retired`, undo),
  `weak_topics.py`, `hookpick.py` (3 opening lines, remake), `engage/drafts.py` (comment replies, his tap),
  `production/camera.py` (his own video, caption "my video"), `publish/uploads.py` (why Instagram refuses; no claim under 8+8),
  `production/telugu.py` (asleep until the font file exists). `patterns.py` feeds the best reels' openings to the script writer.
  `media.public_put` uses the run's own GITHUB_TOKEN on THIS repo: the guides key expired on 29 Dec and took the backup upload with it.
- **Stronger**: `claims.py` (unproven numbers marked), `exists.py` (engineer checks before building twice), `results.py`
  (monthly: agents with no result), `llm.brain_check` (weekly order of the free brains), `slim.py` (monthly pruning of dead rows; never
  leads, posts, notes or approvals), `vault.encrypt_bytes` packs the memory (12.6 -> ~3 MB), `selftest.py` (weekly, sealed
  subprocess with no network or keys: lead, email and reel chains; a failure goes to the engineer).
- Hourly guards: every tick keeps its own period in kv. A test that runs `ceo.hourly` must stub results/slim/selftest ticks.
