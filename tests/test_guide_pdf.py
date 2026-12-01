"""Offline tests for guide PDFs (Chrome and the Meta upload are mocked)."""
import json
from pathlib import Path

import pytest

from diablo import db as dbmod
from diablo import meta
from diablo.publish import guide_pdf as gp
from diablo.publish import guides


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(gp, "PDF_DIR", tmp_path / "pdf")
    monkeypatch.setenv("META_PAGE_TOKEN", "tok")
    monkeypatch.delenv("META_PAGE_ID", raising=False)
    md = tmp_path / "0007-gradé.md"
    md.write_text("# Color Grade Guide\nIntro line.\n\n## Steps\n1. **Find** it\n2. Paste `code`\n", encoding="utf-8")
    with dbmod.connect() as db:
        db.execute("INSERT INTO reels (id, keyword, status, guide_path, script_json, created_at) VALUES (7,'GRADE','posted',?,?,?)",
                   (str(md), json.dumps({"title": "Copy any grade"}), dbmod.now()))
        guides.ensure_tables(db)
        db.execute("INSERT INTO guide_pages (reel_id, url, provider) VALUES (7, 'https://telegra.ph/x', 'telegraph')")
    calls = {"print": []}

    def fake_print(html_path, out):
        calls["print"].append(html_path.read_text(encoding="utf-8"))
        out.write_bytes(b"%PDF-1.4 fake")
    monkeypatch.setattr(gp, "_print", fake_print)
    return calls


def test_make_pdf_renders_branded_html_and_caches(setup):
    path = gp.make_pdf(7)
    assert path.name == "0007-grad.pdf" and path.read_bytes().startswith(b"%PDF")  # ASCII-only name for Meta
    page = setup["print"][0]
    assert "Color Grade Guide" in page and "https://telegra.ph/x" in page and "<ol>" in page
    assert "SpaceGrotesk.ttf" in page and "file://" in page and "@page{size:A4" in page
    assert "fonts.googleapis" not in page and "$" not in page.split("<body>")[1][:200]
    assert gp.make_pdf(7) == path and len(setup["print"]) == 1  # cached
    gp.make_pdf(7, force=True)
    assert len(setup["print"]) == 2


def test_attachment_uploaded_once(monkeypatch):
    posts = []

    class R:
        status_code = 200

        def json(self):
            return {"attachment_id": "999"}

    def fake_post(url, data=None, files=None, timeout=None):
        posts.append((url, data, files))
        return R()
    monkeypatch.setattr(gp.requests, "post", fake_post)
    assert gp.attachment_id(7) == "999" and gp.attachment_id(7) == "999"
    assert len(posts) == 1
    url, data, files = posts[0]
    assert url.endswith("/me/message_attachments") and data["platform"] == "instagram"
    assert json.loads(data["message"])["attachment"]["type"] == "file"
    assert files["filedata"][2] == "application/pdf"
    gp.make_pdf(7, force=True)  # a new render invalidates the stored attachment
    gp.attachment_id(7)
    assert len(posts) == 2


def test_upload_error_raises_graph_error(monkeypatch):
    class R:
        status_code = 403

        def json(self):
            return {"error": {"code": 10, "message": "(#10) Requires pages_messaging"}}
    monkeypatch.setattr(gp.requests, "post", lambda *a, **k: R())
    with pytest.raises(meta.GraphError):
        gp.attachment_id(7)


def test_find_chrome(monkeypatch, tmp_path):
    exe = tmp_path / "chrome-headless-shell"
    exe.write_text("")
    monkeypatch.setenv("REMOTION_BROWSER", str(exe))
    assert gp.find_chrome() == str(exe)
    monkeypatch.setenv("REMOTION_BROWSER", "")
    monkeypatch.setattr(gp, "ROOT", tmp_path)
    monkeypatch.setattr(gp.shutil, "which", lambda n: None)
    with pytest.raises(gp.PdfError):
        gp.find_chrome()
    assert isinstance(gp.PDF_DIR, Path)
