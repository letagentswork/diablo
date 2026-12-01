"""Offline tests for the engagement department (comment replies + keyword DMs)."""
import json
import sys
import types
from datetime import datetime, timedelta, timezone

import pytest

from diablo import config, meta
from diablo import db as dbmod
from diablo import llm
from diablo.engage import comments as eng


def _ts(days_ago: float = 0) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%S+0000")


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    for k, v in {"IG_USER_ID": "1784", "META_PAGE_TOKEN": "tok"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("META_PAGE_ID", raising=False)
    monkeypatch.setattr(eng.time, "sleep", lambda s: None)
    base = config.settings()
    monkeypatch.setattr(eng, "settings", lambda: {**base, "engage": {}})
    monkeypatch.setitem(sys.modules, "diablo.publish.youtube", None)  # no YouTube unless a test adds it
    now = datetime.now(timezone.utc)
    with dbmod.connect() as db:
        for rid, kw, media, yt, status, days in [
            (1, "GRADE", "M1", None, "posted", 1),
            (2, "BOOKIT", "M2", None, "posted", 2),
            (3, "OLD", "M3", None, "posted", 30),      # too old
            (4, "DRAFT", None, None, "approved", 0),   # not posted
        ]:
            db.execute("INSERT INTO reels (id, keyword, status, ig_media_id, yt_video_id, posted_at, created_at) "
                       "VALUES (?,?,?,?,?,?,?)",
                       (rid, kw, status, media, yt, (now - timedelta(days=days)).isoformat(), dbmod.now()))


COMMENTS = {
    "M1": [
        {"id": "c1", "text": "grade!", "username": "ana", "timestamp": _ts(0.5), "from": {"id": "u1", "username": "ana"}},
        {"id": "c2", "text": "GRADE pls", "username": "bo", "timestamp": _ts(0.5), "from": {"id": "u2", "username": "bo"}},
        {"id": "c3", "text": "Grade 🙏", "username": "cy", "timestamp": _ts(0.5), "from": {"id": "u3", "username": "cy"}},
        {"id": "c4", "text": "upgrade my life", "username": "di", "timestamp": _ts(0.5), "from": {"id": "u4"}},
        {"id": "c5", "text": "Sent! Check your DMs", "username": "letagentswork", "timestamp": _ts(0.1),
         "from": {"id": "1784", "username": "letagentswork"}},
    ],
    "M2": [{"id": "c6", "text": "bookit", "username": "ed", "timestamp": _ts(8), "from": {"id": "u6"}}],
}


@pytest.fixture
def graph(monkeypatch):
    calls = {"get": [], "post": []}

    def fake_get(path, params=None, token=None, retries=3):
        calls["get"].append((path, dict(params or {})))
        media = path.split("/")[0]
        items = COMMENTS.get(media, [])
        if media == "M1" and "after" not in (params or {}):  # two pages
            return {"data": items[:2], "paging": {"cursors": {"after": "CUR"}, "next": "https://next"}}
        if media == "M1":
            return {"data": items[2:], "paging": {"cursors": {"after": "END"}}}
        return {"data": items}

    def fake_post(path, params):
        calls["post"].append((path, params))
        if calls.get("dm_error") and path.endswith("/messages"):
            raise meta.GraphError(400, {"error": {"code": 10, "message": "(#10) Application does not have permission"}})
        return {"id": "r" + str(len(calls["post"]))}

    monkeypatch.setattr(meta, "get", fake_get)
    monkeypatch.setattr(eng, "_graph_post", fake_post)
    return calls


@pytest.mark.parametrize("text,ok", [
    ("grade!", True), ("GRADE pls", True), ("Grade 🙏", True), ("  #grade  ", True), ("grade.", True),
    ("Gradé", True), ("upgrade", False), ("grades", False), ("", False), ("gr ade", False),
])
def test_match_keyword(text, ok):
    assert eng.match_keyword(text, "GRADE") is ok


def test_run_replies_and_dms_keyword_comments(graph):
    res = eng.run(guide_url_for=lambda rid: f"https://guides.example/{rid}")
    assert res["comments"] == 5          # c1-c4 + c6; own c5 skipped; reels 3/4 ignored
    assert res["matches"] == 4 and res["dms"] == 3 and res["replies"] == 4
    assert res["needs_permission"] is None
    assert {p for p, _ in graph["get"]} == {"M1/comments", "M2/comments"}
    assert any(p.get("after") == "CUR" for _, p in graph["get"])  # followed paging
    dms = [(p, d) for p, d in graph["post"] if p.endswith("/messages")]
    assert dms[0][0] == "me/messages"
    assert json.loads(dms[0][1]["recipient"]) == {"comment_id": "c1"}
    assert "https://guides.example/1" in json.loads(dms[0][1]["message"])["text"]
    replies = [d["message"] for p, d in graph["post"] if p.endswith("/replies")]
    assert all(a != b for a, b in zip(replies, replies[1:]))  # never identical twice in a row
    with dbmod.connect() as db:
        c6 = db.execute("SELECT * FROM engagements WHERE comment_id='c6'").fetchone()
        assert c6["dm_sent"] == 0 and c6["replied"] == 1 and "7 days" in c6["error"]
        assert db.execute("SELECT replied FROM engagements WHERE comment_id='c4'").fetchone()[0] == 0
    # second run: nothing new
    graph["post"].clear()
    again = eng.run()
    assert again["comments"] == 0 and graph["post"] == []


def test_dm_permission_error_still_replies_and_flags(graph):
    graph["dm_error"] = True
    res = eng.run()
    assert res["needs_permission"] == "pages_messaging" and res["permission_first_seen"]
    assert res["dms"] == 0 and res["replies"] == 4
    assert sum(p.endswith("/messages") for p, _ in graph["post"]) == 1  # stops retrying a known failure
    replies = [d["message"] for p, d in graph["post"] if p.endswith("/replies")]
    assert all(m in eng.BIO_TEMPLATES for m in replies)  # don't claim "check your DMs"
    assert "pages_messaging" in eng.summary_text(res)
    COMMENTS["M2"].append({"id": "c7", "text": "BOOKIT", "username": "fi", "timestamp": _ts(0.2), "from": {"id": "u7"}})
    try:
        assert eng.run()["permission_first_seen"] is False  # tell the owner once
    finally:
        COMMENTS["M2"].pop()


def test_action_cap(graph, monkeypatch):
    base = config.settings()
    monkeypatch.setattr(eng, "settings", lambda: {**base, "engage": {"max_actions_per_run": 3}})
    res = eng.run()
    assert len(graph["post"]) == 3 and res["capped"]
    with dbmod.connect() as db:
        n = db.execute("SELECT COUNT(*) FROM engagements").fetchone()[0]
    assert n < 5  # unprocessed comments stay for the next run


def test_question_replies_only_when_enabled_and_not_spam(graph, monkeypatch):
    base = config.settings()
    monkeypatch.setattr(eng, "settings", lambda: {**base, "engage": {"reply_to_questions": True}})
    monkeypatch.setitem(COMMENTS, "M2", [
        {"id": "q1", "text": "How do I connect this to Gmail?", "username": "gi", "timestamp": _ts(0.1)},
        {"id": "q2", "text": "How? check my page www.spam.com", "username": "sp", "timestamp": _ts(0.1)},
        {"id": "q3", "text": "nice", "username": "ni", "timestamp": _ts(0.1)},
    ])
    asked = []
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: asked.append(p) or
                        {"is_question": True, "is_spam": False, "reply": "Use the Gmail node, it's in the guide!"})
    res = eng.run()
    assert res["question_replies"] == 1 and len(asked) == 1
    assert ("q1/replies", {"message": "Use the Gmail node, it's in the guide!"}) in graph["post"]


def test_youtube_keyword_reply(graph, monkeypatch):
    with dbmod.connect() as db:
        db.execute("UPDATE reels SET yt_video_id='YT1' WHERE id=1")
    sent = []
    yt = types.ModuleType("diablo.publish.youtube")
    yt.list_recent_comments = lambda vid: [
        {"id": "y1", "text": "GRADE please!", "author": "Zed"},
        {"id": "y2", "text": "cool", "author": "Ann"},
        {"id": "y3", "text": "grade", "author": "@LetAgentsWork", "is_owner": True},
    ]
    yt.reply_to_comment = lambda parent, text: sent.append((parent, text))
    monkeypatch.setitem(sys.modules, "diablo.publish.youtube", yt)
    res = eng.run(guide_url_for=lambda rid: "https://g.example/x")
    assert res["youtube_replies"] == 1 and sent[0][0] == "y1" and "https://g.example/x" in sent[0][1]


def test_summary_text():
    assert eng.summary_text({"comments": 12, "matches": 9, "replies": 9, "dms": 9}) == \
        "💬 12 new comments, 9 keyword matches, 9 replies, 9 DMs sent"


# ---------- templates, DM threads, follow-ups, ice breakers ----------

def test_dm_has_link_and_pdf_invite_and_tracks_thread(graph, monkeypatch):
    graph_post = eng._graph_post

    def post(path, params):
        out = graph_post(path, params)
        if path.endswith("/messages"):
            out["recipient_id"] = "IGS-" + json.loads(params["recipient"])["comment_id"]
        return out
    monkeypatch.setattr(eng, "_graph_post", post)
    eng.run(guide_url_for=lambda rid: f"https://guides.example/{rid}")
    text = json.loads(next(d for p, d in graph["post"] if p.endswith("/messages"))["message"])["text"]
    assert "https://guides.example/1" in text and "PDF" in text and "{" not in text
    with dbmod.connect() as db:
        t = db.execute("SELECT * FROM dm_threads WHERE igsid='IGS-c1'").fetchone()
    assert t["reel_id"] == 1 and t["keyword"] == "GRADE" and t["pdf_sent"] == 0 and t["greeted"] == 1


def test_templates_from_settings_fill_and_never_repeat(monkeypatch):
    base = config.settings()
    monkeypatch.setattr(eng, "settings", lambda: {**base, "engage": {"templates": {
        "public_reply": ["A {name}", "B {keyword}"], "welcome_dm": ["Hi {name}! {url}", "Hi {name}!"]}}})
    with dbmod.connect() as db:
        eng.ensure_tables(db)
        picks = [eng.compose(db, "public_reply", keyword="GRADE", name="ana") for _ in range(6)]
        assert set(picks) == {"A ana", "B GRADE"} and all(a != b for a, b in zip(picks, picks[1:]))
        assert eng.compose(db, "welcome_dm", name=None) == "Hi!"  # needs-{url} template skipped, blank name tidied
        assert eng.compose(db, "pdf_followup", keyword="X") in [eng.fill(t, keyword="X") for t in eng.DEFAULT_TEMPLATES["pdf_followup"]]
    for kind in ("public_reply", "dm_with_link", "pdf_followup", "welcome_dm"):
        assert len(eng.DEFAULT_TEMPLATES[kind]) >= 5


def _conv(igsid, username, msgs):
    return {"participants": {"data": [{"id": "1784", "username": "letagentswork"}, {"id": igsid, "username": username}]},
            "updated_time": msgs[0][2] if msgs else _ts(0),
            "messages": {"data": [{"id": f"m{i}", "message": t, "from": {"id": who}, "created_time": ts}
                                  for i, (who, t, ts) in enumerate(msgs)]}}


@pytest.fixture
def inbox(monkeypatch):
    calls = {"get": [], "post": [], "convs": [], "perm": False, "uploads": 0, "media_share_fails": False}

    def fake_get(path, params=None, token=None, retries=3):
        calls["get"].append((path, dict(params or {})))
        if calls["perm"]:
            raise meta.GraphError(403, {"error": {"code": 200, "message": "Requires pages_messaging permission"}})
        if params.get("fields") == "is_user_follow_business":
            return {"is_user_follow_business": calls.setdefault("follows", {}).get(path, True)}
        assert path == "me/conversations" and params["platform"] == "instagram"
        return {"data": calls["convs"]}

    def fake_post(path, params):
        calls["post"].append((path, params))
        msg = json.loads(params.get("message", "{}"))
        if calls["media_share_fails"] and msg.get("attachment", {}).get("type") == "MEDIA_SHARE":
            raise meta.GraphError(400, {"error": {"code": 100, "message": "Invalid attachment type"}})
        return {"recipient_id": "x", "message_id": "mid"}

    from diablo.publish import guide_pdf

    def fake_attachment(reel_id):
        calls["uploads"] += 1
        return f"ATT{reel_id}"

    monkeypatch.setattr(meta, "get", fake_get)
    monkeypatch.setattr(eng, "_graph_post", fake_post)
    monkeypatch.setattr(guide_pdf, "attachment_id", fake_attachment)
    with dbmod.connect() as db:
        eng.ensure_tables(db)
        old = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        db.executemany("INSERT INTO dm_threads (igsid, username, reel_id, keyword, first_contact_at, pdf_sent, greeted) "
                       "VALUES (?,?,?,?,?,?,1)", [
                           ("A", "ana", 1, "GRADE", old, 0),   # replied after our link -> PDF
                           ("B", "bo", 1, "GRADE", old, 0),    # no reply since -> nothing
                           ("C", "cy", 2, "BOOKIT", old, 1),   # already has the PDF
                           ("user:dee", "dee", 2, "BOOKIT", old, 0),  # IGSID unknown until now
                       ])
    return calls


def _sent(calls):
    return [(json.loads(d["recipient"])["id"], json.loads(d["message"])) for p, d in calls["post"] if p.endswith("/messages")]


def test_followups_link_after_follow_welcome_and_windows(inbox):
    inbox["convs"] = [
        _conv("A", "ana", [("A", "LINK", _ts(0.02)), ("1784", "follow first", _ts(0.1))]),
        _conv("B", "bo", [("1784", "follow first", _ts(0.08)), ("B", "hi", _ts(0.2))]),
        _conv("C", "cy", [("C", "thanks!", _ts(0.01))]),
        _conv("D9", "dee", [("D9", "link", _ts(0.01))]),
        _conv("N", "newbie", [("N", "Send me today's free guide", _ts(0.03))]),
        _conv("O", "oldie", [("O", "hello?", _ts(2))]),                       # outside 24h
        _conv("P", "pal", [("P", "yo", _ts(0.01)), ("1784", "hey!", _ts(5))]),  # talked before: no welcome
    ]
    res = eng.followups(guide_url_for=lambda rid: f"https://g.example/{rid}")
    assert res["links"] == 2 and res["welcomes"] == 1 and res["conversations"] == 6 and not res["errors"]
    sent = _sent(inbox)
    a = [m["text"] for who, m in sent if who == "A"]
    assert len(a) == 1 and "https://g.example/1" in a[0]
    assert "https://g.example/2" in [m["text"] for who, m in sent if who == "D9"][0]
    assert not any("attachment" in m for _, m in sent)  # no PDFs any more
    welcome = [m["text"] for who, m in sent if who == "N"]
    assert len(welcome) == 1 and "{" not in welcome[0]
    assert not {"B", "C", "O", "P"} & {who for who, _ in sent}
    with dbmod.connect() as db:
        rows = {r["igsid"]: r for r in db.execute("SELECT * FROM dm_threads")}
    assert rows["A"]["pdf_sent"] == 1 and rows["D9"]["pdf_sent"] == 1 and "user:dee" not in rows
    inbox["post"].clear()
    again = eng.followups(guide_url_for=lambda rid: f"https://g.example/{rid}")
    assert again["links"] == 0 and again["welcomes"] == 0 and inbox["post"] == []


def test_followups_not_following_gets_one_nudge(inbox):
    inbox["follows"] = {"A": False}
    inbox["convs"] = [_conv("A", "ana", [("A", "LINK", _ts(0.01))])]
    res = eng.followups(guide_url_for=lambda rid: "https://g.example/1")
    texts = [m["text"] for _, m in _sent(inbox)]
    assert res["nudges"] == 1 and res["links"] == 0 and "follow" in texts[0].lower() and "https://" not in texts[0]
    inbox["post"].clear()
    assert eng.followups()["nudges"] == 0 and inbox["post"] == []  # only one nudge
    # they follow and reply again -> link
    inbox["follows"] = {"A": True}
    inbox["convs"] = [_conv("A", "ana", [("A", "done, LINK", _ts(-0.001))])]  # a newer reply
    res = eng.followups(guide_url_for=lambda rid: "https://g.example/1")
    assert res["links"] == 1 and "https://g.example/1" in _sent(inbox)[0][1]["text"]


def test_followups_permission_missing(inbox):
    inbox["perm"] = True
    res = eng.followups()
    assert res["needs_permission"] == "pages_messaging" and res["permission_first_seen"]
    assert "pages_messaging" in eng.followups_summary(res)
    assert eng.followups()["permission_first_seen"] is False


def test_set_ice_breakers(monkeypatch):
    posted = []
    monkeypatch.setattr(eng, "_graph_post", lambda path, params: posted.append((path, params)) or {"result": "success"})
    out = eng.set_ice_breakers(["a", "b", "c", "d", "e"])
    assert out["ok"] and out["questions"] == ["a", "b", "c", "d"]
    path, params = posted[0]
    body = json.loads(params["ice_breakers"])
    assert path == "me/messenger_profile" and params["platform"] == "instagram"
    assert body[0]["locale"] == "default" and body[0]["call_to_actions"][0] == {"question": "a", "payload": "ICEBREAKER_1"}
    assert eng.set_ice_breakers()["questions"] == eng.DEFAULT_ICE_BREAKERS

    def denied(path, params):
        raise meta.GraphError(403, {"error": {"code": 10, "message": "(#10) permission"}})
    monkeypatch.setattr(eng, "_graph_post", denied)
    out = eng.set_ice_breakers()
    assert not out["ok"] and "pages_manage_metadata" in out["needs_permission"]
