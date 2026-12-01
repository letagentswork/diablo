# Orchestrator (Diablo on the bus) + agent collaboration + agent factory

Files: `diablo/agents/orchestrator.py`, `diablo/agents/factory.py`, `on_message` handlers appended to senna,
testarossa, ultima, carrera, chiron, miura, valkyrie. Tests: `tests/test_orchestrator.py`, `tests/test_factory.py`.
No new dependencies, env vars or secrets.

## Public functions (orchestrator)
| Function | Returns | When |
|---|---|---|
| `tick()` | status lines | every 2-hour check (cheap; runs `weekly_plan`, `review`, `proactive`, each kv-gated) |
| `weekly_plan(force=False)` | lines | Mondays IST, once per ISO week: ONE `ask_json` sets 1-3 goals/agent (`bus.set_goal`) + ≤8 cross-agent requests + optional hire proposal. Rule-based goals if the LLM fails. Closes last week (hit/missed). |
| `review(force=False)` | lines | once a day: measures goals from the DB (`measure(metric, agent)`), marks hits, nudges goals unchanged for 3 days |
| `proactive(force=False)` | lines | once a day: top-earning reel (Senna per_reel) → Ultima "build kit" + follow-up reel in the make queue; hot radar item (score ≥ 8) → Miura "newsletter item" |
| `on_message(msg)` | dict/None | called by `team.deliver_all` for messages to "diablo" |
| `scorecard(week=None) -> str` | text | Sunday report (goal, current/target, ✅/⚠️ per agent) |
| `morning() -> str` | "Diablo: 9 goals this week · 6 on track · 2 handoffs today" | 06:00 |
| `sheet_tab()` | ("Goals & messages", header, rows) | goals of the week + last 50 bus messages |
| `health()` | checks | LLM budget, weekly plan made, bus backlog |
| `send(sender, to, subject, body, payload, kind, parent_id)` | id or None | guarded `bus.post` for anything that creates new work |
| `queue_reel(topic, by)` | queued/duplicate/approval/empty | team reel requests into kv `queue` (like /make) |

`on_message` subjects: **make reel** {topic} → kv `queue` (max `max_auto_reels_day` a day, more become approval
`diablo.make_reel`; the reel still waits for the owner's Approve before posting) · **need approval / escalate**
{title, detail, action?, payload?} → `ledger.queue_approval` (default action `diablo.note` tells the asker) ·
**need agent / hire** → `factory.propose` · **help / blocked / anything else** → keyword router (+ ≤1 LLM call)
forwards to the best agent; that agent's answer is relayed back to the original asker · **results / fyi /
progress** {goal_id, current} → logged / `bus.update_goal`.

## Agent asks now answered (all cheap, no LLM)
senna: `revenue`/`summary` {period}, `money per reel` · ultima: `build kit` {topic|reel_ids} (kit built on its
next tick, launch goes to approval, asker gets a reply), `featured product` {reel_id?} · testarossa: `case study`
(peek; `commit: true` consumes), `lead` payload (request or fyi) → `ledger.upsert_lead` · carrera: `affiliate
links` {reel_id}, `sponsor fit` {company} · chiron: `crosspost` {reel_id} → its normal approval · miura:
`newsletter item` {text,url} (added to Friday's draft via `week_items`), `radar topic` · valkyrie: `health`,
`budget`/`usage` (stored checks + Gemini counts, no network).
Note: ultima's `tick` and miura's `week_items` are wrapped at the end of their modules (requested kits; stashed items).

## Guardrails
- `orchestrator.max_msgs_per_agent_day` (10): `send()` refuses more per sender per day.
- Loop guard: a chain deeper than `max_depth` (4) is not extended and `on_message` drops it. Replies never create
  new requests (bus), and all new requests go through `send()`.
- LLM: `max_llm_calls_day` (6) shared by orchestrator + factory + custom agents (`spend_llm`).
- Approvals are never bypassed: public/money/contact → `ledger.queue_approval`.

## Agent factory (`diablo/agents/factory.py`)
Custom agents are rows in `custom_agents` (+ `custom_notes`); `CustomAgent(row)` implements NAME, ROLE, tick,
morning, sheet_tab, health, on_message. Each run: context (its goals, inbox, read-only data for its tools) → ONE
`ask_json` → only whitelisted actions: post (via `orchestrator.send`), goal_progress (own goals), approval
(`factory.custom_approved`), make_reel (to diablo), note, query (named queries `QUERIES`, never LLM SQL), research
(`llm.grounded`, only with the `research` tool). Everything else is rejected and logged in its notes. Max 8 actions/run.
Tools: reels, insights, revenue, leads (no contact fields), calendar, research. Schedules: daily | weekly | every_tick.
- `propose(reason, created_by) -> {"text","agent_id","approval_id","name"}`: spec by LLM (rule-based fallback),
  car-themed unique name, status `proposed`, approval "Hire new agent <Name> — <role>" (`factory.activate`).
- `active_agents() -> list[CustomAgent]`, `get(key)`, `retire(name)`, `command(cmd, arg)` for `/hire <text>`,
  `/agents`, `/fire <name>` (retire needs no approval).

### Exact change the lead makes in `diablo/team.py`
```python
def enabled() -> list[str]:
    cfg = settings().get("team", {})
    off = set(cfg.get("disabled") or [])
    names = [a for a in AGENTS if a not in off]
    try:
        from .agents import factory
        names += [a.key for a in factory.active_agents() if a.key not in off]  # tick_all still runs valkyrie last
    except Exception as e:  # noqa: BLE001
        log.warning("custom agents unavailable: %s", e)
    return names


def load(name: str):
    if name not in AGENTS:
        from .agents import factory
        return factory.get(name)
    ...  # existing body
```
With that, tick_all (time budget + rotation), deliver_all, morning_lines, sheet_tabs and roster include custom
agents. Also add `"hire": ("factory", "command"), "agents": ..., "fire": ...` — since COMMANDS maps to team agents,
handle them before the lookup: `if cmd in ("hire", "agents", "fire"): from .agents import factory; return factory.command(cmd, arg)`.
In ceo.py: call `orchestrator.tick()` in the 2-hour check (before `team.tick_all`), add `orchestrator.morning()`
to the 06:00 message and `orchestrator.scorecard()` to the Sunday report, and the sheet tab `orchestrator.sheet_tab()`.
Add `/hire`, `/agents`, `/fire` to telegram HELP.

## Settings (add to settings.yaml; all optional, these are defaults)
```yaml
orchestrator:
  max_msgs_per_agent_day: 10
  max_llm_calls_day: 6        # orchestrator + factory + custom agents
  max_depth: 4
  stall_days: 3
  max_auto_reels_day: 1       # team reel requests straight into the make queue; more go to approval
  plan_weekday: 0             # Monday
  max_requests_per_plan: 8
factory:
  max_llm_calls_per_agent_day: 2
```

## Known limits
- Every custom agent costs ≥1 Gemini call per run; with the shared cap of 6, raise `max_llm_calls_day` if you hire
  more than ~3 daily agents (Gemini free tier allows far more; the cap protects the free quota).
- Custom agents cannot act in the world; owner-approved items from them only notify the agent (owner/lead does the
  public step), until a real action is coded and registered for them.
- Goal measuring knows 8 metrics (`orchestrator.METRICS`); LLM goals with other metrics are tracked only via agents'
  `goal_progress` reports.

## Owner checklist
Nothing to sign up for. Optional: tap Approve on "Hire new agent …" items in the digest; use `/hire`, `/agents`, `/fire`.
