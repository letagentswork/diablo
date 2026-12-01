"""Printable, branded PDF of each reel's guide, sent in Instagram DMs.

`make_pdf(reel_id)` renders the guide Markdown with the guide site's template and stylesheet
(guides.py) plus print rules and the brand fonts from remotion/public/fonts, then prints it with the
headless Chrome that Remotion installs. PDFs are cached in renders/pdf/.

`attachment_id(reel_id)` uploads the PDF once to Meta's Attachment Upload API
(POST /{page-id}/message_attachments, platform=instagram, type=file, multipart `filedata`) and keeps
the reusable attachment_id in the `guide_pdfs` table, so later DMs just reference it.
"""
from __future__ import annotations

import glob
import html
import json
import logging
import os
import re
import shutil
import string
import subprocess
from pathlib import Path

import requests

from .. import db, meta
from ..config import ROOT, env
from . import guides

log = logging.getLogger("diablo.guide_pdf")

PDF_DIR = ROOT / "renders" / "pdf"
FONTS_DIR = ROOT / "remotion" / "public" / "fonts"
MAX_BYTES = 25 * 1024 * 1024  # Meta: file attachments (pdf) up to 25 MB

PRINT_CSS = """
@font-face{font-family:"Space Grotesk";src:url("$grotesk") format("truetype");font-weight:300 700}
@font-face{font-family:"Instrument Serif";src:url("$serif") format("truetype");font-style:italic;font-weight:400}
@font-face{font-family:"Instrument Serif";src:url("$serif") format("truetype");font-style:normal;font-weight:400}
@font-face{font-family:"JetBrains Mono";src:url("$mono") format("truetype");font-weight:100 800}
@page{size:A4;margin:14mm 0 16mm;background:#F6F4EE}
@page:first{margin-top:0}
html,body{-webkit-print-color-adjust:exact;print-color-adjust:exact;background:#F6F4EE}
body{display:block;min-height:0;font-size:11.5pt;line-height:1.6}
.wrap{max-width:none;padding-left:18mm;padding-right:18mm}
header .wrap{padding-top:9mm;padding-bottom:5mm}
main.wrap{padding-top:9mm}
h1{font-size:30pt;margin-bottom:5mm}
h2{font-size:17pt;break-after:avoid;margin-top:9mm}
h3{font-size:13pt;break-after:avoid}
p,li{orphans:3;widows:3}
pre,blockquote,.online,footer{break-inside:avoid}
h2+ul,h2+ol,h3+ul,h3+ol{break-before:avoid}
pre{white-space:pre-wrap;word-break:break-word}
code{font-size:9.5pt}
.online{display:flex;gap:4mm;align-items:center;justify-content:space-between;background:#fff;border:2px solid #0A0A0A;
 border-radius:12px;box-shadow:4px 4px 0 #FF3D7F;padding:3.5mm 5mm;margin:0 0 8mm;font:500 9pt "JetBrains Mono",monospace}
.online b{font:700 10.5pt "Space Grotesk",sans-serif;letter-spacing:-.01em}
.online a{word-break:break-all}
footer{margin-top:10mm}
footer .wrap{padding-top:9mm;padding-bottom:9mm}
.cta{box-shadow:none}
"""


class PdfError(RuntimeError):
    pass


# ----------------------------------------------------------------------------- storage

def ensure_tables(conn) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS guide_pdfs (
            reel_id       INTEGER PRIMARY KEY,
            path          TEXT,
            attachment_id TEXT,
            uploaded_at   TEXT
        )"""
    )


# ----------------------------------------------------------------------------- chrome

def find_chrome() -> str:
    """Headless Chrome: $REMOTION_BROWSER, Remotion's download, or a system Chrome/Chromium."""
    cand = env("REMOTION_BROWSER", required=False)
    if cand and Path(cand).is_file():
        return cand
    base = ROOT / "remotion" / "node_modules" / ".remotion"
    for pattern in ("**/chrome-headless-shell", "**/headless_shell", "**/chrome", "**/chrome.exe",
                    "**/chrome-headless-shell.exe"):
        for hit in sorted(glob.glob(str(base / pattern), recursive=True)):
            if Path(hit).is_file() and os.access(hit, os.X_OK):
                return hit
    for name in ("chrome-headless-shell", "google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        hit = shutil.which(name)
        if hit:
            return hit
    raise PdfError("no headless Chrome found: run `npx remotion browser ensure` in remotion/ or set REMOTION_BROWSER")


def _print(html_path: Path, out: Path) -> None:
    cmd = [find_chrome(), "--headless", "--disable-gpu", "--no-pdf-header-footer", "--hide-scrollbars",
           "--run-all-compositor-stages-before-draw", f"--print-to-pdf={out}", html_path.resolve().as_uri()]
    if hasattr(os, "geteuid") and os.geteuid() == 0:  # Chrome refuses to sandbox as root (containers)
        cmd.insert(1, "--no-sandbox")
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise PdfError(f"chrome failed: {type(e).__name__}: {e}") from None
    if not out.is_file() or out.stat().st_size == 0:
        raise PdfError(f"chrome produced no PDF (exit {r.returncode}): {(r.stderr or '')[-300:]}")


# ----------------------------------------------------------------------------- html

def _slug(g: dict) -> str:
    """ASCII-only file name: Meta rejects attachment names with non-ASCII characters."""
    return re.sub(r"[^a-z0-9-]+", "-", g["slug"].encode("ascii", "ignore").decode().lower()).strip("-") \
        or f"guide-{g['reel_id']}"


def pdf_html(g: dict, url: str | None = None) -> str:
    """Print-ready HTML for one guide (dict from guides._load)."""
    md = re.sub(r"^(\s+)>\s?", r"\1", g["md"], flags=re.M)  # quotes nested in list items: keep the text, drop '>'
    title, nodes = guides.md_to_nodes(md, "h2", "h3")
    title = title or g["reel_title"] or g["keyword"] or "Free guide"
    made, reel = guides._footer_text(g)
    online = (f'<div class="online"><b>Read it online</b><a href="{html.escape(url)}">{html.escape(url)}</a></div>'
              if url else "")
    body = (f'<p class="kicker">Free guide · printable</p><h1>{html.escape(title)}</h1>\n{online}\n'
            f"{guides.nodes_to_html(nodes)}\n"
            f'<p class="made">{html.escape(made)}' + (f"<br>{html.escape(reel)}" if reel else "") + "</p>")
    tag = f'<span class="tag">{html.escape(g["keyword"].upper())}</span>' if g["keyword"] else ""
    fonts = {k: (FONTS_DIR / f).resolve().as_uri() for k, f in
             {"grotesk": "SpaceGrotesk.ttf", "serif": "InstrumentSerif-Italic.ttf", "mono": "JetBrainsMono.ttf"}.items()}
    css = (guides.SITE_DIR / "style.css").read_text(encoding="utf-8") + string.Template(PRINT_CSS).substitute(fonts)
    tpl = (guides.SITE_DIR / "page.html").read_text(encoding="utf-8")
    tpl = re.sub(r"^<link rel=\"(preconnect|stylesheet)\" href=\"https://fonts\.[^\n]*\n", "", tpl, flags=re.M)
    return string.Template(tpl).substitute(
        title=html.escape(title), description=html.escape(title), url=html.escape(url or guides.INSTAGRAM_URL),
        root=html.escape(guides.INSTAGRAM_URL), body=body, tag=tag, css=css)


# ----------------------------------------------------------------------------- entry points

def make_pdf(reel_id: int, force: bool = False) -> Path:
    """Render (or reuse the cached) printable PDF for a reel's guide. Returns its path."""
    with db.connect() as conn:
        ensure_tables(conn)
        guides.ensure_tables(conn)
        g = guides._load(conn, reel_id)
        row = conn.execute("SELECT path FROM guide_pdfs WHERE reel_id=?", (reel_id,)).fetchone()
        page = conn.execute("SELECT url FROM guide_pages WHERE reel_id=?", (reel_id,)).fetchone()
    src = next((p for p in (Path(g["guide_path"]), ROOT / g["guide_path"], guides.GUIDES_DIR / Path(g["guide_path"]).name)
                if p.is_file()), None)
    out = PDF_DIR / f"{_slug(g)}.pdf"
    cached = Path(row["path"]) if row and row["path"] else None
    if (not force and cached and cached.is_file()
            and (src is None or cached.stat().st_mtime >= src.stat().st_mtime)):
        return cached
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    html_path = PDF_DIR / f".{_slug(g)}.html"
    html_path.write_text(pdf_html(g, page["url"] if page else None), encoding="utf-8")
    try:
        _print(html_path, out)
    finally:
        html_path.unlink(missing_ok=True)
    if out.stat().st_size > MAX_BYTES:
        raise PdfError(f"PDF for reel {reel_id} is {out.stat().st_size // 1024} KB, over Meta's 25 MB limit")
    with db.connect() as conn:  # new file -> the old attachment_id is stale
        conn.execute("""INSERT INTO guide_pdfs (reel_id, path, attachment_id, uploaded_at) VALUES (?,?,NULL,NULL)
                        ON CONFLICT(reel_id) DO UPDATE SET path=excluded.path, attachment_id=NULL, uploaded_at=NULL""",
                     (reel_id, str(out)))
    log.info("guide PDF for reel %s: %s", reel_id, out)
    return out


def upload(path: Path) -> str:
    """Attachment Upload API -> reusable attachment_id. Needs a Page token with pages_messaging."""
    page = env("META_PAGE_ID", required=False) or "me"
    with open(path, "rb") as f:
        r = requests.post(
            f"{meta.base_url()}/{page}/message_attachments",
            data={"platform": "instagram", "access_token": meta.access_token(),
                  "message": json.dumps({"attachment": {"type": "file", "payload": {"is_reusable": True}}})},
            files={"filedata": (path.name, f, "application/pdf")}, timeout=180)
    try:
        data = r.json()
    except ValueError:
        data = {"error": {"message": f"HTTP {r.status_code}"}}
    if r.status_code >= 400 or "error" in data or not data.get("attachment_id"):
        raise meta.GraphError(r.status_code, data)
    return str(data["attachment_id"])


def attachment_id(reel_id: int) -> str:
    """The reel's PDF as a Meta attachment_id: rendered and uploaded once, then reused."""
    path = make_pdf(reel_id)
    with db.connect() as conn:
        row = conn.execute("SELECT attachment_id FROM guide_pdfs WHERE reel_id=?", (reel_id,)).fetchone()
    if row and row["attachment_id"]:
        return row["attachment_id"]
    aid = upload(path)
    with db.connect() as conn:
        conn.execute("UPDATE guide_pdfs SET attachment_id=?, uploaded_at=? WHERE reel_id=?", (aid, db.now(), reel_id))
    return aid


if __name__ == "__main__":  # python -m diablo.publish.guide_pdf <reel_id>
    import sys

    logging.basicConfig(level=logging.INFO)
    print(make_pdf(int(sys.argv[1]), force=True))
