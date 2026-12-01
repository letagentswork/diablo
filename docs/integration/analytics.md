# Analytics and the learning loop (`diablo/agents/analytics.py`)

Collects Instagram (and YouTube, when available) metrics for posted reels, scores them against
our own rolling median, turns top-vs-bottom comparisons into lessons (which `script.py` and
`strategy.py` already read from the `lessons` table), and builds a weekly Telegram report.

## Public functions
| Function | Returns | Notes |
|---|---|---|
| `collect(min_age_hours=None) -> list[dict]` | `[{"reel_id", "metrics"}]` for reels updated this run | Reels with `status='posted'` + `ig_media_id`. Fetches when never fetched, daily (20h+ since last) while the reel is ≤ `refresh_days` old, plus one final snapshot after the window closes. Writes `reels.insights_json` and appends to `metrics_history`. One failing media is logged and skipped. |
| `learn(force=False) -> list[str]` | lessons added (may be `[]`) | Only reels with ≥ `collect_after_hours` of data. **No LLM call if fewer than 3 such reels**, or if the set of reels is unchanged since the last run (`force=True` overrides the latter). Max 3 lessons, near-duplicates of existing lessons are dropped; `reel_id` = example reel the LLM named (validated) or the best reel. |
| `weekly_report() -> str` | plain-text report with emojis (no Markdown) | Send with `telegram.send(text)`. Safe on an empty account. Fetches IG permalinks lazily (`GET /{media-id}?fields=permalink`), cached in `insights_json.permalink`. |
| `topic_boosts(min_ratio=1.5) -> dict` | `{"topics": [{topic, angle, hook_type, theme, ratio, reel_id}], "hook_types": {type: avg ratio}, "angles": {...}, "themes": {...}, "words": [...], "reels_judged": int}` | Pure data, no side effects. |
| `score(m) -> float` | `hooktest.score` on IG+YT views (IG avg watch time as multiplier) `+ 5 * comments` (IG+YT) | Same formula family as hook testing, so trial and regular reels compare. |
| `performance(min_hours=0) -> list[dict]` | per-reel features + `score` + `ratio` vs median of previous `median_window` reels | Used by everything above; handy for debugging. |
| `theme_averages(reels)` | `{"light": {reels, avg_views, avg_score, avg_watch_s}, "dark": {...}}` | Light vs dark comparison (in learn prompt and weekly report). |
| `ensure_tables(conn)` | creates `metrics_history(id, reel_id, platform, fetched_at, json)` | Called by `collect()`. |

`insights_json` shape (IG metrics stay flat, so `hooktest.score` and older readers still work):
`{"views", "reach", "saved", "shares", "comments", "likes", "ig_reels_avg_watch_time", "youtube": {"views","likes","comments"}, "score", "fetched_at", "permalink"}`

## Schedule (Diablo / GitHub Actions)
- **Daily** (e.g. in the 06:00 IST research run, or its own job): `analytics.collect()` then `analytics.learn()`.
  Optionally `telegram.send("🧠 New lessons:\n" + "\n".join(added))` when `learn()` returns something.
- **Weekly, Sunday 10:00 IST** (= cron `30 4 * * 0` UTC): `telegram.send(analytics.weekly_report())`.
- No approvals needed; nothing is posted or changed on Instagram/YouTube.

## Wiring `topic_boosts()` into strategy (lead)
`strategy.run()` already injects the last 15 lessons. To also use boosts, in `strategy.py` add a block to
`PICK_PROMPT` like `What over-performed for us (ratio = x our median): {boosts}` filled with
`analytics.topic_boosts()["topics"][:5]` and `hook_types`, and/or add a small score bonus to `content_map`
ideas whose topic contains any of `topic_boosts()["words"]` before the `ORDER BY score` pick.
The plan's `preferred_hook_type` could default to the best entry of `hook_types` when it has ≥ 2 reels.

## Settings keys (add under `analytics:` in settings.yaml; all optional)
```yaml
analytics:
  min_age_hours: 3          # don't fetch insights for reels younger than this
  collect_after_hours: 48   # a reel counts for learning / boosts only after this much data
  refresh_days: 7           # refresh daily until the reel is this old, then one final snapshot
  median_window: 20         # rolling median over the previous N reels
  min_reels_to_learn: 3     # below this, learn() makes no LLM call
```
`schedule.analytics_delay_days` in the current settings is not used by this module.

## Env vars / dependencies
None new. Uses existing `META_PAGE_TOKEN`/`META_USER_TOKEN` via `diablo.meta`; no new pip packages
(`zoneinfo`, `difflib`, `statistics` are stdlib).

## Manual steps for the owner
None. `instagram_manage_insights` is already granted. YouTube numbers appear automatically once the
YouTube department's `diablo.publish.youtube.video_stats(ids)` exists (imported lazily; any error is
logged and Instagram analytics continue). Any YouTube scope/consent is covered in that department's doc.

## Known limits
- Instagram insights are only available for media owned by the account; metric names can change between
  Graph versions (`reel_insights` skips refused metrics instead of failing). Comments in the weekly report
  are totals on that week's reels, not new comments on older reels.
- `video_stats` is expected to return `{video_id: {...}}` or a list of `{"id": ...}` items, with either
  `views/likes/comments` or YouTube's `viewCount/likeCount/commentCount` (optionally under `statistics`).
- Lessons are only as good as the sample: with 3-6 reels they are hypotheses to test, not facts. The prompt
  forbids invented numbers and passes only real metrics, but the LLM's wording is not otherwise verified.
