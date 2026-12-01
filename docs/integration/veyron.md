# Veyron: long-form YouTube videos

Veyron makes one 6 to 10 minute YouTube deep-dive a week. It starts from the best reels, renders the video chapter by chapter over several runs, and asks the owner for approval. After approval it uploads to YouTube, asks chiron to cross-post a teaser, and asks diablo for 2 or 3 Shorts/Reels cut from the strongest chapters.

Files:
- `diablo/growth/veyron.py`: the agent and its contract.
- `diablo/growth/veyron_parts/studio.py`: voice, Remotion render, ffmpeg join and PIL thumbnail.
- `remotion/src/LongForm.tsx`: the 16:9 composition.
- `remotion/src/longform/{parts.tsx,Composition.tsx,entry.ts}`.
- `tests/test_veyron.py`.

## Flow (table `longform`, one row per ISO week)
1. **topic** (`plan_week`, once a week). Veyron picks the top reel from `senna.per_reel()`, ranked by revenue, then leads, then views. If senna is unavailable it falls back to `reels.insights_json` views. A topic the owner set through the bus overrides this. Veyron then posts `huayra` the subject **`seo youtube`** with payload `{title, script}`. Huayra's reply (`keyword, title, tags`) is stored in `seo_json`. No new week is planned while a video is still in production.
2. **planned → producing** (`maybe_outline`). This runs once huayra has answered, or after `huayra_wait_hours`. It makes ONE `llm.ask_json` call that returns title options, keywords, tags, description, thumbnail text, 6-10 chapters (each made of 3-5 scenes of narration + accent + visual from `motion.CATALOG`) and `clip_chapters`. `clean_outline` checks every visual with `motion.clean_visual`. Only the very last scene gets the CTA.
3. **producing** (`produce`). This runs at most once every `produce_every_hours` (20). Veyron bundles Remotion once per run and renders chapters until `max_render_minutes_per_run` (25) would be exceeded. The estimate uses the measured speed, kept in kv `veyron:speed`. Each chapter is Kokoro voice → `LongForm` 1920x1080 → `renders/longform/lf-NNN/ch-XX/chapter.mp4` → `media.put`. The next run restores finished chapters with `media.restore` and continues. A chapter that fails keeps the others and is retried in the next session.
4. **awaiting_approval** (`finish`). The chapters are joined with ffmpeg (video copied, audio re-encoded to AAC). Veyron makes a 1280x720 thumbnail and queues `ledger.queue_approval("veyron", "veyron.publish", "Publish long video '<title>' (8:42)", detail = titles + outline + description + thumbnail text)`.
5. **posted** (`publish`, the registered `veyron.publish` action):
   - `upload_long()` does a resumable upload of a regular video (no `#Shorts`), with chapter timestamps in the description. It reuses the `youtube._start_session/_send/_tags/_clean` helpers. `diablo/publish/youtube.py` was **not** edited.
   - `youtube.set_thumbnail()` sets the thumbnail. If that fails, for example because the channel is not verified, the upload still stands and the row gets a note.
   - Veyron sends `bus.post → chiron "cross-post teaser"` with `{url, title, youtube_id, thumbnail, description, kind:"longform_teaser"}`.
   - Veyron sends `bus.post → diablo "make reel"` with `{topic, source:"longform", chapter, longform_id, youtube_url, notes}` for 2-3 chapters. These go through the normal reel pipeline and approval.
   - When `veyron.instagram: true`, the video is also posted as an Instagram reel. The API allows up to 15 min, but a 16:9 video shows letterboxed, so this is off by default.
   - If the owner rejects the approval, the row becomes `rejected`.

## Contract (for team.py)
Add `"veyron": "diablo.growth.veyron"` to `AGENTS`, before valkyrie.
- `tick() -> list[str]` runs every 2-hour check. It is cheap except during the once-a-day render session, which can take up to about 25 min plus about 1 min of voice and setup. **Give the workflow a timeout ≥ 40 min**, or move rendering into its own job (see below).
- `morning() -> str`, e.g. "Veyron: 'Build an AI email agent' rendering, 4/8 chapters".
- `sheet_tab()` returns the "Long videos" tab: #, Week, Title, Status, Chapters, Length, Render min, YouTube, Topic from, Note.
- `health()` reports the YouTube secrets, ffmpeg/npx, the media store, render minutes this month and the latest errors.
- `on_message(msg)`:
  - `long video idea` with payload `{topic}` sets next week's topic. Without a topic it answers with the top 3 ideas.
  - `status` answers with the status line.
  - Replies from huayra are stored as SEO input.
- Other entry points: `plan_week(force=False)`, `produce(lf_id, budget_minutes=None)`, `publish({"longform_id": id})`, `status_line()`.
- Optional separate workflow (recommended): `python -c "from diablo.growth import veyron; r=veyron._active(); print(veyron.produce(r['id'], 50) if r and r['status']=='producing' else 'idle')"` once a day with `timeout-minutes: 60`. Set `produce_every_hours` high (e.g. 9999) so that tick() never renders.

## Remotion
`LongForm` reuses `VISUALS`, `theme`, fonts, Background, Orbit and the reel's word/beat logic (`motion.build_props`). The reel stage (1080 wide, y 640-1540) is shifted into the right half at 86% scale. The left half shows the narration phrase by phrase, with pink serif accents. Each chapter opens with a 1.6 s title card (big pink chapter number, title, Orbit) and a diagonal wipe. Chapter pips and a progress bar sit at the bottom. The SVG grain was left out on purpose because it roughly doubles render time at 1080p; the vignette is kept.

Veyron renders through its **own entry** `src/longform/entry.ts`, so Root.tsx does not need to change. To list the composition in Studio, the lead may add these lines to `remotion/src/Root.tsx`:
```tsx
import { LongFormComposition } from "./longform/Composition";
// inside the fragment Root returns (wrap the existing <Composition id="Reel" .../> in <>...</> if needed):
<LongFormComposition />
```

Smoke test (2026-11-30, this container, 2 vCPU shared with other agents' renders, load avg about 6):
- One 10.5 s chapter rendered in 69 s, which is **≈9 s of video per render minute**.
- Bundling once took 7.5 s. Kokoro voice plus setup took about 20 s.
- Rendering without a prebuilt bundle costs about 30 s more per chapter, which is why Veyron bundles once per run.
- An 8 min video is about 55 render minutes, i.e. 2-3 daily sessions. About 4 videos a month is about 250 Actions minutes.
- Output: `out/longform_chapter_test.mp4`. Thumbnail sample: `out/longform_thumb_test.jpg`.

## Settings (add to config/settings.yaml; these are the defaults)
```yaml
veyron:
  enabled: true
  max_render_minutes_per_run: 25
  produce_every_hours: 20        # one render session a day
  monthly_render_minutes: 400    # health turns amber above this
  chapters_min: 6
  chapters_max: 10
  target_minutes: 8
  theme: light                   # light | dark
  intro_seconds: 1.6
  huayra_wait_hours: 20
  clips: 3
  crf: 23
  concurrency: null              # Remotion --concurrency
  entry: src/longform/entry.ts
  speed_guess: 9.0               # s of video per render minute until measured
  privacy: null                  # null = youtube.privacy
  instagram: false
```
No new env vars or secrets: Veyron uses the existing `YT_CLIENT_ID/SECRET/REFRESH_TOKEN` and `GITHUB_TOKEN` (media store). No new pip or npm dependencies (Remotion, Kokoro, ffmpeg and Pillow are already in use). The workflow needs Node + `npm ci` in `remotion/` and ffmpeg, which the reel job already has.

## Known limits (checked 2026-11-30)
- **YouTube length:** unverified accounts can upload up to **15 min**. Veyron targets 6-10 min, so this is fine. Custom thumbnails (`thumbnails.set`) also need a phone-verified channel; until then the thumbnail is skipped and noted.
- **YouTube quota:** an upload is about 100 units and thumbnails.set is 50 units, against the default 10,000 units a day. A weekly video is negligible.
- **YouTube Partner Program:**
  - Today: 1,000 subscribers plus either 4,000 public long-form watch hours in 12 months or 10M Shorts views in 90 days. Shorts-feed watch time does not count toward the 4,000 hours, which is why long-form matters.
  - YouTube announced on 2026-08-10 that **from 2027-02-01 new applicants need 8,000 watch hours in 365 days or 20M Shorts views in 90 days**. Channels already in YPP keep their place.
- **Instagram:** the Graph API reel publishing doc gives 3 s to 15 min for REELS. Meta's community answers and older docs still say 90 s for Facebook Reels. Instagram has no separate long-video product, so a long 16:9 video posts as a letterboxed reel. That is why `instagram: false` is the default, and the "make reel" cut-downs are the Instagram path.
- **AI voice:** uploads set `containsSyntheticMedia: true`, which is YouTube's disclosure flag for realistic AI-generated content.
- **Render cost:** CPU rendering is the main cost. If minutes get tight, lower `target_minutes`, raise `produce_every_hours`, or set `crf` higher (a higher crf only shrinks the file, it does not speed up rendering).

## Owner checklist
1. Nothing new is needed if YouTube upload already works (YT_ secrets set).
2. Optional, recommended: verify the YouTube channel by phone. Go to https://www.youtube.com/verify, sign in as the channel owner, choose text or call, and enter the code. This unlocks custom thumbnails and videos over 15 min. Then set `youtube.set_thumbnail: true`.
3. Each week, tap **Approve** on "Publish long video '…' (m:ss)" in the daily digest, or **Review each** to read the outline first.
