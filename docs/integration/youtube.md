# YouTube Shorts publishing (`diablo/publish/youtube.py`)

Uploads approved reels to YouTube @LetAgentsWork as Shorts through the YouTube Data API v3, using plain
`requests` and an OAuth refresh token. It also exposes stats and comment helpers for analytics and engagement.
YouTube turns a video into a Short when it is square or vertical and **3 minutes or shorter**. Our 9:16 reels of about 45 s qualify.
The module also adds `#Shorts` to the description.

## Public functions
| Function | Returns | Notes |
|---|---|---|
| `build_metadata(reel_row, guide_url=None) -> (title, description, tags)` | strings + list | Title from `script_json.title` (falls back to hook/keyword), cut to 100 chars on a word boundary. Description = caption + `Comment "KEYWORD" on Instagram @letagentswork for the free guide.` (+ `Or grab it here: <guide_url>` if given) + hashtags with `#Shorts` first (YouTube shows the first 3 above the title). Tags = hashtags without `#` + brand tags, 500-char total limit. `<` and `>` are stripped because YouTube rejects them. |
| `upload_short(video_path, title, description, tags, made_for_kids=False, privacy="public", category_id="28", synthetic_media=False, chunk_size=8 MiB) -> video_id` | str | Resumable chunked upload. Retries 5xx/429/dropped connections from the last byte YouTube confirmed, honours `Retry-After`, refreshes the token on 401 and restarts once if the session expired (404). Category 28 = Science & Technology. |
| `publish(reel_row, guide_url=None, privacy="public") -> video_id` | str | Convenience wrapper: `build_metadata` + `upload_short(row["video_path"], ...)`. It does **not** write to the DB, so the lead sets `reels.yt_video_id`. |
| `set_thumbnail(video_id, image_path) -> bool` | True/False | JPEG/PNG, up to 50 MB, 9:16 is fine. Returns `False` (logged, no exception) on 403 (channel not verified), 400/404/409 (video still processing) and 429. |
| `video_stats(video_ids) -> {id: {"views","likes","comments"}}` | dict | `videos.list part=statistics`, 50 ids per call (1 unit each). Unknown or deleted ids are left out. |
| `list_recent_comments(video_id, max_results=50, page_token=None) -> list[dict]` | `[{id, thread_id, author, author_channel_id, text, published_at, like_count, reply_count, can_reply}]` | Newest first, plain text. Returns `[]` if comments are disabled. `id` is the top-level comment id. |
| `reply_to_comment(parent_id, text) -> comment_id` | str | Replies as the channel (`comments.insert`, 50 units). |
| `access_token(force=False)`, `api(method, path, params, body)`, `YouTubeError(.status, .reason, .data)` | | Low-level helpers. The token is cached for the run. `api()` can call any v3 endpoint. |

`youtube_auth.py` is the one-time helper the owner runs on his PC to get the refresh token. Steps are below.

## When Diablo should call it
- **Post time (19:00 IST, after the Telegram Approve tap)**, right after `instagram.publish_reel(...)`:
  ```python
  from diablo.publish import youtube
  try:
      vid = youtube.publish(row, guide_url=None)   # pass the guide's public URL once one exists
      # UPDATE reels SET yt_video_id=? ...
      telegram.send(f"▶️ YouTube Short live: https://youtube.com/shorts/{vid}")
  except youtube.YouTubeError as e:
      telegram.send(f"⚠️ YouTube upload failed: {e}")   # IG post stays; retry next run
  ```
  Keep YouTube failures from blocking Instagram. If `settings.youtube.set_thumbnail` is on and a cover exists,
  call `youtube.set_thumbnail(vid, cover_path)` **5 to 10 minutes later** (for example in the next hourly run),
  because Shorts thumbnails only work once processing is done.
- **Daily (analytics)**: `video_stats([...all yt_video_id...])` in one batch.
- **Hourly (engagement)**: `list_recent_comments(vid)` for reels from the last ~7 days, then `reply_to_comment(c["id"], text)`.
  Each reply costs 50 units, so cap it at about 100 replies a day (see quota).

## Secrets / settings / deps
- GitHub secrets (add them to the workflow `env:` blocks): `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`.
- Suggested `settings.yaml` block (code defaults match):
  ```yaml
  youtube:
    enabled: true
    privacy: public          # public | unlisted | private
    category_id: "28"        # Science & Technology
    set_thumbnail: false     # true once the channel is phone-verified
    guide_url: null          # e.g. "https://letagentswork.com/guides/{keyword}" (lead formats it)
  ```
- No new dependencies (`requests` + stdlib only, no google client libs).

## Quota and limits (checked against Google's docs, 28 Nov 2026)
- The default project quota is **10,000 units/day**, reset at midnight Pacific (13:30 IST).
- **Uploads**: on 4 Dec 2025 Google cut the cost of an upload from about 1,600 units to about 100. Since 1 Jun 2026,
  `videos.insert` has its **own bucket of 100 calls/day** and does not use the 10,000. One Short a day is nowhere near either limit.
- `videos.list` 1, `commentThreads.list` 1, `comments.insert` 50, `thumbnails.set` 50 units.
  Replies are the main cost: 100 replies = 5,000 units.
- Title: 100 characters. Description: 5,000 bytes. Tags: 500 characters in total. The module enforces all three.
- Custom thumbnails need a **phone-verified channel**. Shorts thumbnails via the API are supported only since 3 Nov 2026,
  and only after processing finishes. Without verification `set_thumbnail` returns False and YouTube picks a frame.
- Google's current `videos.insert` docs say uploads from unverified API projects are **not** forced to private.
  If a test upload ever comes out locked as "Private", that is the old audit rule. Tell the lead: the fix is Google's
  free "YouTube API Services audit" form. No code change is needed.
- `containsSyntheticMedia` defaults to False. Our flat motion graphics and owl mascot are not realistic, so no disclosure is needed.
  Set it to True for any video showing realistic AI-made people or events.
- Refresh tokens from a **published** consent screen do not expire after 7 days. They still stop working if the owner
  revokes access, if they go unused for 6 months, or after 100 newer tokens for the same client.
  When that happens, `access_token()` raises `YouTubeError` with reason `invalid_grant`. Rerun the helper and update the secret.

## Manual steps for the owner (one time, about 10 minutes)
**A. Google Cloud (signed in as letagentswork@gmail.com)**
1. Open https://console.cloud.google.com/ and pick the Let Agents Work project in the project selector at the top.
2. Go to **APIs & Services → Library**. Search **YouTube Data API v3** → **Enable**. Go back, search **YouTube Analytics API** → **Enable**.
3. Go to **APIs & Services → Credentials**. Under *OAuth 2.0 Client IDs*, check for a client of type **Desktop**.
   If there is none: **+ Create credentials → OAuth client ID → Application type: Desktop app**, name it `diablo-desktop`, **Create**.
4. Click the Desktop client and **Download JSON**. Save it as `client_secret.json` (keep it private, never commit it).
   The same page shows the *Client ID* and *Client secret* for step C.
5. (Check) **Google Auth Platform → Audience** should say *Publishing status: In production*. If the app is unverified,
   that is fine for your own account. You will just see a warning screen in step B.

**B. Get the refresh token on Windows**
1. Install Python if `python --version` fails in PowerShell: get it from https://www.python.org/downloads/ and **tick
   "Add python.exe to PATH"** in the installer, or run `winget install Python.Python.3.12`. Reopen PowerShell.
2. Run `pip install requests`.
3. Get the repo on the PC (GitHub → **Code → Download ZIP**, then unzip), or copy just `diablo/publish/youtube_auth.py`.
   It has no other imports.
4. In PowerShell, inside the repo folder, run: `python -m diablo.publish.youtube_auth C:\path\to\client_secret.json`
   (or `python youtube_auth.py client_secret.json` if you copied only that file; without a path it asks for the ID and secret).
5. The browser opens. Sign in with the account that owns the **Let Agents Work** YouTube channel, and choose that channel if
   it asks (brand channels show up as a separate entry). On "Google hasn't verified this app", click **Advanced → Go to … (unsafe)**,
   which is safe because it is your own app. **Tick every permission box → Continue.**
6. The terminal prints `YT_REFRESH_TOKEN` once. Copy it. If it says no refresh token came back, remove the app at
   https://myaccount.google.com/permissions and run it again.

**C. Add the GitHub secrets**
1. Open the repo on GitHub → **Settings → Secrets and variables → Actions → New repository secret**.
2. Add `YT_CLIENT_ID`, `YT_CLIENT_SECRET` (from A.4) and `YT_REFRESH_TOKEN` (from B.6), one secret each. Paste the values with no quotes or spaces.

**D. (Optional) Verify the channel** so `set_thumbnail` works: open https://www.youtube.com/verify while signed in to the
channel, enter a phone number and type in the code. This also unlocks videos longer than 15 minutes and live streams.
It does not change the 100-character title limit.
