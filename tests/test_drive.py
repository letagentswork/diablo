"""Guide PDFs go to a public Drive folder (HTTP mocked)."""
from diablo import db as dbmod
from diablo.publish import drive, guide_pdf


def test_upload_creates_folder_once_then_replaces(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    pdf = tmp_path / "g.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    monkeypatch.setattr(guide_pdf, "make_pdf", lambda rid: pdf)
    monkeypatch.setattr(drive, "_token", lambda: "tok")
    with dbmod.connect() as db:
        db.execute("INSERT INTO reels (id, topic_id, keyword, status, script_json, created_at) VALUES (7,1,'GUIDE','posted',?,?)",
                   ('{"title": "Inbox agent"}', dbmod.now()))
    calls = []

    def fake(method, url, **kw):
        calls.append((method, url))
        if "upload" in url:
            return {"id": "FILE1"}
        if url.endswith("/files") and method == "POST":
            return {"id": "FOLDER1"}
        return {}

    monkeypatch.setattr(drive, "_req", fake)
    links = drive.upload_pdf(7)
    assert links["download_url"].endswith("id=FILE1") and drive.folder_url().endswith("FOLDER1")
    n_perm = sum(1 for m, u in calls if u.endswith("/permissions"))
    assert n_perm == 2  # folder + file made public
    calls.clear()
    drive.upload_pdf(7)  # second time: same file updated, no new folder or permission
    assert [m for m, u in calls] == ["PATCH"]
    assert drive.download_url(7).endswith("id=FILE1")
