"""Offline tests for Veyron (long-form video). Renders, TTS, LLM and uploads are faked."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from diablo import bus, llm
from diablo import db as dbmod
from diablo.growth import veyron
from diablo.growth.veyron_parts import studio
from diablo.money import ledger
from diablo.publish import youtube as yt


def scene(n=30, visual=None):
    return {"narration": " ".join(["word"] * n), "accent": ["word"], "visual": visual or {"type": "agents", "count": 3, "label": "hq"}}


def raw_outline(chapters=6):
    return {
        "topic": "Email agent", "title_options": ["Build an AI email agent (full walkthrough)", "Email on autopilot"],
        "keywords": ["ai email agent", "gmail automation"], "tags": ["ai agents", "gmail"],
        "description": "We build it step by step.", "thumbnail_text": "Email agent build", "thumbnail_accent": "agent",
        "chapters": [{"title": f"Chapter {i + 1}", "scenes": [scene(), scene(visual={"type": "nope"}), scene()]}
                     for i in range(chapters)] + [{"title": "empty", "scenes": [{"narration": ""}]}],
        "clip_chapters": [2, 4, 99],
    }


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(veyron, "RENDERS", tmp_path / "renders")
    for k in ("GITHUB_TOKEN", "GITHUB_REPOSITORY", "YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(veyron, "candidates", lambda limit=6: [{"reel_id": 7, "title": "AI agent answers emails", "keyword": "AGENT", "views": 9000}])
    monkeypatch.setattr(llm, "ask_json", lambda prompt, **kw: raw_outline())
    return tmp_path


def fake_render(calls):
    def render(chapter, index, total, keyword, work, **kw):
        work.mkdir(parents=True, exist_ok=True)
        p = work / "chapter.mp4"
        p.write_bytes(b"mp4")
        calls.append((index, kw.get("last_chapter")))
        return {"path": str(p), "seconds": 60.0, "render_s": 600.0}
    return render


def inbox_of(agent):
    with dbmod.connect() as conn:
        bus.ensure_tables(conn)
        return [dict(r) for r in conn.execute("SELECT * FROM messages WHERE recipient=?", (agent,))]


def test_clean_outline_validates_visuals_and_chapters():
    o = veyron.clean_outline(raw_outline(), "AGENT", 10, {"title": "SEO title", "keyword": "ai email agent", "tags": ["seo tag"]})
    assert len(o["chapters"]) == 6  # the empty chapter is dropped
    assert o["title"] == "Build an AI email agent (full walkthrough)" and "SEO title" in o["title_options"]
    assert o["keywords"][0] == "ai email agent" and o["tags"][0] == "ai email agent"
    assert o["chapters"][0]["scenes"][1]["visual"]["type"] == "orbit"  # unknown type -> Orbit
    assert o["chapters"][-1]["scenes"][-1]["visual"] == {"type": "cta", "keyword": "AGENT"}
    assert all(sc["visual"]["type"] != "cta" for ch in o["chapters"][:-1] for sc in ch["scenes"])
    assert o["clip_chapters"] == [2, 4] and "seo tag" in o["tags"]
    with pytest.raises(ValueError):
        veyron.clean_outline({"chapters": [{"title": "x", "scenes": [scene()]}]}, "AGENT")


def test_plan_week_once_and_asks_huayra(env):
    row = veyron.plan_week()
    assert row["topic"] == "AI agent answers emails" and row["status"] == "topic"
    msgs = inbox_of("huayra")
    assert len(msgs) == 1 and msgs[0]["subject"] == "seo youtube"
    assert json.loads(msgs[0]["payload"])["title"] == "AI agent answers emails"
    assert veyron.plan_week() is None  # same week: nothing new


def test_huayra_reply_then_outline(env):
    row = veyron.plan_week()
    assert veyron.maybe_outline(row) == []  # still waiting for SEO input
    reply = {"kind": "reply", "sender": "huayra", "parent_id": row["huayra_msg"], "subject": "Re: titles",
             "payload": {"title": "Best SEO title", "keyword": "email agent", "tags": ["x"]}}
    assert veyron.on_message(reply) is None
    with dbmod.connect() as conn:
        row = veyron._row(conn, row["id"])
    lines = veyron.maybe_outline(row)
    assert "outlined 'Build an AI email agent" in lines[0]
    with dbmod.connect() as conn:
        row = veyron._row(conn, row["id"])
    assert row["status"] == "producing" and json.loads(row["chapters_json"]) == [None] * 6


def test_outline_after_wait_without_huayra(env):
    row = veyron.plan_week()
    old = (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat()
    veyron._set(row["id"], created_at=old)
    row["created_at"] = old
    assert veyron.maybe_outline(row)[0].startswith("Veyron: outlined")


def _producing(env):
    row = veyron.plan_week()
    veyron._set(row["id"], seo_json="{}")
    row["seo_json"] = "{}"
    veyron.maybe_outline(row)
    return row["id"]


def test_produce_resumes_within_budget_then_queues_approval(env, monkeypatch):
    lf = _producing(env)
    calls = []
    monkeypatch.setattr(studio, "concat", lambda paths, out: (out.write_bytes(b"x"), out)[1])
    monkeypatch.setattr(studio, "thumbnail", lambda text, accent, out, **kw: (out.write_bytes(b"j"), out)[1])
    lines = veyron.produce(lf, budget_minutes=5, render_fn=fake_render(calls))
    assert len(calls) == 1 and "1/6" in lines[0]  # 10 min per chapter measured -> next doesn't fit in 5
    assert veyron.speed() == 6.0
    veyron.produce(lf, budget_minutes=500, render_fn=fake_render(calls))
    assert [c[0] for c in calls] == [0, 1, 2, 3, 4, 5] and calls[-1][1] is True
    with dbmod.connect() as conn:
        row = veyron._row(conn, lf)
    assert row["status"] == "awaiting_approval" and row["seconds"] == 360.0 and row["render_s"] == 3600.0
    ap = ledger.pending_approvals()
    assert ap[0]["action"] == "veyron.publish" and ap[0]["title"] == "Publish long video 'Build an AI email agent (full walkthrough)' (6:00)"
    assert "Chapters:\n0:00 Chapter 1\n1:00 Chapter 2" in ap[0]["detail"]


def test_produce_missing_chapter_file_is_redone(env, monkeypatch):
    lf = _producing(env)
    calls = []
    veyron._set(lf, chapters_json=json.dumps([{"path": str(env / "gone.mp4"), "seconds": 60, "render_s": 1}] + [None] * 5))
    monkeypatch.setattr(veyron, "finish", lambda lf_id: ["done"])
    veyron.produce(lf, budget_minutes=500, render_fn=fake_render(calls))
    assert calls[0][0] == 0 and len(calls) == 6


def test_render_failure_keeps_progress(env):
    lf = _producing(env)
    calls = []
    good = fake_render(calls)

    def flaky(chapter, index, *a, **kw):
        if index == 1:
            raise RuntimeError("chrome crashed")
        return good(chapter, index, *a, **kw)
    lines = veyron.produce(lf, budget_minutes=500, render_fn=flaky)
    assert "chapter 2 render failed" in lines[0]
    with dbmod.connect() as conn:
        row = veyron._row(conn, lf)
    st = json.loads(row["chapters_json"])
    assert st[0] and st[1] is None and "chrome crashed" in row["error"]


def test_publish_uploads_and_hands_off(env, monkeypatch):
    lf = _producing(env)
    monkeypatch.setattr(studio, "concat", lambda paths, out: (out.write_bytes(b"x"), out)[1])
    monkeypatch.setattr(studio, "thumbnail", lambda text, accent, out, **kw: (out.write_bytes(b"j"), out)[1])
    veyron.produce(lf, budget_minutes=500, render_fn=fake_render([]))
    got = {}

    def upload(path, title, desc, tags, privacy):
        got.update(path=path, title=title, desc=desc, tags=tags, privacy=privacy)
        return "VID123"
    monkeypatch.setattr(veyron, "upload_long", upload)
    monkeypatch.setattr(yt, "set_thumbnail", lambda vid, path: False)  # unverified channel
    aid = ledger.pending_approvals()[0]["id"]
    assert ledger.decide(aid, True) == "done"
    assert got["title"].startswith("Build an AI email agent") and "0:00 Chapter 1" in got["desc"]
    with dbmod.connect() as conn:
        row = veyron._row(conn, lf)
    assert row["status"] == "posted" and row["yt_video_id"] == "VID123" and "thumbnail not set" in row["error"]
    teaser = inbox_of("chiron")
    assert teaser and json.loads(teaser[0]["payload"])["url"] == "https://youtu.be/VID123"
    clips = [json.loads(m["payload"]) for m in inbox_of("diablo") if m["subject"] == "make reel"]
    assert [c["chapter"] for c in clips] == [2, 4] and all(c["source"] == "longform" for c in clips)
    assert "VID123" in veyron.status_line()


def test_rejected_approval_marks_row(env, monkeypatch):
    lf = _producing(env)
    monkeypatch.setattr(veyron, "finish", veyron.finish)
    monkeypatch.setattr(studio, "concat", lambda paths, out: (out.write_bytes(b"x"), out)[1])
    monkeypatch.setattr(studio, "thumbnail", lambda text, accent, out, **kw: (out.write_bytes(b"j"), out)[1])
    veyron.produce(lf, budget_minutes=500, render_fn=fake_render([]))
    ledger.decide(ledger.pending_approvals()[0]["id"], False)
    veyron._sync_approval()
    with dbmod.connect() as conn:
        assert veyron._row(conn, lf)["status"] == "rejected"


def test_upload_long_is_not_a_short(monkeypatch, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"0" * 1000)
    seen = {}
    monkeypatch.setattr(yt, "_start_session", lambda size, mime, meta: seen.update(meta=meta, size=size) or "https://up/session")
    monkeypatch.setattr(yt, "_send", lambda session, path, size, mime, chunk: {"id": "LONG1"})
    vid = veyron.upload_long(str(video), "A <long> title", "Intro\n\nChapters:\n0:00 A", ["ai agents", "#gmail"], "unlisted")
    assert vid == "LONG1" and seen["size"] == 1000
    sn = seen["meta"]["snippet"]
    assert "#Shorts" not in sn["description"] and "<" not in sn["title"] and sn["tags"] == ["ai agents", "gmail"]
    assert seen["meta"]["status"]["privacyStatus"] == "unlisted"


def test_tick_gates_renders_per_day(env, monkeypatch):
    produced = []
    monkeypatch.setattr(veyron, "produce", lambda lf_id: produced.append(lf_id) or [])
    lines = veyron.tick()
    assert any("this week's long video" in l for l in lines)
    with dbmod.connect() as conn:
        row = dict(conn.execute("SELECT * FROM longform").fetchone())
    veyron._set(row["id"], seo_json="{}")
    veyron.tick()  # outline + first render session
    veyron.tick()  # same day: no second session
    assert len(produced) == 1


def test_on_message_requests(env):
    r = veyron.on_message({"kind": "request", "sender": "diablo", "subject": "long video idea", "payload": {}})
    assert "AI agent answers emails" in r["text"]
    r = veyron.on_message({"kind": "request", "sender": "owner", "subject": "Long video idea",
                           "payload": {"topic": "Notion second brain agent"}})
    assert "Notion second brain agent" in r["text"]
    assert veyron.plan_week()["topic"] == "Notion second brain agent"
    assert veyron.on_message({"kind": "request", "subject": "status", "payload": {}})["text"].startswith("Veyron:")
    assert veyron.on_message({"kind": "request", "subject": "unrelated", "payload": {}}) is None


def test_reporting(env):
    lf = _producing(env)
    title, header, rows = veyron.sheet_tab()
    assert title == "Long videos" and rows[0][3] == "producing" and rows[0][4] == "0/6"
    assert "rendering, 0/6" in veyron.morning()
    checks = {h["check"]: h for h in veyron.health()}
    assert checks["Veyron YouTube"]["status"] == "amber"
    assert checks["Veyron render minutes"]["status"] == "green"
    assert lf


def test_description_and_props():
    o = veyron.clean_outline(raw_outline(3), "AGENT")
    state = [{"seconds": 61.2}, {"seconds": 75}, {"seconds": 3600}]
    d = veyron.youtube_description(o, state)
    assert "0:00 Chapter 1\n1:01 Chapter 2\n2:16 Chapter 3" in d and "#AiEmailAgent" in d
    assert veyron.mmss(3725) == "1:02:05"
    voiced = {"words": [{"word": "word", "start": i * 0.3, "end": i * 0.3 + 0.2, "scene": i // 30} for i in range(90)],
              "durations": [9.0, 9.0, 9.0], "total": 27.4}
    p = studio.chapter_props(o["chapters"][2], 2, 3, voiced, "AGENT", "a.wav", "light", 1.6, True, "full walkthrough")
    assert p["chapter"] == {"index": 3, "total": 3, "title": "Chapter 3"} and p["intro"] == 1.6
    assert p["beats"][-1]["visual"]["type"] == "cta" and p["beats"][0]["counter"] == "PART 1/3"


def test_thumbnail_is_1280x720(tmp_path):
    from PIL import Image

    out = studio.thumbnail("Build an email agent", "agent", tmp_path / "t.jpg")
    assert Image.open(out).size == (1280, 720)
    out = studio.thumbnail("", "", tmp_path / "d.jpg", theme="dark")
    assert Image.open(out).size == (1280, 720)
