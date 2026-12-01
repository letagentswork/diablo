"""Offline tests for Chiron (cross-posting). All HTTP is faked."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from diablo import config, llm, meta
from diablo import db as dbmod
from diablo.growth import chiron
from diablo.growth.platforms import base, bluesky, linkedin, threads, x
from diablo.money import ledger

ENV = {"META_PAGE_TOKEN": "ptok", "THREADS_TOKEN": "ttok", "THREADS_USER_ID": "tu1",
       "BSKY_HANDLE": "letagentswork.bsky.social", "BSKY_APP_PASSWORD": "app-pw"}


class Resp:
    def __init__(self, status=200, body=None, headers=None, content=None):
        self.status_code, self._body, self.headers = status, body, headers or {}
        self.content = content if content is not None else (json.dumps(body).encode() if body is not None else b"")
        self.text = self.content.decode(errors="ignore")

    def json(self):
        return self._body if self._body is not None else json.loads(self.content)


class FakeHTTP:
    """Routes (METHOD, url substring) -> Resp or callable(kwargs) -> Resp. Later routes win."""

    def __init__(self):
        self.routes, self.calls = [], []

    def on(self, method, part, resp):
        self.routes.insert(0, (method, part, resp))

    def __call__(self, method, url, **kw):
        self.calls.append((method, url, kw))
        for m, part, resp in self.routes:
            if m == method and part in url:
                return resp(kw) if callable(resp) else resp
        raise AssertionError(f"unexpected {method} {url}")

    def find(self, method, part):
        return [c for c in self.calls if c[0] == method and part in c[1]]


def happy(http: FakeHTTP):
    # Facebook
    http.on("POST", "/PAGE1/video_reels", lambda kw: Resp(body={"video_id": "FV1", "upload_url": "x"})
            if kw["data"]["upload_phase"] == "start" else Resp(body={"success": True}))
    http.on("POST", "rupload.facebook.com/video-upload/v27.0/FV1", Resp(body={"success": True}))
    # Threads
    http.on("POST", "/tu1/threads", Resp(body={"id": "TC1"}))
    http.on("POST", "/tu1/threads_publish", Resp(body={"id": "TM1"}))
    http.on("GET", "/TC1", Resp(body={"status": "FINISHED"}))
    http.on("GET", "/TM1", Resp(body={"permalink": "https://www.threads.com/@letagentswork/post/abc"}))
    # Bluesky
    http.on("POST", "createSession", Resp(body={
        "accessJwt": "jwt", "did": "did:plc:me", "handle": "letagentswork.bsky.social",
        "didDoc": {"service": [{"id": "#atproto_pds", "serviceEndpoint": "https://pds.example.host"}]}}))
    http.on("GET", "getServiceAuth", Resp(body={"token": "svc"}))
    http.on("POST", "uploadVideo", Resp(body={"jobId": "J1", "state": "JOB_STATE_RUNNING"}))
    http.on("GET", "getJobStatus", Resp(body={"jobStatus": {"jobId": "J1", "state": "JOB_STATE_COMPLETED",
                                                            "blob": {"$type": "blob", "ref": {"$link": "bafy"}}}}))
    http.on("POST", "createRecord", Resp(body={"uri": "at://did:plc:me/app.bsky.feed.post/3kx", "cid": "c"}))


def fake_meta(path, params=None, token=None, retries=3):
    if path == "me":
        return {"id": "PAGE1", "name": "Let Agents Work"}
    if path == "IG8":
        return {"permalink": "https://www.instagram.com/reel/XYZ/", "media_url": "https://cdn.example/reel.mp4",
                "thumbnail_url": "https://cdn.example/thumb.jpg"}
    if path == "FV1":
        return {"permalink_url": "/reel/FV1"}
    if path.endswith("/video_insights"):
        return {"data": [{"name": "blue_reels_play_count", "values": [{"value": 120}]}]}
    if path == "FV1" or path.startswith("FV"):
        return {}
    raise meta.GraphError(400, {"error": {"message": "nope"}})


CAPTIONS = {p: {"text": f"{p} caption about a lead-qualifying agent", "hashtags": ["#AIagents"]}
            for p in chiron.STYLE}


@pytest.fixture
def http(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    for k in [*ENV, "META_PAGE_ID", "LINKEDIN_TOKEN", "LINKEDIN_PERSON_URN", "X_ACCESS_TOKEN", "GITHUB_TOKEN",
              "GH_GUIDES_TOKEN"]:
        monkeypatch.delenv(k, raising=False)
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    s = config.settings()
    monkeypatch.setattr(chiron, "settings", lambda: {**s, "chiron": {}})
    monkeypatch.setattr(base, "_sleep", lambda s: None)
    monkeypatch.setattr(meta, "get", fake_meta)
    asked = []
    monkeypatch.setattr(llm, "ask_json", lambda prompt, **kw: asked.append(prompt) or CAPTIONS)
    fake = FakeHTTP()
    fake.asked = asked
    monkeypatch.setattr(base.requests, "request", fake)
    video = tmp_path / "reel.mp4"
    video.write_bytes(b"\x00" * 2048)
    script = {"title": "The agent that qualifies leads", "hook": "Stop answering DMs", "caption": "IG caption",
              "hashtags": ["AIagents"], "scenes": [{"narration": "Step one: connect your inbox."}]}
    now = datetime.now(timezone.utc)
    with dbmod.connect() as conn:
        conn.execute("INSERT INTO reels (id, status, ig_media_id, video_path, script_json, posted_at, created_at) "
                     "VALUES (8,'posted','IG8',?,?,?,?)", (str(video), json.dumps(script), now.isoformat(), dbmod.now()))
        conn.execute("INSERT INTO reels (id, status, ig_media_id, posted_at, created_at) VALUES (2,'posted','IG2',?,?)",
                     ((now - timedelta(days=20)).isoformat(), dbmod.now()))  # too old: never offered
    return fake


def rows():
    with dbmod.connect() as conn:
        return {r["platform"]: dict(r) for r in conn.execute("SELECT * FROM crossposts WHERE reel_id=8")}


def test_one_approval_then_posts_everywhere(http):
    happy(http)
    chiron.tick()
    pend = ledger.pending_approvals()
    assert [p["title"] for p in pend] == ["Cross-post reel #8 to Facebook, Threads, Bluesky"]
    assert json.loads(pend[0]["payload"]) == {"reel_id": 8, "platforms": ["facebook", "threads", "bluesky"]}
    assert "bluesky caption" in pend[0]["detail"]
    chiron.tick()
    assert len(ledger.pending_approvals()) == 1          # queued once per reel
    assert len(http.asked) == 1                           # one LLM call for all platforms, cached
    assert ledger.decide(pend[0]["id"], True) == "done"
    r = rows()
    assert {p: r[p]["status"] for p in r} == {"facebook": "posted", "threads": "posted", "bluesky": "posted"}
    assert r["facebook"]["url"] == "https://www.facebook.com/reel/FV1"
    assert r["bluesky"]["url"] == "https://bsky.app/profile/letagentswork.bsky.social/post/3kx"
    up = http.find("POST", "rupload")[0][2]
    assert up["headers"]["file_size"] == "2048" and up["headers"]["Authorization"] == "OAuth ptok"
    tc = http.find("POST", "/tu1/threads")[0][2]["data"]
    assert tc["media_type"] == "VIDEO" and tc["video_url"] == "https://cdn.example/reel.mp4"
    rec = http.find("POST", "createRecord")[0][2]["json"]["record"]
    assert rec["embed"]["$type"] == "app.bsky.embed.video" and len(rec["text"]) <= 300
    assert any(f["features"][0]["$type"].endswith("#link") for f in rec["facets"])
    n = len(http.calls)
    chiron.crosspost({"reel_id": 8, "platforms": ["facebook"]})   # idempotent: never re-posts
    assert len(http.calls) == n
    assert chiron.morning() == "Chiron: reel #8 on 3 platforms"
    title, header, data = chiron.sheet_tab()
    assert title == "Cross-posts" and header[0] == "Reel" and len(data) == 3


def test_missing_token_waits_then_posts(http, monkeypatch):
    happy(http)
    monkeypatch.delenv("THREADS_TOKEN")
    chiron.tick()
    ledger.decide(ledger.pending_approvals()[0]["id"], True)
    r = rows()
    assert r["threads"]["status"] == "waiting" and "THREADS_TOKEN" in r["threads"]["error"]
    assert chiron.morning() == "Chiron: reel #8 on 2 platforms · Threads waiting for THREADS_TOKEN"
    assert any(h["status"] == "amber" and "Threads" in h["check"] for h in chiron.health())
    monkeypatch.setenv("THREADS_TOKEN", "ttok")
    lines = chiron.tick()
    assert rows()["threads"]["status"] == "posted" and any("Threads: posted" in line for line in lines)


def test_failures_retry_three_times(http):
    happy(http)
    http.on("POST", "/PAGE1/video_reels", Resp(500, {"error": {"message": "boom"}}))
    chiron.tick()
    ledger.decide(ledger.pending_approvals()[0]["id"], True)
    assert rows()["facebook"]["status"] == "failed" and rows()["facebook"]["attempts"] == 1
    chiron.tick()
    chiron.tick()
    assert rows()["facebook"]["attempts"] == 3
    n = len(http.find("POST", "video_reels"))
    chiron.tick()
    assert len(http.find("POST", "video_reels")) == n     # gave up after 3
    assert any(h["status"] == "amber" and "reel #8" in h["check"] for h in chiron.health())


def test_bluesky_falls_back_to_link_card(http):
    happy(http)
    http.on("POST", "uploadVideo", Resp(400, {"error": "InvalidVideo", "message": "bad codec"}))
    http.on("GET", "cdn.example/thumb.jpg", Resp(200, content=b"jpegbytes"))
    http.on("POST", "uploadBlob", Resp(body={"blob": {"$type": "blob", "ref": {"$link": "img"}}}))
    res = chiron.post_one(8, "bluesky")
    assert res["status"] == "posted"
    rec = http.find("POST", "createRecord")[0][2]["json"]["record"]
    assert rec["embed"]["$type"] == "app.bsky.embed.external"
    assert rec["embed"]["external"]["uri"] == "https://www.instagram.com/reel/XYZ/"
    assert rec["embed"]["external"]["thumb"]["ref"]["$link"] == "img"
    assert "video failed" in rows()["bluesky"]["error"]


def test_adapt_limits_link_and_ad_label(http, monkeypatch):
    long = {p: {"text": "word " * 400, "hashtags": ["#AIagents", "#automation"]} for p in chiron.STYLE}
    monkeypatch.setattr(llm, "ask_json", lambda prompt, **kw: long)
    with dbmod.connect() as conn:
        conn.execute("UPDATE reels SET script_json=? WHERE id=8", (json.dumps({"title": "t", "sponsored": True}),))
    b = chiron.adapt(8, "bluesky", "https://letagentswork.github.io/guides/8")
    assert len(b["text"]) <= 300 and b["text"].startswith("Ad · ") and "#ad" in b["text"]
    assert b["text"].endswith("https://letagentswork.github.io/guides/8")
    t = chiron.adapt(8, "threads", "https://x.y")
    assert len(t["text"]) <= 500 and "https://x.y" not in t["text"]
    assert len(chiron.adapt(8, "x")["text"]) <= 280


def test_facets_use_utf8_byte_offsets():
    text = "🦉 Build it: https://a.io/g #AIagents"
    f = bluesky.facets(text)
    link = next(x for x in f if x["features"][0]["$type"].endswith("#link"))
    raw = text.encode()
    assert raw[link["index"]["byteStart"]:link["index"]["byteEnd"]] == b"https://a.io/g"
    tag = next(x for x in f if x["features"][0]["$type"].endswith("#tag"))
    assert tag["features"][0]["tag"] == "AIagents"
    assert raw[tag["index"]["byteStart"]:tag["index"]["byteEnd"]] == b"#AIagents"


def test_threads_token_refresh_and_expiry(http):
    http.on("GET", "refresh_access_token", Resp(body={"access_token": "ttok2", "token_type": "bearer",
                                                      "expires_in": 5184000}))
    now = datetime.now(timezone.utc)
    assert threads.refresh(now=now) is False            # first sighting: wait (token must be >= 24 h old)
    assert threads.token() == "ttok"
    assert threads.refresh(now=now + timedelta(days=8)) is True
    assert threads.token() == "ttok2"
    assert http.find("GET", "refresh_access_token")[0][2]["params"]["grant_type"] == "th_refresh_token"
    with dbmod.connect() as conn:
        st = json.loads(dbmod.kv_get(conn, threads.KV))
        st["expires_at"] = (now + timedelta(days=4)).isoformat()
        dbmod.kv_set(conn, threads.KV, json.dumps(st))
    assert any(h["check"] == "Chiron Threads token" and h["status"] == "amber" for h in chiron.health())


def test_reddit_is_draft_only(http, monkeypatch):
    s = config.settings()
    monkeypatch.setattr(chiron, "settings", lambda: {**s, "chiron": {"platforms": ["reddit"]}})
    drafts = {"posts": [{"subreddit": "AI_Agents", "title": "How I qualify leads with one agent",
                         "body": "Here is the whole workflow...", "link_allowed": False}]}
    monkeypatch.setattr(llm, "ask_json", lambda prompt, **kw: drafts)
    chiron.tick()
    pend = ledger.pending_approvals()
    assert [p["action"] for p in pend] == ["chiron.reddit_draft"]
    assert "How I qualify leads" in pend[0]["detail"] and "never posts" in pend[0]["detail"]
    assert ledger.decide(pend[0]["id"], True) == "done"
    assert rows()["reddit"]["status"] == "draft"
    assert not [c for c in http.calls if "reddit" in c[1]]


def test_daily_metrics(http):
    happy(http)
    http.on("GET", "/TM1/insights", Resp(body={"data": [{"name": "views", "values": [{"value": 55}]},
                                                       {"name": "likes", "values": [{"value": 4}]}]}))
    http.on("GET", "getPosts", Resp(body={"posts": [{"likeCount": 3, "repostCount": 1, "replyCount": 0, "quoteCount": 0}]}))
    chiron.crosspost({"reel_id": 8, "platforms": ["facebook", "threads", "bluesky"]})
    assert chiron.collect_metrics() == 3
    assert chiron.collect_metrics() == 0                 # once a day
    r = rows()
    assert json.loads(r["threads"]["metrics_json"])["views"] == 55
    assert json.loads(r["bluesky"]["metrics_json"])["like"] == 3
    assert json.loads(r["facebook"]["metrics_json"])["blue_reels_play_count"] == 120


def test_auto_after_approval_skips_digest(http, monkeypatch):
    happy(http)
    s = config.settings()
    monkeypatch.setattr(chiron, "settings", lambda: {**s, "chiron": {"auto_after_approval": True}})
    lines = chiron.tick()
    assert not ledger.pending_approvals() and any("reel #8" in line for line in lines)
    assert rows()["facebook"]["status"] == "posted"


def test_x_strips_links_and_linkedin_falls_back(http, monkeypatch):
    http.on("POST", "api.x.com/2/tweets", Resp(201, {"data": {"id": "99", "text": "t"}}))
    monkeypatch.setenv("X_ACCESS_TOKEN", "xt")
    out = x.post(None, "Read this https://a.io/g now", {})
    assert out["remote_id"] == "99" and "https" not in http.find("POST", "tweets")[0][2]["json"]["text"]
    monkeypatch.setenv("LINKEDIN_TOKEN", "lt")
    monkeypatch.setenv("LINKEDIN_PERSON_URN", "urn:li:person:abc")
    http.on("POST", "rest/documents", Resp(403, {"message": "ACCESS_DENIED"}))
    http.on("POST", "v2/ugcPosts", Resp(201, {}, headers={"x-restli-id": "urn:li:share:1"}))
    res = linkedin.post(None, "lesson", {"link": "https://a.io/g", "pdf": __file__})
    assert res["kind"] == "text" and res["url"].endswith("urn:li:share:1/")
    body = http.find("POST", "v2/ugcPosts")[0][2]["json"]
    assert body["specificContent"]["com.linkedin.ugc.ShareContent"]["media"][0]["originalUrl"] == "https://a.io/g"


def _approve_threads_only(http):
    happy(http)
    chiron.crosspost({"reel_id": 8, "platforms": ["threads"]})
    return rows()["threads"]


def test_threads_video_comes_from_a_short_lived_public_copy(http, monkeypatch):
    from diablo import media
    gone = []
    monkeypatch.setattr(media, "public_put", lambda p: ("https://github.com/o/guides/releases/download/crosspost/r.mp4", 77))
    monkeypatch.setattr(media, "public_delete", gone.append)
    r = _approve_threads_only(http)
    tc = http.find("POST", "/tu1/threads")[0][2]["data"]
    assert tc["media_type"] == "VIDEO" and tc["video_url"].startswith("https://github.com/o/guides/")
    assert r["status"] == "posted" and not r["error"]
    assert gone == [77]                                   # public copy removed once posted


def test_threads_falls_back_to_text_and_link_when_video_fails(http, monkeypatch):
    from diablo import media
    gone = []
    monkeypatch.setattr(media, "public_put", lambda p: ("https://pub/r.mp4", 78))
    monkeypatch.setattr(media, "public_delete", gone.append)
    happy(http)
    http.on("GET", "/TC1", Resp(body={"status": "ERROR", "error_message": "UNKNOWN"}))
    chiron.crosspost({"reel_id": 8, "platforms": ["threads"]})
    r = rows()["threads"]
    sent = [c[2]["data"] for c in http.find("POST", "/tu1/threads") if "threads_publish" not in c[1]]
    assert [d["media_type"] for d in sent] == ["VIDEO", "TEXT"]
    assert sent[1]["link_attachment"] == "https://www.instagram.com/reel/XYZ/"
    assert r["status"] == "posted" and r["error"].startswith("video failed, posted link")
    assert gone == [78]


def test_retry_failed_gives_fresh_attempts_and_sets_aside_facebook_without_video(http, monkeypatch):
    from diablo import media
    monkeypatch.setattr(media, "public_put", lambda p: None)
    happy(http)
    with dbmod.connect() as conn:
        chiron.ensure_tables(conn)
        for name in ("threads", "facebook"):
            chiron._row(conn, 8, name)
    for name in ("threads", "facebook"):
        chiron._set(8, name, status="failed", error="old", attempts=3)
    monkeypatch.setattr(chiron, "_video", lambda reel: None)          # the reel file was never saved
    lines = chiron.retry_failed()
    r = rows()
    assert r["facebook"]["status"] == "skipped"
    assert r["threads"]["status"] == "posted"                        # retried despite 3 old attempts
    assert any("Facebook skipped" in x for x in lines) and any("Threads: posted" in x for x in lines)
