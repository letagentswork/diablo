"""Google Drive: each guide as a branded PDF in a public "anyone with the link" folder.

Uses the owner's Google sign-in (the YouTube refresh token, with the drive.file scope added):
a service account has no Drive storage of its own. drive.file only lets Diablo see files it created.
"""
from __future__ import annotations

import json
import logging

import requests

from .. import db

log = logging.getLogger("diablo.drive")
API = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
FOLDER_NAME = "Let Agents Work — Free guide PDFs"


class DriveError(RuntimeError):
    pass


def ensure_tables(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS drive_pdfs (reel_id INTEGER PRIMARY KEY, file_id TEXT,
                    view_url TEXT, download_url TEXT, uploaded_at TEXT)""")


def _token() -> str:
    from .youtube import google_access_token as access_token

    return access_token()


def _req(method: str, url: str, **kw) -> dict:
    r = requests.request(method, url, headers={"Authorization": f"Bearer {_token()}", **kw.pop("headers", {})},
                         timeout=120, **kw)
    if r.status_code >= 400:
        hint = " (re-run youtube_auth.py so the token includes Google Drive)" if r.status_code in (401, 403) else ""
        raise DriveError(f"Drive {r.status_code}: {r.text[:200]}{hint}")
    return r.json() if r.content else {}


def _make_public(file_id: str) -> None:
    _req("POST", f"{API}/files/{file_id}/permissions", json={"role": "reader", "type": "anyone"})


def folder_id() -> str:
    with db.connect() as conn:
        fid = db.kv_get(conn, "drive_folder_id")
    if fid:
        return fid
    f = _req("POST", f"{API}/files", json={"name": FOLDER_NAME, "mimeType": "application/vnd.google-apps.folder"})
    _make_public(f["id"])
    with db.connect() as conn:
        db.kv_set(conn, "drive_folder_id", f["id"])
    return f["id"]


def folder_url() -> str | None:
    with db.connect() as conn:
        fid = db.kv_get(conn, "drive_folder_id")
    return f"https://drive.google.com/drive/folders/{fid}" if fid else None


def upload_pdf(reel_id: int) -> dict:
    """Make the guide's PDF and put it in the public folder (replacing an older copy). Returns its links."""
    from . import guide_pdf

    path = guide_pdf.make_pdf(reel_id)
    with db.connect() as conn:
        ensure_tables(conn)
        row = conn.execute("SELECT file_id FROM drive_pdfs WHERE reel_id=?", (reel_id,)).fetchone()
        title = (json.loads((conn.execute("SELECT script_json FROM reels WHERE id=?", (reel_id,)).fetchone() or ["{}"])[0]
                            or "{}").get("title") or f"Guide {reel_id}")
    name = f"{title} — Let Agents Work.pdf"
    boundary = "diablo-pdf-boundary"
    meta = {"name": name, "mimeType": "application/pdf"}
    if not row:
        meta["parents"] = [folder_id()]
    body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n"
            f"--{boundary}\r\nContent-Type: application/pdf\r\n\r\n").encode() + path.read_bytes() + f"\r\n--{boundary}--".encode()
    headers = {"Content-Type": f"multipart/related; boundary={boundary}"}
    if row:
        f = _req("PATCH", f"{UPLOAD}/{row['file_id']}", params={"uploadType": "multipart"}, data=body, headers=headers)
    else:
        f = _req("POST", UPLOAD, params={"uploadType": "multipart"}, data=body, headers=headers)
        _make_public(f["id"])
    links = {"file_id": f["id"], "view_url": f"https://drive.google.com/file/d/{f['id']}/view",
             "download_url": f"https://drive.google.com/uc?export=download&id={f['id']}"}
    with db.connect() as conn:
        conn.execute("""INSERT INTO drive_pdfs (reel_id, file_id, view_url, download_url, uploaded_at) VALUES (?,?,?,?,?)
                        ON CONFLICT(reel_id) DO UPDATE SET file_id=excluded.file_id, view_url=excluded.view_url,
                        download_url=excluded.download_url, uploaded_at=excluded.uploaded_at""",
                     (reel_id, links["file_id"], links["view_url"], links["download_url"], db.now()))
    log.info("PDF for reel %s on Drive: %s", reel_id, links["view_url"])
    return links


def download_url(reel_id: int) -> str | None:
    with db.connect() as conn:
        ensure_tables(conn)
        row = conn.execute("SELECT download_url FROM drive_pdfs WHERE reel_id=?", (reel_id,)).fetchone()
    return row[0] if row else None
