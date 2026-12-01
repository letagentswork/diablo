# Valkyrie (project doctor) + Enzo (skills scout)

Modules: `diablo/agents/valkyrie.py`, `diablo/agents/enzo.py`. Tests: `tests/test_valkyrie.py`, `tests/test_enzo.py`.

## Valkyrie: public functions
| Function | Returns |
|---|---|
| `run_checks(now=None) -> list[dict]` | `[{"check","status":"green/amber/red","detail","fix"}]`, every check wrapped so one crash can't hide the others |
| `tick(now=None) -> list[str]` | runs the checks, stores them in kv `valkyrie_last`, sends **one** combined Telegram alert (`⚠️/🔴 <check>: <detail>\nFix: <fix>`) for checks that are not green and weren't alerted in the last 24 h (or got worse, amber -> red). Returns one line per non-green check |
| `morning() -> str` | `Valkyrie: All green ✅` or `Valkyrie: 2 amber, 1 red — <worst 3>` (uses the last tick if < 3 h old) |
| `sheet_tab()` | `("Health", ["Check","Status","Detail","Fix","Checked at"], rows)` |
| `note_llm_call(model, ok, rate_limited=False)` | counter for llm.py; never raises. Daily counts in kv `llm_calls_YYYY-MM-DD` (IST) |
| `set_manual(key, value) -> str` | owner override stored for the current month, e.g. `replykaro_dms_used` |
| `command(cmd, arg) -> str` | `dms 870` -> saves the ReplyKaro count; `health` -> full checklist (re-runs if last tick > 15 min old) |

Checks: GitHub Actions minutes (billing usage summary API, else sum of this month's run durations, projected to month end; amber 70%, red 90%, amber if the projection passes 2,000) · Gemini 429s today (> 5 amber) · ReplyKaro DMs (owner `/dms` value, else sum of `insights_json.comments` of reels posted this month; same thresholds) · Meta token (`debug_token` with app token; < 10 days amber, invalid red) · YouTube token refresh (fail red) · approved reels > 2 h past their slot (red), failed extras in the last 7 days (amber), approved extras > 2 h past `due_at` (red) · IG `content_publishing_limit` (> 80% of `quota_total` amber, i.e. > 40/50) · YouTube units today (uploads x 1600 / 10,000, since midnight Pacific) · other agents' `health()` (prefixed with the agent's NAME; ImportError skipped) · weekly `llm.grounded` "outside changes" (amber items only for concrete dated changes; result re-shown all week; failures return nothing).

### Lead to-do
1. `llm.py`: after each Gemini request call `valkyrie.note_llm_call(model, ok=r.ok, rate_limited=r.status_code == 429)` (lazy import, it never raises).
2. `ceo.py` 2-hour check: `lines += valkyrie.tick()` **last**, after the other agents ran. Morning: `valkyrie.morning()`, `enzo.morning()`. Sheet: both `sheet_tab()`.
3. Telegram router: `/dms <n>` -> `valkyrie.command("dms", n)`, `/health` -> `valkyrie.command("health", "")`. Add both to `telegram.HELP`.
4. **Import `diablo.agents.enzo` before `ledger.decide()`** runs, so the `enzo.install` action is registered.

## Enzo: public functions
| Function | Returns |
|---|---|
| `tick(now=None) -> list[str]` | runs `scout()` once per 7 days (kv `enzo_last_scout`, gated before the run so failures wait a week). `["Enzo: scouted 8 new tools, 2 queued for approval"]` or `[]` |
| `scout(now=None) -> list[dict]` | GitHub repo search per query + `filename:SKILL.md` code search (auth only, max 10 repo lookups); keeps MIT/Apache/BSD/0BSD/ISC/CC0/Unlicense, pushed within 12 months, >= 20 stars, not archived, not in `enzo_finds`; one `llm.ask_json` (tier fast) scores the top 15; stores them; queues up to 3 with score >= 7 |
| `install(payload)` = action `enzo.install` | does not change the live system: marks the find `approved_for_trial` and opens a GitHub issue "Enzo: try <name>" labelled `enzo` (retries without the label on 422) |
| `morning()` | `Enzo: 2 new skills to review` or `""` (pending enzo approvals) |
| `sheet_tab()` | `("Skills scout", ["Name","URL","Improves","Score","Effort","License","Stars","Status","Issue","Found"], rows)` |
| `health()` | amber if the last scout failed or is > 9 days old |

Approval flow: the item shows in the daily digest as "Install <name> — <improves>" (detail: why, url, license, stars, effort, risk). Approve -> GitHub issue for the lead engineer to test in a branch.

## Settings (optional; defaults in code)
```yaml
valkyrie:
  actions_free_minutes: 2000
  replykaro_free_dms: 1000
  gemini_429_amber: 5
  ig_publish_amber_pct: 80
  yt_daily_units: 10000
  yt_upload_units: 1600
  late_post_hours: 2
  meta_token_amber_days: 10
  outside_every_days: 7
  agents: [diablo.money.senna, diablo.money.testarossa, diablo.money.ultima, diablo.money.carrera,
           diablo.growth.chiron, diablo.growth.miura, diablo.agents.enzo]
enzo:
  every_days: 7
  min_stars: 20
  max_age_months: 12
  score_top: 15
  queue_max: 3
  min_score: 7
  queries: ["remotion skill", "remotion 3d", "remotion transitions", "remotion captions", "remotion sound design",
            "open source text to speech voice", "kokoro tts alternative", "cc0 sound effects", "free sound effects library",
            "open source ai model video", "motion graphics react", "instagram growth automation"]
  code_queries: ["filename:SKILL.md remotion", "filename:SKILL.md video", "filename:SKILL.md instagram"]
```

## Env / secrets / dependencies
- Uses existing `GITHUB_TOKEN`, `GITHUB_REPOSITORY`, `META_*`, `IG_USER_ID`, `YT_*`. No new secrets needed. No new pip deps (`requests`).
- Workflow `permissions:` must include `actions: read` (run list) and `issues: write` (Enzo issues) for the hourly workflow (the lead owns `.github/workflows/*`).
- The workflow `GITHUB_TOKEN` usually can't read the billing API (it returns 403/404). Valkyrie then falls back to the run-duration estimate automatically.

## Known limits
- The minutes estimate counts each run's wall time rounded up to whole minutes. Real billing is per job, so with parallel jobs the estimate reads low. Linux runners have a x1 multiplier.
- ReplyKaro has no API: the comments proxy over-counts (not every comment has the keyword) and lags insights by up to 3 days. Send `/dms <n>` from ReplyKaro's dashboard for the real number.
- Debug_token needs `META_APP_SECRET`. Page tokens normally show `expires_at: 0` = never (green).
- GitHub search: 30 req/min, code search 10 req/min. Enzo uses ~13-25 requests a week.
- The weekly outside-changes answer comes from Gemini + Google Search. It can be wrong, so treat amber items as "go check", not fact.

## Owner checklist
1. Nothing to sign up for. Both agents use accounts you already have.
2. Once a week or so, open ReplyKaro -> Dashboard, read "DMs sent this month" and send `/dms <number>` to the Diablo bot on Telegram.
3. When the digest shows "Install <name>? Yes/No", tap Yes only if it sounds useful. Yes just opens a GitHub issue. Nothing changes until the lead engineer tests it.
