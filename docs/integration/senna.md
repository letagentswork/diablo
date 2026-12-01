# Senna — CFO agent + revenue dashboard (`diablo/money/senna.py`)

Reads the shared ledger (`revenue`, `leads`) and the `reels` table (plus `follower_history` from
`agents/goal.py` when it exists). Converts to INR and USD, attributes money to reels, writes money lessons
into `lessons`, and tells the owner which agent deserves approvals. **Senna never moves money**; payouts are
only ever recorded by other agents as `kind="payout"` (negative amount) and Senna reports them separately
(they are not counted as earnings).

## Public functions
| Function | Returns |
|---|---|
| `NAME`, `ROLE` | `"Senna"`, one-line role |
| `summary(period="week"\|"month"\|"all") -> dict` | `total_inr`, `total_usd`, `count`, `by_agent`/`by_source`/`by_kind` (₹), `by_currency` (original units), `paid_out_inr`, `unconverted_currencies`, `leads_new` (in period), `lead_stages` (all leads), `pipeline_inr` (open stages new/contacted/call/proposal), `won_inr`, `followers_gained` (`{"instagram","youtube"}` or `None`), `usd_inr`. Week = last 7 days, month = current IST calendar month. Refunds (negative) are included. |
| `per_reel() -> list[dict]` | posted reels: `reel_id, title, keyword, views (IG + YT), revenue_inr, leads, inr_per_1k_views, posted_at`, best earners first |
| `money_lessons() -> list[str]` | 1-3 `"Money: …"` lessons written to `lessons` (reel_id = best reel of that topic; exact duplicates skipped). `[]` when there is no attributed money/leads — nothing is invented. |
| `effort_advice() -> str` | agent with highest revenue + open pipeline (₹, last 30 days) |
| `weekly_report() -> str` | plain-text Sunday Telegram message |
| `morning() -> str` | `"Senna: ₹0 so far this month · pipeline ₹0"` |
| `tick() -> list[str]` | once per IST day (kv `senna.last_day`): refresh FX; on Sundays write money lessons |
| `command(cmd, arg) -> str` | `/money` (this month), `/money week`, `/money all`; `""` for other commands |
| `sheet_tab()` | `("Money", ["month","source","events","inr","usd"], rows)` — per-month per-source table (payouts excluded) |
| `sheet_tabs()` | `[("Money", ledger rows newest first: date, agent, source, kind, amount, currency, reel, note), ("Money by reel", per_reel), ("Pipeline", leads)]` |
| `health()` | amber when the FX fetch has failed 3+ days in a row, else green |
| helpers | `refresh_fx()`, `rates()`, `to_inr()`, `to_usd()`, `summary_text(period)`, `agent_value(days)` |

Note: `sheet_tab()` and `sheet_tabs()[0]` are both titled "Money". Use `sheet_tabs()` for the HQ Sheet
(if you also want the monthly table, rename it e.g. "Money by month" when you add it).

## Schedule / flow
- Every 2-hour check: `senna.tick()` (cheap; real work once a day, no LLM).
- 06:00 IST morning message: `senna.morning()`.
- Sunday (e.g. with the analytics weekly report, cron `30 4 * * 0`): `telegram.send(senna.weekly_report())`.
- Telegram router: `"money"` → `senna.command(cmd, arg)`.
- Senna queues no approvals (it never takes public or money actions).

## FX
`https://open.er-api.com/v6/latest/USD` (free, no key, updates daily). Cached in kv `senna.fx`; failure start
date in `senna.fx_fail_since`. Fallback when nothing is cached: `senna.usd_inr` (default 84). Currencies with no
rate are listed in `unconverted_currencies` and left out of totals.

## Settings / env / deps
- settings.yaml (optional): `senna: {usd_inr: 84}`
- No env vars or secrets. No new dependencies (`requests`).

## Known limits
- Attribution is only as good as the `reel_id` other agents put on revenue/leads; unattributed money still
  counts in totals but not in `per_reel`.
- Pipeline value uses each lead's `value` as given (not probability-weighted).
- open.er-api.com asks for no more than about one call per day; Senna makes one.

## Owner checklist
Nothing to sign up for. Optionally set `senna.usd_inr` in `config/settings.yaml` to your preferred fallback rate.
