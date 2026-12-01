"""Diablo's orchestrator: weekly goals, routing, guardrails and real agent-to-agent flows over the bus."""
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from diablo import bus, db as dbmod, llm, team
from diablo.agents import orchestrator as orch
from diablo.money import ledger

IST = ZoneInfo("Asia/Kolkata")
MONDAY = datetime(2026, 11, 30, 10, 0, tzinfo=IST).astimezone(timezone.utc)
AGENTS = ["diablo", "senna", "testarossa", "ultima", "carrera", "chiron", "miura", "valkyrie"]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    cfg = {"timezone": "Asia/Kolkata", "orchestrator": {}}
    monkeypatch.setattr(orch, "settings", lambda: cfg)
    monkeypatch.setattr(orch, "_now", lambda: MONDAY)
    monkeypatch.setattr(team, "enabled", lambda: list(AGENTS))

    def no_llm(*a, **k):
        raise AssertionError("unexpected LLM call")
    monkeypatch.setattr(llm, "ask_json", no_llm)
    with dbmod.connect() as conn:
        bus.ensure_tables(conn)
        ledger.ensure_tables(conn)
    return cfg


def _queue():
    with dbmod.connect() as conn:
        return json.loads(dbmod.kv_get(conn, "queue", "[]"))


def _reel(rid, kw, days_ago=10, guide=True, views=1000):
    at = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat(timespec="seconds")
    with dbmod.connect() as conn:
        conn.execute("INSERT INTO reels (id, keyword, status, script_json, insights_json, guide_path, posted_at, "
                     "ig_media_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (rid, kw, "posted", json.dumps({"title": f"{kw} agent", "hook": "h"}),
                      json.dumps({"views": views, "saved": 5}), "g.md" if guide else None, at, f"m{rid}", at, at))


# ---------------------------------------------------------------- weekly plan

def test_weekly_plan_with_llm(env, monkeypatch):
    prompts = []

    def fake(prompt, **k):
        prompts.append(prompt)
        return {"goals": [{"agent": "senna", "goal": "Answer money asks", "metric": "messages_done", "target": 2},
                          {"agent": "ultima", "goal": "List a kit", "metric": "products_listed", "target": 1},
                          *[{"agent": "chiron", "goal": f"g{i}", "metric": "crossposts", "target": 3} for i in range(5)],
                          {"agent": "nobody", "goal": "x", "metric": "followers", "target": 1},
                          {"agent": "diablo", "goal": "Grow", "metric": "followers", "target": 50}],
                "requests": [{"to": "carrera", "subject": "affiliate links", "payload": {"reel_id": 1}},
                             {"to": "owner", "subject": "spam"}]}
    monkeypatch.setattr(llm, "ask_json", fake)
    lines = orch.weekly_plan()
    assert lines and "weekly plan 2026-W49" in lines[0] and "rule-based" not in lines[0]
    assert "1,000 Instagram followers" in prompts[0] and "senna:" in prompts[0]
    week = orch.week_id()
    assert len(bus.goals_for("chiron", week)) == 3          # capped at 3 per agent
    assert bus.goals_for("diablo", week)[0]["target"] == 50
    assert bus.goals_for("miura", week)                     # forgotten agents get a fallback goal
    assert not bus.goals_for("nobody", week)
    inbox = bus.inbox("carrera")
    assert inbox[0]["sender"] == "diablo" and inbox[0]["payload"] == {"reel_id": 1}
    assert not bus.inbox("owner")
    assert orch.weekly_plan() == []                         # kv-gated: once a week


def test_weekly_plan_fallback_and_monday_gate(env, monkeypatch):
    monkeypatch.setattr(orch, "_now", lambda: MONDAY + timedelta(days=1))
    assert orch.weekly_plan() == []                         # not Monday

    def boom(*a, **k):
        raise RuntimeError("quota")
    monkeypatch.setattr(llm, "ask_json", boom)
    lines = orch.weekly_plan(force=True)
    assert "rule-based" in lines[0]
    goals = bus.goals_for("testarossa", orch.week_id())
    assert goals[0]["metric"] == "leads_new" and goals[0]["target"] == 2
    assert any(g["metric"] == "reels_posted" for g in bus.goals_for("diablo", orch.week_id()))


def test_llm_budget(env, monkeypatch):
    env["orchestrator"] = {"max_llm_calls_day": 2}
    assert orch.spend_llm() and orch.spend_llm("jesko", per_who=1)
    assert not orch.spend_llm("jesko", per_who=5)          # team cap reached
    assert orch.llm_used() == 2 and orch.llm_used("jesko") == 1


# ---------------------------------------------------------------- routing + guardrails

def test_keyword_and_llm_routing(env, monkeypatch):
    assert orch.route("need the affiliate links for reel 3") == "carrera"
    assert orch.route("what is our revenue this week?") == "senna"
    assert orch.route("crosspost reel 4 to threads") == "chiron"
    calls = []
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: calls.append(p) or {"agent": "miura"})
    assert orch.route("we should grow the email audience somehow") == "miura" and len(calls) == 1
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: {"agent": "hacker"})
    assert orch.route("something vague") is None
    assert orch.route("revenue please", exclude="senna") != "senna"


def test_loop_guard_and_message_cap(env):
    env["orchestrator"] = {"max_depth": 4, "max_msgs_per_agent_day": 3}
    a = bus.post("senna", "ultima", "q1")
    b = bus.post("ultima", "senna", "q2", parent_id=a)
    c = bus.post("senna", "ultima", "q3", parent_id=b)
    assert orch.depth(c) == 3
    d = orch.send("ultima", "senna", "q4", parent_id=c)    # depth 4: allowed
    assert d and orch.send("senna", "ultima", "q5", parent_id=d) is None   # depth 5: stopped
    bus.post("x", "diablo", "make reel", payload={"topic": "t"}, parent_id=d)
    assert orch.on_message(bus.inbox("diablo")[0]) is None   # chain too deep: dropped, nothing queued
    assert _queue() == []
    assert orch.send("chiron", "senna", "1") and orch.send("chiron", "senna", "2")
    assert orch.send("chiron", "senna", "3") and orch.send("chiron", "senna", "4") is None  # daily cap


def test_make_reel_and_approvals(env):
    env["orchestrator"] = {"max_auto_reels_day": 1}
    mid = bus.post("miura", "diablo", "make reel", payload={"topic": "Claude computer use"})
    r = orch.on_message(bus.inbox("diablo")[0])
    assert r["status"] == "queued" and _queue() == ["Claude computer use"]
    bus.finish(mid, "diablo", r)
    assert orch.on_message({"id": 0, "sender": "miura", "kind": "request", "subject": "make reel",
                            "payload": {"topic": "Claude computer use"}})["status"] == "approval"  # cap reached
    item = ledger.pending_approvals()[-1]
    assert item["action"] == "diablo.make_reel"
    assert ledger.decide(item["id"], True) == "done" and _queue() == ["Claude computer use"]   # deduped
    r = orch.on_message({"id": 0, "sender": "carrera", "kind": "request", "subject": "need approval",
                         "payload": {"title": "Pitch Lindy", "detail": "email draft", "action": "carrera.send_pitch",
                                     "payload": {"prospect": 1}}})
    item = ledger.pending_approvals()[-1]
    assert r["approval_id"] == item["id"] and item["agent"] == "carrera" and item["action"] == "carrera.send_pitch"


# ---------------------------------------------------------------- review + reporting

def test_review_hits_and_nudges(env, monkeypatch):
    week = orch.week_id()
    bus.set_goal(week, "ultima", "List a kit", "products_listed", 1)
    bus.set_goal(week, "testarossa", "Get leads", "leads_new", 5)
    ledger.upsert_lead("testarossa", "offdefault", "r1", name="A")
    with dbmod.connect() as conn:
        from diablo.money import ultima
        ultima.ensure_tables(conn)
        conn.execute("INSERT INTO products (slug, title, status, listed_at) VALUES ('k','Kit','listed',?)", (dbmod.now(),))
    orch.review()
    g = {x["agent"]: x for x in orch._goals()}
    assert g["ultima"]["status"] == "hit" and g["testarossa"]["current"] == 1
    assert orch.review() == []                               # once a day
    monkeypatch.setattr(orch, "_now", lambda: MONDAY + timedelta(days=3))
    lines = orch.review()
    assert any("nudged 1" in x for x in lines)
    nudge = bus.inbox("testarossa")[0]
    assert nudge["kind"] == "fyi" and nudge["payload"]["goal_id"] == g["testarossa"]["id"]
    card = orch.scorecard()
    assert "✅ List a kit 1/1" in card and "⚠️ Get leads 1/5" in card
    assert orch.morning().startswith("Diablo: 2 goals this week · 1 on track ·")
    title, header, rows = orch.sheet_tab()
    assert title == "Goals & messages" and rows[0][0] == "goal" and any(r[0] == "message" for r in rows)
    assert {c["check"] for c in orch.health()} >= {"Diablo LLM budget", "Team message bus"}


# ---------------------------------------------------------------- real collaboration flows (team.deliver_all)

def test_flow_money_signal_to_ultima_kit_and_followup_reel(env, monkeypatch):
    """Senna's per-reel money -> Diablo -> Ultima builds a kit -> Ultima reports back; a follow-up reel is queued."""
    from diablo.money import ultima
    _reel(1, "email triage")
    _reel(2, "invoice bot")
    ledger.record_revenue("carrera", "affiliate:make", "commission", 10, "USD", ref="x", reel_id=1)
    lines = orch.proactive()
    assert any("Ultima" in x for x in lines) and any("follow-up reel" in x for x in lines)
    assert "email triage" in _queue()[0]
    assert team.deliver_all() == 1                         # Ultima queues the kit (Diablo was served first)
    assert team.deliver_all() == 1                         # next pass: Diablo notes Ultima's reply
    with dbmod.connect() as conn:
        p = dict(conn.execute("SELECT * FROM products").fetchone())
    assert json.loads(p["source_reel_ids"]) == [1] and p["status"] == "idea"
    built = []
    monkeypatch.setattr(ultima, "build_product", lambda pid: built.append(pid))
    monkeypatch.setattr(ultima, "queue_launch", lambda pid: built.append(-pid))
    assert "team request" in ultima._build_requested()[0] and built == [p["id"], -p["id"]]
    reply = [m for m in bus.recent() if m["subject"] == "Re: build kit" and m["sender"] == "ultima"]
    assert reply and reply[0]["recipient"] == "diablo"
    assert orch.proactive(force=True) == []                # same reel is not pushed twice


def test_flow_help_routed_and_answer_relayed(env):
    """Chiron is blocked -> Diablo routes to Senna -> Senna answers -> Diablo relays the answer to Chiron."""
    _reel(1, "email triage")
    ledger.record_revenue("ultima", "gumroad", "sale", 12, "USD", ref="o1", reel_id=1)
    ask = bus.post("chiron", "diablo", "blocked: which reels earn money per reel?")
    team.deliver_all()
    team.deliver_all()
    got = [m for m in bus.recent() if m["recipient"] == "chiron"]
    assert any("Forwarded to Senna" in (m["body"] or "") for m in got)
    relayed = [m for m in got if "Top earners" in (m["body"] or "")]
    assert relayed and relayed[0]["sender"] == "diablo" and relayed[0]["parent_id"] == ask


def test_flow_lead_handoff_then_pipeline_numbers(env):
    """Carrera hands a lead to Testarossa (fyi) -> Miura asks Senna for revenue and sees the new lead."""
    bus.post("carrera", "testarossa", "lead: agency wants an agent", kind="fyi",
             payload={"name": "Riya", "company": "Acme", "contact": "riya@acme.test", "value": 800, "ref": "acme"})
    team.deliver_all()
    with dbmod.connect() as conn:
        lead = dict(conn.execute("SELECT * FROM leads").fetchone())
    assert lead["agent"] == "testarossa" and lead["company"] == "Acme" and lead["stage"] == "new"
    q = bus.post("miura", "senna", "revenue summary", payload={"period": "week"})
    team.deliver_all()
    reply = bus.thread(q)[1]
    assert reply["recipient"] == "miura" and "1 new lead" in reply["body"]
    assert json.loads(reply["payload"])["summary"]["pipeline_inr"] > 0


def test_flow_radar_to_newsletter_and_budget_question(env):
    """Hot radar story -> Diablo -> Miura stashes it for Friday's email; Ultima asks Valkyrie about the budget."""
    from diablo.growth import miura, radar
    with dbmod.connect() as conn:
        radar.ensure_tables(conn)
        conn.execute("INSERT INTO radar_items (id, source, title, url, score, angle, queued, seen_at) VALUES "
                     "('a','hn','OpenAI ships agent builder','https://x.test/a',9,'what it means',1,?)", (dbmod.now(),))
        dbmod.kv_set(conn, "valkyrie_last", json.dumps({"at": dbmod.now(), "checks": [
            {"check": "GitHub Actions minutes", "status": "green", "detail": "300/2000 min (15%)", "fix": ""}]}))
    assert any("Miura" in x for x in orch.proactive())
    q = bus.post("ultima", "valkyrie", "budget check")
    team.deliver_all()
    items = miura.week_items()
    assert any(i["title"] == "OpenAI ships agent builder" and i["guide_url"] == "https://x.test/a" for i in items)
    ans = bus.thread(q)[1]
    assert ans["recipient"] == "ultima" and "300/2000" in ans["body"] and "Gemini today" in ans["body"]
    hot = bus.post("chiron", "miura", "radar topic")
    team.deliver_all()
    assert "OpenAI ships agent builder" in bus.thread(hot)[1]["body"]


def test_agent_handlers_answer_cheaply(env):
    from diablo.money import carrera, testarossa
    from diablo.growth import chiron
    from diablo.agents import valkyrie
    assert "isn't posted" in chiron.on_message({"kind": "request", "subject": "crosspost", "payload": {"reel_id": 9}})["text"] \
        or "No reel" in chiron.on_message({"kind": "request", "subject": "crosspost", "payload": {"reel_id": 9}})["text"]
    assert "not on the sponsor list" in carrera.on_message({"kind": "request", "subject": "sponsor fit",
                                                            "payload": {"company": "Nope"}})["text"]
    assert carrera.on_message({"kind": "reply", "subject": "Re: x"}) is None
    r = testarossa.on_message({"kind": "request", "subject": "case study", "payload": {}})
    assert "title" in r and r.get("topic") is None          # peek never consumes
    assert "not checked yet" in valkyrie.on_message({"kind": "request", "subject": "health"})["text"]
