"""Carousels & Stories: planning (mock LLM), rendering (mock Remotion), Graph publishing (mock requests)."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from diablo import db as dbmod
from diablo.production import carousel
from diablo.publish import ig_images

KW = "INBOX"
LLM_CAROUSEL = {
    "slides": [
        {"headline": "Your inbox can answer itself", "accent": ["itself"], "body": "Here is how."},
        {"headline": "Sort mail with one agent", "accent": ["one"], "body": "Labels everything as it lands.",
         "visual": {"type": "checklist", "title": "does", "items": ["Sorts", "Drafts", "Flags"]}},
        {"headline": "Run it from the terminal", "accent": ["nope"], "visual": {"type": "terminal", "command": "npx agent init"}},
        {"headline": "Cost", "body": " ".join(["word"] * 60), "visual": {"type": "bogus"}},
        {"headline": "Compare", "visual": {"type": "compare", "left": {"label": "VA", "value": "$900"}, "right": {"label": "bot", "value": "$0"}}},
        {"headline": "Recap", "visual": {"type": "flow", "nodes": ["Read", "Draft", "Approve"]}},
        {"headline": "Want the setup?", "accent": ["setup?"]},
    ],
    "caption": "Your inbox, on autopilot.\nSave this. Comment INBOX for the full guide.",
}
LLM_STORIES = {"frames": [
    {"kind": "teaser", "headline": "My inbox answers itself", "accent": ["itself"], "body": "New reel on my profile"},
    {"kind": "value", "headline": "One agent per job", "visual": {"type": "flow", "nodes": ["Read", "Reply"]}},
    {"kind": "poll", "headline": "Which first?", "options": ["Email", "Leads", "Extra"]},
    {"kind": "link", "headline": "Want the guide?", "action": "dm"},
]}


@pytest.fixture
def reel(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    guide = tmp_path / "guide.md"
    guide.write_text("# Inbox agent\n1. Connect Gmail\n2. Add rules")
    script = {"title": "Inbox agent", "hook": "My inbox answers itself", "hashtags": ["#aiagents"],
              "scenes": [{"narration": "My inbox answers itself."}, {"narration": "Comment INBOX."}]}
    with dbmod.connect() as db:
        db.execute("INSERT INTO reels (id, keyword, status, script_json, guide_path, production_json, created_at) VALUES (1,?,?,?,?,?,?)",
                   ("inbox", "rendered", json.dumps(script), str(guide), json.dumps({"theme": "dark"}), dbmod.now()))
    return 1


def fake_npx(*args, timeout=0):
    """Pretend Remotion rendered one JPEG per slide into the --sequence folder."""
    out = Path(args[3])
    props = json.loads(Path(next(a for a in args if a.startswith("--props=")).split("=", 1)[1]).read_text())
    out.mkdir(parents=True, exist_ok=True)
    for i in range(len(props["slides"])):
        (out / f"element-{i}.jpeg").write_bytes(b"\xff\xd8jpeg")
    fake_npx.calls.append((args, props))


def test_plan_carousel_cleans_and_stores(reel, monkeypatch):
    prompts = []
    monkeypatch.setattr(carousel.llm, "ask_json", lambda p, **k: prompts.append((p, k)) or LLM_CAROUSEL)
    plan = carousel.plan_carousel(reel)
    s = plan["slides"]
    assert prompts[0][1]["tier"] == "smart" and "Connect Gmail" in prompts[0][0]  # guide feeds the prompt
    assert s[0]["kind"] == "cover" and s[-1] == {**s[-1], "kind": "cta", "keyword": KW}
    assert 6 <= len(s) <= 8 and [x["number"] for x in s[1:-1]] == list(range(1, len(s) - 1))
    assert s[2]["accent"] == []                                   # accent must be a headline word
    assert s[3]["visual"] == {"type": "none"}                     # unknown visual dropped
    assert all(len((x["headline"] + " " + x.get("body", "")).split()) <= carousel.MAX_WORDS for x in s)
    assert plan["theme"] == "dark" and plan["caption"].endswith("#aiagents")
    with dbmod.connect() as db:
        row = db.execute("SELECT * FROM extras WHERE id=?", (plan["extra_id"],)).fetchone()
    assert row["kind"] == "carousel" and row["status"] == "planned"


def test_plan_stories_arc(reel, monkeypatch):
    monkeypatch.setattr(carousel.llm, "ask_json", lambda p, **k: LLM_STORIES)
    plan = carousel.plan_stories(reel)
    kinds = [f["kind"] for f in plan["slides"]]
    assert kinds == ["teaser", "point", "poll", "link"]
    assert plan["slides"][2]["options"] == ["Email", "Leads"]
    assert plan["slides"][-1]["keyword"] == KW and plan["slides"][-1]["action"] == "dm"


def test_render_uses_one_bundle_and_jpegs(reel, tmp_path, monkeypatch):
    fake_npx.calls = []
    monkeypatch.setattr(carousel.motion, "ensure_deps", lambda: None)
    monkeypatch.setattr(carousel.motion, "_npx", fake_npx)
    plan = carousel.clean_carousel(LLM_CAROUSEL, KW)
    paths = carousel.render_carousel(plan, "dark", tmp_path / "out")
    assert [p.name for p in paths][:2] == ["slide-01.jpg", "slide-02.jpg"] and len(paths) == len(plan["slides"])
    args, props = fake_npx.calls[0]
    assert args[1:3] == (carousel.ENTRY, "CarouselDeck") and "--sequence" in args and props["theme"] == "dark"
    story = carousel.render_stories(carousel.clean_stories(LLM_STORIES, KW), None, tmp_path / "out")
    assert len(story) == 4 and fake_npx.calls[1][0][2] == "StoryDeck"


def test_due_times():
    posted = "2026-11-24T13:30:00+00:00"  # 19:00 IST Tuesday
    c = carousel.due_time("carousel", posted, at=datetime(2026, 11, 24, 14, tzinfo=timezone.utc))
    assert c == datetime(2026, 11, 25, 7, 30, tzinfo=timezone.utc)  # 13:00 IST next day
    s = carousel.due_time("story", posted, at=datetime(2026, 11, 24, 13, 31, tzinfo=timezone.utc))
    assert s == datetime(2026, 11, 24, 14, 0, tzinfo=timezone.utc)
    assert carousel.wants_carousel(datetime(2026, 11, 24, 6, tzinfo=timezone.utc))      # Tuesday
    assert not carousel.wants_carousel(datetime(2026, 11, 25, 6, tzinfo=timezone.utc))  # Wednesday


def test_make_approve_and_post(reel, tmp_path, monkeypatch):
    from diablo import telegram

    sent = []
    monkeypatch.setattr(carousel, "RENDERS", tmp_path / "r")
    monkeypatch.setattr(carousel.llm, "ask_json", lambda p, **k: LLM_CAROUSEL if "carousel" in p else LLM_STORIES)
    monkeypatch.setattr(carousel.motion, "ensure_deps", lambda: None)
    fake_npx.calls = []
    monkeypatch.setattr(carousel.motion, "_npx", fake_npx)
    monkeypatch.setattr(telegram, "send_photos", lambda paths, caption="": sent.append(("photos", len(paths))))
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None: sent.append(("msg", buttons)))
    cid = carousel.make(reel, "carousel")
    sid = carousel.make(reel, "story")
    assert sent[1][1] == [[("✅ Approve", f"xapprove:{cid}"), ("❌ Reject", f"xreject:{cid}")]]
    assert carousel.get(cid)["status"] == "awaiting_approval"

    assert "Approved" in carousel.on_action("xapprove", cid)
    assert "Approved" in carousel.on_action("xapprove", sid)
    assert carousel.get(sid)["due_at"] is None  # story waits for the reel to go live

    posted = []
    monkeypatch.setattr(ig_images, "publish_carousel", lambda paths, caption: posted.append(("c", len(paths))) or "C1")
    monkeypatch.setattr(ig_images, "publish_story", lambda p: posted.append(("s", p)) or f"S{len(posted)}")
    with dbmod.connect() as db:
        db.execute("UPDATE reels SET status='posted', posted_at='2026-11-24T13:30:00+00:00' WHERE id=1")
    far = datetime(2030, 1, 1, tzinfo=timezone.utc)
    assert carousel.post_due(far) == [cid]   # carousel goes; the story only gets its slot now
    assert carousel.post_due(far) == [sid]
    assert carousel.post_due(far) == []
    assert json.loads(carousel.get(cid)["ig_media_ids"]) == ["C1"] and len(json.loads(carousel.get(sid)["ig_media_ids"])) == 4
    assert "not found" in carousel.on_action("xreject", 999)

    # retry: a story that fails half-way resumes without re-posting frames, and gives up after 3 tries
    sid2 = carousel.make(reel, "story")
    carousel.on_action("xapprove", sid2)  # reel already live, so it's due straight away
    calls = {"n": 0}

    def flaky(p):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("Graph hiccup")
        return f"F{calls['n']}"

    monkeypatch.setattr(ig_images, "publish_story", flaky)
    assert carousel.post_due(far) == [] and carousel.get(sid2)["status"] == "approved"
    assert json.loads(carousel.get(sid2)["ig_media_ids"]) == ["F1"]
    assert carousel.post_due(far) == [sid2]
    assert json.loads(carousel.get(sid2)["ig_media_ids"]) == ["F1", "F3", "F4", "F5"]  # frame 1 not re-posted
    sid3 = carousel.make(reel, "story")
    carousel.on_action("xapprove", sid3)
    monkeypatch.setattr(ig_images, "publish_story", lambda p: (_ for _ in ()).throw(RuntimeError("down")))
    for _ in range(3):
        carousel.post_due(far)
    assert carousel.get(sid3)["status"] == "failed"


# ---------------------------------------------------------------- Graph API (mocked)

class Resp:
    def __init__(self, data, status=200):
        self._d, self.status_code, self.content = data, status, b"x"

    def json(self):
        return self._d


@pytest.fixture
def graph(tmp_path, monkeypatch):
    monkeypatch.setenv("IG_USER_ID", "IG1")
    monkeypatch.setenv("META_PAGE_ID", "PAGE1")
    monkeypatch.setattr(ig_images.meta, "access_token", lambda: "tok")
    monkeypatch.setattr(ig_images.meta, "base_url", lambda: "https://graph.example/v27.0")
    log = {"post": [], "get": [], "delete": []}
    n = {"photo": 0, "container": 0}

    def post(url, data=None, files=None, timeout=0):
        log["post"].append((url, dict(data or {}), bool(files)))
        if url.endswith("/photos"):
            n["photo"] += 1
            return Resp({"id": f"P{n['photo']}", "post_id": "x"})
        if url.endswith("/media_publish"):
            return Resp({"id": "MEDIA9"})
        n["container"] += 1
        return Resp({"id": f"C{n['container']}"})

    def get(path, params=None, **k):
        log["get"].append((path, params))
        if params and params.get("fields") == "images":
            return {"images": [{"width": 720, "source": f"https://cdn/{path}-small.jpg"}, {"width": 1080, "source": f"https://cdn/{path}.jpg"}]}
        return {"status_code": "FINISHED"}

    monkeypatch.setattr(ig_images.requests, "post", post)
    monkeypatch.setattr(ig_images.requests, "delete", lambda url, **k: log["delete"].append(url))
    monkeypatch.setattr(ig_images.meta, "get", get)
    from diablo.publish import instagram
    monkeypatch.setattr(instagram.requests, "post", post)
    monkeypatch.setattr(instagram.meta, "get", get)
    imgs = []
    for i in range(3):
        p = tmp_path / f"s{i}.jpg"
        p.write_bytes(b"\xff\xd8jpeg")
        imgs.append(str(p))
    return log, imgs


def test_publish_carousel_flow(graph):
    log, imgs = graph
    assert ig_images.publish_carousel(imgs, "cap") == "MEDIA9"
    photos = [p for p in log["post"] if p[0].endswith("/PAGE1/photos")]
    assert len(photos) == 3 and all(p[1]["published"] == "false" and p[2] for p in photos)
    items = [p[1] for p in log["post"] if p[0].endswith("/IG1/media") and p[1].get("is_carousel_item")]
    assert [i["image_url"] for i in items] == ["https://cdn/P1.jpg", "https://cdn/P2.jpg", "https://cdn/P3.jpg"]  # largest rendition
    parent = next(p[1] for p in log["post"] if p[1].get("media_type") == "CAROUSEL")
    assert parent["children"] == "C1,C2,C3" and parent["caption"] == "cap"
    assert next(p[1] for p in log["post"] if p[0].endswith("media_publish"))["creation_id"] == "C4"
    assert len(log["delete"]) == 3  # temporary Page photos cleaned up


def test_publish_story_and_custom_host(graph):
    log, imgs = graph
    assert ig_images.publish_story(imgs[0], hoster=lambda p: "https://host/x.jpg") == "MEDIA9"
    c = next(p[1] for p in log["post"] if p[0].endswith("/IG1/media"))
    assert c == {**c, "image_url": "https://host/x.jpg", "media_type": "STORIES"}
    assert not any(p[0].endswith("/photos") for p in log["post"])


def test_rejects_bad_inputs(graph, tmp_path):
    _, imgs = graph
    png = tmp_path / "a.png"
    png.write_bytes(b"x")
    with pytest.raises(ValueError):
        ig_images.publish_carousel(imgs[:1], "cap")
    with pytest.raises(ValueError):
        ig_images.publish_story(str(png))
    assert re.search(r"8 MB", ig_images.__doc__ or "")
