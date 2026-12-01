# Zonda (monetization) and Huayra (SEO / AEO / GEO)

Modules: `diablo/growth/zonda.py`, `diablo/growth/huayra.py`. Tests: `tests/test_zonda.py`, `tests/test_huayra.py`.
No new pip/npm dependencies (`requests` only). Both follow the agent contract; add to `diablo/team.py` AGENTS:

```python
"zonda": "diablo.growth.zonda",
"huayra": "diablo.growth.huayra",
```

## Zonda: platform monetization

### Researched requirements (checked 2026-11-30, seeded in `monetization_programs`)

| Platform | Program | Requirement | India | Source |
|---|---|---|---|---|
| YouTube | YPP expanded (fan funding + Shopping) | 500 subs + 3 valid public uploads in 90 days + (3,000 qualified watch hours in **12 months** or 3M qualified Shorts views in 90 days) | Yes, listed | https://support.google.com/youtube/answer/13429240 |
| YouTube | YPP full (ads + Premium) | 1,000 subs + (4,000 watch hours in 12 months or 10M Shorts views in 90 days) | Yes | https://support.google.com/youtube/answer/72851 |
| YouTube | YPP full, **from 2027-02-01** | 1,000 subs + (8,000 watch hours in 365 days or 20M Shorts views in 90 days) for new entrants; earning from the Shorts pool needs 10M Shorts views per 90 days each month | Yes | https://support.google.com/youtube/answer/12843009 |
| YouTube | Shopping affiliate | In YPP + 500 subs; not music / Made-for-Kids | Yes (launched 2024) | https://support.google.com/youtube/answer/13376398 |
| Instagram | Gifts on Reels | 500 followers, professional account, 18+, payout account | Yes, listed | https://help.instagram.com/738469380549477 |
| Instagram | Creator Marketplace | 1,000 followers (from Indian creator guides, Sep 2026; confirm in app) | Yes | https://help.instagram.com/427415519366046 |
| Instagram | Subscriptions | 10,000 followers, 18+ | Yes, listed | https://help.instagram.com/478012211024479 |
| Instagram | Bonuses | Invite-only | Not in India | https://help.instagram.com/427415519366046 |
| Facebook | Stars | 500 followers for 30 days, 18+ | Yes | https://www.facebook.com/business/help/267128784014981 |
| Facebook | Content Monetization | Invite-only, invitations sent periodically | Invite | https://creators.facebook.com/tools/facebook-content-monetization/ |
| Threads | Bonus | Invite-only bonus ended in 2025; no open payout program in late 2026 | No | https://threadstomillions.com/blog/threads-monetization-requirements |
| Web | AdSense on the guides site | Needs a custom domain. `*.github.io` subdomains are not approved (based on consistent reports; Google has no FAQ entry on it) | n/a | https://support.google.com/adsense/answer/9724 |

Important: the brief's YPP numbers were close, but two details were wrong. Watch hours count over **12 months**, not 90 days. And from **1 Feb 2027**, new channels need 8,000 hours or 20M Shorts views for the full tier. Zonda applies the new numbers automatically from that date (`changes` in requirements_json). The expanded tier (500 subs) does not change.

### Functions

- `tick() -> list[str]` runs every 2 hours and is cheap. Its daily work, gated with kv: `collect()`, then `update_progress()`, which queues "Apply" approvals. Weekly on Monday IST (`zonda.strategy_weekday`, 0 = Monday) it runs `strategy()`. Monthly it runs `recheck()`, which makes one `llm.grounded` call per program (about 10 calls, once a month).
- `collect(today=None) -> dict` reads these metrics: `ig_followers` and `yt_subs` (latest row of `follower_history`, from goal.py), `yt_uploads_90d` (reels with `yt_video_id` posted in the last 90 days), `yt_shorts_views_90d` and `yt_watch_hours_365d` (YouTube Analytics API `reports`, `dimensions=creatorContentType`, with SHORTS split from the rest), `fb_followers` (Page `followers_count`) and `custom_domain`. When Analytics fails it falls back to the stored YouTube views of Shorts posted in the last 90 days (lifetime views, so the number runs high). Rows are stored in `monetization_metrics`.
- `update_progress()` works out progress per program. The binding requirement is the one furthest behind; for OR groups the best option counts. The ETA comes from the last ~14 days of pace. When a program turns eligible, it queues the approval `zonda.mark_applied`, titled "Apply for <program> — steps inside", with click-by-click steps. Approving it means "I applied in the app", and the status becomes `applied`. Zonda never signs terms or touches payouts.
- `recheck()` uses grounded search to compare thresholds. Any difference sets the `note` column and queues `zonda.accept_change`. Nothing changes until the owner approves.
- `strategy()` posts bus requests to `diablo`, plus `veyron` when watch hours matter, aimed at the binding YouTube metric. Example: "Shorts views are the binding constraint…".
- `progress_line(program_row)` gives text like "YPP full: 5/1,000 subs · 12k/10M Shorts views (90d) · ETA ~Apr 2027 at current pace".
- `morning()` gives a line like "Zonda: YouTube monetization 1% · next: 1,000 subs".
- `sheet_tab()` gives the "Monetization" tab: platform, program, status, %, detail, ETA, source, checked, flagged change.
- `on_message(msg)`: a subject containing monetization, ypp, status or payout gets the progress lines plus a `programs` list. The subject `applied <key>` (or payload `{"applied": key}`) marks that program applied.
- `health()` returns 5 checks: YouTube token, Analytics scope, snapshot freshness, requirements checked within 45 days, flagged changes.
- `set_status(key, status)` sets status to not_eligible, eligible, applied or active. The lead or a Telegram command can mark a program `active` once payouts start.

## Huayra: SEO, AEO and GEO

- `optimize_youtube(reel_id=None, title=None, script=None, keyword=None, guide_url=None) -> {keyword, title, description, tags, hashtags}`. It makes no LLM call. The title is at most 70 characters and starts with the keyword. The keyword is chosen in this order: the script's `seo_keyword`, a multi-word reel keyword, the "<…> agent/workflow" phrase in the title, then the key words of the title. The keyword also appears in the first 150 characters of the description. The description includes chapters (only when there are at least 3, each at least 10 s long, starting at 0:00, as YouTube requires), the comment-keyword CTA, the guide URL, the newsletter page, more guides, and 3 hashtags with #Shorts first. Tags go through `youtube._tags` (500-character limit).
  **Lead:** in `youtube.build_metadata`, or in veyron, prefer this output. Veyron can also ask over the bus: subject `seo youtube`, payload `{title, script, keyword?, reel_id?}`.
- `optimize_instagram(script, keyword=None) -> {keyword, first_line, caption, hashtags (3-5), alt_text}`. Bus subject: `seo instagram`, payload `{script}`. The publish code can pass `alt_text` to the Graph API, where supported for the media type.
- `propose_youtube_updates(limit=3)` runs weekly. It calls videos.list (1 quota unit) and compares the live title and description with the optimized ones. Each difference queues `huayra.update_youtube`. On approval it calls `videos.update part=snippet` (50 units, needs youtube.force-ssl, which is already in SCOPES).
- `profile_suggestions()` runs monthly with one fast LLM call. It queues `huayra.profile_done` with a name, bio and YouTube description suggestion and the click path. The owner makes the edit in the app.
- `publish_site_files(with_faq=True)` pushes files to the Pages repo through `guides._gh_put`:
  - `/llms.txt` follows the llmstxt.org format, and `/llms-full.txt` contains every guide's markdown.
  - `/about/` is the entity page. It has Organization and WebSite JSON-LD, `sameAs` links (Instagram, YouTube, Threads, Bluesky from `BSKY_HANDLE`, plus `huayra.same_as`) and `rel="me"` links.
  - `/faq/` has FAQPage JSON-LD. Questions come from `engagements` comments ending in "?" and from competitor captions, plus the target "people also ask" topics. One fast LLM call writes the answers, weekly.
  - The daily run refreshes llms.txt and about with no LLM call. The weekly run adds the FAQ.
- `howto_jsonld(reel_id) -> dict | None` builds HowTo schema from a guide's numbered steps. **Lead:** if you want it on guide pages, add it to `guides.page_html` with `seo.inject_head(page, seo.head_tags([huayra.howto_jsonld(id)]))`. Huayra does not edit guides.py.
- `audit()` runs weekly. It does a GET on our own public pages: home, about, faq, blog, llms.txt and every guide or blog URL. It checks the title (15-65 characters), meta description (50-160), canonical, JSON-LD, a single h1, img alt text, and broken internal links (up to 60). Results go to `seo_audit` and the "SEO" sheet tab. The CI container can't reach github.io, so this runs on GitHub Actions.
- `geo_check()` runs weekly. It asks `llm.grounded` each question in `huayra.geo_questions`, which defaults to 5 questions such as "best free AI agent guides" and "how to build an AI email agent". It records `appears` (brand or handle named) and `cited` (our site or profile URL in the answer) in `geo_checks`. `geo_trend()` feeds the "AI answers" tab (TREND rows first).
- `tick()` covers the daily, weekly (Wednesday IST, `huayra.weekday`, 2 = Wednesday) and monthly gates above. `morning()` gives a line like "Huayra: AI answers 1/5 questions · 3 pages need SEO fixes". `sheet_tabs()` gives the "SEO" and "AI answers" tabs. `health()` and `on_message()` also exist: subjects `seo youtube`, `seo instagram`, `geo`.

## Settings keys (optional, defaults shown)

```yaml
zonda:
  strategy_weekday: 0        # Monday IST: weekly asks on the bus
  recheck_monthly: true      # grounded re-check of every program's requirements
huayra:
  weekday: 2                 # Wednesday IST: FAQ, audit, GEO check, YouTube metadata proposals
  ig_hashtags: 4             # 3-5
  geo_questions: []          # default: 5 built-in target questions
  same_as: []                # extra official profile URLs (LinkedIn, X ...)
  person_name: ""            # only if the owner wants a public Person entity (brand is faceless)
  person_same_as: []
  logo_url: ""               # absolute URL of the logo for Organization schema
```

There are no new secrets. The agents use the existing `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`, `META_PAGE_TOKEN`, `META_PAGE_ID`, `GH_GUIDES_TOKEN`, `BSKY_HANDLE` and `GEMINI_API_KEY`.

## Approvals (all go through the daily digest)

| Action | Title | On approve |
|---|---|---|
| `zonda.mark_applied` | Apply for <program> — steps inside | records that the owner applied (status `applied`) |
| `zonda.accept_change` | <program>: requirements changed? | updates the stored thresholds |
| `huayra.update_youtube` | Update YouTube SEO for reel N | videos.update with the new title, description and tags |
| `huayra.profile_done` | Profile SEO: new name/bio suggestion | records it (the owner edits in the app) |

## Known limits

- **YouTube Analytics:** the brief says `access_token()` has upload, readonly and drive.file scopes, but `youtube.SCOPES` lists yt-analytics.readonly. If the owner's refresh token was created before that scope was added, Analytics returns 403. Zonda then falls back to stored views and health shows amber "YouTube Analytics". In that case the owner re-runs auth (see checklist). Analytics data lags by about 2 days, and "qualified" views and hours can differ a little from Studio's YPP card. **Studio's Earn page is the final word.**
- **Quota:** videos.update costs 50 units each, capped at 3 a week, out of a 10,000 per day quota.
- **Instagram:** the API doesn't expose monetization eligibility, so Zonda only works from follower counts. Account Status or policy problems are visible only in the app.
- **Facebook:** Stars progress needs `META_PAGE_TOKEN`. The "30 consecutive days" rule is not tracked. Content Monetization and Threads bonuses are invite-only, so Zonda can't measure them.
- **AdSense:** it needs a paid custom domain, which conflicts with the $0 rule. That is the owner's decision.
- **GEO checks:** only Gemini with Google Search grounding is used (free). ChatGPT and Perplexity have no free API, so results are a proxy. Answers change from run to run, so look at the weekly trend, not single results.
- **HowTo:** Google no longer shows HowTo rich results. The schema is kept because assistants parse it.

## Owner checklist

1. Make sure the YouTube token has Analytics access. If health shows amber "Zonda: YouTube Analytics":
   1. On your PC, run `python youtube_auth.py`.
   2. Tick every permission on the Google consent screen.
   3. Copy the new refresh token into the GitHub secret `YT_REFRESH_TOKEN`: repo, then Settings, then Secrets and variables, then Actions, then `YT_REFRESH_TOKEN`, then Update.
2. Turn on 2-Step Verification on the Google account that owns the channel: myaccount.google.com, then Security, then 2-Step Verification. YPP requires it.
3. When the digest shows "Apply for … — steps inside", follow the steps in YouTube Studio or the Instagram app, then tap Approve to record that you applied.
4. Optional: if you want a public founder entity in AI answers, set `huayra.person_name` (and your profile links in `person_same_as`).
