"""Ultima: turns the best-performing free guides into paid digital products and sells them everywhere.

Flow: pick_next_product() weekly -> build_product() (PDF + prompts zip + covers + sales copy) -> approval
"ultima.launch" -> list on every store (API where possible, else a browser `listing_tasks` row for the lead)
-> /shop/ page on the guides site -> sync_sales() every tick into the shared ledger -> retire_flops() monthly.
Stores live in diablo/money/stores/ (one adapter each). Money goes to whichever payout account the owner set
on each store; Ultima never moves money.
"""
from __future__ import annotations

import base64
import html
import json
import logging
import re
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import db, llm
from ..config import DATA_DIR, ROOT, settings
from . import ledger
from . import stores as storemod

log = logging.getLogger("diablo.ultima")

NAME = "Ultima"
ROLE = "Digital products: bundles top guides into paid kits, lists them on every store, tracks sales."

PRODUCTS_DIR = DATA_DIR / "products"
FONTS = ROOT / "remotion" / "public" / "fonts"
PAPER, INK, PINK, MINT = "#F6F4EE", "#0A0A0A", "#FF3D7F", "#3DFFB3"
TIERS = {"starter": (9, 19), "pack": (29, 49), "bundle": (49, 99)}
DEFAULTS = {"stores": ["gumroad", "payhip", "razorpay"], "fx_inr": 83, "flop_days": 45,
            "pick_every_days": 7, "retire_every_days": 30, "min_reel_age_days": 3, "starter_usd": 12}

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    slug            TEXT UNIQUE,
    title           TEXT NOT NULL,
    tier            TEXT NOT NULL DEFAULT 'starter',   -- starter | pack | bundle
    price_usd       REAL,
    price_inr       INTEGER,
    source_reel_ids TEXT,                               -- JSON list of reel ids
    file_path       TEXT,                               -- the zip buyers download
    cover_path      TEXT,                               -- 1280x720 cover
    description_md  TEXT,
    status          TEXT NOT NULL DEFAULT 'idea',       -- idea | built | awaiting_approval | approved | listed | retired
    store_urls_json TEXT,                               -- {"gumroad": "https://..."}
    sales           INTEGER DEFAULT 0,
    created_at      TEXT,
    outline_json    TEXT,                               -- title/positioning/contents/copy from the LLM
    listed_at       TEXT
);
CREATE TABLE IF NOT EXISTS listing_tasks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id  INTEGER NOT NULL,
    store       TEXT NOT NULL,
    task        TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'open',            -- open | done
    url         TEXT,
    created_at  TEXT,
    done_at     TEXT,
    UNIQUE(product_id, store)
);
"""


# ----------------------------------------------------------------------------- basics

def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)
    ledger.ensure_tables(conn)


def _opts() -> dict:
    try:
        return {**DEFAULTS, **(settings().get("ultima") or {})}
    except Exception:  # noqa: BLE001 - settings missing in tests/other runners
        return dict(DEFAULTS)


def _loads(s, default=None):
    try:
        return json.loads(s) if s else (default if default is not None else {})
    except (TypeError, ValueError):
        return default if default is not None else {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _due(conn, key: str, days: float) -> bool:
    last = _parse(db.kv_get(conn, key, None))
    return last is None or _now() - last >= timedelta(days=days)


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.encode("ascii", "ignore").decode().lower()).strip("-")[:60] or "kit"


def inr_price(usd: float) -> int:
    """Rounded 'nice' rupee price: $12 -> ₹999, $9 -> ₹749, $19 -> ₹1599."""
    raw = usd * float(_opts()["fx_inr"])
    return max(99, int(round(raw / 50.0)) * 50 - 1)


def _stores() -> dict:
    return {n: storemod.ALL[n] for n in _opts()["stores"] if n in storemod.ALL}


def get_product(pid: int) -> dict | None:
    with db.connect() as conn:
        ensure_tables(conn)
        row = conn.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
    return dict(row) if row else None


def _update(pid: int, **fields) -> None:
    with db.connect() as conn:
        sets = ", ".join(f"{k}=?" for k in fields)
        conn.execute(f"UPDATE products SET {sets} WHERE id=?", (*fields.values(), pid))


# ----------------------------------------------------------------------------- picking

def _reel_money() -> dict[int, float]:
    """₹ attributed to each reel, from Senna when available (else straight from the ledger)."""
    try:
        from . import senna

        return {r["reel_id"]: float(r.get("revenue_inr") or 0) for r in senna.per_reel()}
    except Exception:  # noqa: BLE001 - Senna optional
        pass
    with db.connect() as conn:
        ledger.ensure_tables(conn)
        return {r["reel_id"]: float(r["s"] or 0) for r in conn.execute(
            "SELECT reel_id, SUM(amount) s FROM revenue WHERE reel_id IS NOT NULL GROUP BY reel_id")}


def _score(ins: dict, money_inr: float) -> float:
    yt = ins.get("youtube") if isinstance(ins.get("youtube"), dict) else {}
    saves, shares = int(ins.get("saved") or 0), int(ins.get("shares") or 0)
    comments = int(ins.get("comments") or 0) + int(yt.get("comments") or 0)
    return 3 * saves + 3 * shares + comments + money_inr / 10


def candidates(limit: int = 10) -> list[dict]:
    """Posted reels with a guide, not yet inside a starter kit, best first."""
    money = _reel_money()
    cutoff = (_now() - timedelta(days=float(_opts()["min_reel_age_days"]))).isoformat()
    with db.connect() as conn:
        ensure_tables(conn)
        used = set()
        for r in conn.execute("SELECT source_reel_ids FROM products WHERE tier='starter' AND status!='retired'"):
            used.update(_loads(r["source_reel_ids"], []))
        rows = conn.execute(
            "SELECT id, keyword, script_json, insights_json, guide_path, posted_at FROM reels "
            "WHERE status='posted' AND guide_path IS NOT NULL AND (parent_id IS NULL OR parent_id=id)").fetchall()
    out = []
    for r in rows:
        if r["id"] in used or (r["posted_at"] and r["posted_at"] > cutoff):
            continue
        script = _loads(r["script_json"])
        out.append({"reel_id": r["id"], "keyword": r["keyword"] or "", "title": script.get("title") or "",
                    "hook": script.get("hook") or "", "score": round(_score(_loads(r["insights_json"]), money.get(r["id"], 0)), 1)})
    out.sort(key=lambda c: (-c["score"], c["reel_id"]))
    return out[:limit]


def _clamp_price(tier: str, usd) -> float:
    lo, hi = TIERS[tier]
    try:
        v = float(usd)
    except (TypeError, ValueError):
        v = float(_opts()["starter_usd"]) if tier == "starter" else lo
    return float(min(hi, max(lo, round(v))))


def _insert(conn, title: str, tier: str, usd: float, reel_ids: list[int], outline: dict) -> int:
    base, n = _slugify(title), 1
    slug = base
    while conn.execute("SELECT 1 FROM products WHERE slug=?", (slug,)).fetchone():
        n += 1
        slug = f"{base}-{n}"
    cur = conn.execute(
        "INSERT INTO products (slug, title, tier, price_usd, price_inr, source_reel_ids, status, store_urls_json, "
        "sales, created_at, outline_json) VALUES (?,?,?,?,?,?,'idea','{}',0,?,?)",
        (slug, title, tier, usd, inr_price(usd), json.dumps(reel_ids), db.now(), json.dumps(outline)))
    return cur.lastrowid


def _pick_starter() -> int | None:
    cands = candidates()
    if len(cands) < 2:
        return None
    listing = "\n".join(f"- id {c['reel_id']} (score {c['score']}): {c['title']} | keyword {c['keyword']} | hook: {c['hook']}"
                        for c in cands)
    prompt = (
        "You package free Instagram guides about AI agents/workflows into a paid digital product for the account "
        "@letagentswork. From these guides (best performers first), choose 2-4 that belong together and make one "
        "'<Topic> Agent Starter Kit' priced $9-19.\n" + listing +
        '\nReturn JSON: {"reel_ids": [ids], "topic": "...", "title": "<Topic> Agent Starter Kit", '
        '"positioning": "one sentence: who it is for and the result", "contents": ["module or file 1", "..."], '
        '"price_usd": 12}')
    ids = {c["reel_id"] for c in cands}
    try:
        plan = llm.ask_json(prompt, tier="smart", max_tokens=1200) or {}
    except Exception as e:  # noqa: BLE001 - fall back to the top guides
        log.warning("ultima pick LLM failed: %s", e)
        plan = {}
    chosen = [int(i) for i in plan.get("reel_ids") or [] if str(i).isdigit() and int(i) in ids][:4]
    if len(chosen) < 2:
        chosen = [c["reel_id"] for c in cands[:3]]
        top = next(c for c in cands if c["reel_id"] == chosen[0])
        plan = {"topic": top["keyword"].title() or "AI", "positioning": "", "contents": []}
    title = (plan.get("title") or f"{plan.get('topic') or 'AI'} Agent Starter Kit").strip()[:90]
    with db.connect() as conn:
        ensure_tables(conn)
        return _insert(conn, title, "starter", _clamp_price("starter", plan.get("price_usd")), chosen, plan)


def _pick_bigger() -> int | None:
    """A pack (3+ starters, none packed yet) or a bundle (everything, once there are 2+ packs)."""
    with db.connect() as conn:
        ensure_tables(conn)
        live = [dict(r) for r in conn.execute(
            "SELECT * FROM products WHERE status IN ('approved','listed') ORDER BY sales DESC, id")]
        recent = conn.execute("SELECT 1 FROM products WHERE tier IN ('pack','bundle') AND created_at>?",
                              ((_now() - timedelta(days=28)).isoformat(),)).fetchone()
        if recent:
            return None
        starters = [p for p in live if p["tier"] == "starter"]
        packs = [p for p in live if p["tier"] == "pack"]
        packed = set()
        for p in packs:
            packed.update(_loads(p["outline_json"]).get("product_ids") or [])
        fresh = [p for p in starters if p["id"] not in packed]
        if len(packs) >= 2 and not conn.execute("SELECT 1 FROM products WHERE tier='bundle' AND status!='retired'").fetchone():
            parts, tier = starters + packs, "bundle"
            title = "The Let Agents Work Complete Agent Bundle"
        elif len(fresh) >= 3:
            parts, tier = fresh[:5], "pack"
            title = f"Agent Builder Pack: {', '.join(re.sub(r' Agent Starter Kit$', '', p['title']) for p in parts[:3])}"[:90]
        else:
            return None
        reels: list[int] = []
        for p in parts:
            reels += [r for r in _loads(p["source_reel_ids"], []) if r not in reels]
        usd = _clamp_price(tier, sum(p["price_usd"] or 0 for p in parts) * 0.6)
        outline = {"topic": tier, "positioning": f"Every kit in one download: {len(parts)} kits, {len(reels)} builds.",
                   "contents": [p["title"] for p in parts], "product_ids": [p["id"] for p in parts]}
        return _insert(conn, title, tier, usd, reels, outline)


def pick_next_product(force: bool = False) -> int | None:
    """Weekly: create the next product idea (pack/bundle when due, else a starter kit). Returns its id or None."""
    with db.connect() as conn:
        ensure_tables(conn)
        if not force and not _due(conn, "ultima.last_pick", float(_opts()["pick_every_days"])):
            return None
        db.kv_set(conn, "ultima.last_pick", db.now())
    return _pick_bigger() or _pick_starter()


# ----------------------------------------------------------------------------- building

def _demote(md: str) -> str:
    """Guide headings one level down so each guide becomes a chapter (# -> ##)."""
    out, fence = [], False
    for line in md.splitlines():
        if re.match(r"^\s*(```|~~~)", line):
            fence = not fence
        out.append("#" + line if not fence and re.match(r"^#{1,5}\s", line) else line)
    return "\n".join(out)


def _prompts(md: str) -> list[str]:
    """Copy-paste material from a guide: fenced code blocks and > quoted prompts."""
    blocks = [b.strip() for b in re.findall(r"```[^\n]*\n(.*?)```", md, flags=re.S) if b.strip()]
    quotes = [m.strip() for m in re.findall(r"(?m)^\s*>\s?(.+)$", md) if len(m.strip()) > 30]
    return blocks + quotes


def _guides(reel_ids: list[int]) -> list[dict]:
    from ..publish import guides

    out = []
    with db.connect() as conn:
        guides.ensure_tables(conn)
        for rid in reel_ids:
            try:
                out.append(guides._load(conn, rid))
            except Exception as e:  # noqa: BLE001 - a missing guide file just drops that chapter
                log.warning("ultima: guide for reel %s unavailable: %s", rid, e)
    return out


def _copy(p: dict, outline: dict, chapters: list[str]) -> dict:
    prompt = (f"Write sales copy for a ${p['price_usd']:g} digital product '{p['title']}' by @letagentswork "
              f"(AI agents & workflows). Positioning: {outline.get('positioning', '')}. Chapters: {chapters}. "
              f"Contents: {outline.get('contents', [])}. Plain, concrete, no hype words, no fake numbers.\n"
              'Return JSON: {"summary": "one line, max 140 chars", "description": "2 short paragraphs", '
              '"bullets": ["benefit", "... 4-6"], "faq": [{"q": "...", "a": "..."}]}')
    try:
        c = llm.ask_json(prompt, tier="smart", max_tokens=1500) or {}
    except Exception as e:  # noqa: BLE001
        log.warning("ultima copy LLM failed: %s", e)
        c = {}
    c.setdefault("summary", outline.get("positioning") or f"{len(chapters)} step-by-step AI agent builds in one kit.")
    c.setdefault("description", f"{c['summary']}\n\nEvery build from the reels, expanded into a printable guide plus "
                                "the exact prompts and templates, ready to copy.")
    c.setdefault("bullets", [f"Step-by-step: {t}" for t in chapters] + ["Copy-paste prompts and templates"])
    c.setdefault("faq", [{"q": "What do I get?", "a": "A PDF guide and a prompts/templates file, as one download."},
                         {"q": "Do I need to code?", "a": "No. Each build uses free tools and copy-paste steps."},
                         {"q": "Refunds?", "a": "Yes: if it doesn't help, reply to your receipt within 14 days."}])
    return c


def copy_markdown(p: dict, c: dict) -> str:
    bullets = "\n".join(f"- {b}" for b in c["bullets"])
    faq = "\n\n".join(f"**{f['q']}**\n{f['a']}" for f in c["faq"])
    return (f"# {p['title']}\n\n{c['description']}\n\n## What's inside\n{bullets}\n\n## FAQ\n{faq}\n\n"
            f"Price: ${p['price_usd']:g} / ₹{p['price_inr']}\n")


def _md_html(md: str) -> str:
    from ..publish import guides

    _, nodes = guides.md_to_nodes(md, "h2", "h3")
    return guides.nodes_to_html(nodes)


def _font(name: str, size: int, weight: str | None = None):
    from PIL import ImageFont

    try:
        f = ImageFont.truetype(str(FONTS / name), size)
    except OSError:
        return ImageFont.load_default()
    if weight:
        try:
            f.set_variation_by_name(weight)
        except Exception:  # noqa: BLE001 - static font or name missing
            pass
    return f


def _wrap(draw, text: str, font, width: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        trial = f"{cur} {w}".strip()
        if draw.textlength(trial, font=font) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def make_cover(p: dict, size: tuple[int, int], out: Path) -> Path:
    """Brand cover: cream paper, ink card with a mint hard shadow, pink price sticker."""
    from PIL import Image, ImageDraw

    w, h = size
    img = Image.new("RGB", size, PAPER)
    d = ImageDraw.Draw(img)
    pad = int(w * 0.07)
    d.rectangle([pad + 14, pad + 14, w - pad + 14, h - pad + 14], fill=MINT)
    d.rectangle([pad, pad, w - pad, h - pad], fill=INK)
    label = {"starter": "STARTER KIT", "pack": "AGENT PACK", "bundle": "COMPLETE BUNDLE"}.get(p["tier"], "KIT")
    d.text((pad * 1.6, pad * 1.5), f"LET AGENTS WORK · {label}", font=_font("JetBrainsMono.ttf", max(18, w // 48)), fill=MINT)
    size_px = w // 12 if w > h else w // 10
    font = _font("SpaceGrotesk.ttf", size_px, "Bold")
    lines = _wrap(d, p["title"], font, int(w - pad * 3.2))
    while len(lines) > 4 and size_px > 24:
        size_px -= 4
        font = _font("SpaceGrotesk.ttf", size_px, "Bold")
        lines = _wrap(d, p["title"], font, int(w - pad * 3.2))
    y = pad * 1.5 + w // 20
    for line in lines[:5]:
        d.text((pad * 1.6, y), line, font=font, fill="#EDEDED")
        y += int(size_px * 1.15)
    tag = f"${p['price_usd']:g}  ·  ₹{p['price_inr']}"
    tf = _font("SpaceGrotesk.ttf", max(22, w // 34), "Bold")
    tw = d.textlength(tag, font=tf)
    bx, by = w - pad * 1.6 - tw - 40, h - pad * 1.5 - tf.size - 30
    d.rounded_rectangle([bx, by, bx + tw + 40, by + tf.size + 30], radius=18, fill=PINK)
    d.text((bx + 20, by + 12), tag, font=tf, fill=INK)
    d.text((pad * 1.6, h - pad * 1.5 - 30), "@letagentswork", font=_font("InstrumentSerif-Italic.ttf", max(22, w // 36)),
           fill="#EDEDED")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "PNG")
    return out


def _pdf(p: dict, md: str, out: Path) -> Path | None:
    """Premium PDF through guide_pdf's branded template + headless Chrome. None if Chrome is unavailable."""
    from ..publish import guide_pdf

    g = {"reel_id": p["id"], "keyword": p["tier"].upper(), "reel_title": "", "md": md, "slug": p["slug"],
         "guide_path": "", "pdf_url": None}
    page = guide_pdf.pdf_html(g, None).replace("Free guide · printable",
                                                f"{p['tier'].title()} kit · ${p['price_usd']:g}")
    tmp = out.with_name(f".{out.stem}.html")
    tmp.write_text(page, encoding="utf-8")
    try:
        guide_pdf._print(tmp, out)
    except guide_pdf.PdfError as e:
        log.warning("ultima: PDF not printed (%s); shipping the Markdown edition", e)
        return None
    finally:
        tmp.unlink(missing_ok=True)
    return out


def build_product(pid: int) -> dict:
    """Make the deliverable under data/products/<slug>/: PDF, prompts.md, kit.zip, covers, copy.md. status -> built."""
    p = get_product(pid)
    if not p:
        raise KeyError(f"product {pid} not found")
    outline = _loads(p["outline_json"])
    folder = PRODUCTS_DIR / p["slug"]
    folder.mkdir(parents=True, exist_ok=True)
    gs = _guides(_loads(p["source_reel_ids"], []))
    if not gs:
        raise RuntimeError(f"product {pid}: none of its guides could be loaded")
    chapters = []
    for g in gs:
        m = re.search(r"(?m)^#\s+(.+)$", g["md"])
        chapters.append((m.group(1) if m else g["reel_title"] or g["keyword"]).strip())
    intro = outline.get("positioning") or ""
    toc = "\n".join(f"{i}. {t}" for i, t in enumerate(chapters, 1))
    md = (f"# {p['title']}\n\n{intro}\n\n## What's inside\n{toc}\n\n"
          + "\n\n".join(_demote(g["md"]) for g in gs) + "\n")
    (folder / "guide.md").write_text(md, encoding="utf-8")
    prompts = [f"## {t}\n\n" + "\n\n".join(f"```\n{b}\n```" for b in _prompts(g["md"])) for t, g in zip(chapters, gs)]
    (folder / "prompts.md").write_text(f"# {p['title']}: prompts & templates\n\nCopy, paste, adapt.\n\n"
                                       + "\n\n".join(prompts) + "\n", encoding="utf-8")
    pdf = _pdf(p, md, folder / f"{p['slug']}.pdf")
    zip_path = folder / f"{p['slug']}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(pdf if pdf else folder / "guide.md", (pdf or folder / "guide.md").name)
        z.write(folder / "prompts.md", "prompts-and-templates.md")
        z.writestr("README.txt", f"{p['title']}\nby Let Agents Work (@letagentswork)\n\nStart with the guide, "
                                 "then copy the prompts. Personal use; please don't resell.\n")
    cover = make_cover(p, (1280, 720), folder / "cover-1280x720.png")
    make_cover(p, (1080, 1080), folder / "cover-1080x1080.png")
    c = _copy(p, outline, chapters)
    outline["copy"] = c
    outline["chapters"] = chapters
    (folder / "copy.md").write_text(copy_markdown(p, c), encoding="utf-8")
    _update(pid, file_path=str(zip_path), cover_path=str(cover), description_md=copy_markdown(p, c),
            outline_json=json.dumps(outline), status="built")
    return {"folder": str(folder), "zip": str(zip_path), "pdf": str(pdf) if pdf else None, "cover": str(cover)}


# ----------------------------------------------------------------------------- approval + launch

def queue_launch(pid: int) -> int:
    p = get_product(pid)
    outline = _loads(p["outline_json"])
    contents = "\n".join(f"- {t}" for t in outline.get("chapters") or outline.get("contents") or [])
    detail = f"{p['description_md']}\n\nContents:\n{contents}\n\nFiles: {p['file_path']}"
    aid = ledger.queue_approval("ultima", "ultima.launch",
                                f"Launch '{p['title']}' at ${p['price_usd']:g} / ₹{p['price_inr']}", detail, {"pid": pid})
    _update(pid, status="awaiting_approval")
    return aid


def _store_payload(p: dict) -> dict:
    folder = Path(p["file_path"]).parent if p.get("file_path") else PRODUCTS_DIR / p["slug"]
    c = _loads(p["outline_json"]).get("copy") or {}
    pdfs = list(folder.glob("*.pdf"))
    return {**p, "zip_path": p["file_path"], "pdf_path": str(pdfs[0]) if pdfs else None,
            "cover_square_path": str(folder / "cover-1080x1080.png"), "copy_path": str(folder / "copy.md"),
            "summary": c.get("summary", ""), "description_html": _md_html(p["description_md"] or ""),
            "cover_url": _cover_url(p)}


def _cover_url(p: dict) -> str | None:
    try:
        from ..publish import guides

        return f"{guides._site_root()}shop/{p['slug']}/cover.png" if guides.provider() == "pages" else None
    except Exception:  # noqa: BLE001
        return None


def _add_task(pid: int, store: str, task: str) -> None:
    with db.connect() as conn:
        ensure_tables(conn)
        conn.execute("INSERT OR IGNORE INTO listing_tasks (product_id, store, task, created_at) VALUES (?,?,?,?)",
                     (pid, store, task, db.now()))


@ledger.register_action("ultima.launch")
def launch(payload: dict) -> dict:
    """Approved: list the product on every configured store, file browser tasks for the rest, update /shop/."""
    pid = int(payload["pid"])
    p = get_product(pid)
    if not p:
        raise KeyError(f"product {pid} not found")
    _upload_cover(p)
    sp = _store_payload(p)
    urls = _loads(p["store_urls_json"])
    errors = []
    for name, s in _stores().items():
        if urls.get(name):
            continue
        url = None
        if s.AUTO_CREATE and s.configured():
            try:
                url = s.create_product(sp)
            except Exception as e:  # noqa: BLE001 - one store failing must not block the others
                errors.append(f"{name}: {e}")
        if url:
            urls[name] = url
        else:
            _add_task(pid, name, ("manual upload needed: " + s.manual_steps(sp)))
    status = "listed" if urls else "approved"
    _update(pid, store_urls_json=json.dumps(urls), status=status,
            **({"listed_at": db.now()} if urls and not p.get("listed_at") else {}))
    try:
        publish_shop()
    except Exception as e:  # noqa: BLE001
        errors.append(f"shop page: {e}")
    if errors:
        log.warning("ultima launch %s: %s", pid, "; ".join(errors))
    return {"urls": urls, "errors": errors}


def listing_tasks(open_only: bool = True) -> list[dict]:
    """Browser tasks for the lead: [{id, product_id, title, store, task, files...}]."""
    with db.connect() as conn:
        ensure_tables(conn)
        rows = conn.execute(
            "SELECT t.*, p.title, p.file_path, p.cover_path FROM listing_tasks t JOIN products p ON p.id=t.product_id"
            + (" WHERE t.status='open'" if open_only else "") + " ORDER BY t.id").fetchall()
    return [dict(r) for r in rows]


def complete_listing(task_id: int, url: str) -> None:
    """The lead listed it by hand: save the store URL, mark the product listed, refresh /shop/."""
    with db.connect() as conn:
        ensure_tables(conn)
        t = conn.execute("SELECT * FROM listing_tasks WHERE id=?", (task_id,)).fetchone()
        if not t:
            raise KeyError(f"listing task {task_id} not found")
        conn.execute("UPDATE listing_tasks SET status='done', url=?, done_at=? WHERE id=?", (url, db.now(), task_id))
        p = conn.execute("SELECT store_urls_json, listed_at FROM products WHERE id=?", (t["product_id"],)).fetchone()
        urls = {**_loads(p["store_urls_json"]), t["store"]: url}
        conn.execute("UPDATE products SET store_urls_json=?, status='listed', listed_at=COALESCE(listed_at, ?) WHERE id=?",
                     (json.dumps(urls), db.now(), t["product_id"]))
    try:
        publish_shop()
    except Exception as e:  # noqa: BLE001
        log.warning("ultima shop page: %s", e)


# ----------------------------------------------------------------------------- guides site: /shop/ + CTAs

def _gh_put_bytes(path: str, data: bytes, message: str) -> bool:
    """Binary twin of guides._gh_put (covers) using the same repo/token."""
    from ..publish import guides

    url = f"{guides.GITHUB_API}/repos/{guides._repo()}/contents/{path}"
    branch = guides._cfg().get("pages_branch") or "main"
    r = guides._request("GET", url, headers=guides._gh_headers(), params={"ref": branch})
    body = {"message": message, "branch": branch, "content": base64.b64encode(data).decode("ascii")}
    if r.status_code == 200:
        cur = r.json()
        if cur.get("content") and base64.b64decode(cur["content"]) == data:
            return False
        body["sha"] = cur.get("sha")
    r = guides._request("PUT", url, headers=guides._gh_headers(), json=body)
    if r.status_code not in (200, 201):
        raise RuntimeError(f"GitHub PUT {path}: HTTP {r.status_code}")
    return True


def _upload_cover(p: dict) -> None:
    try:
        from ..publish import guides

        if guides.provider() == "pages" and p.get("cover_path") and Path(p["cover_path"]).is_file():
            _gh_put_bytes(f"shop/{p['slug']}/cover.png", Path(p["cover_path"]).read_bytes(), f"shop: cover {p['slug']}")
    except Exception as e:  # noqa: BLE001 - the listing works without a hosted cover
        log.warning("ultima cover upload: %s", e)


def _utm(url: str, reel_id: int | None, medium: str = "shop") -> str:
    q = f"utm_source=letagentswork&utm_medium={medium}" + (f"&utm_campaign=reel-{reel_id}" if reel_id else "")
    return url + ("&" if "?" in url else "?") + q


def _buy_url(p: dict) -> str | None:
    urls = _loads(p["store_urls_json"])
    for name in ("gumroad", "payhip", "razorpay", *urls):
        if urls.get(name):
            return urls[name]
    return None


def shop_html() -> tuple[str, str]:
    """(url, html) for the /shop/ page listing every listed product with buy buttons."""
    from ..publish import guides

    with db.connect() as conn:
        ensure_tables(conn)
        prods = [dict(r) for r in conn.execute("SELECT * FROM products WHERE status='listed' ORDER BY id DESC")]
    labels = {"gumroad": "Buy (card, PayPal, UPI)", "payhip": "Buy on Payhip", "razorpay": "Pay in ₹ (UPI)"}
    cards = []
    for p in prods:
        c = _loads(p["outline_json"]).get("copy") or {}
        btns = " ".join(
            f'<a class="cta" href="{html.escape(_utm(u, None))}">{html.escape(labels.get(s, s.title()))}</a>'
            for s, u in _loads(p["store_urls_json"]).items())
        cover = _cover_url(p)
        img = f'<img src="{html.escape(cover)}" alt="" style="width:100%;border:3px solid #0A0A0A;border-radius:14px">' if cover else ""
        bullets = "".join(f"<li>{html.escape(b)}</li>" for b in (c.get("bullets") or [])[:5])
        cards.append(f'<section id="{html.escape(p["slug"])}">{img}<h2>{html.escape(p["title"])}</h2>'
                     f'<p><b>${p["price_usd"]:g}</b> · ₹{p["price_inr"]}</p><p>{html.escape(c.get("summary", ""))}</p>'
                     f'<ul>{bullets}</ul><p>{btns}</p></section>')
    body = ('<p class="kicker">Shop</p><h1 class="hero">Agent kits from <em>Let Agents Work</em></h1>'
            '<p class="lede">The free guides, expanded: printable step-by-step builds plus the exact prompts and templates.</p>'
            + ("\n".join(cards) or "<p>First kit drops soon.</p>"))
    url = f"{guides._site_root()}shop/"
    return url, guides._render("Shop: AI agent kits", "Paid starter kits and packs from @letagentswork.", url, body)


def publish_shop() -> str | None:
    """Write shop/index.html to the guides site (Pages provider only). Returns its URL."""
    from ..publish import guides

    if guides.provider() != "pages":
        return None
    url, page = shop_html()
    guides._gh_put("shop/index.html", page, "shop: update products")
    return url


def cta_for_reel(reel_id: int) -> dict | None:
    """'Want the full kit? → <url>' for a reel's guide page / DM, or None when no listed product holds it."""
    with db.connect() as conn:
        ensure_tables(conn)
        rows = [dict(r) for r in conn.execute("SELECT * FROM products WHERE status='listed' ORDER BY "
                                              "CASE tier WHEN 'starter' THEN 0 WHEN 'pack' THEN 1 ELSE 2 END, id")]
    for p in rows:
        if reel_id in _loads(p["source_reel_ids"], []):
            url = _buy_url(p)
            if not url:
                continue
            url = _utm(url, reel_id, "guide")
            return {"product_id": p["id"], "title": p["title"], "price_usd": p["price_usd"], "price_inr": p["price_inr"],
                    "url": url, "text": f"Want the full kit? → {p['title']} (${p['price_usd']:g} / ₹{p['price_inr']}): {url}"}
    return None


# ----------------------------------------------------------------------------- sales

def _match(products: list[dict], store: str, sale: dict) -> dict | None:
    ref = (sale.get("product_ref") or "").lower()
    name = (sale.get("product_name") or "").lower()
    for p in products:
        url = (_loads(p["store_urls_json"]).get(store) or "").lower()
        if ref and (ref == p["slug"] or ref == p["title"].lower() or (url and ref in url)):
            return p
        if name and name == p["title"].lower():
            return p
    return None


def sync_sales() -> list[str]:
    """Pull new sales/refunds from every configured store into the ledger. Cheap: one call per store per tick."""
    lines = []
    with db.connect() as conn:
        ensure_tables(conn)
        products = [dict(r) for r in conn.execute("SELECT * FROM products")]
    for name, s in _stores().items():
        if not s.configured():
            continue
        key = f"ultima.sales_since.{name}"
        with db.connect() as conn:
            since = db.kv_get(conn, key, None) or (_now() - timedelta(days=30)).isoformat()
        try:
            sales = s.list_sales(since)
        except Exception as e:  # noqa: BLE001
            lines.append(f"Ultima: {name} sales sync failed ({str(e)[:80]})")
            continue
        new, newest = 0, _parse(since)
        for sale in sales:
            p = _match(products, name, sale)
            reel = sale.get("reel_id")
            if reel is None and p:
                ids = _loads(p["source_reel_ids"], [])
                reel = ids[0] if len(ids) == 1 else None
            ok = ledger.record_revenue("ultima", name, sale["kind"], sale["amount"], sale.get("currency") or "USD",
                                       ref=sale["id"], reel_id=reel, at=sale.get("at"),
                                       note=(p["slug"] if p else sale.get("product_name")))
            if ok:
                new += sale["kind"] == "sale"
                if p:
                    _update_sales(p["id"], 1 if sale["kind"] == "sale" else -1)
            at = _parse(sale.get("at"))
            if at and (newest is None or at > newest):
                newest = at
        with db.connect() as conn:  # keep a 1-day overlap: (source, ref) dedupe makes re-reads free
            db.kv_set(conn, key, ((newest or _now()) - timedelta(days=1)).isoformat())
        if new:
            lines.append(f"Ultima: {new} new {name} sale{'s' if new != 1 else ''}")
    return lines


def record_manual_sale(store: str, order_id: str, amount: float, currency: str = "USD", pid: int | None = None,
                       reel_id: int | None = None, refund: bool = False) -> bool:
    """For stores without a sales API (Payhip): the lead enters a sale from the store email/dashboard."""
    ok = ledger.record_revenue("ultima", store, "refund" if refund else "sale", -abs(amount) if refund else amount,
                               currency, ref=order_id, reel_id=reel_id)
    if ok and pid:
        _update_sales(pid, -1 if refund else 1)
    return ok


def _update_sales(pid: int, delta: int) -> None:
    with db.connect() as conn:
        conn.execute("UPDATE products SET sales=MAX(0, sales + ?) WHERE id=?", (delta, pid))


# ----------------------------------------------------------------------------- retire

def retire_flops(force: bool = False) -> list[int]:
    """Monthly: listed products with 0 sales after `flop_days` -> approval to retire (or refresh)."""
    with db.connect() as conn:
        ensure_tables(conn)
        if not force and not _due(conn, "ultima.last_retire", float(_opts()["retire_every_days"])):
            return []
        db.kv_set(conn, "ultima.last_retire", db.now())
        cutoff = (_now() - timedelta(days=float(_opts()["flop_days"]))).isoformat()
        flops = [dict(r) for r in conn.execute(
            "SELECT * FROM products WHERE status='listed' AND COALESCE(sales,0)=0 AND COALESCE(listed_at, created_at)<?",
            (cutoff,))]
        queued = {(_loads(r["payload"]).get("pid")) for r in conn.execute(
            "SELECT payload FROM approvals WHERE action='ultima.retire' AND status='pending'")}
    out = []
    for p in flops:
        if p["id"] in queued:
            continue
        ledger.queue_approval("ultima", "ultima.retire", f"Retire '{p['title']}' (0 sales in {_opts()['flop_days']} days)?",
                              "Approve to unpublish it everywhere and drop it from /shop/. Reject to keep it; "
                              "consider a new cover/title or a lower price instead.", {"pid": p["id"]})
        out.append(p["id"])
    return out


@ledger.register_action("ultima.retire")
def retire(payload: dict) -> None:
    p = get_product(int(payload["pid"]))
    if not p:
        return
    for name, url in _loads(p["store_urls_json"]).items():
        s = storemod.ALL.get(name)
        if s and hasattr(s, "retire"):
            try:
                s.retire(url, p)
            except Exception as e:  # noqa: BLE001
                log.warning("ultima retire on %s: %s", name, e)
        elif s:
            _add_task(p["id"], f"{name}:retire", f"Unpublish '{p['title']}' on {name}: {url}")
    _update(p["id"], status="retired")
    try:
        publish_shop()
    except Exception as e:  # noqa: BLE001
        log.warning("ultima shop page: %s", e)


# ----------------------------------------------------------------------------- launch content

def launch_content(pid: int) -> list[str]:
    """Briefs for a launch reel, carousel and story sequence the lead plugs into the content calendar."""
    p = get_product(pid)
    o = _loads(p["outline_json"])
    chapters = o.get("chapters") or o.get("contents") or []
    url = _buy_url(p) or "link in bio"
    c = o.get("copy") or {}
    n = len(chapters)
    return [
        f"REEL: '{p['title']}' launch. Hook: 'I turned my {n} most-saved agent builds into one kit.' Show the PDF "
        f"pages + prompts file scrolling, 3 quick wins ({'; '.join(chapters[:3])}), end on price ${p['price_usd']:g} / "
        f"₹{p['price_inr']}. CTA: comment KIT for the link. Link: {url}",
        f"CAROUSEL: 'What's inside {p['title']}' — slide 1 cover, one slide per chapter ({'; '.join(chapters[:6])}), "
        f"a slide of 2 sample prompts, last slide price + 'link in bio'. Caption: {c.get('summary', '')}",
        f"STORY: 4 frames — poll 'Building agents yourself? yes/not yet', sneak peek of a PDF page, "
        f"link sticker to {url}, countdown/reminder for 48h launch price.",
    ]


# ----------------------------------------------------------------------------- contract

def _missing() -> list[str]:
    miss = []
    for s in _stores().values():
        miss += s.needs()
    return miss


def _week_sales() -> tuple[int, dict]:
    since = (_now() - timedelta(days=7)).isoformat()
    with db.connect() as conn:
        ensure_tables(conn)
        rows = conn.execute("SELECT kind, amount, currency FROM revenue WHERE agent='ultima' AND at>=?", (since,)).fetchall()
    n = sum(1 for r in rows if r["kind"] == "sale")
    money: dict = {}
    for r in rows:
        money[r["currency"]] = money.get(r["currency"], 0) + r["amount"]
    return n, money


def _money_text(money: dict) -> str:
    sym = {"USD": "$", "INR": "₹"}
    return " + ".join(f"{sym.get(c, c + ' ')}{v:,.0f}" for c, v in sorted(money.items()) if v) or "$0"


def tick() -> list[str]:
    """Every 2 h: sync sales (cheap). Weekly: pick + build + queue a product. Monthly: retire flops."""
    lines = []
    with db.connect() as conn:
        ensure_tables(conn)
    try:
        lines += sync_sales()
    except Exception as e:  # noqa: BLE001
        lines.append(f"Ultima: sales sync error ({str(e)[:80]})")
    try:
        pid = pick_next_product()
        if pid:
            build_product(pid)
            queue_launch(pid)
            lines.append(f"Ultima: '{get_product(pid)['title']}' built, waiting for your approval")
    except Exception as e:  # noqa: BLE001
        log.exception("ultima weekly build failed")
        lines.append(f"Ultima: product build failed ({str(e)[:80]})")
    try:
        n = len(retire_flops())
        if n:
            lines.append(f"Ultima: {n} product{'s' if n != 1 else ''} with no sales queued for retire/refresh")
    except Exception as e:  # noqa: BLE001
        lines.append(f"Ultima: retire check failed ({str(e)[:80]})")
    if not any(s.configured() for s in _stores().values()):
        lines.append(f"Ultima: waiting for store keys ({', '.join(_missing()) or 'store settings'}) — see checklist")
    return lines


def morning() -> str:
    with db.connect() as conn:
        ensure_tables(conn)
        ready = conn.execute("SELECT COUNT(*) c FROM products WHERE status='awaiting_approval'").fetchone()["c"]
        live = conn.execute("SELECT COUNT(*) c FROM products WHERE status='listed'").fetchone()["c"]
        tasks = conn.execute("SELECT COUNT(*) c FROM listing_tasks WHERE status='open'").fetchone()["c"]
    n, money = _week_sales()
    parts = []
    if ready:
        parts.append(f"{ready} kit{'s' if ready != 1 else ''} ready to launch")
    parts.append(f"{n} sale{'s' if n != 1 else ''} ({_money_text(money)}) this week" if live or n else "no products live yet")
    if tasks:
        parts.append(f"{tasks} manual listing{'s' if tasks != 1 else ''} to do")
    if not any(s.configured() for s in _stores().values()):
        parts.append(f"waiting for store keys ({', '.join(_missing())})")
    return "Ultima: " + " · ".join(parts)


def sheet_tab() -> tuple[str, list[str], list[list]]:
    header = ["ID", "Title", "Tier", "USD", "INR", "Status", "Sales", "Stores", "Reels", "Created", "Open tasks"]
    with db.connect() as conn:
        ensure_tables(conn)
        prods = [dict(r) for r in conn.execute("SELECT * FROM products ORDER BY id DESC")]
        tasks: dict[int, int] = {}
        for r in conn.execute("SELECT product_id, COUNT(*) c FROM listing_tasks WHERE status='open' GROUP BY product_id"):
            tasks[r["product_id"]] = r["c"]
    rows = [[p["id"], p["title"], p["tier"], p["price_usd"], p["price_inr"], p["status"], p["sales"] or 0,
             " ".join(f"{k}: {v}" for k, v in _loads(p["store_urls_json"]).items()),
             ", ".join(map(str, _loads(p["source_reel_ids"], []))), (p["created_at"] or "")[:10], tasks.get(p["id"], 0)]
            for p in prods]
    return "Products", header, rows


def health() -> list[dict]:
    out = []
    for name, s in _stores().items():
        miss = s.needs()
        if miss:
            out.append({"check": f"ultima.{name}", "status": "amber", "detail": f"missing {', '.join(miss)}",
                        "fix": f"Owner checklist in docs/integration/ultima.md ({name})"})
        elif not s.configured():
            out.append({"check": f"ultima.{name}", "status": "amber", "detail": "store not set up",
                        "fix": f"Create the {name} store and add its settings (docs/integration/ultima.md)"})
        else:
            out.append({"check": f"ultima.{name}", "status": "green", "detail": "configured", "fix": ""})
    stale = [t for t in listing_tasks() if (_parse(t["created_at"]) or _now()) < _now() - timedelta(days=3)]
    out.append({"check": "ultima.listing_tasks", "status": "amber" if stale else "green",
                "detail": f"{len(stale)} manual listing(s) open > 3 days" if stale else "none overdue",
                "fix": "Lead: do ultima.listing_tasks() in the browser, then ultima.complete_listing(id, url)" if stale else ""})
    chrome_ok = True
    try:
        from ..publish import guide_pdf

        guide_pdf.find_chrome()
    except Exception:  # noqa: BLE001
        chrome_ok = False
    out.append({"check": "ultima.pdf", "status": "green" if chrome_ok else "amber",
                "detail": "headless Chrome found" if chrome_ok else "no Chrome: kits ship the Markdown edition",
                "fix": "" if chrome_ok else "Run `npx remotion browser ensure` in remotion/ in the workflow"})
    return out


# ----------------------------------------------------------------------------- team bus

def _match_topic(topic: str) -> list[int]:
    words = [w for w in re.findall(r"[a-z0-9]+", (topic or "").lower()) if len(w) > 2]
    return [c["reel_id"] for c in candidates(limit=50)
            if words and any(w in f"{c['keyword']} {c['title']}".lower() for w in words)][:4]


def _featured() -> dict | None:
    with db.connect() as conn:
        ensure_tables(conn)
        row = conn.execute("SELECT * FROM products WHERE status='listed' ORDER BY sales DESC, id DESC LIMIT 1").fetchone()
    if not row:
        return None
    p = dict(row)
    url = _buy_url(p)
    return {"product_id": p["id"], "title": p["title"], "price_usd": p["price_usd"], "price_inr": p["price_inr"],
            "url": url, "text": f"{p['title']} (${p['price_usd']:g} / ₹{p['price_inr']})" + (f": {url}" if url else "")}


def on_message(msg: dict) -> dict | None:
    """Team asks: 'build kit' {topic | reel_ids} -> queues a kit (built on the next tick, then owner approval);
    'featured product' / 'cta' {reel_id?} -> the product to promote now."""
    if msg.get("kind") not in ("request", "handoff"):
        return None
    subj, p = (msg.get("subject") or "").lower(), msg.get("payload") or {}
    if "build kit" in subj or subj.startswith("kit"):
        free = {c["reel_id"] for c in candidates(limit=50)}
        ids = [int(i) for i in p.get("reel_ids") or [] if str(i).isdigit() and int(i) in free][:4] or _match_topic(p.get("topic") or "")
        if not ids:
            return {"text": "No unpackaged guides for that yet; I'll include it in my weekly pick.", "queued": False}
        topic = str(p.get("topic") or "").strip().title() or "AI"
        with db.connect() as conn:
            ensure_tables(conn)
            pid = _insert(conn, f"{topic} Agent Starter Kit"[:90], "starter", float(_opts()["starter_usd"]), ids,
                          {"topic": topic, "positioning": "", "contents": [], "requested_by": msg.get("sender")})
            todo = json.loads(db.kv_get(conn, "ultima.requested", "[]") or "[]")
            db.kv_set(conn, "ultima.requested", json.dumps(todo + [{"pid": pid, "to": msg.get("sender"), "msg": msg.get("id")}]))
        return {"text": f"Kit #{pid} queued from reels {ids}; I build it on my next run and the owner approves the launch.",
                "product_id": pid, "queued": True}
    if "featured" in subj or subj in ("cta", "product"):
        hit = cta_for_reel(int(p["reel_id"])) if str(p.get("reel_id", "")).isdigit() else None
        hit = hit or _featured()
        return hit or {"text": "No product is listed yet."}
    return {"text": "Ultima can answer: 'build kit' {topic | reel_ids}, 'featured product' {reel_id?}."}


def _build_requested() -> list[str]:
    """Build one team-requested kit per tick, queue its launch approval, and tell the asker."""
    from .. import bus

    with db.connect() as conn:
        todo = json.loads(db.kv_get(conn, "ultima.requested", "[]") or "[]")
    if not todo:
        return []
    job, rest = todo[0], todo[1:]
    with db.connect() as conn:
        db.kv_set(conn, "ultima.requested", json.dumps(rest))
    try:
        build_product(job["pid"])
        queue_launch(job["pid"])
    except Exception as e:  # noqa: BLE001
        log.warning("requested kit %s failed: %s", job["pid"], e)
        return [f"Ultima: requested kit #{job['pid']} failed ({str(e)[:60]})"]
    title = (get_product(job["pid"]) or {}).get("title", "kit")
    if job.get("to"):
        bus.post("ultima", job["to"], "Re: build kit", f"'{title}' is built and waiting for the owner's approval.",
                 {"product_id": job["pid"]}, kind="reply", parent_id=job.get("msg"))
    return [f"Ultima: '{title}' (team request) built, waiting for your approval"]


_weekly_tick = tick


def tick() -> list[str]:  # noqa: F811 - the weekly tick plus team-requested kits
    return _weekly_tick() + _build_requested()


if __name__ == "__main__":  # python -m diablo.money.ultima [pick|build <id>|sync]
    import sys

    logging.basicConfig(level=logging.INFO)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "tick"
    if cmd == "pick":
        print(pick_next_product(force=True))
    elif cmd == "build":
        print(build_product(int(sys.argv[2])))
    elif cmd == "sync":
        print(sync_sales())
    else:
        print(tick())
