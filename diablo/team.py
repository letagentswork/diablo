"""Diablo's team: the business and growth agents he governs.

Every agent module follows one contract (NAME, ROLE, tick, morning, sheet_tab(s), health, optional command).
Diablo calls `tick_all()` on every 2-hour check, puts `morning_lines()` in the 06:00 message, sends one
`send_digest()` a day with everything that needs the owner's tap ("Approve all / Review each"), and adds
each agent's tabs to the Diablo HQ Sheet. One broken agent never stops the others.
"""
from __future__ import annotations

import importlib
import logging
from types import ModuleType

from . import bus, db, fmt, telegram
from .config import settings
from .money import ledger

log = logging.getLogger("diablo.team")

# Order matters: the doctor goes last so it sees what the others just did.
AGENTS: dict[str, str] = {
    "diablo": "diablo.agents.orchestrator",   # the CEO: weekly goals, routing, hiring new agents
    "senna": "diablo.money.senna",
    "testarossa": "diablo.money.testarossa",
    "ultima": "diablo.money.ultima",
    "carrera": "diablo.money.carrera",
    "chiron": "diablo.growth.chiron",
    "miura": "diablo.growth.miura",
    "enzo": "diablo.agents.enzo",
    "monza": "diablo.money.monza",
    "zonda": "diablo.growth.zonda",
    "huayra": "diablo.growth.huayra",
    "veyron": "diablo.growth.veyron",
    "countach": "diablo.agents.countach",  # sound: music on the beat, sound effects
    "valkyrie": "diablo.agents.valkyrie",
}


def enabled() -> list[str]:
    """Built-in agents plus the ones Diablo hired (with the owner's approval). No cap on how many."""
    cfg = settings().get("team", {})
    from . import results

    off = set(cfg.get("disabled") or []) | results.paused()  # paused by the owner's tap (no results in 30 days)
    names = [a for a in AGENTS if a not in off]
    try:
        from .agents import factory

        names += [a.key for a in factory.active_agents() if a.key not in off and a.key not in names]
    except Exception as e:  # noqa: BLE001
        log.warning("Custom agents unavailable: %s", e)
    return names


def load(name: str) -> ModuleType | None:
    """Import an agent; registering its approval actions happens on import."""
    try:
        if name not in AGENTS:
            from .agents import factory

            return factory.get(name)
        return importlib.import_module(AGENTS[name])
    except Exception as e:  # noqa: BLE001 - missing/broken agent must not stop Diablo
        log.warning("Agent %s unavailable: %s", name, e)
        return None


class _TooSlow(Exception):
    pass


def _call(name: str, fn: str, *args, limit_s: int | None = None):
    """Call one agent function. A tick gets at most `limit_s` seconds (default 120) so one stuck agent
    can never hold up the others or the owner's Telegram taps."""
    import signal
    import threading

    mod = load(name)
    f = getattr(mod, fn, None) if mod else None
    if not callable(f):
        return None
    limit = limit_s if limit_s is not None else (int(settings().get("team", {}).get("agent_limit_s", 120)) if fn == "tick" else 0)
    use_alarm = limit > 0 and threading.current_thread() is threading.main_thread() and hasattr(signal, "SIGALRM")

    def _stop(signum, frame):
        raise _TooSlow(f"{name}.{fn} took longer than {limit}s")

    old = signal.signal(signal.SIGALRM, _stop) if use_alarm else None
    if use_alarm:
        signal.alarm(limit)
    try:
        out = f(*args)
        if fn == "tick":
            _vital(name, None)
        return out
    except Exception as e:  # noqa: BLE001
        log.warning("%s.%s failed: %s", name, fn, e)
        if fn == "tick":
            _vital(name, e)
        return None
    finally:
        if use_alarm:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old)


# ---------------------------------------------------------------- watchdog: no agent dies quietly

CODE_BUGS = (TypeError, KeyError, AttributeError, ImportError, NameError, IndexError, ValueError, SyntaxError)


def _vital(name: str, err: Exception | None) -> None:
    """Keep each agent's pulse: consecutive failed ticks, last error, last good tick (HQ shows it)."""
    import json as _json

    with db.connect() as conn:
        vit = _json.loads(db.kv_get(conn, "agent_vitals") or "{}")
        v = vit.get(name, {})
        if err is None:
            if v.get("fails", 0) >= 3 and v.get("told_level"):
                v.update(recovered_at=db.now(), recovery_told=False)
            v.update(fails=0, last_ok=db.now())
        else:
            v.update(fails=int(v.get("fails", 0)) + 1, error=f"{type(err).__name__}: {str(err)[:200]}",
                     code_bug=isinstance(err, CODE_BUGS), failed_at=db.now())
        vit[name] = v
        db.kv_set(conn, "agent_vitals", _json.dumps(vit))


def watchdog() -> list[str]:
    """After the team's turn: rescue agents that keep failing.

    1-2 failed turns: at risk, retried first next time. 3+: about to die. Diablo tells the owner once per level
    (3, 6, 12 … failures). A bug in the code can't be fixed from Telegram, so it goes on the Claude Code backlog
    with the error; anything else (timeouts, rate limits, an API being down) is retried every run.
    Recovery is announced too."""
    import json as _json

    from . import telegram

    with db.connect() as conn:
        vit = _json.loads(db.kv_get(conn, "agent_vitals") or "{}")
        skipped = [n for n in (db.kv_get(conn, "team_skipped", "") or "").split(",") if n]
    lines, changed = [], False
    team_now = set(enabled())
    if vit and team_now and (gone := [n for n in vit if n not in team_now]):  # not on the team (e.g. test rows)
        vit, changed = {n: v for n, v in vit.items() if n in team_now}, True
        skipped = [n for n in skipped if n not in gone]
    sick = [n for n, v in vit.items() if v.get("fails", 0) >= 1]
    if sick:  # sick agents get their turn first next run
        with db.connect() as conn:
            db.kv_set(conn, "team_skipped", ",".join(sick + [n for n in skipped if n not in sick]))
    for name, v in vit.items():
        fails = int(v.get("fails", 0))
        if v.get("recovered_at") and v.get("recovery_told") is False:
            telegram.send(f"💚 {name.title()} is back on its feet.")
            v.update(recovery_told=True, told_level=0)
            changed = True
        if fails < 3:
            continue
        level = max(k for k in (3, 6, 12, 24, 48) if fails >= k)
        if v.get("told_level", 0) >= level:
            continue
        v["told_level"], changed = level, True
        v.pop("recovery_told", None)
        if v.get("code_bug"):
            from . import strategist

            strategist.add_backlog(f"Fix agent {name}: its tick keeps failing with {v.get('error')}")
            telegram.send(f"🩸 {name.title()} is about to die: {fails} failed turns in a row.\nError: {v.get('error')}\n"
                          "That's a bug in its code: my engineer is fixing it now (tests must pass before it ships). "
                          "Until then I keep retrying it.")
        else:
            telegram.send(f"⚠️ {name.title()} is struggling: {fails} failed turns in a row.\nError: {v.get('error')}\n"
                          "Looks like something outside (a slow or busy service). I keep retrying it first every run.")
        lines.append(f"Watchdog: {name} at {fails} failed turns")
    if changed:
        with db.connect() as conn:
            db.kv_set(conn, "agent_vitals", _json.dumps(vit))
    return lines


def tick_all(budget_s: float | None = None) -> list[str]:
    """Run every agent's 2-hourly tick within a time budget (free GitHub minutes).

    Agents that don't get a turn this time go first next time; Valkyrie (the doctor) always runs last.
    """
    import time

    budget = float(budget_s if budget_s is not None else settings().get("team", {}).get("tick_budget_s", 240))
    names = [n for n in enabled() if n != "valkyrie"]
    with db.connect() as conn:
        skipped = [n for n in (db.kv_get(conn, "team_skipped", "") or "").split(",") if n in names]
    names = skipped + [n for n in names if n not in skipped]
    from . import llm

    llm.TEAM_MODE = True
    try:
        return _tick_names(names, budget, valkyrie="valkyrie" in enabled())
    finally:
        llm.TEAM_MODE = False


def _tick_names(names: list[str], budget: float, valkyrie: bool) -> list[str]:
    import time

    start, lines, left, idle = time.monotonic(), [], [], []
    for name in names:
        if time.monotonic() - start > budget:
            left.append(name)
            continue
        t0 = time.monotonic()
        out = _call(name, "tick")
        log.info("Team: %s tick took %.0fs", name, time.monotonic() - t0)  # to tune team.tick_budget_s
        if out:
            lines += [str(x) for x in out]
        elif name != "diablo":
            idle.append(name)
    try:  # nobody sits idle: agents with nothing scheduled get one standing job a day (free brain pool)
        from . import standing

        lines += standing.run(idle, float(settings().get("team", {}).get("standing_budget_s", 90)))
    except Exception as e:  # noqa: BLE001
        log.warning("Standing work failed: %s", e)
    if left:
        lines.append(f"Team: time budget used, next time first: {', '.join(left)}")
    with db.connect() as conn:
        db.kv_set(conn, "team_skipped", ",".join(left))
    try:
        n = deliver_all()
        if n:
            lines.append(f"Team: {n} message(s) between agents handled")
    except Exception as e:  # noqa: BLE001
        log.warning("Message delivery failed: %s", e)
    if valkyrie:
        lines += [str(x) for x in (_call("valkyrie", "tick") or [])]
    try:
        lines += watchdog()
    except Exception as e:  # noqa: BLE001
        log.warning("Watchdog failed: %s", e)
    try:  # Diablo HQ office: refresh its data (committed with the DB) and keep the page up to date
        from . import hq

        hq.record_ticks(lines)
        hq.write()
        hq.publish_page()
    except Exception as e:  # noqa: BLE001
        log.warning("HQ office update failed: %s", e)
    return lines


def deliver_all(max_per_agent: int = 5) -> int:
    """Hand each agent its open bus messages via `on_message(msg) -> dict | None`. Returns messages handled."""
    handled = 0
    bus.expire(int(settings().get("team", {}).get("message_ttl_days", 7)))
    for name in enabled():
        mod = load(name)
        fn = getattr(mod, "on_message", None) if mod else None
        if not callable(fn):
            continue
        for msg in bus.inbox(name, limit=max_per_agent):
            if bus.answered_by(msg, name):
                continue
            try:
                result = fn(msg)
                bus.finish(msg["id"], name, result if isinstance(result, dict) else ({"text": str(result)} if result else None))
            except Exception as e:  # noqa: BLE001
                log.warning("%s could not handle message %s: %s", name, msg["id"], e)
                bus.finish(msg["id"], name, {"text": f"failed: {e}"}, ok=False)
            handled += 1
    # Answers and questions addressed to the owner go to Telegram.
    for msg in bus.inbox("owner", limit=10):
        try:
            from . import fmt

            telegram.send(fmt.Html(f"<b>💬 {fmt.esc(msg['sender'].title())}</b>\n{fmt.esc((msg['body'] or msg['subject'])[:1500])}"))
        except Exception:  # noqa: BLE001
            telegram.send(f"💬 {msg['sender'].title()}: {(msg['body'] or msg['subject'])[:1500]}")
        bus.finish(msg["id"], "owner", None)
    return handled


def morning_lines() -> list[str]:
    lines = []
    for name in enabled():
        line = _call(name, "morning")
        if line:
            lines.append(f"• {line}")
    return lines


def sheet_tabs() -> dict[str, list[list]]:
    """{tab title: rows incl. header} from every agent, for the Diablo HQ Sheet."""
    tabs: dict[str, list[list]] = {}
    for name in enabled():
        mod = load(name)
        if not mod:
            continue
        got = []
        try:
            if callable(getattr(mod, "sheet_tabs", None)):
                got = mod.sheet_tabs() or []
            elif callable(getattr(mod, "sheet_tab", None)):
                got = [mod.sheet_tab()]
        except Exception as e:  # noqa: BLE001
            log.warning("%s sheet tabs failed: %s", name, e)
        for item in got:
            if item and len(item) == 3:
                title, header, rows = item
                tabs[title] = [list(header), *[["" if v is None else v for v in r] for r in rows]]
    return tabs


def roster() -> str:
    """/team: one agent per short block, name bold, role on its own line."""
    blocks = [f"<b>👥 Diablo's team · {len(enabled())} working</b>"]
    for name in AGENTS:
        mod = load(name)
        role = getattr(mod, "ROLE", "not built yet") if mod else "unavailable"
        off = "" if name in enabled() else " · <i>off</i>"
        who = getattr(mod, "NAME", name.title()) if mod else name.title()
        blocks.append(f"{fmt.b(who)}{off}\n{fmt.esc(role)}")
    return fmt.Html("\n\n".join(blocks))


# ---------------------------------------------------------------- approvals digest

def _short(text: str, n: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def send_digest(force: bool = False) -> int:
    """One message with every pending item: [Approve all] [Review each]. Sent once a day (or forced)."""
    for name in {*AGENTS, *enabled()}:
        load(name)  # make sure actions are registered
    items = ledger.pending_approvals()
    if not items:
        return 0
    ids = ",".join(str(i["id"]) for i in items)
    with db.connect() as conn:
        if not force and db.kv_get(conn, "digest_sent_ids") == ids:
            return 0
        db.kv_set(conn, "digest_sent_ids", ids)
    from . import claims

    facts = claims.known()
    sure = sum(not claims.flag(i, facts) for i in items)  # Approve all leaves the unconfirmed ones out
    telegram.send(digest_text(items),
                  buttons=[([(f"✅ Approve all ({sure})", "dg:all")] if sure else []) + [("🔎 Review each", "dg:review")]])
    return len(items)


def digest_text(items: list[dict]) -> str:
    """'3 things need your OK' + one numbered line per item: '1 · Ultima — Launch …'."""
    from . import claims

    n, facts = len(items), claims.known()
    lines = [f"<b>🗂 {n} thing{'s' if n != 1 else ''} need{'s' if n == 1 else ''} your OK</b>", ""]
    for k, i in enumerate(items, 1):
        lines.append(f"{k} · {fmt.b(i['agent'].title())} — {fmt.esc(_short(i['title'], 90))}"
                     + (" ⚠️ not confirmed" if claims.flag(i, facts) else ""))
    return fmt.Html("\n".join(lines))


def _review_each() -> None:
    for i in ledger.pending_approvals():
        telegram.send(review_text(i), buttons=[[("✅ Approve", f"ap:{i['id']}"), ("❌ Skip", f"rj:{i['id']}")]])


def review_text(i: dict) -> str:
    """Bold title, agent name, then the detail folded (tap to expand)."""
    parts = [fmt.b(_short(i["title"], 200)), fmt.i(i["agent"].title())]
    detail = _short(i.get("detail") or "", 3300)
    if detail:
        parts.append(fmt.fold("", detail.splitlines()))
    return fmt.Html("\n".join(parts))


def handle_tap(kind: str, arg: str) -> str | None:
    """Callback buttons from the digest. Returns the reply text."""
    for name in {*AGENTS, *enabled()}:  # a paused agent's waiting items still work
        load(name)
    from . import engineer, results, strategist  # noqa: F401 - registers Diablo's own actions (proposals, code fixes)
    if kind == "dg" and arg == "all":
        from . import claims

        facts, items = claims.known(), ledger.pending_approvals()
        held = {i["id"] for i in items if claims.flag(i, facts)}  # rests on something he never confirmed: one by one only
        results = [ledger.decide(i["id"], True) for i in items if i["id"] not in held]
        failed = results.count("failed")
        n = len(results)
        return f"✅ Approved {n} item{'s' if n != 1 else ''}." + (f"\n⚠️ {failed} failed. See the Sheet." if failed else "") + (
            f"\n⚠️ {len(held)} left out: they claim something you haven't confirmed. Send /approvals to see them." if held else "")
    if kind == "dg" and arg.startswith("build:") and arg[6:].isdigit():
        return engineer.build_anyway(int(arg[6:]))
    if kind == "dg" and arg.startswith("wake:"):
        return results.wake(arg[5:])
    if kind == "dg" and arg == "review":
        _review_each()
        return None
    if kind in ("ap", "rj") and arg.isdigit():
        what = next((f" {i['title'][:90]}" for i in ledger.pending_approvals() if i["id"] == int(arg)), "")
        st = ledger.decide(int(arg), kind == "ap")
        return {"done": f"✅ Done.{what}", "rejected": f"❌ Skipped.{what}",
                "failed": f"⚠️ Approved, but it failed.{what} See the Sheet."}.get(st, f"Already {st}.{what}")
    return None


# ---------------------------------------------------------------- owner commands

# /command -> (agent, function name); the function takes the argument string and returns reply text.
COMMANDS: dict[str, tuple[str, str]] = {
    "dms": ("valkyrie", "command"),
    "health": ("valkyrie", "command"),
    "lead": ("testarossa", "command"),
    "aff": ("carrera", "command"),
    "earn": ("carrera", "command"),
    "deal": ("carrera", "command"),
    "paid": ("carrera", "command"),
    "exp": ("carrera", "command"),
    "money": ("senna", "command"),
    "sub": ("monza", "command"),
    "budget": ("monza", "command"),
    "hire": ("factory", "command"),
    "agents": ("factory", "command"),
    "fire": ("factory", "command"),
}


def handle_command(cmd: str, arg: str) -> str:
    if cmd == "team":
        from . import results

        asleep = [a for a in AGENTS if a in results.paused()]
        if not asleep:
            return roster()
        telegram.send(roster(), buttons=[[(f"▶️ Wake {a.title()}", f"dg:wake:{a}")] for a in asleep])
        return ""
    if cmd == "approvals":
        n = send_digest(force=True)
        return "" if n else "Nothing waiting for you. ✅"
    if cmd == "ask":  # /ask <agent> <text>: the owner talks to one agent through the bus
        who, _, text = arg.partition(" ")
        if who.lower() not in enabled() or not text.strip():
            return "Use: /ask <agent> <question>, e.g. /ask senna how much did we earn this week?"
        bus.post("owner", who.lower(), text.strip()[:200], text.strip())
        return f"📨 Sent to {who.title()}. The answer comes in the next check (within 2 hours)."
    agent, fn = COMMANDS.get(cmd, (None, None))
    if not agent:
        return telegram.HELP
    if agent == "factory":
        from .agents import factory as mod
        return mod.command(cmd, arg) or "OK."
    mod = load(agent)
    f = getattr(mod, fn, None) if mod else None
    if not callable(f):
        return f"{agent.title()} isn't ready for /{cmd} yet."
    try:
        return f(cmd, arg) or "OK."
    except Exception as e:  # noqa: BLE001
        return f"⚠️ /{cmd} failed: {e}"
