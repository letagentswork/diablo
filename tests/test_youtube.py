"""Offline tests for YouTube Shorts publishing (requests is faked)."""
import json
import threading
import urllib.parse
import urllib.request

import pytest

from diablo.publish import youtube as yt
from diablo.publish import youtube_auth as auth


class Resp:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}
        self.content = b"" if body is None else json.dumps(body).encode()
        self.text = self.content.decode()

    def json(self):
        if self._body is None:
            raise ValueError("no body")
        return self._body


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"):
        monkeypatch.setenv(k, f"fake-{k}")
    monkeypatch.setattr(yt, "_token", {})
    monkeypatch.setattr(yt.time, "sleep", lambda s: None)
    calls = {"token": 0}

    def fake_post(url, data=None, timeout=None, **kw):
        assert url == yt.TOKEN_URL and data["grant_type"] == "refresh_token"
        calls["token"] += 1
        return Resp(200, {"access_token": f"tok{calls['token']}", "expires_in": 3599})

    monkeypatch.setattr(yt.requests, "post", fake_post)
    return calls


def test_access_token_is_cached(setup):
    assert yt.access_token() == "tok1" and yt.access_token() == "tok1"
    assert setup["token"] == 1
    assert yt.access_token(force=True) == "tok2"


def test_invalid_grant_raises(monkeypatch):
    monkeypatch.setattr(yt.requests, "post", lambda *a, **k: Resp(400, {"error": "invalid_grant",
                                                                         "error_description": "Token has been expired"}))
    with pytest.raises(yt.YouTubeError) as e:
        yt.access_token()
    assert e.value.reason == "invalid_grant"


def test_build_metadata_from_row():
    row = {"id": 7, "keyword": "agent", "script_json": json.dumps({
        "title": "This AI agent answers my emails while I sleep " * 4,
        "caption": "Build it in 10 minutes <for free>.",
        "hashtags": ["#aiagents", "#automation", "n8n"]})}
    title, desc, tags = yt.build_metadata(row, guide_url="https://example.com/g/7")
    assert len(title) <= 100 and title.endswith("…")
    assert "<" not in desc and "Build it in 10 minutes for free." in desc
    assert 'Comment "AGENT" on Instagram @letagentswork for the free guide.' in desc
    assert "https://example.com/g/7" in desc
    assert desc.splitlines()[-1].startswith("#Shorts #aiagents #automation #n8n")
    assert tags[:3] == ["aiagents", "automation", "n8n"] and "Shorts" not in tags


def test_tags_respect_500_chars():
    tags = yt._tags([f"tag number {i}" for i in range(100)])
    assert sum(len(t) + 2 for t in tags) + len(tags) - 1 <= 500


def test_upload_short_chunked_with_retry(tmp_path, monkeypatch):
    video = tmp_path / "reel.mp4"
    video.write_bytes(b"x" * (256 * 1024 * 2 + 100))  # 3 chunks of 256 KiB
    size = video.stat().st_size
    seen = {"init": None, "puts": []}

    def fake_request(method, url, headers=None, params=None, data=None, json=None, timeout=None):
        assert method == "POST" and url.endswith("/upload/youtube/v3/videos")
        assert params["uploadType"] == "resumable" and headers["X-Upload-Content-Length"] == str(size)
        seen["init"] = __import__("json").loads(data)
        return Resp(200, {}, {"Location": "https://upload/session?upload_id=1"})

    script = iter([
        Resp(308, None, {"Range": "bytes=0-262143"}),          # chunk 1 ok
        Resp(503, {"error": {"message": "busy"}}),             # chunk 2 fails
        Resp(308, None, {"Range": "bytes=0-262143"}),          # status check: only chunk 1 stored
        Resp(308, None, {"Range": "bytes=0-524287"}),          # chunk 2 again ok
        Resp(201, {"id": "VID123"}),                           # last chunk
    ])

    def fake_put(url, headers=None, data=None, timeout=None):
        seen["puts"].append(headers["Content-Range"])
        return next(script)

    monkeypatch.setattr(yt.requests, "request", fake_request)
    monkeypatch.setattr(yt.requests, "put", fake_put)
    vid = yt.upload_short(str(video), "My agent " * 20, "desc", ["ai"], chunk_size=256 * 1024)
    assert vid == "VID123"
    assert seen["puts"] == [f"bytes 0-262143/{size}", f"bytes 262144-524287/{size}", f"bytes */{size}",
                            f"bytes 262144-524287/{size}", f"bytes 524288-{size - 1}/{size}"]
    sn, st = seen["init"]["snippet"], seen["init"]["status"]
    assert len(sn["title"]) <= 100 and sn["categoryId"] == "28" and sn["description"].endswith("#Shorts")
    assert st == {"privacyStatus": "public", "selfDeclaredMadeForKids": False, "embeddable": True,
                  "containsSyntheticMedia": False}


def test_upload_rejects_bad_privacy(tmp_path):
    with pytest.raises(ValueError):
        yt.upload_short(str(tmp_path / "x.mp4"), "t", "d", privacy="friends")


def test_set_thumbnail_403_is_graceful(tmp_path, monkeypatch):
    img = tmp_path / "cover.jpg"
    img.write_bytes(b"jpg")
    monkeypatch.setattr(yt.requests, "request", lambda *a, **k: Resp(403, {"error": {
        "message": "The authenticated user doesnt have permissions to upload and set custom video thumbnails.",
        "errors": [{"reason": "forbidden"}]}}))
    assert yt.set_thumbnail("VID", str(img)) is False


def test_401_refreshes_token_once(monkeypatch, setup):
    responses = iter([Resp(401, {"error": {"message": "expired"}}),
                      Resp(200, {"items": [{"id": "a", "statistics": {"viewCount": "12", "likeCount": "3"}}]})])
    auths = []

    def fake_request(method, url, headers=None, **kw):
        auths.append(headers["Authorization"])
        return next(responses)

    monkeypatch.setattr(yt.requests, "request", fake_request)
    assert yt.video_stats(["a", "a", "missing"]) == {"a": {"views": 12, "likes": 3, "comments": 0}}
    assert auths == ["Bearer tok1", "Bearer tok2"]


def test_comments_list_and_reply(monkeypatch):
    def fake_request(method, url, headers=None, params=None, json=None, **kw):
        if url.endswith("/commentThreads"):
            assert params["videoId"] == "VID" and params["order"] == "time"
            return Resp(200, {"items": [{"id": "T1", "snippet": {"totalReplyCount": 0, "canReply": True,
                     "topLevelComment": {"id": "C1", "snippet": {"authorDisplayName": "Ana", "textDisplay": "agent",
                                         "authorChannelId": {"value": "UCx"}, "publishedAt": "2026-11-28T10:00:00Z",
                                         "likeCount": 2}}}}]})
        assert url.endswith("/comments") and method == "POST"
        assert json == {"snippet": {"parentId": "C1", "textOriginal": "Sent!"}}
        return Resp(200, {"id": "R1"})

    monkeypatch.setattr(yt.requests, "request", fake_request)
    c = yt.list_recent_comments("VID")
    assert c[0]["id"] == "C1" and c[0]["author"] == "Ana" and c[0]["text"] == "agent" and c[0]["like_count"] == 2
    assert yt.reply_to_comment(c[0]["id"], "Sent!") == "R1"


def test_comments_disabled_returns_empty(monkeypatch):
    monkeypatch.setattr(yt.requests, "request", lambda *a, **k: Resp(403, {"error": {
        "message": "disabled", "errors": [{"reason": "commentsDisabled"}]}}))
    assert yt.list_recent_comments("VID") == []


def test_auth_helper_url_and_loopback(monkeypatch):
    verifier, challenge = auth.pkce_pair()
    url = auth.auth_url("cid", "http://127.0.0.1:5555", "st", challenge)
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert q["redirect_uri"] == ["http://127.0.0.1:5555"] and q["code_challenge_method"] == ["S256"]
    assert set(q["scope"][0].split()) == set(auth.SCOPES) and q["access_type"] == ["offline"]

    import http.server
    server = http.server.HTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)
    port = server.server_address[1]
    t = threading.Thread(target=lambda: urllib.request.urlopen(f"http://127.0.0.1:{port}/?state=st&code=abc").read())
    t.start()
    try:
        assert auth.wait_for_code(server, "st") == "abc"
    finally:
        t.join()
        server.server_close()


def test_auth_helper_reads_client_json(tmp_path):
    p = tmp_path / "client_secret.json"
    p.write_text(json.dumps({"installed": {"client_id": "id1", "client_secret": "s1"}}))
    assert auth.load_client(str(p)) == ("id1", "s1")
