# Chiron — distribution (cross-posting)

Takes each reel Instagram has published and puts it on Facebook (Page Reel), Threads and Bluesky.
LinkedIn and X adapters exist but are off by default; Reddit only gets drafts that the owner posts by hand.

## Files
- `diablo/growth/chiron.py`: agent, captions, approvals, retries, metrics, reporting
- `diablo/growth/platforms/`: `base.py` (HTTP + retries), `facebook.py`, `threads.py`, `bluesky.py`, `linkedin.py`, `x.py`, `reddit.py`
- `tests/test_chiron.py`: 11 offline tests, all HTTP mocked

## Public functions
| Function | Returns / does |
|---|---|
| `tick() -> list[str]` | Every 2 h. Finds reels that are `posted` with an `ig_media_id` and were posted in the last 3 days. For each one it writes captions (one `ask_json`, cached in kv) and queues **one** approval `chiron.crosspost`. It also retries failed and waiting rows (3 tries at most), refreshes the Threads token once a week and pulls metrics once a day. |
| `morning() -> str` | e.g. `Chiron: reel #8 on 3 platforms · Threads waiting for THREADS_TOKEN` |
| `sheet_tab()` | `("Cross-posts", [Reel, Platform, Status, URL, Posted at, Tries, Metrics, Note], rows)` |
| `health() -> list[dict]` | Amber for a missing secret, a Threads token that expires within 10 days, X switched on (it is paid), or a row that failed 3 times. Red when the Threads token has expired. |
| `adapt(reel_id, platform, link=None) -> {"text","hashtags","link"}` | The final caption, kept within the platform's limit. Adds an `Ad · ` prefix and `#ad` when the script or plan has `sponsored`/`sponsor`. The link goes in the text on Facebook, Bluesky and LinkedIn. On Threads it is a `link_attachment` (text posts only), and X never gets a link. |
| `crosspost({"reel_id","platforms"})` | Registered action `chiron.crosspost`. Posts to each platform, is idempotent (a posted row is never posted again) and never raises when one platform fails. |
| `reddit_draft({"reel_id","drafts"})` | Registered action `chiron.reddit_draft`. Only marks the drafts as handed over. The full drafts are in the approval `detail`. |
| `post_one(reel_id, platform)`, `collect_metrics(force=False)` | For manual use and debugging. |

Table `crossposts(reel_id, platform, remote_id, url, status pending|waiting|posted|failed|draft, error, attempts, metrics_json, posted_at, updated_at)`, unique on (reel_id, platform).

**Flow:** the IG reel is posted, then the next `tick` queues "Cross-post reel #N to Facebook, Threads, Bluesky" (Review each shows every caption). On Approve, `crosspost` runs. A platform whose secret is missing becomes `waiting` and posts by itself on the first tick after the secret is added.

**Video source:** `reels.video_path`, through `media.restore()`, is uploaded to Facebook and Bluesky. Threads only accepts a public URL, so it gets the IG reel's own CDN `media_url`, fetched fresh at post time. Facebook falls back to that URL (`file_url`) when the file is gone. Bluesky falls back to a link card with the IG thumbnail when the video upload fails. **Link:** the guide page (`guides.url_for`), otherwise the IG permalink.

**Wiring:** `team.py` already lists `diablo.growth.chiron`. Nothing else is needed.

## Settings (add to settings.yaml)
```yaml
chiron:
  enabled: true
  platforms: [facebook, threads, bluesky]   # phase 2: add linkedin, reddit (drafts); x is PAID
  auto_after_approval: false   # true = no extra digest item; cross-posts ride on the reel's approval
  max_attempts: 3
  lookback_days: 3
  metrics_days: 30
  reddit_subreddits: [AI_Agents, automation, nocode]
  linkedin_version: "202610"   # LinkedIn-Version header (YYYYMM, keep it within the last 12 months)
```

## Env vars / GitHub secrets
`META_PAGE_TOKEN` (exists, but needs new permissions), optional `META_PAGE_ID` (otherwise read once from `GET /me` and kept in kv), `THREADS_TOKEN`, `THREADS_USER_ID` (optional), `BSKY_HANDLE`, `BSKY_APP_PASSWORD`. Phase 2: `LINKEDIN_TOKEN`, `LINKEDIN_PERSON_URN` (optional), `X_ACCESS_TOKEN`.
The workflow must pass them to the job's env. No new dependencies (`requests`, plus Pillow for the LinkedIn PDF).

## Known limits (honest)
- **Facebook:** Page Reels must be 3–90 s and 9:16 (ours are about 45 s). The limit is 30 API reels per Page per 24 h. Today's Page token lacks `pages_manage_posts`, so posting fails until step 1 below is done. The app is Live with Standard Access, which covers **your own Page** because you hold a role on the app. You do not need App Review unless the app should post to other people's Pages. Metrics (`video_insights`) need `read_insights`. Without it you get only likes and comments.
- **Threads:** text up to 500 chars, 250 posts per 24 h, video up to 5 min at a public URL. The long-lived token lasts 60 days. Chiron refreshes it weekly and stores it in the kv table, so **the refresh only sticks if `data/diablo.db` persists between runs**, as it already must for the other agents. If the DB is lost, the secret's token expires 60 days after you made it, and then you make a new one (health turns amber or red).
- **Bluesky:** 300 graphemes. Video upload needs a **confirmed email** on the account, and videos may be at most 3 min / 100 MB within a daily upload quota. A failed video becomes a link-card post (noted in the Sheet). Metrics come from the public AppView: likes, reposts, replies and quotes.
- **LinkedIn (off):** "Share on LinkedIn" gives `w_member_social` for your personal profile. A PDF document post (the carousel) is tried first, but the Documents API is documented under Community Management, so it may be refused. In that case Chiron posts text plus a link through `/v2/ugcPosts`. Company Page posting needs Community Management API approval and is not built. Tokens last 60 days with no refresh token for self-serve apps. Member analytics are restricted, so this platform has no metrics.
- **X (off): not free.** Since Feb 2026 the X API is pay-per-use only: about $0.015 per post, $0.20 if the post contains a URL, and no free tier. The adapter strips links and stays off. Health shows amber if it is ever switched on.
- **Reddit:** never posted automatically. Drafts are value-first with no links unless a sub allows them. Re-check each sub's rules before posting.

## Manual steps for the owner
1. **Facebook Page posting** (5 min)
   1. developers.facebook.com → My Apps → your Diablo app → **Use cases** → "Manage everything on your Page" → **Customize** → Permissions → **Add** `pages_manage_posts` and `read_insights` (`pages_read_engagement` and `pages_show_list` are already there).
   2. Open **Tools → Graph API Explorer**, select the app, choose "User Token" and add `pages_manage_posts` and `read_insights` to the existing permissions. Click **Generate Access Token**. In the Facebook popup choose **Edit settings** and tick the Let Agents Work Page and @letagentswork.
   3. Copy the token into `.env` as `META_SHORT_LIVED_TOKEN` and run `python -m diablo setup-meta`. Then update the GitHub secrets `META_PAGE_TOKEN` and `META_USER_TOKEN` with the new values from `.env`.
2. **Threads** (10 min)
   1. Make sure @letagentswork has a Threads profile. Open Threads with your Instagram login if it doesn't.
   2. developers.facebook.com → **Create app** → use case **"Access the Threads API"**. Meta doesn't let Threads share an app with other use cases, so this is a separate app.
   3. Use cases → Access the Threads API → **Customize** → add `threads_basic`, `threads_content_publish` and `threads_manage_insights`.
   4. **App roles → Roles → Add people → Threads Tester** → enter `letagentswork`. In the Threads app, accept it under Settings → Account → Website permissions → **Invites**.
   5. Use cases → Access the Threads API → **Settings → User Token Generator** → **Generate access token** for letagentswork (this is a long-lived 60-day token).
   6. Add the GitHub secret `THREADS_TOKEN`. `THREADS_USER_ID` is optional, because Chiron reads it from `/me`. The app can stay in development mode because you are a tester of your own account.
3. **Bluesky** (3 min)
   1. Sign up at bsky.app (for example `letagentswork.bsky.social`) and **confirm the email**, which video upload requires.
   2. Settings → Privacy and security → **App passwords** → Add → name it "Diablo" → copy it.
   3. Add the GitHub secrets `BSKY_HANDLE` (the handle) and `BSKY_APP_PASSWORD`. Never use your main password.
4. **LinkedIn (later)**
   1. linkedin.com/developers → Create app. LinkedIn requires a Company Page to link it to, and an Offdefault Page works.
   2. Products → request **Share on LinkedIn** and **Sign In with LinkedIn using OpenID Connect** (both are instant).
   3. Docs and tools → **OAuth Token Tools** → create a token with `openid profile w_member_social` → GitHub secret `LINKEDIN_TOKEN`. Repeat every 60 days.
   4. Add `linkedin` to `chiron.platforms`.
5. **Reddit (later):** add `reddit` to `chiron.platforms`. Drafts arrive in the digest and you post them yourself.

## Owner checklist
1. Add `pages_manage_posts` and `read_insights` to the Meta app, make a new token, run `setup-meta` and update `META_PAGE_TOKEN` (step 1).
2. Create the Threads app and tester, generate a token, and save it as `THREADS_TOKEN` (step 2).
3. Create a Bluesky account, confirm the email, make an app password, and save `BSKY_HANDLE` and `BSKY_APP_PASSWORD` (step 3).
4. Later, optional: LinkedIn token (step 4) and Reddit drafts (step 5). Leave X off, because it costs money.
