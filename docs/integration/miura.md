# Miura: audience agent (email list, SEO blog, AI news radar, Agent Lab community)

Files: `diablo/growth/miura.py` (agent + newsletter + community plan), `diablo/growth/community.py` (all community
channels), `diablo/growth/seo.py` (blog), `diablo/growth/radar.py` (news radar), `tests/test_miura.py`,
`tests/test_community.py`.
Goal: **a huge audience for Offdefault** (www.offdefault.in) → `miura.offdefault_audience()` = newsletter subscribers +
community members (Telegram + Discord).
Already in `team.AGENTS` as `"miura": "diablo.growth.miura"`. Importing miura registers all three approval actions.

## Newsletter provider: Kit (free plan)

| | Kit free | Beehiiv free | Buttondown free |
|---|---|---|---|
| Embeddable signup form | yes (plain HTML form) | yes | yes |
| API on free | yes (v4) | read-only. Create Post ("Send API") is Pro/Enterprise only | yes, but the 100-subscriber cap rules it out |
| Create/schedule a broadcast by API | **yes** (`POST /v4/broadcasts`, `send_at`) | no | not checked |
| Subscriber cap | 10,000 | lower (see pricing) | 100 |

Kit is the only one where a $0 account lets Diablo both collect signups and create and schedule the weekly email.
The adapter can be swapped: implement `subscriber_count()` + `create_broadcast(subject, html, preview_text, send_at)`
and add it to `miura.PROVIDERS`, then set `miura.newsletter_provider`.

## Public functions

| Call | Returns | When |
|---|---|---|
| `miura.tick()` | status lines | every 2-hour check (via `team.tick_all`). Once a day (IST, kv `miura_daily`): `sync_subscribers()`, publish `/newsletter/` page once, `seo.publish_pending(1)`, `radar.scan()`. On Fridays: `draft_weekly()` (once per ISO week, kv `miura_newsletter_week`). |
| `miura.morning()` | `"Miura: 42 subscribers (+5) · 18 in Agent Lab (Telegram 10 · Discord 8) · 2 blog posts live · Offdefault audience 60"` | 06:00 message |
| `miura.sheet_tabs()` | tabs "Audience" (per channel + Offdefault audience), "Community posts", "Blog", "News radar" | Sheet sync |
| `miura.offdefault_audience() -> int` / `miura.audience() -> dict` | total / `{newsletter, telegram, discord, total}` | goal metric |
| `miura.reel_cta(consume=True) -> str \| None` | weekly "Join Agent Lab…" line for one reel | **Lead:** caption step |
| `miura.add_newsletter_sponsor(brand, text, url)` | paid slot shown with a "Sponsored" label in the next issue | used by Carrera |
| `miura.health()` | amber checks for missing Kit key/form, Pages site, community, stale radar, failed articles | Valkyrie |
| `miura.signup_html(source="guides") -> str` | HTML `<form>` posting to Kit (`""` until `kit_form_id` is set) | **Lead:** insert into every guide page (e.g. above the footer in `guides.page_html`) |
| `miura.publish_subscribe_page() -> url \| None` | writes `/newsletter/` | done by tick. Call it again after you change the form |
| `miura.announce_reel(reel_id) -> bool` | posts "New build: … + guide link" (+ disclosed affiliate links) to every connected community channel once per reel | **Lead:** call right after a reel posts. It rides on the reel's approval, no separate approval |
| `miura.post_to_community(text) -> message_id` | raw post to Agent Lab | only for already-approved content |
| `miura.community_size() -> int` | Telegram `getChatMemberCount` | used by sync |
| `miura.draft_weekly(force=False) -> approval_id \| None` | queues `miura.send_newsletter` | Fridays (tick) |
| `miura.sync_subscribers() -> dict` | row of `audience_stats` (date, subscribers, community_members, blog_posts) | daily (tick) |
| `seo.publish_article(reel_id) -> url \| None` | article live, or None if queued/held | **Lead (optional):** call after `guides.publish(reel_id)`. Otherwise tick picks up one pending guide a day |
| `radar.scan() -> list[dict]` | new scored items | daily (tick) |

## Community channels (`community.py`)

One adapter per channel, each with `configured()`, `post(text, image=None, buttons=None)`, `size()`:

| Channel | Needs | Post | Size |
|---|---|---|---|
| `telegram` (Agent Lab) | `TELEGRAM_BOT_TOKEN` + `COMMUNITY_CHAT_ID` | Bot API `sendMessage`/`sendPhoto`, link buttons as inline keyboard | `getChatMemberCount` |
| `discord` | secret `DISCORD_WEBHOOK_URL` | webhook `POST ?wait=true`, links in text, image as embed (URL) or upload (file) | public invite API `GET /invites/<code>?with_counts=true` → `approximate_member_count` (needs `miura.discord_invite`) |
| `newsletter` (Kit) | `KIT_API_KEY` | not a blast: saves the post as an item for the next Friday issue | Kit subscriber count |

Not connected = skipped silently, health amber "not connected", never an error. One channel failing doesn't stop the others.

| Call | Returns | Notes |
|---|---|---|
| `community.publish(kind, text, ref=None, image=None, buttons=None)` | `posted \| queued \| held \| skipped \| duplicate \| failed` | **The** way to post. `kind="reel"` goes out at once (the reel was approved). Any other kind: the first post queues approval `community.post` ("New community post type: … (approve once, then auto)"); after that the kind posts on its own. `(kind, ref)` is deduped. |
| `community.broadcast(text, image, buttons, names=("telegram","discord"))` | `{channel: message id or "error: …"}` | raw post, only for already-approved content |
| `community.sizes()` / `links()` / `join_buttons()` / `health()` | | links = public join URLs (Telegram, Discord, newsletter page) |

Table `community_posts` (kind, ref, text, status, channels JSON). `audience_stats` gains `telegram_members`,
`discord_members` (added automatically).

### Weekly community rhythm (`miura.community_plan()`, from `tick()`; ≤1 post and ≤1 LLM call a day, after 11:00 IST)

| Day | Kind | Content | LLM |
|---|---|---|---|
| Mon | `tool` | Tool of the week from our last 3 weeks of reels; affiliate-linked tools first, link + Carrera's disclosure added | 1 `ask` (fast) |
| Wed | `breakdown` | Build breakdown of the best reel (most views) of the last 2 weeks, from its script + guide | 1 `ask` |
| Thu | `offdefault` | "Running a <industry> business? This is the agent we'd build." `testarossa.industries` in rotation, button to `testarossa.website` (UTM) + `booking_url` if set. Prompt forbids invented clients, results, numbers, prices. Template if the LLM fails | 1 `ask` |
| Fri | `teaser` | Newsletter teaser with this week's titles + subscribe link (skipped if the approved newsletter already posted its teaser) | none |
| any | `reel` | every new reel + guide (`announce_reel`, now on every channel, with disclosed affiliate links) | none |

Each new kind needs one tap the first time; then it's automatic. Override days with `miura.community_rhythm`.

### Growth tactics
- Guide pages: `signup_html()` (already inserted by `guides.py`) now also shows "Join Agent Lab on Telegram / our Discord",
  even before the Kit form exists. The /newsletter/ page and the email link Discord too.
- Weekly (`weekly_growth()`): bus **fyi** to `diablo` "reel CTA: mention the Agent Lab community this week" with
  payload `{cta, links}`; `miura.reel_cta()` returns that line **once per week**. **Lead:** in the caption/CTA step call
  `miura.reel_cta()` and append it when not None.
- Weekly: bus fyi to `testarossa` "Offdefault audience: N" (payload per channel), and updates this week's goals with
  metric `offdefault_audience` / `audience` / `subscribers` / `community_members`.
- `on_message`: `audience` → counts + links; `community post` {text} → `community.publish("team_<sender>", …)`.

## Approvals (all show in the daily digest)

- `miura.send_newsletter`: title "Send newsletter: <subject> to N subscribers". On approve it creates the Kit
  broadcast with `send_at` = now+10 min (setting `newsletter_send: draft` leaves a draft for the owner to send
  in Kit instead), then posts the teaser to Agent Lab.
  The email lists the week's posted reels (guide link, plus a blog link when there is one). It adds a product CTA
  when `diablo.money.ultima` has a `featured_product()` or `listed_products()` that returns a dict with `url`
  (imported lazily). It adds Carrera tool lines plus an affiliate disclosure when `diablo.money.carrera.affiliate_links()`
  returns `[{tool, url}]` or `{tool: url}` and the LLM uses one. **Ultima/Carrera owners: expose those functions.**
- `miura.publish_article`: the **first** blog article only. Later ones go live on their own while
  `miura.blog_auto_after_first` is true. Other articles stay drafts until the first is approved.
- `community.post`: the first post of each new community kind (tool, breakdown, offdefault, teaser, advertise,
  team_*). Approve once → posted and that kind is automatic from then on.
- `radar.make_reel`: "Breaking: <headline> — make a same-day reel?" (score >= 8 and < 36h old, max 2/day).
  On approve it sets kv `radar_topic` = JSON `{headline, url, angle, source}` and kv `radar_make_now` = `"1"`.
  **Lead:** in the hourly/daily run, if `radar_make_now == "1"`, make a reel on `radar_topic` (like `/make`) and
  reset it to `"0"`. Or set `radar.on_make = callable(topic)`.

## Blog (seo.py)

Each article goes in the guides Pages repo at `blog/<slug>/index.html`. It gets the brand template (`guides._render`):
a `<title>`, meta description, canonical and OG tags, one H1 and H2 sections, an FAQ with FAQPage JSON-LD, Article
JSON-LD, and a link to the guide. It also links to 3 other guides, the shop (`shop_url`), the audit (`audit_url`),
all guides and the blog index. Every article also rewrites `blog/index.html`, `sitemap.xml` and `robots.txt` at the
site root. Each article costs one `ask_json` (smart tier). Nothing is pinged: Google retired sitemap ping, so
submit the sitemap once in Search Console.

## Radar sources (all free, no keys)

- Hacker News front page: `hn.algolia.com/api/v1/search?tags=front_page`, filtered by an AI word list.
- GitHub search API (unauthenticated, 10 req/min): agent/llm/mcp repos created in the last 2 days with 30+ stars.
  GitHub trending is HTML only, so it is skipped.
- RSS: OpenAI `openai.com/news/rss.xml`, Google DeepMind `deepmind.google/blog/rss.xml`, Google AI
  `blog.google/technology/ai/rss/`. Anthropic and Meta AI publish **no official RSS**, so the radar uses the open-source
  Olshansk/rss-feeds mirrors on raw.githubusercontent.com. Override the list with `miura.radar.feeds`.
- `llm.grounded()` fallback when fewer than 5 items come back.
- One `ask_json` (fast tier) scores the new items. Table `radar_items` dedups them.

## Settings (add to settings.yaml)

```yaml
miura:
  newsletter_provider: kit
  kit_form_id: ""              # number from the Kit form's embed URL
  kit_email_template_id: ""    # optional
  newsletter_day: fri
  newsletter_send: schedule    # schedule (sends 10 min after approval) | draft (owner presses Send in Kit)
  newsletter_public: false     # true also posts the issue to Kit's public web archive
  community_url: ""            # Agent Lab invite link: lead adds it to DMs, bio and guides
  community_post_reels: true
  community_post_newsletter: true
  discord_invite: ""           # optional, a never-expiring invite code or link (abc123 / https://discord.gg/abc123): member count + join link
  community_plan: true         # weekly rhythm on/off
  community_post_hour: 11      # IST hour from which the day's rhythm post goes out
  # community_rhythm: {mon: tool, wed: breakdown, thu: offdefault, fri: teaser}
  blog_auto_after_first: true
  blog_per_day: 1
  shop_url: ""
  audit_url: ""
  gsc_meta_tag: ""             # Search Console HTML-tag token (full <meta> tag or just the content value)
  gsc_html_file: ""            # or the HTML-file method, e.g. google1a2b3c4d.html (recommended, see below)
  radar:
    enabled: true
    min_score: 8
    max_age_hours: 36
    max_alerts_per_day: 2
    # feeds: {name: url}  (optional override)
```

## Secrets

- `KIT_API_KEY`: a Kit v4 API key (header `X-Kit-Api-Key`).
- `COMMUNITY_CHAT_ID`: the Agent Lab chat id, e.g. `-100…`.
- `DISCORD_WEBHOOK_URL` (new, optional): the Discord channel webhook URL. Treat it like a password.
- It reuses `TELEGRAM_BOT_TOKEN` and `GH_GUIDES_TOKEN`.
- `telegram.py` is not touched. Miura makes its own Bot API call because `telegram.send` always posts to the owner chat.

No new dependencies (requests and the stdlib xml parser only).

## Known limits

- Kit free plan: 10,000 subscribers, then a paid plan is needed. No automations or sequences, so there is no welcome
  sequence (Kit's form "incentive/confirmation email" still works). Kit's docs say nothing about API limits on free.
  If a create call fails on free, set `newsletter_send: draft` and send by hand.
- The guides site is a GitHub *project* page (`/guides/`), so `robots.txt` there is not at the host root and
  crawlers ignore it. It only works if the repo becomes `letagentswork.github.io` or gets a custom domain.
  The sitemap still works once you submit it in Search Console.
- The Search Console meta tag only verifies when it is on the property's home page (`/guides/`), and `guides.py` owns
  that page. Either the lead injects `seo.head_tags()` into `guides.index_html`, or the owner uses the HTML-file method
  (`gsc_html_file`), which Miura uploads by itself.
- Telegram `getChatMemberCount` needs the bot in the chat (as admin for channels).
- Discord webhooks can only post (no reading, no member list). The member count comes from the public invite endpoint and is
  approximate; without `discord_invite` the Discord count is unknown (shown as not counted).
- Discord link buttons need an app-owned webhook, so links are written in the message text instead.
- Kit cannot "post" a single update: newsletter posts are stashed for Friday's issue.
- Anthropic and Meta feeds are community mirrors and can lag about an hour or break.

## Owner checklist

1. **Kit account**: go to kit.com → Pricing → choose **Free** → sign up with the brand email.
2. **Signup form**: Kit → Grow → Landing pages & forms → **Create new** → Form → Inline → pick any style → Save.
   Click **Publish** → **HTML** tab. In the code, find `app.kit.com/forms/1234567/subscriptions` and send the number to
   the lead (`miura.kit_form_id`). Optional: Settings of the form → Incentive → turn off double opt-in, or keep it.
3. **API key**: Kit → avatar → Settings → **Developer** → **Add a new key** (v4) → copy it → GitHub repo → Settings →
   Secrets and variables → Actions → New repository secret `KIT_API_KEY`.
4. **Agent Lab**: in Telegram → New Channel (or Group) → name "Agent Lab" → Public or Private → create.
   Channel info → Administrators → Add Admin → search the Diablo bot → allow "Post messages".
   Copy the invite link and send it to the lead (`miura.community_url`).
5. **Chat id**: post any message in the channel, forward it to @userinfobot (or @RawDataBot) and copy the
   `-100…` id → GitHub secret `COMMUNITY_CHAT_ID`.
6. **Google Search Console**: search.google.com/search-console → Add property → **URL prefix** →
   `https://letagentswork.github.io/guides/` → choose **HTML file** → download the file and send its *name*
   (e.g. `google1a2b3c4d.html`) to the lead (`miura.gsc_html_file`). Wait for the next daily run, then click
   **Verify**. (Or choose **HTML tag** and send the `content="…"` value for `miura.gsc_meta_tag`. This only works if the
   lead adds it to the guides home page.)
7. In Search Console → Sitemaps → enter `sitemap.xml` → Submit.
8. Approve the first blog article and the first Friday newsletter from the daily digest.
9. **Discord (optional, free)**:
   1. Open Discord → click **+** on the left → **Create My Own** → **For a club or community** → name it "Agent Lab" → Create.
   2. Make a text channel for our posts: click **+** next to "Text Channels" → name it `announcements` → Create.
   3. Click the gear next to that channel (**Edit Channel**) → **Integrations** → **Webhooks** → **New Webhook**.
      Name it "Agent Lab", click it, then **Copy Webhook URL**.
   4. GitHub repo → Settings → Secrets and variables → Actions → **New repository secret** → name `DISCORD_WEBHOOK_URL`,
      paste the URL → Add secret.
   5. Optional, for the member count and a join link on guides: right-click the server name → **Invite People** →
      **Edit invite link** → Expire after **Never** → copy the link (e.g. `https://discord.gg/abc123`) and send it to the
      lead (`miura.discord_invite`).
10. Approve each new type of community post once when it appears in the digest (tool of the week, build breakdown,
    "the agent we'd build", newsletter teaser). After that Diablo posts them by itself.
