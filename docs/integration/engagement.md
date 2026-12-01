# Engagement: comment replies and keyword DMs

Modules: `diablo/engage/comments.py`, `diablo/publish/guide_pdf.py`. Tests: `tests/test_engage.py`,
`tests/test_guide_pdf.py` (offline, mocked). Message wording: see `docs/integration/dm-templates.md`.

Every reel says *Comment "KEYWORD" and I'll send you the full guide*. This department finds those
comments and answers them: one **private reply** (a DM) with the guide link and an invite to reply
"PDF", plus a short public reply. When the person replies, Meta's 24-hour window opens and
`followups()` sends the printable guide PDF. People who DM us first get one welcome message.

## Public functions

| Function | Returns |
|---|---|
| `engage.run(guide_url_for=None, max_media=10) -> dict` | Summary: `comments, matches, replies, dms, question_replies, youtube_replies, errors: [str], needs_permission: str or None, permission_first_seen: bool, capped: bool` |
| `engage.summary_text(result) -> str` | Telegram line, e.g. `💬 12 new comments, 9 keyword matches, 9 replies, 9 DMs sent`, plus warnings |
| `engage.ensure_tables(conn)` | Creates `engagements` (run() calls it itself) |
| `comments.followups(guide_url_for=None) -> dict` | `conversations, pdfs, welcomes, errors: [str], needs_permission, permission_first_seen, capped` |
| `comments.followups_summary(result) -> str` | Telegram line, e.g. `📎 3 PDFs sent, 2 welcome DMs (5 open conversations)` |
| `comments.set_ice_breakers(questions=None) -> dict` | `{ok, questions, error, needs_permission}`; run once (and after changing `engage.ice_breakers`) |
| `guide_pdf.make_pdf(reel_id, force=False) -> Path` | Branded A4 PDF in `renders/pdf/` (cached until the guide .md changes) |
| `guide_pdf.attachment_id(reel_id) -> str` | Renders if needed, uploads once to Meta, reuses the stored `attachment_id` |
| `engage.match_keyword(text, keyword) -> bool` | Whole-word, case-insensitive match that ignores punctuation, emoji and accents |

`guide_url_for(reel_id) -> str | None` comes from the Guides department. If it returns `None`, the DM
says the guide is at the link in the bio.

What `run()` does:
- Looks at up to `max_media` reels with `status='posted'`, an `ig_media_id` and `posted_at` within
  `engage.lookback_days`. It reads `GET /{ig-media-id}/comments?fields=id,text,username,timestamp,from`
  and follows the cursor pages.
- Skips comments already in `engagements` and comments from our own account (`from.id == IG_USER_ID`
  or username `brand.instagram`).
- **Keyword match:** it sends the DM first (`POST /{page-id}/messages`, with
  `recipient={"comment_id": ...}` and `message={"text": ...}`), then posts the public reply
  (`POST /{comment-id}/replies`). If the DM went through, the public reply is a "Sent! Check your
  DMs 📩" style line (`engage.templates.public_reply`). If not, it is a "link in my bio" line, so the reply never claims a DM that
  wasn't sent. Templates are picked at random and never repeat back to back (the last one is stored
  in `kv`). Comments older than 7 days get only the public reply, because Meta closes the
  private-reply window after 7 days.
- **DM text** comes from `engage.templates.dm_with_link` (guide link + "reply PDF"). The Graph
  response's `recipient_id` (the person's IGSID) is stored in `dm_threads` so a reply can be matched
  later; if it is missing, the thread is keyed by username and re-keyed when the conversation shows up.
- **Other comments:** nothing happens unless `engage.reply_to_questions` is true. Then genuine
  questions that pass a spam filter (links, "check my page", crypto, f4f, 2 or more @mentions and so
  on) get a 1–2 sentence reply written by `llm.ask_json`. The LLM can still turn a comment down as
  spam or as not a question.
- **YouTube:** if `diablo.publish.youtube` has `list_recent_comments(video_id)` and
  `reply_to_comment(parent_id, text)`, keyword comments on reels with a `yt_video_id` get a public
  reply that contains the guide link. YouTube has no DMs. The module is imported lazily and skipped
  if it is missing. The comment dicts can carry `id`, `text`/`textOriginal`, `author`, and
  `is_owner`/`author_channel_id`; our own comments are skipped.
- **Rate limits:** every write counts toward `engage.max_actions_per_run`, and the module sleeps
  `engage.sleep_seconds` after each one. When the cap is hit, the comments it hasn't handled yet are
  not recorded, so the next run picks them up.
- **Errors** are saved per comment in `engagements.error` and listed in `errors`. If a DM fails with
  a permission error (Graph code 10/200/3/230/299, or a 403), the public replies still go out, the
  rest of the run stops trying DMs, and the result carries
  `needs_permission: "instagram_manage_messages"`. `permission_first_seen` is true only the first
  time (stored in `kv`) and resets after DMs work again.

What `followups()` does (all inside Meta's 24h window after the person's last message):
- Reads `GET /{page-id}/conversations?platform=instagram&fields=participants,updated_time,
  messages.limit(10){id,message,from,created_time}` (newest first, stops paging past 24h).
- **PDF:** someone in `dm_threads` with a guide (`reel_id`) who has written since we sent the link and
  hasn't had the PDF gets a `pdf_followup` line plus the file. The PDF is rendered once per reel
  (`guide_pdf.make_pdf`: guide site template + `style.css` + print CSS, fonts embedded from
  `remotion/public/fonts`, printed by Remotion's headless Chrome) and uploaded once with the
  Attachment Upload API (`POST /{page-id}/message_attachments`, `platform=instagram`, type `file`,
  multipart `filedata`, `is_reusable`). The `attachment_id` is kept in `guide_pdfs` and reused. The
  send is `POST /{page-id}/messages` with `{"attachment": {"type": "MEDIA_SHARE", "payload":
  {"attachment_id": ...}}}` as Meta's Instagram docs show; if Meta rejects that type (not a
  permission error) it retries once with `"type": "file"`. One PDF per guide per person.
- **Welcome:** someone not in `dm_threads` whose conversation has no message from us gets one
  `welcome_dm` (with the guide of a keyword they typed, else the newest guide). Existing contacts are
  recorded silently, so the first run doesn't greet the whole inbox.
- Writes count against `engage.followup_max_actions`; errors are listed per person. A missing
  permission stops the run and returns `needs_permission: "pages_messaging"` (`permission_first_seen`
  only once). A failed PDF render/upload leaves `pdf_sent=0`, so the next hourly run retries while
  the window is open.

Tables (created automatically): `dm_threads(igsid PK, username, reel_id, keyword, first_contact_at,
last_user_msg_at, pdf_sent, greeted)`, `guide_pdfs(reel_id PK, path, attachment_id, uploaded_at)`.

## Schedule and Telegram flow

- Diablo should call this from `hourly()`: `res = engage.run(guide_url_for=guides.url_for)`, then
  `fu = comments.followups(guide_url_for=guides.url_for)` (import `from .engage import comments`;
  `engage/__init__.py` doesn't re-export the new functions). Hourly runs keep replies quick and catch
  replies inside the 24h window.
- Send `comments.followups_summary(fu)` only when `fu["pdfs"]`, `fu["welcomes"]` or `fu["errors"]`
  is non-zero; on `fu["needs_permission"] and fu["permission_first_seen"]` send the same one-time
  permission note as for `run()`.
- Call `comments.set_ice_breakers()` once after the permissions below are added (e.g. a manual job,
  or on `_once("ice_breakers", <hash of the list>)`), and Telegram the result if `ok` is false.
- CI: GitHub Actions needs the headless Chrome Remotion uses. If the workflow already runs
  `npx remotion browser ensure` (or renders a reel) it's there; otherwise add that step, or set
  `REMOTION_BROWSER` to any Chrome/Chromium path (`google-chrome` on ubuntu-latest also works).
- Send `engage.summary_text(res)` to Telegram only when `res["comments"]` or `res["errors"]` is
  non-zero (or bundle it into the daily digest).
- If `res["needs_permission"] and res["permission_first_seen"]`, send the owner one message pointing
  to the manual steps below. No approval buttons are needed: replies are automatic.

## Settings (add to `config/settings.yaml`)

```yaml
engage:
  lookback_days: 7          # reels posted in the last N days (private replies expire 7 days after the comment)
  max_actions_per_run: 25   # API writes (DMs + replies) per run
  reply_to_questions: false # LLM-written replies to genuine questions
  sleep_seconds: 3          # pause after every write
  max_pages: 10             # comment pages (50 each) per reel
  followup_max_actions: 20  # DM writes (PDF line + file, welcomes, uploads) per followups() run
  conversation_pages: 4     # conversation pages (25 each) to scan
  templates: {}             # public_reply / dm_with_link / pdf_followup / welcome_dm lists, see dm-templates.md
  ice_breakers:             # up to 4, shown to first-time DM visitors
    - "Send me today's free guide"
    - "What do you post about?"
    - "How do I start with AI agents?"
```

## Env vars / secrets

- Existing: `IG_USER_ID`, `META_PAGE_TOKEN` (**required for DMs**: private replies need a *Page*
  token, and the user-token fallback won't work).
- Optional new: `META_PAGE_ID` (the Facebook Page ID). Without it the code calls `me/messages`, and
  `me` is the Page when the token is a Page token.
- Optional: `YT_CHANNEL_ID`, used to skip our own YouTube comments.
- Optional: `REMOTION_BROWSER` (path to headless Chrome) if Remotion's own download isn't found.

No new pip or npm dependencies (PDFs use Remotion's Chrome).

## Permissions (checked against Meta's docs, Nov 2026)

Instagram API with Facebook Login, Messenger Platform:
- Public comment replies: `instagram_basic`, `instagram_manage_comments`, `pages_show_list`,
  `pages_read_engagement`. **These are already granted.** Meta's reference adds that if your Page
  role came through a Business portfolio (Business Manager), the token also needs `ads_read` or
  `ads_management`.
- Private replies: `instagram_manage_comments` + **`pages_messaging`**. Instagram Messaging overall
  also lists **`instagram_manage_messages`** and **`pages_manage_metadata`** (with `instagram_basic`,
  `pages_show_list`, `business_management`). The Page token must belong to someone who can do the
  MESSAGING task on the Page (you, as admin, can).
- The Instagram account must allow API access to messages (step 6 below).
- **Status now:** `instagram_manage_messages` is granted; **`pages_messaging` and
  `pages_manage_metadata` are not yet.** Until they are, private replies, `followups()`, the PDF
  upload (Attachment Upload API lists `instagram_basic`, `instagram_manage_comments`,
  `instagram_manage_messages`, `pages_messaging`) and `set_ice_breakers()` fail with a permission
  error. The code then keeps doing public replies and reports `needs_permission`. Reading
  conversations may also need `read_page_mailboxes` on some setups; add it in step 3 if
  `followups()` reports a permission error after the others are granted.

## Manual steps for the owner

1. Open developers.facebook.com → **Tools → Graph API Explorer**.
2. Top right: **Meta App** = the Diablo app. **User or Page** = *User Token*.
3. Under **Permissions**, keep the 7 you have (`instagram_basic`, `instagram_content_publish`,
   `instagram_manage_insights`, `instagram_manage_comments`, `pages_show_list`,
   `pages_read_engagement`, `business_management`) and **add**: `instagram_manage_messages`,
   `pages_messaging`, `pages_manage_metadata`, and `ads_read` (only needed if comment replies fail
   with a permission error; harmless otherwise).
   If a permission isn't in the list, first add the **Messenger** product to the app:
   App dashboard → **Add product** → **Messenger** → *Set up*. Then do the same for
   **Instagram → API setup with Facebook login** if it isn't already there.
4. Click **Generate Access Token**. In the Facebook popup choose **Edit settings**, tick the
   **Let Agents Work** Page and **@letagentswork**, allow every permission, then **Save** / **Got it**.
5. Copy the token and swap it for long-lived ones exactly as before: save it as
   `META_SHORT_LIVED_TOKEN` (GitHub secret, or `.env` locally), then run the **Diablo manual**
   workflow with job **`setup-telegram`** (or `python -m diablo setup-telegram`). When the Telegram
   message arrives, replace the GitHub secrets **`META_PAGE_TOKEN`** and **`META_USER_TOKEN`** with
   the new values and delete the message. The old Page token does **not** gain the new permissions,
   so you have to replace it.
6. In the **Instagram app** on your phone (logged in as @letagentswork): **Settings and privacy →
   Messages and story replies → Message controls → Connected tools → turn on "Allow access to
   messages"**.
7. Test it: from an account that has a role on the app (see the limits below), comment the keyword
   on a recent reel and wait for the next hourly run.

## Known limits

- **No "greet every new follower".** The Instagram API has no new-follower event (webhook) and no
  follower list endpoint, so we can't detect or DM new followers. The closest we can do, and do:
  a one-time welcome DM when someone messages us first, ice breaker buttons for first-time
  visitors, and replies to comments.
- PDF delivery needs the person to reply (any message). If they never reply, they still have the
  link. Files go up to 25 MB (ours are ~200 KB); file names are ASCII-only (Meta rejects others).
- Ice breakers show in the Instagram app only (not on desktop), max 4.

- **Development mode (Standard Access) is the big one.** Meta says: *"Standard Access apps can only
  access data for people who have a role on the app."* In practice, **DMs reach only commenters
  who are admins, developers or testers of the app.** Ordinary viewers' comments make the DM fail.
  Those comments are recorded, get the "link in my bio" public reply, and come back as
  `needs_permission`. Public comment replies on our own reels work in development mode.
  The same applies to `followups()`: PDFs and welcome DMs only reach people with a role on the app
  until App Review grants Advanced Access.
- **DMs to real followers need App Review** for **Advanced Access** to `instagram_manage_messages`
  and `pages_messaging` (plus `instagram_manage_comments`), and the **Human Agent** feature, which
  Meta lists as required for private replies. App Review costs nothing but takes effort: Business
  Verification, a privacy policy URL, a screencast of the flow, and switching the app to Live. Meta
  also requires a way for people to reach a human. Your normal Instagram inbox covers this, and the
  DM tells people they can reply there.
- Meta allows **one private reply per comment**, **within 7 days** of the comment. The DM lands in
  the person's Requests folder if they don't follow you, and further messages are only possible
  within 24 hours after they reply.
- Public replies can only go on top-level comments, not on hidden comments or Live comments.
- Links in Instagram comments are not clickable, so the guide link only goes in the DM. YouTube
  replies include the link as text.
- Messaging has its own rate limits. The per-run cap (25 writes) and the 3 s pause keep us far below
  them. The Graph comments endpoint is polled, not webhook-driven: GitHub Actions has no public URL
  for webhooks, and Meta's docs recommend webhooks for very high volume.
