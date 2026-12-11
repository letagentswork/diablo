"""Offline tests for diablo.publish.guides (Telegraph + GitHub Pages providers, all HTTP mocked)."""
import base64
import json

import pytest

from diablo import db as dbmod
from diablo.publish import guides as G

GUIDE = """# Build an Inbox Agent
Sort email **for free** with *n8n*.

## What You Need
*   **n8n:** free ([site](https://n8n.io)).
    *   Nested: `npx n8n`
1. First step
2. Second step

```bash
npx n8n
```

> Paste this <prompt>

| Tool | Cost |
|---|---|
| n8n | Free |

[bad](javascript:alert(1))

---
"""


class Resp:
    def __init__(self, status=200, body=None):
        self.status_code, self._body = status, body or {}

    def json(self):
        return self._body


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(G, "GUIDES_DIR", tmp_path / "guides")
    monkeypatch.setattr(G, "_cfg", lambda: {})
    monkeypatch.delenv("GH_GUIDES_TOKEN", raising=False)
    monkeypatch.setattr(G, "env", lambda name, required=True: __import__("os").environ.get(name))
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    (tmp_path / "guides").mkdir()


def add_reel(tmp_path, rid=1, keyword="inbox", md=GUIDE, guide_name=None, status="scripted"):
    path = tmp_path / "guides" / (guide_name or f"{rid:04d}-{keyword}.md")
    path.write_text(md, encoding="utf-8")
    with dbmod.connect() as conn:
        conn.execute("INSERT INTO reels (id, keyword, status, script_json, guide_path) VALUES (?,?,?,?,?)",
                     (rid, keyword, status, json.dumps({"title": "AI sorts my inbox"}), f"/runner/old/{path.name}"))
    return path


class FakeTelegraph:
    def __init__(self):
        self.calls, self.n = [], 0

    def __call__(self, method, url, **kw):
        name = url.split("api.telegra.ph/")[1]
        self.calls.append((name, kw.get("data", {})))
        if name == "createAccount":
            return Resp(200, {"ok": True, "result": {"access_token": "tok123"}})
        if name == "createPage":
            self.n += 1
            return Resp(200, {"ok": True, "result": {"path": f"Guide-11-28-{self.n}",
                                                     "url": f"https://telegra.ph/Guide-11-28-{self.n}"}})
        if name.startswith("editPage/"):
            path = name.split("/", 1)[1]
            return Resp(200, {"ok": True, "result": {"path": path, "url": f"https://telegra.ph/{path}"}})
        return Resp(200, {"ok": False, "error": "UNKNOWN"})


class FakeGitHub:
    def __init__(self):
        self.files, self.puts = {}, []

    def __call__(self, method, url, **kw):
        assert kw["headers"]["Authorization"] == "Bearer ghtok"
        path = url.split("/contents/")[1]
        if method == "GET":
            if path not in self.files:
                return Resp(404, {"message": "Not Found"})
            content, sha = self.files[path]
            return Resp(200, {"sha": sha, "content": base64.b64encode(content.encode()).decode()})
        body = kw["json"]
        if path in self.files:
            assert body["sha"] == self.files[path][1]
        self.files[path] = (base64.b64decode(body["content"]).decode(), f"sha{len(self.puts)}")
        self.puts.append(path)
        return Resp(201, {})


# ----------------------------------------------------------------------------- converter

def test_markdown_to_telegraph_nodes():
    title, nodes = G.md_to_nodes(GUIDE)
    assert title == "Build an Inbox Agent"
    tags = [n["tag"] for n in nodes]
    assert tags[:2] == ["p", "h3"] and "pre" in tags and "blockquote" in tags and "ol" in tags
    assert tags[-1] != "hr"  # trailing rule dropped
    assert nodes[0]["children"][1] == {"tag": "strong", "children": ["for free"]}
    ul = next(n for n in nodes if n["tag"] == "ul")
    li = ul["children"][0]
    assert li["children"][-1]["tag"] == "ul"  # nested list kept
    assert {"tag": "a", "attrs": {"href": "https://n8n.io"}, "children": ["site"]} in li["children"]
    assert next(n for n in nodes if n["tag"] == "pre")["children"] == ["npx n8n"]
    assert any(n["tag"] == "p" and n["children"] == ["n8n · Free"] for n in nodes)  # table row
    assert "javascript" not in json.dumps(nodes)  # unsafe link dropped, text kept
    allowed = {"a", "b", "blockquote", "br", "code", "em", "h3", "h4", "hr", "i", "li", "ol", "p", "pre",
               "s", "strong", "u", "ul"}

    def walk(ns):
        for n in ns:
            if isinstance(n, dict):
                assert n["tag"] in allowed
                walk(n.get("children", []))
    walk(nodes)


def test_html_is_escaped():
    out = G.nodes_to_html(G.inline('<script>x</script> [a](https://e.com/?q="1") **b**'))
    assert "<script>" not in out and "&lt;script&gt;" in out
    assert '<a href="https://e.com/?q=&quot;1&quot;">a</a>' in out and "<strong>b</strong>" in out


# ----------------------------------------------------------------------------- telegraph

def test_telegraph_publish_is_idempotent_and_stores_token(tmp_path, monkeypatch):
    add_reel(tmp_path)
    tg = FakeTelegraph()
    monkeypatch.setattr(G.requests, "request", tg)
    url = G.publish(1)
    assert url == "https://telegra.ph/Guide-11-28-1"
    assert G.url_for(1) == url and G.url_for(99) is None
    with dbmod.connect() as conn:
        assert dbmod.kv_get(conn, "telegraph_token") == "tok123"
    created = dict(tg.calls)["createPage"]
    assert created["title"] == "Build an Inbox Agent"
    content = json.loads(created["content"])
    tail = json.dumps(content[-2:])
    assert "@letagentswork" in tail and "From the reel: AI sorts my inbox" in tail

    assert G.publish(1) == url  # second run edits the same page, no new account
    names = [c[0] for c in tg.calls]
    assert names.count("createAccount") == 1 and names.count("createPage") == 1
    assert names[-1] == "editPage/Guide-11-28-1"


def test_telegraph_trims_oversized_guides(tmp_path):
    big = "# Big\n\n" + "\n\n".join("Paragraph %d " % i + "x" * 900 for i in range(120))
    title, content = G.telegraph_content({"md": big, "reel_title": "R", "keyword": "big"})
    assert len(json.dumps(content, ensure_ascii=False).encode()) <= G.TELEGRAPH_MAX_BYTES
    assert "shortened" in json.dumps(content) and "@letagentswork" in json.dumps(content)


def test_telegraph_error_raises(tmp_path, monkeypatch):
    add_reel(tmp_path)
    monkeypatch.setattr(G.requests, "request", lambda *a, **k: Resp(200, {"ok": False, "error": "FLOOD_WAIT_5"}))
    with pytest.raises(G.GuideError, match="FLOOD_WAIT"):
        G.publish(1)
    assert G.url_for(1) is None


def test_publish_pending_skips_done_and_shares_variant_page(tmp_path, monkeypatch):
    add_reel(tmp_path, 1)
    add_reel(tmp_path, 2, guide_name="0001-inbox.md")  # hook-test variant: same guide file
    add_reel(tmp_path, 3, keyword="cad", status="rejected")
    with dbmod.connect() as conn:
        conn.execute("INSERT INTO reels (id, keyword, status) VALUES (4, 'none', 'planned')")
    tg = FakeTelegraph()
    monkeypatch.setattr(G.requests, "request", tg)
    res = G.publish_pending()
    assert [r["reel_id"] for r in res] == [1, 2]
    assert res[0]["url"] == res[1]["url"]  # variant reuses (edits) the parent's page
    assert [c[0] for c in tg.calls].count("createPage") == 1
    assert G.publish_pending() == []
    assert G.link_in_bio_url() is None


# ----------------------------------------------------------------------------- github pages

def pages_on(monkeypatch):
    monkeypatch.setattr(G, "_cfg", lambda: {"pages_repo": "letagentswork/guides"})
    monkeypatch.setenv("GH_GUIDES_TOKEN", "ghtok")


def test_provider_switches_to_pages_only_when_configured(monkeypatch):
    assert G.provider() == "telegraph"
    monkeypatch.setattr(G, "_cfg", lambda: {"pages_repo": "letagentswork/guides"})
    assert G.provider() == "telegraph"  # repo set but no token yet
    monkeypatch.setenv("GH_GUIDES_TOKEN", "ghtok")
    assert G.provider() == "pages"
    monkeypatch.setattr(G, "_cfg", lambda: {"provider": "telegraph", "pages_repo": "letagentswork/guides"})
    assert G.provider() == "telegraph"
    monkeypatch.delenv("GH_GUIDES_TOKEN")
    monkeypatch.setattr(G, "_cfg", lambda: {"provider": "pages"})
    with pytest.raises(G.GuideError):
        G.provider()


def test_pages_publish_branded_page_index_and_overwrite(tmp_path, monkeypatch):
    pages_on(monkeypatch)
    add_reel(tmp_path, 1)
    add_reel(tmp_path, 2, keyword="cad", md="# CAD Guide\n\nPrint it.\n")
    gh = FakeGitHub()
    monkeypatch.setattr(G.requests, "request", gh)
    url = G.publish(1)
    assert url == "https://letagentswork.github.io/guides/0001-inbox/"
    page = gh.files["0001-inbox/index.html"][0]
    for needle in ("#F6F4EE", "#FF3D7F", "Space+Grotesk", "Instrument+Serif", "JetBrains+Mono",
                   "Follow @letagentswork", "Made by Let Agents Work", "From the reel: AI sorts my inbox",
                   "<h1>Build an Inbox Agent</h1>", "&lt;prompt&gt;", 'name="viewport"'):
        assert needle in page, needle
    assert ".nojekyll" in gh.files and "Build an Inbox Agent" in gh.files["index.html"][0]

    with dbmod.connect() as conn:
        conn.execute("UPDATE guide_pages SET published_at='2026-01-01T00:00:00+00:00' WHERE reel_id=1")
    G.publish(2)
    index = gh.files["index.html"][0]
    assert index.index("CAD Guide") < index.index("Build an Inbox Agent")  # newest first
    puts = len(gh.puts)
    G.publish(1)  # unchanged content: no new commits
    assert len(gh.puts) == puts
    (tmp_path / "guides" / "0001-inbox.md").write_text(GUIDE + "\nNew tip.\n", encoding="utf-8")
    G.publish(1)  # changed: overwritten in place with the stored sha
    assert "New tip." in gh.files["0001-inbox/index.html"][0]
    assert G.link_in_bio_url() == "https://letagentswork.github.io/guides/"


def test_upgrade_moves_telegraph_guides_to_pages(tmp_path, monkeypatch):
    add_reel(tmp_path, 1)
    monkeypatch.setattr(G.requests, "request", FakeTelegraph())
    assert "telegra.ph" in G.publish(1)
    pages_on(monkeypatch)
    gh = FakeGitHub()
    monkeypatch.setattr(G.requests, "request", gh)
    res = G.publish_pending()
    assert res == [{"reel_id": 1, "url": "https://letagentswork.github.io/guides/0001-inbox/"}]
    assert G.url_for(1).startswith("https://letagentswork.github.io/")
    assert gh.puts.count("index.html") == 1


def test_github_error_is_reported(tmp_path, monkeypatch):
    pages_on(monkeypatch)
    add_reel(tmp_path, 1)
    monkeypatch.setattr(G.requests, "request", lambda m, u, **k: Resp(403 if m == "GET" else 201))
    with pytest.raises(G.GuideError, match="HTTP 403"):
        G.publish(1)


def test_list_dedented_past_first_item_stays_flat():
    from diablo.publish import guides

    _, nodes = guides.md_to_nodes("  - indented first\n- dedented second\n")
    assert [li["children"] for li in nodes[0]["children"]] == [["indented first"], ["dedented second"]]
