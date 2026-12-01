# Monza — treasurer (`diablo/money/monza.py`)

Monza remembers the paid subscriptions that keep the company alive, asks the owner for a budget every
Monday, and turns a budget into a spend plan (keep-alive first, then credits, then 1-3 tools with a
stop-loss). **It never moves money, buys, subscribes or enters payment details.** Approving a "Buy:"
item only records the tool as `planned`; the owner buys it and sends `/sub active <name>`.

Revenue comes from Senna (`senna.summary("month")`), FX from Senna (`senna.rates()` / `to_inr`,
fallback `senna.usd_inr`). No revenue tracking is duplicated.

## Public functions
| Function | Returns | Notes |
|---|---|---|
| `tick() -> list[str]` | status lines | every 2-hour check. Once a day: roll past renewal dates forward; on Monday (IST, once per ISO week) queue the budget question. When a new budget exists: posts `budget/usage` to valkyrie and `paid tools worth it` to enzo, waits for both replies or `reply_wait_min` (90 min), then runs **one** `llm.ask_json` and queues purchases. |
| `morning() -> str` | e.g. `Monza: ₹2,000/month fixed (+2 unknown) · Claude renews in 3 days · no budget set` | |
| `weekly_section() -> str` | Telegram **HTML** block | money in, fixed costs per sub, renewals (expandable blockquote), budget vs planned vs spent, profit line, recommended purchases, left. Send with `parse_mode=HTML` (today `telegram.send` sends plain text — lead: add `parse_mode` or strip tags). |
| `command(cmd, arg) -> str` | reply text | `cmd` = `sub` or `budget` (see below) |
| `sheet_tabs()` | `Subscriptions`, `Budget` tabs | |
| `health() -> list[dict]` | amber while Claude's currency is unconfirmed or any active sub has no amount | |
| `on_message(msg)` | `{"text", ...}` | subject contains `afford` + payload `{amount, currency}` → `{"ok": bool, "text": "yes: ₹800 vs budget left ₹700"}`; `costs` → `{"monthly_inr", "unknown", "subscriptions"}`; `budget` → current budget + plan. Replies from valkyrie/enzo are stored for the plan. |
| `can_afford(amount, currency)`, `fixed_costs()`, `current_budget()`, `make_plan(budget)` | helpers | |

Approval actions registered: `monza.budget_ask` (no-op; the answer comes as `/budget`, which closes the item)
and `monza.plan_purchase` (records a `planned` subscription only).

## Owner Telegram commands (lead: add to `team.COMMANDS` and `telegram.HELP`)
```
"sub": ("monza", "command"), "budget": ("monza", "command"),
```
- `/sub` — list subscriptions + monthly fixed total
- `/sub add Higgsfield 9 USD monthly 2026-12-15 video ai` — add/activate (words left over = purpose)
- `/sub set Claude 2000 INR` — change fields; also `renews 2026-12-03`, `yearly|usage`, `personal|business`, `essential|optional`
- `/sub cancel X`, `/sub pause X`, `/sub active X` (bought a planned tool). Names with spaces work if saved.
- `/budget 5000 INR month`, `/budget 1500 INR week`, `/budget 0`, `/budget` (show)

## Seeded subscriptions (status active)
- **Claude** 2000 **INR** monthly, essential. The owner wrote "Claude 2k per month": **confirm ₹2,000 or $2,000?**
  Monza flags it in the weekly report and health until `/sub set Claude 2000 INR|USD`.
- **Higgsfield** — amount unknown. **Gemini** — amount unknown (note: Diablo itself uses the FREE Gemini API tier).
- No renewal dates are known yet; set them with `/sub set <name> 2026-12-15` to get 3-day reminders.

## Schedule / wiring for the lead
- Add `"monza": "diablo.money.monza"` to `team.AGENTS` (before valkyrie) and to `settings.yaml team.agents`.
- Put `monza.weekly_section()` into the Sunday weekly report.
- Valkyrie/Enzo don't have `on_message` yet; Monza falls back to kv `valkyrie_last` and table `enzo_finds`
  after `reply_wait_min`, so planning works either way.

## Settings (optional, defaults shown)
```yaml
monza:
  renew_warn_days: 3
  ask_weekday: 0        # Monday
  max_tools: 3
  reply_wait_min: 90
```
No new env vars, secrets or dependencies.

## Known limits
- "Spent" = monthly cost of active subscriptions (Monza can't see bank charges); "planned" = planned subs.
- Yearly subs count as amount/12; `usage` amounts are monthly estimates.
- Plan quality depends on Gemini; items without a data-backed "why", over budget, or tools without a stop-loss are dropped. If the LLM fails, keep-alive essentials are still listed.

## Owner checklist
1. Send `/sub set Claude 2000 INR` (or `2000 USD`) to confirm the Claude cost.
2. Send `/sub set Higgsfield <amount> <INR|USD>` and `/sub set Gemini <amount> INR`.
3. Add renewal dates: `/sub set Claude 2026-12-15` (etc.).
4. Every Monday answer the budget question: `/budget 5000 INR month` or `/budget 0`.
5. Approving a "Buy:" item does not buy anything — buy it yourself, then send `/sub active <name>`.
