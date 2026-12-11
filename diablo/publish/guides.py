"""Publishes each reel's free step-by-step guide (guides/NNNN-keyword.md) as a public web page.

Two providers behind one interface:
- "telegraph" (default, zero setup): telegra.ph pages via its open API. No signup; the account
  token is created once and kept in kv["telegraph_token"].
- "pages" (upgrade): a branded static site in a PUBLIC repo (settings guides.pages_repo,
  e.g. letagentswork/guides) served by GitHub Pages, written through the GitHub Contents API.
  Turns on by itself once the GH_GUIDES_TOKEN secret and guides.pages_repo both exist.

Diablo uses: publish(reel_id) -> url, url_for(reel_id), publish_pending(), link_in_bio_url().
"""
from __future__ import annotations

import base64
import html
import json
import logging
import re
import string
import time
from pathlib import Path

import requests

from .. import db
from ..config import GUIDES_DIR, ROOT, env, settings

log = logging.getLogger("diablo.guides")

TELEGRAPH_API = "https://api.telegra.ph"
GITHUB_API = "https://api.github.com"
INSTAGRAM_URL = "https://www.instagram.com/letagentswork/"
BRAND = "Let Agents Work"
TELEGRAPH_MAX_BYTES = 64_000  # API limit is 64 KB of content JSON; keep a little headroom
SITE_DIR = Path(__file__).with_name("guide_site")


class GuideError(RuntimeError):
    pass


# ----------------------------------------------------------------------------- storage

def ensure_tables(conn) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS guide_pages (
            reel_id      INTEGER PRIMARY KEY,
            keyword      TEXT,
            provider     TEXT,          -- telegraph | pages
            url          TEXT,
            path         TEXT,          -- telegraph page path or repo folder
            published_at TEXT,
            updated_at   TEXT
        )"""
    )


def _cfg() -> dict:
    return (settings() or {}).get("guides") or {}


def provider() -> str:
    """Active provider: 'pages' when configured (or forced), else 'telegraph'."""
    cfg = _cfg()
    mode = (cfg.get("provider") or "auto").lower()
    has_pages = bool(cfg.get("pages_repo")) and bool(env("GH_GUIDES_TOKEN", required=False))
    if mode == "pages" and not has_pages:
        raise GuideError("guides.provider is 'pages' but GH_GUIDES_TOKEN or guides.pages_repo is missing")
    if mode == "pages" or (mode == "auto" and has_pages):
        return "pages"
    return "telegraph"


def url_for(reel_id: int) -> str | None:
    """Public guide URL for a reel, or None if it is not published yet."""
    with db.connect() as conn:
        ensure_tables(conn)
        row = conn.execute("SELECT url FROM guide_pages WHERE reel_id=?", (reel_id,)).fetchone()
    return row["url"] if row else None


def link_in_bio_url() -> str | None:
    """Site root listing every guide (for the Instagram bio). None until the Pages upgrade is on."""
    return _site_root() if provider() == "pages" else None


# ----------------------------------------------------------------------------- markdown

_FENCE = re.compile(r"^\s*(```|~~~)")
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_HR = re.compile(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$")
_LIST = re.compile(r"^(\s*)([-*+]|\d{1,3}[.)])\s+(.*)$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{3,}")
_INLINE = re.compile(
    r"`([^`]+)`"                                   # 1 code
    r"|!?\[([^\]]+)\]\(\s*<?((?:[^()\s<>]|\([^()\s]*\))+)>?(?:\s+\"[^\"]*\")?\s*\)"  # 2,3 link / image
    r"|<((?:https?://|mailto:)[^>\s]+)>"           # 4 autolink
    r"|\*\*(?=\S)(.+?)(?<=\S)\*\*(?!\*)"            # 5 bold
    r"|__(?=\S)(.+?)(?<=\S)__(?!\w)"               # 6 bold
    r"|~~(?=\S)(.+?)(?<=\S)~~"                     # 7 strike
    r"|\*(?=[^\s*])(.+?)(?<=[^\s*])\*"             # 8 italic
    r"|(?<!\w)_(?=[^\s_])(.+?)(?<=[^\s_])_(?!\w)"  # 9 italic
)


def _safe_href(url: str) -> str | None:
    url = url.strip()
    return url if re.match(r"^(https?://|mailto:)", url, re.I) else None


def inline(text: str) -> list:
    """Inline Markdown -> list of nodes (str or {"tag","attrs"?,"children"})."""
    out: list = []
    pos = 0
    for m in _INLINE.finditer(text):
        if m.start() > pos:
            out.append(text[pos:m.start()])
        pos = m.end()
        g = m.groups()
        if g[0] is not None:
            out.append({"tag": "code", "children": [g[0]]})
        elif g[1] is not None:
            href = _safe_href(g[2])
            kids = inline(g[1])
            out.append({"tag": "a", "attrs": {"href": href}, "children": kids} if href else
                       {"tag": "span", "children": kids})
        elif g[3] is not None:
            out.append({"tag": "a", "attrs": {"href": g[3]}, "children": [g[3]]})
        elif g[4] is not None or g[5] is not None:
            out.append({"tag": "strong", "children": inline(g[4] if g[4] is not None else g[5])})
        elif g[6] is not None:
            out.append({"tag": "s", "children": inline(g[6])})
        else:
            out.append({"tag": "em", "children": inline(g[7] if g[7] is not None else g[8])})
    if pos < len(text):
        out.append(text[pos:])
    return _flatten_spans(out)


def _flatten_spans(nodes: list) -> list:
    """Unwrap helper spans (Telegraph has no span tag) and merge adjacent strings."""
    flat: list = []
    for n in nodes:
        items = n["children"] if isinstance(n, dict) and n["tag"] == "span" else [n]
        for it in items:
            if isinstance(it, str) and flat and isinstance(flat[-1], str):
                flat[-1] += it
            elif it != "":
                flat.append(it)
    return flat


def _parse_list(lines: list[str], i: int) -> tuple[dict, int]:
    items: list[list] = []  # [indent, ordered, text]
    while i < len(lines):
        line = lines[i]
        m = _LIST.match(line)
        if m and not _HR.match(line):
            indent, ordered = len(m.group(1).expandtabs(4)), m.group(2)[0].isdigit()
            if items and indent <= items[0][0] and ordered != items[0][1]:
                break  # bullet list followed by a numbered list: start a new list
            items.append([indent, ordered, m.group(3).strip()])
            i += 1
        elif not line.strip():
            j = i
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines) and _LIST.match(lines[j]) and not _FENCE.match(lines[j]):
                i = j
            else:
                break
        elif line[:1] in (" ", "\t") and items and not _FENCE.match(line):
            items[-1][2] += " " + line.strip()
            i += 1
        else:
            break

    root: dict | None = None
    stack: list[tuple[int, dict]] = []
    for indent, ordered, text in items:
        while stack and indent < stack[-1][0]:
            stack.pop()
        if not stack or indent > stack[-1][0]:
            node = {"tag": "ol" if ordered else "ul", "children": []}
            if stack and stack[-1][1]["children"]:
                stack[-1][1]["children"][-1]["children"].append(node)
            elif root is None:
                root = node
            else:  # deeper indent with no parent item, or dedent past the first item: keep it flat
                node = stack[-1][1] if stack else root
            stack.append((indent, node))
        stack[-1][1]["children"].append({"tag": "li", "children": inline(text) or [""]})
    return root or {"tag": "ul", "children": []}, i


def md_to_nodes(md: str, h_big: str = "h3", h_small: str = "h4") -> tuple[str | None, list]:
    """Markdown -> (first H1 title or None, block nodes). '##' -> h_big, '###'+ -> h_small."""
    lines = md.replace("\r\n", "\n").split("\n")
    nodes: list = []
    title = None
    para: list[str] = []

    def flush():
        if para:
            kids = inline(" ".join(s.strip() for s in para))
            if kids:
                nodes.append({"tag": "p", "children": kids})
            para.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        if _FENCE.match(line):
            flush()
            fence = line.strip()[:3]
            code, i = [], i + 1
            while i < len(lines) and not lines[i].strip().startswith(fence):
                code.append(lines[i])
                i += 1
            i += 1
            indent = min((len(c) - len(c.lstrip()) for c in code if c.strip()), default=0)
            nodes.append({"tag": "pre", "children": ["\n".join(c[indent:] for c in code)]})
            continue
        if not line.strip():
            flush()
            i += 1
            continue
        h = _HEADING.match(line)
        if h:
            flush()
            level, text = len(h.group(1)), h.group(2)
            if level == 1 and title is None and not nodes:
                title = text.replace("**", "").strip()
            else:
                nodes.append({"tag": h_big if level <= 2 else h_small, "children": inline(text)})
            i += 1
            continue
        if _HR.match(line):
            flush()
            nodes.append({"tag": "hr"})
            i += 1
            continue
        if _LIST.match(line):
            flush()
            lst, i = _parse_list(lines, i)
            nodes.append(lst)
            continue
        if line.lstrip().startswith(">"):
            flush()
            quote = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                quote.append(lines[i].lstrip()[1:].strip())
                i += 1
            nodes.append({"tag": "blockquote", "children": inline(" ".join(q for q in quote if q))})
            continue
        if line.lstrip().startswith("|"):
            flush()
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                if not _TABLE_SEP.match(lines[i]):
                    cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                    nodes.append({"tag": "p", "children": inline(" · ".join(c for c in cells if c))})
                i += 1
            continue
        para.append(line)
        i += 1
    flush()
    while nodes and nodes[-1].get("tag") == "hr":  # trailing rules look odd before our footer
        nodes.pop()
    return title, nodes


_VOID = {"hr", "br", "img"}


def nodes_to_html(nodes: list) -> str:
    out = []
    for n in nodes:
        if isinstance(n, str):
            out.append(html.escape(n, quote=False))
            continue
        tag = n["tag"]
        attrs = "".join(f' {k}="{html.escape(v)}"' for k, v in (n.get("attrs") or {}).items() if v)
        if tag in _VOID:
            out.append(f"<{tag}{attrs}>")
        elif tag == "pre":
            out.append(f"<pre><code>{nodes_to_html(n.get('children', []))}</code></pre>")
        else:
            out.append(f"<{tag}{attrs}>{nodes_to_html(n.get('children', []))}</{tag}>")
    return "".join(out)


def _plain(nodes: list) -> str:
    return "".join(n if isinstance(n, str) else _plain(n.get("children", [])) for n in nodes)


# ----------------------------------------------------------------------------- guide input

def _pdf_url(reel_id: int) -> str | None:
    try:
        from .drive import download_url

        return download_url(reel_id)
    except Exception:  # noqa: BLE001
        return None


def _load(conn, reel_id: int) -> dict:
    row = conn.execute("SELECT id, keyword, script_json, guide_path FROM reels WHERE id=?", (reel_id,)).fetchone()
    if not row or not row["guide_path"]:
        raise GuideError(f"reel {reel_id} has no guide_path")
    path = Path(row["guide_path"])
    for cand in (path, ROOT / path, GUIDES_DIR / path.name):  # paths written on another runner still resolve
        if cand.is_file():
            path = cand
            break
    else:
        raise GuideError(f"guide file for reel {reel_id} not found: {row['guide_path']}")
    script = json.loads(row["script_json"] or "{}")
    md = path.read_text(encoding="utf-8")
    keyword = (row["keyword"] or "").strip()
    reel_title = (script.get("title") or "").strip()
    return {"reel_id": reel_id, "keyword": keyword, "reel_title": reel_title, "md": md,
            "slug": re.sub(r"[^a-z0-9-]+", "-", path.stem.lower()).strip("-") or f"guide-{reel_id}",
            "guide_path": row["guide_path"], "pdf_url": _pdf_url(reel_id)}


def _footer_text(g: dict) -> tuple[str, str]:
    reel = f"From the reel: {g['reel_title']}" if g["reel_title"] else ""
    return f"Made by {BRAND} — follow @letagentswork", reel


# ----------------------------------------------------------------------------- http

def _request(method: str, url: str, tries: int = 3, **kw) -> requests.Response:
    kw.setdefault("timeout", 30)
    for attempt in range(tries):
        try:
            r = requests.request(method, url, **kw)
        except requests.RequestException as e:
            if attempt == tries - 1:
                raise GuideError(f"{method} {url.split('?')[0]} failed: {type(e).__name__}") from None
        else:
            if r.status_code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                return r
        time.sleep(2 * (attempt + 1))
    raise GuideError("unreachable")  # pragma: no cover


# ----------------------------------------------------------------------------- telegraph

def _tg(method: str, data: dict, path: str | None = None) -> dict:
    url = f"{TELEGRAPH_API}/{method}" + (f"/{path}" if path else "")
    r = _request("POST", url, data=data)
    try:
        body = r.json()
    except ValueError:
        raise GuideError(f"Telegraph {method}: HTTP {r.status_code}") from None
    if not body.get("ok"):
        raise GuideError(f"Telegraph {method}: {body.get('error', r.status_code)}")
    return body["result"]


def _telegraph_token(conn) -> str:
    token = db.kv_get(conn, "telegraph_token")
    if not token:
        acct = _tg("createAccount", {"short_name": "LetAgentsWork", "author_name": BRAND,
                                     "author_url": INSTAGRAM_URL})
        token = acct["access_token"]
        db.kv_set(conn, "telegraph_token", token)
        log.info("created Telegraph account for guides")
    return token


def telegraph_content(g: dict) -> tuple[str, list]:
    title, nodes = md_to_nodes(g["md"], "h3", "h4")
    title = (title or g["reel_title"] or g["keyword"] or "Free guide")[:256]
    made, reel = _footer_text(g)
    footer = [{"tag": "hr"}, {"tag": "p", "children": [
        "Made by ", {"tag": "a", "attrs": {"href": INSTAGRAM_URL}, "children": [BRAND]},
        " — follow ", {"tag": "a", "attrs": {"href": INSTAGRAM_URL}, "children": ["@letagentswork"]}]}]
    if reel:
        footer.append({"tag": "p", "children": [{"tag": "em", "children": [reel]}]})
    note = {"tag": "p", "children": [{"tag": "em", "children": ["(Guide shortened to fit this page.)"]}]}
    trimmed = False
    while nodes and len(json.dumps(nodes + ([note] if trimmed else []) + footer,
                                   ensure_ascii=False).encode()) > TELEGRAPH_MAX_BYTES:
        nodes.pop()
        trimmed = True
    return title, nodes + ([note] if trimmed else []) + footer


def _publish_telegraph(conn, g: dict, existing_path: str | None) -> tuple[str, str]:
    token = _telegraph_token(conn)
    title, content = telegraph_content(g)
    data = {"access_token": token, "title": title, "author_name": BRAND, "author_url": INSTAGRAM_URL,
            "content": json.dumps(content, ensure_ascii=False)}
    if existing_path:
        try:
            page = _tg("editPage", data, existing_path)
            return page["url"], page["path"]
        except GuideError as e:  # e.g. token was reset: fall back to a fresh page
            log.warning("editPage %s failed (%s); creating a new page", existing_path, e)
    page = _tg("createPage", data)
    return page["url"], page["path"]


# ----------------------------------------------------------------------------- github pages

def _repo() -> str:
    repo = (_cfg().get("pages_repo") or "").strip().strip("/")
    if repo.count("/") != 1:
        raise GuideError("settings guides.pages_repo must look like owner/repo")
    return repo


def _site_root() -> str:
    custom = (_cfg().get("pages_url") or "").strip()
    if custom:
        return custom.rstrip("/") + "/"
    owner, name = _repo().split("/")
    if name.lower() == f"{owner.lower()}.github.io":
        return f"https://{owner.lower()}.github.io/"
    return f"https://{owner.lower()}.github.io/{name}/"


def _gh_headers() -> dict:
    return {"Authorization": f"Bearer {env('GH_GUIDES_TOKEN')}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"}


def _gh_put(path: str, content: str, message: str) -> bool:
    """Create or overwrite one file in the Pages repo. Returns False if it was already identical."""
    url = f"{GITHUB_API}/repos/{_repo()}/contents/{path}"
    branch = _cfg().get("pages_branch") or "main"
    r = _request("GET", url, headers=_gh_headers(), params={"ref": branch})
    sha = None
    if r.status_code == 200:
        cur = r.json()
        sha = cur.get("sha")
        if "content" in cur and base64.b64decode(cur["content"]).decode("utf-8", "replace") == content:
            return False
    elif r.status_code != 404:
        raise GuideError(f"GitHub GET {path}: HTTP {r.status_code}")
    body = {"message": message, "branch": branch,
            "content": base64.b64encode(content.encode("utf-8")).decode("ascii")}
    if sha:
        body["sha"] = sha
    r = _request("PUT", url, headers=_gh_headers(), json=body)
    if r.status_code not in (200, 201):
        raise GuideError(f"GitHub PUT {path}: HTTP {r.status_code}")
    return True


def _render(title: str, description: str, url: str, body: str, tag: str = "") -> str:
    tpl = string.Template((SITE_DIR / "page.html").read_text(encoding="utf-8"))
    return tpl.substitute(title=html.escape(title), description=html.escape(description[:200]),
                          url=html.escape(url), root=html.escape(_site_root()), body=body, tag=tag,
                          css=(SITE_DIR / "style.css").read_text(encoding="utf-8"))


def team_blocks(reel_id: int | None) -> str:
    """Extras the team adds under each guide: full-kit CTA (Ultima), affiliate links (Carrera),
    newsletter signup (Miura), "Built by Offdefault" (Testarossa). Each one is skipped if not ready."""
    if not reel_id:
        return ""
    parts: list[str] = []
    box = ('<div style="margin:28px 0;padding:18px 20px;border:3px solid #0A0A0A;border-radius:16px;'
           'background:{bg};box-shadow:5px 5px 0 #0A0A0A">{inner}</div>')
    try:
        from ..money import ultima

        cta = ultima.cta_for_reel(reel_id)
        if cta:
            parts.append(box.format(bg="#3DFFB3", inner=(
                f'<strong>Want the full kit?</strong> {html.escape(cta["title"])} — ${cta["price_usd"]:g} / ₹{cta["price_inr"]}<br>'
                f'<a href="{html.escape(cta["url"])}" style="color:#0A0A0A;font-weight:700">Get it here →</a>')))
    except Exception:  # noqa: BLE001
        pass
    try:
        from ..money import carrera

        links = carrera.links_for_reel(reel_id)
        if links:
            items = "".join(f'<li><a href="{html.escape(l["url"])}">{html.escape(l["tool"])}</a></li>' for l in links)
            parts.append(f'<h2>Tools used</h2><ul>{items}</ul><p style="font-size:13px;opacity:.7">'
                         f'{html.escape(links[0].get("disclosure", ""))}</p>')
    except Exception:  # noqa: BLE001
        pass
    for mod, fn, args in (("..growth.miura", "signup_html", ("guide",)), ("..money.testarossa", "guide_footer_html", (reel_id,))):
        try:
            import importlib

            m = importlib.import_module(mod, __package__)
            out = getattr(m, fn)(*args)
            if out:
                parts.append(out)
        except Exception:  # noqa: BLE001
            pass
    return "\n".join(parts) + ("\n" if parts else "")


def page_html(g: dict) -> tuple[str, str]:
    """Branded HTML page for one guide -> (title, html)."""
    title, nodes = md_to_nodes(g["md"], "h2", "h3")
    title = title or g["reel_title"] or g["keyword"] or "Free guide"
    url = f"{_site_root()}{g['slug']}/"
    made, reel = _footer_text(g)
    desc = next((_plain(n["children"]) for n in nodes if isinstance(n, dict) and n["tag"] == "p"), title)
    pdf = g.get("pdf_url")
    button = (f'<p><a class="pdf" href="{html.escape(pdf)}" style="display:inline-block;padding:12px 20px;border:3px solid #0A0A0A;'
              f'border-radius:14px;background:#3DFFB3;color:#0A0A0A;font-weight:700;text-decoration:none;'
              f'box-shadow:5px 5px 0 #0A0A0A">⬇ Download the PDF</a></p>\n') if pdf else ""
    body = (f'<p class="kicker">Free guide</p><h1>{html.escape(title)}</h1>\n{button}{nodes_to_html(nodes)}\n'
            + team_blocks(g.get("reel_id"))
            + f'<p class="made">{html.escape(made)}' + (f"<br>{html.escape(reel)}" if reel else "") + "</p>")
    tag = f'<span class="tag">{html.escape(g["keyword"].upper())}</span>' if g["keyword"] else ""
    return title, _render(title, desc, url, body, tag)


def index_html(entries: list[dict]) -> str:
    """Landing page listing all guides, newest first. entries: {title, url, keyword, date}."""
    cards = "\n".join(
        f'<li><a class="card" href="{html.escape(e["url"])}"><b>{html.escape(e["title"])}</b>'
        f'<span>{html.escape((e.get("keyword") or "").upper())} · {html.escape((e.get("date") or "")[:10])}</span></a></li>'
        for e in entries) or "<li>First guide drops soon.</li>"
    body = ('<h1 class="hero">Free guides from <em>Let Agents Work</em></h1>'
            '<p class="lede">Step-by-step builds from our reels: AI agents and workflows that do real work. '
            'Comment the keyword on a reel and we DM you the link, or grab any guide below.</p>'
            f'<ul class="cards">\n{cards}\n</ul>')
    return _render("Free AI agent guides", "Step-by-step AI agent and workflow guides from @letagentswork.",
                   _site_root(), body)


def _publish_pages(g: dict) -> tuple[str, str]:
    title, page = page_html(g)
    _gh_put(".nojekyll", "", "guides: disable Jekyll")
    _gh_put(f"{g['slug']}/index.html", page, f"guide: {g['slug']}")
    return f"{_site_root()}{g['slug']}/", g["slug"]


def rebuild_index() -> str:
    """Rewrite index.html from every published Pages guide. Returns the site root."""
    with db.connect() as conn:
        ensure_tables(conn)
        rows = conn.execute(
            """SELECT g.reel_id, g.url, g.keyword, g.published_at FROM guide_pages g
               WHERE g.provider='pages' ORDER BY g.published_at DESC, g.reel_id DESC""").fetchall()
        entries, seen = [], set()
        for r in rows:
            if r["url"] in seen:
                continue
            seen.add(r["url"])
            try:
                g = _load(conn, r["reel_id"])
                title = md_to_nodes(g["md"])[0] or g["reel_title"] or g["keyword"]
            except GuideError:
                title = r["keyword"] or "Guide"
            entries.append({"title": title, "url": r["url"], "keyword": r["keyword"], "date": r["published_at"]})
    _gh_put("index.html", index_html(entries), "guides: update index")
    return _site_root()


# ----------------------------------------------------------------------------- entry points

def publish(reel_id: int, _index: bool = True) -> str:
    """Publish (or update in place) the guide for one reel. Returns its public URL."""
    prov = provider()
    with db.connect() as conn:
        ensure_tables(conn)
        g = _load(conn, reel_id)
        own = conn.execute("SELECT * FROM guide_pages WHERE reel_id=?", (reel_id,)).fetchone()
        existing = own["path"] if own and own["provider"] == prov else None
        if existing is None:  # hook-test variants share their parent's guide file: reuse its page
            twin = conn.execute(
                """SELECT g.path FROM guide_pages g JOIN reels r ON r.id=g.reel_id
                   WHERE r.guide_path=? AND g.provider=? AND g.reel_id<>? LIMIT 1""",
                (g["guide_path"], prov, reel_id)).fetchone()
            existing = twin["path"] if twin else None
        if prov == "telegraph":
            url, path = _publish_telegraph(conn, g, existing)
        else:
            url, path = _publish_pages(g)
        ts = db.now()
        published = own["published_at"] if own and own["provider"] == prov else ts
        conn.execute(
            """INSERT INTO guide_pages (reel_id, keyword, provider, url, path, published_at, updated_at)
               VALUES (?,?,?,?,?,?,?) ON CONFLICT(reel_id) DO UPDATE SET keyword=excluded.keyword,
               provider=excluded.provider, url=excluded.url, path=excluded.path,
               published_at=excluded.published_at, updated_at=excluded.updated_at""",
            (reel_id, g["keyword"], prov, url, path, published, ts))
    if prov == "pages" and _index:
        rebuild_index()
    log.info("guide for reel %s published: %s", reel_id, url)
    return url


def publish_pending() -> list[dict]:
    """Publish every reel that has a guide but no page on the active provider.

    After the Pages upgrade this also moves old Telegraph guides to the branded site.
    Returns [{"reel_id", "url"} or {"reel_id", "error"}].
    """
    prov = provider()
    with db.connect() as conn:
        ensure_tables(conn)
        ids = [r[0] for r in conn.execute(
            """SELECT r.id FROM reels r LEFT JOIN guide_pages g ON g.reel_id=r.id
               WHERE r.guide_path IS NOT NULL AND r.guide_path<>'' AND r.status<>'rejected'
                 AND (g.reel_id IS NULL OR g.provider<>?) ORDER BY r.id""", (prov,))]
    results = []
    for rid in ids:
        try:
            results.append({"reel_id": rid, "url": publish(rid, _index=False)})
        except GuideError as e:
            log.warning("guide for reel %s not published: %s", rid, e)
            results.append({"reel_id": rid, "error": str(e)})
    if prov == "pages" and any("url" in r for r in results):
        rebuild_index()
    return results


if __name__ == "__main__":  # python -m diablo.publish.guides [reel_id]
    import sys

    logging.basicConfig(level=logging.INFO)
    print(publish(int(sys.argv[1])) if len(sys.argv) > 1 else publish_pending())


LEGAL = {
    "privacy": ("Privacy Policy", """<p class="kicker">Let Agents Work</p><h1>Privacy Policy</h1>
<p>Last updated: 29 November 2026</p>
<h2>Who we are</h2>
<p>Let Agents Work (<b>@letagentswork</b> on Instagram, <b>@LetAgentsWork</b> on YouTube) publishes short videos and free guides about AI agents and workflows. Contact: <a href="mailto:letagentswork@gmail.com">letagentswork@gmail.com</a>.</p>
<h2>What we collect</h2>
<ul><li>When you comment on our posts or send us a direct message, our automation reads your public username, the text of your comment or message, and whether you follow our account, so it can reply and send the guide you asked for.</li>
<li>Statistics Instagram and YouTube provide about our own posts (views, likes, saves, shares, follower counts). These are about our content, not about you personally.</li></ul>
<h2>How we use it</h2>
<ul><li>To reply to your comment or message and send you the guide you requested.</li>
<li>To understand which of our posts are useful, so we can make better ones.</li></ul>
<p>We do not sell your data, use it for advertising, or share it with anyone except the service providers that run our automation (Meta, which runs Instagram; Google, which runs YouTube and the spreadsheet where we keep records; GitHub, which runs our automation and this website).</p>
<h2>How long we keep it</h2>
<p>Comment and message records are kept for up to 12 months and then deleted. You can ask us to delete them sooner at any time (see below).</p>
<h2>Your choices</h2>
<p>You can delete your comment, stop messaging us, or ask us to delete everything we hold about you by following the <a href="../data-deletion/">data deletion instructions</a>.</p>"""),
    "data-deletion": ("Data deletion instructions", """<p class="kicker">Let Agents Work</p><h1>Data deletion instructions</h1>
<p>To delete the data Let Agents Work holds about you (your Instagram username and the comments and messages you sent us):</p>
<ol><li>Email <a href="mailto:letagentswork@gmail.com?subject=Delete%20my%20data">letagentswork@gmail.com</a> with the subject <b>Delete my data</b>.</li>
<li>Include your Instagram or YouTube username so we can find your records.</li></ol>
<p>We delete your records within 30 days and reply to confirm. Deleting your comment or message on Instagram also removes it from Instagram itself.</p>
<p>See also our <a href="../privacy/">Privacy Policy</a>.</p>"""),
}


def publish_legal() -> dict:
    """Privacy policy + data deletion pages on the branded site (needed to switch the Meta app to Live)."""
    out = {}
    for slug, (title, body) in LEGAL.items():
        url = f"{_site_root()}{slug}/"
        _gh_put(f"{slug}/index.html", _render(title, title, url, body), f"Diablo: {title}")
        out[slug] = url
    return out
