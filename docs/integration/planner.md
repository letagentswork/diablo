# Planner & Goal: monthly calendar, follower goal, self-correction

Files: `diablo/agents/planner.py`, `diablo/agents/goal.py`, `tests/test_planner.py` (15 tests, offline).
No new pip/npm dependencies (Pillow is already installed). No new env vars or secrets.

**Being honest about the goal.** On 2026-11-28 the account had 2 followers and 1 post. 1,000 by 2027-01-01 needs
about 30 new followers a day, every day, for 33 days. Diablo can't promise that, because reach is decided by
Instagram and YouTube. What it does: it measures the real pace every day, raises the effort (more posts, hook
trials, time tests) when behind, and moves toward whatever the numbers show works. Each morning it reports the
real pace. Without data it treats growth as 0, so on day one it starts at **level 3** (2 reels/day).

## Public functions

### `diablo.agents.goal`
| Function | Returns |
|---|---|
| `snapshot(day=None) -> dict` | `GET {IG_USER_ID}?fields=followers_count,media_count` via `meta.get`, + YouTube subscribers (`youtube.api("GET","channels",{"part":"statistics","mine":"true"})`, only if `YT_REFRESH_TOKEN` is set, `None` on any error). Upserts `follower_history(date PK, instagram, youtube, posts, fetched_at)`; the date is in IST. |
| `pace(today=None) -> dict` | `{current, target, deadline, days_left, remaining, needed_per_day, actual_per_day, window_days, measured, projected, status, level}`. `actual_per_day` is the growth from the latest row back to the newest row that is at least 7 days older (or the oldest row we have). It is `None` until 2 days of data exist. Status comes from actual ÷ needed: ≥1.1 `ahead` (L0), ≥0.9 `on_track` (L0), ≥0.6 `behind` (L1), ≥0.3 `behind` (L2), below that or unmeasured `far_behind` (L3). The level is capped by `goal.max_level`. |
| `escalation(level) -> dict` | `{level, reels_per_day, daily_carousel, stories, hook_trials, double_down, time_tests, summary}`. **L0**: 1 reel/day + stories + carousels 3×/week. **L1**: adds hook trials and doubling down on top topics. **L2**: adds a daily carousel and posting-time tests. **L3**: 2 reels/day (13:00 and 19:00). |
| `daily_line(p=None) -> str` | e.g. `🎯 2/1000 followers · need 30/day for 33d · growth: measuring (need 2 days of data) · far behind → 2 reels/day + daily carousel + hook trials + time tests` |

### `diablo.agents.planner`
| Function | Returns |
|---|---|
| `plan_month(year, month, replan_from=None, level=None) -> list[dict]` | Plans the month from `max(1st, replan_from or today)`. It deletes only `planned` slots and keeps the rest. Code sets the counts and times from `goal.pace()["level"]` and the prefs. **One** `llm.ask_json(tier="smart")` call picks a topic and angle for each reel slot, using `content_map` ideas, competitor outliers, `analytics.topic_boosts()`, lessons, prefs and the goal line. If the LLM fails, unused ideas fill the slots in score order. Otherwise `topic=None`, which means strategy picks on the day. Returns every slot of the month. |
| `replan(today=None, level=None) -> list[dict]` | Re-plans every `planned` slot from tomorrow on, for this month and next month if it is already planned. Returns the re-planned slots. |
| `today(day=None)`, `month_slots(y, m)`, `get(id)` | slot dicts |
| `due_to_make(at=None) -> list[dict]` | `planned` slots whose make day is today and whose time hasn't passed. Sorted reels → carousels → stories. Each has `make_date` and `source_reel_id`. A carousel is made the **day before** it posts, in the same batch as the reel it repurposes. Reels before `make_ahead_before` (12:00) are also made the day before. |
| `topic_for(slot) -> str \| None` | `"topic. Angle: …"` for `ceo.daily(topic=...)`. `None` means let strategy pick. |
| `link_slot(slot_id, reel_id=None, extra_id=None, status=None) -> dict` | Status defaults to `making`. Linking a reel writes `{"theme": slot.theme}` into an empty `reels.production_json`, and `produce.pick_theme` honours it. It also marks the slot's `content_map` idea `planned`. |
| `sync_statuses(at=None, grace_hours=6) -> list[dict]` | Copies reel and extra statuses onto their slots. A rejection becomes `skipped`, a failed extra stays `failed`. It also auto-links story and carousel extras made from a slot's reel, and marks slots still `planned` 6h after their time as `skipped` with the note "missed". Returns `[{id, from, to}]`. |
| `corrections() -> list[str]` | Self-correction (below). Returns 🔧 lines for Telegram, or `[]`. |
| `prefs() -> dict`, `prompt_notes() -> str` | kv `planner_prefs`. `prompt_notes()` is a sentence to append to the script and strategy prompts. |
| `slot_due_utc(slot) -> datetime` | When the slot goes out, in UTC. |
| `week_text(start=None) -> str` | Plain text for `/calendar`: the next 7 days with icons, times, theme, IG/YT, topic and status. |
| `month_image(year, month, out=None) -> Path` | A 1080×1350 PNG at `renders/calendar/calendar-YYYY-MM.png`. Cream grid, R/C/S chips (pink, mint, ink), a ✓ on posted items, the reel topic in each cell, a legend and the goal line. |

`calendar` table (created by `ensure_tables`): `id, date (IST), slot_time (IST HH:MM), platforms, format reel|carousel|story,
theme, topic, angle, status planned|making|awaiting_approval|approved|posted|skipped|failed, reel_id, extra_id,
notes, created_at, updated_at`, and two more columns: `source_id` (the reel slot a carousel or story is made from) and `idea_id`.

## Self-correction (`corrections()`, run daily)
It does nothing until `planner.min_reels_to_correct` (6) reels have `analytics.performance()` ratios, meaning 48h+ of data each.
It then changes these, within fixed bounds:
1. **Theme.** If one theme's average score beats the other by more than 25%, with at least 3 reels each, the pattern becomes
   `[winner, winner, other]`. It never drops a theme entirely. It goes back to alternating when the gap closes.
2. **Posting hour.** It moves `reel_time` when one hour (with ≥2 reels) averages >25% above the current hour **and** at least 3 of
   the top 4 recent reels were posted then. It only moves inside `allowed_hours` (08–22 IST). Hours can only be compared
   once time tests (L2+) have posted reels at 09:00, 13:00 and 21:00.
3. **Visual types / hook types** (from `production_json.visuals`, `plan_json.preferred_hook_type`): a type with ≥3 reels and an average ratio
   below 0.75 goes on the avoid list, and above 1.3 on the prefer list. These are stored in prefs and reach the scripts through `prompt_notes()`.
4. **Topic words** from `topic_boosts()["words"]` → prefer list (used by the planner prompt).
When anything changes, it saves the prefs and re-times and re-themes future `planned` reel and story slots (`apply_prefs_to_future`).
It only reports lines when something changed, so you don't get the same message every day.

## Wiring (lead, in `diablo/ceo.py` / `telegram.py`)
**Bootstrap once:** `planner.plan_month(2026, 11)` and `planner.plan_month(2026, 12)` (Nov = the remaining days).

**06:00 IST run** (replaces today's single-reel `run_daily` body):
```python
from .agents import goal, planner
goal.snapshot()                                   # try/except: a Graph error must not stop production
p = goal.pace()
fixes = planner.corrections()
planner.sync_statuses()
made = []
for slot in planner.due_to_make():                # reels first, then carousels, then stories
    if slot["format"] == "reel":
        rep = daily(topic=planner.topic_for(slot), skip_research=bool(made))  # research once per run
        planner.link_slot(slot["id"], reel_id=rep["reel_id"])
        send_for_approval(rep["reel_id"])
    else:
        src = planner.get(slot["id"])["reel_id"]   # link_slot copies the reel id onto its story/carousel slots
        if src:                                    # carousel.make sends its own preview
            planner.link_slot(slot["id"], extra_id=carousel.make(src, slot["format"]))
    made.append(slot["id"])
telegram.send("\n".join([goal.daily_line(p), *fixes, f"📦 {len(made)} item(s) to approve today."]))
```
Notes:
- `daily(topic=...)` goes through `strategy.run(manual_topic=...)`. That's fine, because `link_slot` marks the calendar's idea as `planned`.
- Stop calling `make_extras()` / `carousel.wants_carousel()` once the calendar is wired, since the calendar decides which carousels and stories exist.
- Wrap each slot in try/except. On failure call `planner.link_slot(id, status="failed")` and continue.
- Add `planner.prompt_notes()` to the script prompt (e.g. after the lessons block) so the avoid/prefer notes take effect.
- When `escalation(p["level"])["hook_trials"]` is true, run `hooktest.plan_variants()` on the best recent reel (as the hook-test flow already does).

**Posting at slot times (needed for 2 reels/day and for hour moves):** `_post_due_reel` now posts one reel a day at
`schedule.post`. Change it to post an `approved` reel when its calendar slot is due: `slot_due_utc(slot) <= now`.
If a reel has no slot, keep the old fallback. Drop the `last_post_date` guard for reels that have a slot.
For extras: after `carousel.on_action("xapprove", id)`, set `extras.due_at = planner.slot_due_utc(slot)`
for the slot with that `extra_id`, so carousels go out at the calendar time. `carousel.post_due()` already posts stories
after their reel goes live.

**Hourly:** `planner.sync_statuses()` (cheap, DB only).
**Sunday ≥10:00 IST** (same `_once("…", week)` guard as the weekly report): `planner.replan()`, then
`telegram.send_photos([planner.month_image(y, m)], caption=planner.week_text())`.
**25th of each month** (`_once("plan_next", "YYYY-MM")`): `planner.plan_month(next_year, next_month)`, then send its `month_image`.

**Telegram commands:** add `"/calendar", "/goal"` to the command tuple in `telegram.poll()` and to `HELP`:
- `/calendar` → `telegram.send(planner.week_text())` + `send_photos([planner.month_image(y, m)])`
- `/goal` → `telegram.send(goal.daily_line())`, plus the `pace()` fields if you want detail.

## settings.yaml (add; every key optional, defaults shown)
```yaml
goal:
  followers: 1000
  deadline: "2027-01-01"     # "by Jan 2027" read as Jan 1. Use "2027-01-31" for end of January.
  start_date: "2026-11-28"
  start_followers: 2         # used until the first snapshot exists
  count: instagram           # instagram | combined (IG followers + YT subscribers)
  max_level: 3               # cap the escalation (e.g. 2 = never more than 1 reel/day)

planner:
  reel_time: null            # null = schedule.post; corrections() may move it (stored in kv planner_prefs)
  second_reel_time: "13:00"  # level 3
  test_times: ["09:00", "13:00", "21:00"]
  time_test_every: 4         # with time tests on, every 4th reel posts at a test time
  carousel_alt_time: "10:00" # when extras.carousel_time collides with a reel slot
  max_items_per_day: 5       # approval cap: reels, then the carousel, then stories are kept in that order
  make_ahead_before: "12:00"
  platforms: {reel: "instagram,youtube", carousel: instagram, story: instagram}
  min_reels_to_correct: 6
  theme_margin: 0.25
  theme_min_each: 3
  hour_min_reels: 2
  hour_margin: 0.25
  top_n: 4
  top_hits: 3
  allowed_hours: [8, 22]
  feature_min_reels: 3
  weak_ratio: 0.75
  strong_ratio: 1.3
```
It also reads the existing `extras.carousel_days`, `extras.carousel_time`, `extras.stories`, `extras.story_delay_min`, `schedule.post` and `timezone`.

## Manual steps for the owner
None. Followers come from `instagram_basic` (already granted). YouTube subscribers use the existing YouTube OAuth.

## Known limits
- **YouTube only gets reels (as Shorts).** The YouTube Data API can't publish Stories or Community/image posts, so carousels
  and stories are Instagram-only. The calendar shows this in `platforms`.
- Approval load: level 3 is up to 5 items/day. That's 2 reels, 1 carousel and up to 2 stories, but the cap of 5 drops the second story.
  The 06:00 batch arrives together. Unapproved slots become `skipped` 6h after their time.
- YouTube upload quota: each upload costs 1,600 of the 10,000 daily units, so 2 Shorts/day fits. Instagram allows 100 API posts per 24h.
- The follower count is a daily snapshot, and growth is only measured from the 2nd day. Instagram may round or delay `followers_count`.
- One LLM call plans the whole month (up to ~62 reel slots at L3). If Gemini cuts the JSON short, the missing slots
  fall back to ideas or to `topic=None`. This is safe, but the topics are less planned.
- Corrections need ≥6 reels with 48h of data (about a week at 1/day). Until then nothing changes automatically.
- `ceo.py` still has to be wired as above. Until then the calendar is only a plan and the old single-reel flow keeps running.
