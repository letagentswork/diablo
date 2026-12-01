# Carrera — affiliates, media kit, sponsor pitches, deals, income experiments

Module: `diablo/money/carrera.py` (seed data `diablo/money/carrera_data/affiliates.csv`). Tests: `tests/test_carrera.py`.
Tables it creates itself: `affiliates`, `prospects`, `deals`, `experiments` (plus ledger's `revenue/leads/approvals`).
**Import `diablo.money.carrera` before calling `ledger.decide()`** so its actions are registered:
`carrera.publish_media_kit`, `carrera.send_pitch`, `carrera.start_experiment`, `carrera.post_sponsored`.

## Paid community posts (Agent Lab + newsletter)
Uses Miura's channels (`diablo.growth.community`: Telegram, Discord, Kit) and audience counts (`miura.audience()`).
- **Rate card** `community_rates() -> {name: from $}`, also on the media kit and in pitches/follow-ups (only once the
  community has members):
  - Sponsored post in Agent Lab = members (Telegram + Discord) / 1000 × `community_cpm` ($20)
  - Newsletter sponsor slot = subscribers / 1000 × `newsletter_cpm` ($30)
  - Bundle (reel + community + newsletter) = (reel integration rate + both) × (1 − `bundle_discount` 0.15)
  - every price is floored at `community_min_rate` ($10) and shown "from $X".
- **Deals**: `/deal Brand 50 USD community post due 2026-12-10`. `deal_kind()` reads the deliverable: words community /
  newsletter / Agent Lab / Telegram / Discord → `community`; with a reel too, or "bundle" → `bundle` (the reel part stays in
  `sponsored_topics()`). Carrera drafts the post (one `ask_json`) and queues **"Sponsored post for Brand — $50"**. On
  approve it posts on the due date (today/no date = at once; later dates go out on the first daily tick that day) via
  `community.broadcast`, starting with "📢 Sponsored · Brand" and ending with "Sponsored post: Brand paid to appear here."
  Newsletter slots go into the next Friday issue with a "Sponsored" box (`miura.add_newsletter_sponsor`). Community-only
  deals become `delivered`; `/paid` records the revenue as before. Failed drafts/posts retry daily.
- **Monthly** "Brands and AI tools: advertise in Agent Lab" post (template, rates + media kit + email) via
  `community.publish("advertise")`: the first one waits for approval, later months go out on their own
  (`advertise_monthly: false` turns it off).
- Affiliate-friendly: Miura's Monday "Tool of the week" and every reel announcement include `affiliate_link()` /
  `links_for_reel()` links with `DISCLOSURE`.
- `on_message`: `community rates` → the rate card.
- Table `deals` gains `kind`, `post_status` (queued | scheduled | posted), `post_text` (added automatically).

## Public functions

| Function | Returns | Notes |
|---|---|---|
| `tick()` | `list[str]` | Every 2 h. Daily: queue follow-ups (no LLM), close 7-day experiments. Once per ISO week: build prospects (1 `grounded` + 1 `ask_json`), refresh/queue media kit + `/go/` pages, queue ≤ `pitches_per_week` pitches (1 `ask_json` each, only above the follower gate), propose 1 experiment (1 `ask_json`). |
| `morning()` | `str` | e.g. `Carrera: 2/11 affiliates joined · 14 prospects (3 pitched) · 1 open deal(s) · 23 earned this month · trying: Sell n8n template` |
| `sheet_tabs()` | `[(title, header, rows)]` | `Collabs` (deals + prospects) and `Affiliates`. `sheet_tab()` returns `Collabs` only (contract). |
| `health()` | `list[dict]` | Gmail sender importable, Pages site on (media kit), ≥1 affiliate joined, experiments waiting for a result. |
| `command(cmd, arg)` | `str` | Owner Telegram commands, see below. |
| `links_for_reel(reel_id)` | `[{"tool","url","commission","disclosure"}]` | Tools mentioned in the reel's script **or** guide markdown that the owner has joined. Put `url`s into the guide/DM with `disclosure` ("Some links are affiliate links — I may earn a commission at no extra cost to you.") once, above the links. Ambiguous names (Make, Bolt, Cursor, Gamma, Notion) only match capitalised mid-sentence or as `make.com`, so "Make your inbox…" is not a Make mention. |
| `affiliate_link(tool)` / `set_affiliate(tool, link, status="joined")` | `str\|None` / canonical name | Link only when joined. Aliases work (`make.com`, `integromat`, `n8n cloud`, …). |
| `sponsored_topics()` | `[{"deal_id","company","deliverable","due","label":"Paid partnership","caption_prefix":"Ad","rules"}]` | Open deals for the planner/calendar. The lead **must** add Instagram's Paid partnership label (tag the brand) and start the caption with "Ad". Call `mark_delivered(deal_id, reel_id)` after posting. |
| `record_deal(company, amount, currency, deliverable, due)` | deal id | Lead stage `won`, prospect status `deal`. |
| `mark_paid(deal_id_or_company)` | deal dict | `ledger.record_revenue(kind="sponsorship", source="sponsor:<company>", ref="deal-<id>")` (idempotent). |
| `record_commission(tool, amount, currency)` | bool | `kind="commission"`, `source="affiliate:<tool>"`. |
| `publish_media_kit(force=False)` | url or None | First time: queues "Publish media kit page" approval; after approval it refreshes weekly with no approval. |
| `publish_go_pages()` | urls | `/go/<tool>/` meta-refresh redirect pages for joined programs. |
| `build_prospects()`, `queue_pitches()`, `queue_followups()`, `propose_experiment()`, `check_experiments()`, `set_prospect_status(company, status)` | | Called by `tick()`; exposed for manual runs. |

### Telegram commands (`command(cmd, arg)`)
- `/aff` — list programs, commission, signup URL, ✅ joined / ⏳ applied. `/aff make https://…` saves a link (joined). `/aff gamma applied` marks applied.
- `/earn make 23.5 USD` — record an affiliate commission the owner sees in that program's dashboard.
- `/deal Acme AI 300 USD dedicated reel due 2026-12-20` — record a won deal (`due` optional, `due` word optional).
- `/paid 3` or `/paid Acme AI` — deal paid → sponsorship revenue.
- `/exp 4 2 sales, $18` — close an experiment with its result (extra command).
- (No command yet for replies: the lead can call `set_prospect_status("Acme", "replied"|"no")`, e.g. from a future `/collab`.)

## Approval flow
All public/outbound things go through `ledger.queue_approval`:
- `Publish media kit page` (first time only) → writes `media-kit/index.html` on the guides site.
- `Pitch <company> (fit 8/10)` → detail shows To/Subject/Body. On approve: `send_gmail`, prospect → `pitched`, lead (kind `collab`, stage `contacted`) upserted. Send failure → approval `failed`, prospect can be re-queued next week.
- `Follow up <company>` → one templated follow-up after `followup_days` (6) if the owner logged no reply. Only once.
- `Try: <idea>` → on approve, logged in `experiments`; after 7 days Carrera reports the ledger revenue since the start (all agents — an upper bound, not attribution) and asks for `/exp <id> <result>`.

## Pitch gate
Pitching starts when followers ≥ `carrera.min_followers_to_pitch` (default 3000). Brands usually want 5–10k, but small
AI tools often take smaller creators. Below the gate Carrera only builds the prospect list and affiliates. Followers come
from `follower_history` (Goal agent), else `meta.diagnose()`.

## Settings (add under `carrera:` in settings.yaml; all optional)
```yaml
carrera:
  min_followers_to_pitch: 3000
  pitches_per_week: 5
  followup_days: 6
  experiment_days: 7
  cpm_low: 10            # media kit rates: avg views / 1000 * CPM * format factor, floor min_rate, shown "from $X"
  cpm_high: 25
  min_rate: 50
  affiliate_links: {}    # {tool: url}, same effect as /aff
  subid_param: {}        # {tool: param}, only where that program documents a sub-id param, e.g. {make: "subid"} → ?subid=reel_12
  prospect_query: "AI tools sponsoring Instagram creators 2026"
  community_cpm: 20       # $ per 1,000 community members, one sponsored post
  newsletter_cpm: 30      # $ per 1,000 subscribers, one newsletter slot
  community_min_rate: 10
  bundle_discount: 0.15
  advertise_monthly: true
```
Rate factors: dedicated reel 1.0, integration 0.6, story set 0.4, guide placement 0.3.

## Env / dependencies
- No new env vars. Sending uses `diablo.money.gmail.send_gmail` (Testarossa), which needs the Google OAuth token to
  carry `gmail.send`. Media kit and `/go/` pages need the guides Pages site (`GH_GUIDES_TOKEN` + `guides.pages_repo`).
- No new pip packages.

## Affiliate programs (checked 30 Nov 2026, in `affiliates.csv`)
Open/apply: Make (35%, 12 mo), n8n Cloud (30%, 12 mo, PartnerStack), ElevenLabs (22%, 12 mo, PartnerStack),
beehiiv (50–60% tiered, 12 mo, Dub), Gamma (25% year one, PartnerStack, application), Synthesia (25%, 12 mo, Rewardful),
HeyGen (up to 30%, 6 mo), Descript ($25/subscriber, application), Lovable (up to $100/first subscriber, application),
Manychat (up to 50% tiered, application).
Not joinable now: Notion (paused, applications auto-declined), Zapier (no public affiliate; partner tracks by application),
Bolt.new (no programme), Cursor (referral programme discontinued), Perplexity (Comet referral ended Nov 2025).
Hidden from `/aff`; edit the CSV to refresh (it reseeds on change, keeping the owner's links/status).

## Known limits (honest)
- **Click tracking:** GitHub Pages is static, so `/go/<tool>/` pages cannot count clicks or read `?ref=reel_N`. Clicks and
  conversions are only visible in each program's dashboard. Per-reel attribution works only where a program supports a
  sub-id/UTM param: PartnerStack and Dub links generally allow extra parameters, but check each dashboard and set
  `subid_param` only after confirming; otherwise links are plain.
- **Commission APIs:** none wired. PartnerStack has a partner-side API and Dub has an API, but both need per-account keys and
  the owner's partner account; Make/HeyGen/Lovable have dashboards only. Commissions are recorded via `/earn`.
- **Prospect contacts** come from an LLM reading Google-grounded results. It is told to give only emails the company publishes
  for partnerships; malformed emails are dropped, but the owner should glance at the To: line on every pitch approval.
  Carrera never scrapes private data.
- Weekly batch: ~1 grounded + up to 7 `ask_json` calls (Gemini free tier).
- Experiment revenue is total ledger revenue in the window, not attributed to the experiment.

## Owner checklist
1. Join the free affiliate programs (start with Make, n8n, ElevenLabs, beehiiv, HeyGen, Synthesia): open each link from `/aff`,
   sign up with letagentswork@gmail.com, add payout details (PayPal/bank, your business account) in the program dashboard.
2. Copy each affiliate link and send it to the bot: `/aff make https://…`. For applications (Gamma, Descript, Lovable, Manychat)
   send `/aff gamma applied` and the link once approved.
3. When a program dashboard shows a commission, send `/earn <tool> <amount> <currency>`.
4. Make sure the Google re-auth for `gmail.send` (Testarossa's steps) is done, so approved pitches can send.
5. Tap Approve on "Publish media kit page" once; after that it refreshes weekly.
6. When a brand agrees: `/deal <company> <amount> <currency> <deliverable> due YYYY-MM-DD`; when the money arrives: `/paid <id>`.
   Always turn on Instagram's "Add paid partnership label" for sponsored reels.
7. When a prospect replies, tell the lead (status `replied`/`no`) so no follow-up is sent.
8. When a brand pays for a community or newsletter post: `/deal <Brand> <amount> USD community post due YYYY-MM-DD`
   (or `newsletter sponsor slot`, or `bundle`). Approve "Sponsored post for <Brand>" in the digest; it posts itself on the
   date. When the money arrives: `/paid <Brand>`.
9. Approve the first monthly "advertise in our community" post once; later months are automatic.
