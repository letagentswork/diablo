# Carousels & Stories

Turns each reel into a save-worthy IG carousel (6-8 slides, 1080x1350) and a 4-frame story arc
(1080x1920) in the reel's brand style and light/dark theme. Owner approves on Telegram; Diablo posts at the slot.

## Files
- `remotion/src/stills/` (`types.ts`, `parts.tsx`, `CarouselSlide.tsx`, `StorySlide.tsx`, `entry.ts`) + `remotion/src/StillsRoot.tsx`
- `diablo/production/carousel.py`, `diablo/publish/ig_images.py`, `tests/test_carousel.py`

## Root.tsx (optional, only for Remotion Studio preview)
Rendering does **not** need it: `carousel.py` renders through its own entry `src/stills/entry.ts`.
To see the slides in Studio, add the import and wrap Root's return in a fragment:
```tsx
import { StillsCompositions } from "./StillsRoot";
export const Root: React.FC = () => (<><Composition id="Reel" ... /><StillsCompositions /></>);
```
Compositions: `CarouselSlide` (Still 1080x1350), `StorySlide` (Still 1080x1920), and `CarouselDeck` / `StoryDeck`
(1 frame per slide, so a whole deck renders in ONE `remotion render --sequence` call, about 15 s).

## Public functions (`diablo.production.carousel`)
| Function | Returns |
|---|---|
| `make(reel_id, kind, preview=True) -> int` | `kind` is `"carousel"` or `"story"`. Plans, renders, saves and sends the Telegram preview. Returns the `extra_id`. |
| `plan_carousel(reel_id) -> dict` / `plan_stories(reel_id) -> dict` | `{extra_id, reel_id, kind, theme, slides[...], caption?}` (LLM `ask_json`, tier smart; stored as `planned`) |
| `render_carousel(plan, theme, out_dir) -> list[Path]` / `render_stories(...)` | JPEGs `slide-01.jpg…` / `story-01.jpg…` |
| `send_preview(extra_id)` | `telegram.send_photos` album, then `telegram.send` with `xapprove:<id>` / `xreject:<id>` buttons |
| `on_action(type, extra_id) -> str` | Handles a tap and returns the reply text to send. Approve sets `due_at`. |
| `post_due(at=None) -> list[int]` | Publishes approved extras whose slot has come. Stories wait until their reel is `posted`. |
| `wants_carousel(day=None) -> bool` | True on `extras.carousel_days` (IST) |
| `ensure_tables(conn)` | Creates `extras(id, reel_id, kind, status, plan_json, paths_json, ig_media_ids, due_at, created_at, updated_at)`. I added `due_at` to the spec'd columns for scheduling. |

`diablo.publish.ig_images`: `publish_carousel(image_paths, caption, hoster=None) -> media_id`,
`publish_story(image_path, hoster=None) -> media_id`, `publishing_quota() -> dict`.

Statuses: `planned → rendered → awaiting_approval → approved → posted`. A reject sets `rejected`, and an API error sets `failed`.

## Wiring (lead)
1. **After a reel is sent for approval** (or right after `produce`), in `daily`:
   `if s.get("extras",{}).get("stories", True): carousel.make(reel_id, "story")`, and
   `if carousel.wants_carousel(): carousel.make(reel_id, "carousel")`.
   Wrap each call in try/except so a failure never blocks the reel.
2. **In `hourly()` → poll loop.** `telegram.poll()` already parses `xapprove:7` into `{"type": "xapprove", "reel_id": 7}`.
   Note that `reel_id` here holds the **extra id**.
   `if t in ("xapprove", "xreject"): telegram.send(carousel.on_action(t, a["reel_id"]))`.
3. **Every `hourly()` run:** `carousel.post_due()`. Report the posted ids, and `failed` rows, to Telegram.

Schedule: the carousel posts at **13:00 IST the day after its reel**. Stories post **30 min after the reel goes live**
(all frames back to back, in order). Approving after the slot has passed posts on the next hourly run.

## settings.yaml (add)
```yaml
extras:
  carousel_days: [tue, thu, sat]   # make a carousel from the day's reel on these days
  carousel_time: "13:00"           # IST, day after the reel
  stories: true                    # story arc for every reel
  story_delay_min: 30
```
Optional env var/secret: `META_PAGE_ID`. If it is not set, the Page id is read from `GET /me` with the Page token.
No new pip or npm dependencies.

## Why images go through the Facebook Page (checked against Meta docs, v27.0)
- Image containers (feed, carousel item, `media_type=STORIES`) only accept `image_url`. Meta cURLs it, so it must be
  **public**. It must be a **JPEG of 8 MB or less**. Feed aspect ratio is 4:5 to 1.91:1, and stories should be 9:16.
- `upload_type=resumable` (rupload) is documented **for video only** (REELS / VIDEO / video carousel items). There is
  no binary upload for images.
- The $0 host with no new accounts is the linked Facebook Page. `POST /{page-id}/photos` with `published=false`
  stores the photo unpublished: it never shows on the Page, and Facebook deletes it after about 24 h. `GET /{photo-id}?fields=images`
  gives the fbcdn URL, which is passed as `image_url`. We delete the temp photo right after the post publishes.
  You can pass your own `hoster(path) -> url` to swap the host later.
- A carousel counts as 1 post toward the **100 API posts / 24 h** limit. Each story frame counts as 1.

## Manual steps for the owner (needed once: add `pages_manage_posts`)
The Page photo upload needs **`pages_manage_posts`**, which is not granted today. `pages_read_engagement` and
`pages_show_list` are already granted. The app is in development mode and you are its admin, so **App Review is not needed**.
1. Go to developers.facebook.com → **My Apps** → your Diablo app → **Use cases** (or **App settings → Permissions**).
   Check that `pages_manage_posts` is listed and can be added. In dev mode admins can use it without review.
2. Open **Tools → Graph API Explorer**. Select your app. Under **User or Page**, choose *Get User Access Token*.
3. Under Permissions, tick everything you already use (instagram_basic, instagram_content_publish,
   instagram_manage_insights, instagram_manage_comments, pages_show_list, pages_read_engagement,
   business_management) **plus `pages_manage_posts`**. Click **Generate Access Token**.
4. In the Facebook popup choose **Edit settings**, tick the **Let Agents Work** Page and **@letagentswork**, and continue.
5. Copy the token into `.env` as `META_SHORT_LIVED_TOKEN`, then run `python -m diablo setup-meta` (or `setup-telegram`).
   This saves a new non-expiring Page token, which now carries `pages_manage_posts`. Update the GitHub secrets
   `META_PAGE_TOKEN` / `META_USER_TOKEN` with the new values.
6. Check it: Explorer → `GET me/permissions` should list `pages_manage_posts` as `granted`.

## Known limits
- **No stickers by API.** Link, poll, question and mention stickers cannot be added to API-published stories. The poll
  frame is therefore a visual "Which one? Reply A or B", and replies arrive as DMs. The teaser says "New reel on my
  profile" instead of a link sticker. If you want a real poll, add it by hand in the app.
- Story frames are published one by one. If frame 3 fails, frames 1-2 stay up and the row is marked `failed`.
- Container processing is polled every 5 s, up to 5 min per container.
- Not yet verified live: the container has no Graph access, so the real Page upload → `image_url` hand-off has not
  run. The fbcdn URLs are public and signed, which is the common pattern, but test with one carousel first.
