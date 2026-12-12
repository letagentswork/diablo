"""Carousels and Stories: repurpose a reel into a save-worthy IG carousel and a 3-4 frame story arc.

Plans come from the LLM (carousel-builder / story-sequencer skills), images from the Remotion
stills in remotion/src/stills (same brand style and light/dark theme as the reel). Everything is
stored in the `extras` table; the owner approves on Telegram (xapprove:<id> / xreject:<id>) and
post_due() publishes approved ones at their slot through publish/ig_images.py.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .. import llm
from ..config import ROOT, settings
from ..craft import HUMANIZER_RULES
from ..db import connect, kv_get, kv_set, now, to_json
from . import motion

log = logging.getLogger("diablo.carousel")
RENDERS = ROOT / "renders" / "extras"
ENTRY = "src/stills/entry.ts"
MINI_TYPES = {"checklist", "terminal", "compare", "stat", "flow", "none"}
MAX_WORDS = 25
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def ensure_tables(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS extras (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        reel_id INTEGER NOT NULL,
        kind TEXT NOT NULL,            -- carousel | story
        status TEXT DEFAULT 'planned', -- planned | rendered | awaiting_approval | approved | posted | rejected | failed
        plan_json TEXT,
        paths_json TEXT,
        ig_media_ids TEXT,             -- JSON list (one id for a carousel, one per story frame)
        due_at TEXT,                   -- UTC ISO time the approved extra should go out
        created_at TEXT,
        updated_at TEXT)""")


def opts() -> dict:
    """settings.yaml `extras:` block with defaults."""
    d = {"carousel_days": ["tue", "thu", "sat"], "carousel_time": "13:00", "stories": True, "story_delay_min": 30}
    return {**d, **(settings().get("extras") or {})}


# ---------------------------------------------------------------- reel context

def _reel(reel_id: int) -> dict:
    with connect() as db:
        r = db.execute("SELECT * FROM reels WHERE id=?", (reel_id,)).fetchone()
    if not r:
        raise ValueError(f"reel {reel_id} not found")
    r = dict(r)
    script = json.loads(r.get("script_json") or "{}")
    guide = ""
    if r.get("guide_path") and Path(r["guide_path"]).exists():
        guide = Path(r["guide_path"]).read_text(encoding="utf-8")[:6000]
    theme = (json.loads(r.get("production_json") or "{}") or {}).get("theme", "light")
    return {"id": reel_id, "keyword": (r.get("keyword") or "GUIDE").upper(), "script": script, "guide": guide,
            "theme": theme if theme in ("light", "dark") else "light", "posted_at": r.get("posted_at"), "status": r.get("status")}


def _context(reel: dict) -> str:
    s = reel["script"]
    lines = [f"Reel title: {s.get('title', '')}", f"Hook: {s.get('hook', '')}", "Narration:"]
    lines += [f"- {sc.get('narration', '')}" for sc in s.get("scenes", [])]
    if reel["guide"]:
        lines += ["", "Guide sent to people who comment the keyword (source of the practical steps):", reel["guide"]]
    return "\n".join(lines)


# ---------------------------------------------------------------- cleaning LLM output

def _clip(text, n: int) -> str:
    words = str(text or "").split()
    return " ".join(words[:n])


def _mini(v) -> dict:
    if not isinstance(v, dict) or v.get("type") not in MINI_TYPES:
        return {"type": "none"}
    t = v["type"]
    if t == "checklist":
        items = [_clip(i, 5)[:30] for i in (v.get("items") or [])][:4]
        return {"type": t, "title": str(v.get("title") or "")[:24], "items": items} if items else {"type": "none"}
    if t == "terminal":
        return {"type": t, "command": str(v.get("command") or "")[:34], "lines": [str(x)[:30] for x in (v.get("lines") or [])][:3],
                "result": str(v.get("result") or "")[:28]} if v.get("command") else {"type": "none"}
    if t == "compare":
        l, r = v.get("left") or {}, v.get("right") or {}
        if not (isinstance(l, dict) and isinstance(r, dict) and l.get("value") and r.get("value")):
            return {"type": "none"}
        side = lambda s: {"label": str(s.get("label") or "")[:14], "value": str(s.get("value"))[:10]}  # noqa: E731
        return {"type": t, "left": side(l), "right": side(r)}
    if t == "stat":
        return {"type": t, "value": str(v.get("value") or "")[:7], "label": _clip(v.get("label"), 6)} if v.get("value") else {"type": "none"}
    if t == "flow":
        nodes = [str(n)[:22] for n in (v.get("nodes") or [])][:4]
        return {"type": t, "nodes": nodes} if len(nodes) >= 2 else {"type": "none"}
    return {"type": "none"}


def _slide(s: dict, kind: str) -> dict:
    """Clamp one slide: headline <= 12 words, headline + body <= MAX_WORDS, accents must be headline words."""
    head = _clip(s.get("headline"), 12)
    body = _clip(s.get("body"), max(0, MAX_WORDS - len(head.split())))
    words = {re.sub(r"[^a-z0-9$%]", "", w.lower()) for w in head.split()}
    accent = [a for a in (s.get("accent") or []) if isinstance(a, str) and re.sub(r"[^a-z0-9$%]", "", a.lower()) in words][:2]
    out = {"kind": kind, "headline": head, "accent": accent}
    if body:
        out["body"] = body
    if s.get("kicker"):
        out["kicker"] = str(s["kicker"])[:22]
    return out


def clean_carousel(raw: dict, keyword: str, max_points: int = 6) -> dict:
    slides = [s for s in (raw.get("slides") or []) if isinstance(s, dict) and s.get("headline")]
    if len(slides) < 3:
        raise ValueError("carousel plan has fewer than 3 slides")
    slides = slides[:max_points + 2]
    middle = slides[1:-1][:max_points]
    out = [_slide(slides[0], "cover")]
    for i, s in enumerate(middle, 1):
        sl = _slide(s, "point")
        sl["number"] = i
        sl["visual"] = _mini(s.get("visual"))
        out.append(sl)
    cta = _slide(slides[-1], "cta")
    cta["keyword"] = keyword
    out.append(cta)
    caption = str(raw.get("caption") or "").strip()[:1800]
    return {"slides": out, "caption": caption}


def clean_stories(raw: dict, keyword: str) -> dict:
    frames = [f for f in (raw.get("frames") or []) if isinstance(f, dict) and f.get("headline")][:4]
    if len(frames) < 3:
        raise ValueError("story plan has fewer than 3 frames")
    out = [_slide(frames[0], "teaser")]
    for f in frames[1:-1]:
        opts_ = [str(o)[:40] for o in (f.get("options") or [])][:2]
        if f.get("kind") == "poll" and len(opts_) == 2:
            sl = _slide(f, "poll")
            sl["options"] = opts_
        else:
            sl = _slide(f, "point")
            sl["visual"] = _mini(f.get("visual"))
        out.append(sl)
    last = _slide(frames[-1], "link")
    last["keyword"] = keyword
    last["action"] = "dm" if frames[-1].get("action") == "dm" else "comment"
    out.append(last)
    return {"slides": out}


# ---------------------------------------------------------------- planning

CAROUSEL_PROMPT = """You turn one Instagram reel from @letagentswork (AI agents and automation for solo founders,
mostly non-coders) into a save-worthy carousel. Voice: clear, practical, short sentences, no hype.

{context}

Write 6-8 slides:
- Slide 1 (cover): a scroll-stopping claim or sharp question, max 9 words. Not the reel hook word for word.
- Middle slides: ONE idea each, in order, taken from the reel and guide. Headline max 10 words, body max 15 words.
  Total per slide max 25 words. If an idea needs more, it is two slides. The second-to-last slide is the
  summary/checklist people screenshot.
- Last slide (CTA): a short question offering the full guide; the reader comments the keyword {keyword}.
- "accent": 1 word from that slide's headline to set in pink italic (the word that carries the emotion).
- "visual" (middle slides only, optional), one of:
  {{"type":"checklist","title":str,"items":[2-4 items, max 4 words each]}}
  {{"type":"terminal","command":str (real, max 34 chars),"lines":[max 3, max 30 chars],"result":str}}
  {{"type":"compare","left":{{"label":str,"value":str max 9 chars}},"right":{{"label":str,"value":str}}}}
  {{"type":"stat","value":str max 6 chars (only true numbers),"label":str}}
  {{"type":"flow","nodes":[2-4 steps, max 20 chars]}}
  {{"type":"none"}}
  Vary them; use none when the words are enough.
- "caption": 2-4 short lines. First line restates the cover hook differently. Then "Save this" and
  "Comment {keyword} for the full guide". No hashtags.
Never invent statistics, prices or tool features that are not in the reel or guide.
{humanizer}

JSON: {{"slides":[{{"headline":str,"accent":[str],"body":str,"kicker":str optional,"visual":{{...}}}}],"caption":str}}"""

STORY_PROMPT = """Plan a 4-frame Instagram Story arc that sends people to today's reel from @letagentswork
(AI agents for solo founders). One ask for the whole sequence. Text is read at story speed: max 12 words per frame.

{context}

Frames, in this order:
1. teaser: a hook worth tapping past, about the reel's payoff (max 9 words). "body" = "New reel on my profile" or similar.
2. value: one concrete tip from the reel (headline max 10 words, body max 8 words), optional "visual" of type
   checklist / flow / terminal / none (same shapes as: {{"type":"flow","nodes":[2-3 steps]}}).
3. poll: kind "poll", a question with exactly two short "options" (max 4 words each). We cannot add a real
   poll sticker by API, so it is a visual "which one?" and people reply A or B.
4. link: kind "link", the ask: comment {keyword} on the reel for the guide (action "comment"), or DM it (action "dm").
"accent": 1 word from the headline for pink italic. "kicker": 1-3 word label.
{humanizer}

JSON: {{"frames":[{{"kind":"teaser|value|poll|link","kicker":str,"headline":str,"accent":[str],"body":str,
"options":[str,str],"visual":{{...}},"action":"comment|dm"}}]}}"""


def _save(reel_id: int, kind: str, plan: dict) -> int:
    with connect() as db:
        ensure_tables(db)
        cur = db.execute("INSERT INTO extras (reel_id, kind, status, plan_json, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                         (reel_id, kind, "planned", to_json(plan), now(), now()))
        return cur.lastrowid


def plan_carousel(reel_id: int) -> dict:
    """LLM plan for a 6-8 slide carousel. Returns {extra_id, reel_id, kind, theme, slides, caption}."""
    reel = _reel(reel_id)
    raw = llm.ask_json(CAROUSEL_PROMPT.format(context=_context(reel), keyword=reel["keyword"], humanizer=HUMANIZER_RULES),
                       tier="smart", max_tokens=3000)
    plan = clean_carousel(raw if isinstance(raw, dict) else {"slides": raw}, reel["keyword"])
    tags = " ".join(reel["script"].get("hashtags") or [])
    plan["caption"] = (plan["caption"] or f"Save this. Comment {reel['keyword']} for the full guide.") + (f"\n\n{tags}" if tags else "")
    plan.update(reel_id=reel_id, kind="carousel", theme=reel["theme"])
    plan["extra_id"] = _save(reel_id, "carousel", plan)
    return plan


def plan_stories(reel_id: int) -> dict:
    """LLM plan for a 3-4 frame story arc: teaser -> value -> question -> CTA."""
    reel = _reel(reel_id)
    raw = llm.ask_json(STORY_PROMPT.format(context=_context(reel), keyword=reel["keyword"], humanizer=HUMANIZER_RULES),
                       tier="smart", max_tokens=2000)
    plan = clean_stories(raw if isinstance(raw, dict) else {"frames": raw}, reel["keyword"])
    plan.update(reel_id=reel_id, kind="story", theme=reel["theme"])
    plan["extra_id"] = _save(reel_id, "story", plan)
    return plan


# ---------------------------------------------------------------- rendering

def _render_deck(composition: str, slides: list[dict], theme: str, out_dir: Path, prefix: str,
                 handle: str | None = None) -> list[Path]:
    """One Remotion bundle renders the whole deck: frame i = slide i, written as JPEG (Instagram wants JPEG)."""
    motion.ensure_deps()
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    seq = out_dir / f"tmp_{prefix}_frames"  # no dot: Remotion rejects sequence dirs with an "extension"
    shutil.rmtree(seq, ignore_errors=True)
    props = out_dir / f"{prefix}-props.json"
    props.write_text(json.dumps({"slides": slides, "theme": theme if theme in ("light", "dark") else "light",
                                 "handle": handle or "@" + settings()["brand"]["instagram"]}, ensure_ascii=False))
    motion._npx("render", ENTRY, composition, str(seq), "--sequence", "--image-format=jpeg", "--jpeg-quality=92",
                f"--props={props}", "--overwrite", timeout=600)
    frames = sorted(seq.glob("*.jp*g"), key=lambda p: int(re.findall(r"\d+", p.stem)[-1]))
    if len(frames) != len(slides):
        raise RuntimeError(f"expected {len(slides)} images, Remotion wrote {len(frames)}")
    paths = []
    for i, f in enumerate(frames, 1):
        dest = out_dir / f"{prefix}-{i:02d}.jpg"
        shutil.move(str(f), dest)
        paths.append(dest)
    shutil.rmtree(seq, ignore_errors=True)
    return paths


def render_carousel(plan: dict, theme: str | None, out_dir: Path) -> list[Path]:
    """plan["deck"] picks the look (ToolsDeck for the weekly tools carousel); any other deck falls back to the classic one."""
    theme = theme or plan.get("theme") or "light"
    deck = plan.get("deck") or "CarouselDeck"
    if deck != "CarouselDeck":
        try:
            return _render_deck(deck, plan["slides"], theme, out_dir, "slide")
        except Exception:  # noqa: BLE001
            log.warning("%s render failed, using the classic CarouselDeck", deck, exc_info=True)
    return _render_deck("CarouselDeck", plan["slides"], theme, out_dir, "slide")


def render_stories(plan: dict, theme: str | None, out_dir: Path) -> list[Path]:
    return _render_deck("StoryDeck", plan["slides"], theme or plan.get("theme") or "light", out_dir, "story")


# ---------------------------------------------------------------- end-to-end + approval

def _set(extra_id: int, **cols) -> None:
    cols["updated_at"] = now()
    with connect() as db:
        ensure_tables(db)
        db.execute(f"UPDATE extras SET {', '.join(f'{k}=?' for k in cols)} WHERE id=?", (*cols.values(), extra_id))


def get(extra_id: int) -> dict | None:
    with connect() as db:
        ensure_tables(db)
        r = db.execute("SELECT * FROM extras WHERE id=?", (extra_id,)).fetchone()
    return dict(r) if r else None


TOOLS_N = 8  # cover + 8 tools + closing slide = 10 images, Instagram's carousel limit

TOOLS_PICK = """Weekly series "Free Tools Thursday" for @letagentswork (AI agents and automation for solo founders, mostly
non-coders). Pick ONE job our audience wants done that free open-source tools cover well, different from these recent
ones: {recent}. Give a GitHub search query (2-4 plain words) that finds those tools.
JSON: {{"job": "the job in 3-6 words, e.g. 'automate your inbox'", "query": "..."}}"""

TOOLS_WRITE = """Write a 10-slide carousel "{n} free tools to {job}" from these REAL GitHub repos (facts exactly as given).
First "pick" the {n} best for our audience (non-coders who want the job done), by number. Never pick a tool for
evading bans or limits, scraping people's personal data, mass-creating accounts, spam, or anything unrelated to the job.
For each picked repo n: "body" = what it does for a non-coder, max 16 words, ONLY from its description; add "replaces <paid
tool>" only if the description makes that obvious. Also a cover headline (max 9 words, says {n} free tools + the job;
"accent" = 1 cover word) and a caption (2-3 short lines, then "Save this" and "Comment {keyword} for the setup guide").
{humanizer}
REPOS:
{repos}
JSON: {{"pick": [n, ...], "cover": str, "accent": [str], "bodies": {{"<n>": str}}, "caption": str}}"""


def _stars(n: int) -> str:
    return f"{n / 1000:.1f}K".replace(".0K", "K") if n >= 1000 else str(n)


def github_tools(query: str, n: int = 25) -> list[dict]:
    """The most-starred live repos for a search: real names, stars and descriptions (never the model's)."""
    import os

    import requests

    h = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        h["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    r = requests.get("https://api.github.com/search/repositories", headers=h, timeout=30,
                     params={"q": f"{query} stars:>300 archived:false", "sort": "stars", "per_page": 25})
    r.raise_for_status()
    out = [{"repo": x["full_name"], "name": x["name"], "stars": x["stargazers_count"], "about": (x.get("description") or "")[:240],
            "lang": x.get("language") or "", "topics": (x.get("topics") or [])[:4],
            "license": ((x.get("license") or {}).get("spdx_id") or "").replace("NOASSERTION", ""),
            "created": (x.get("created_at") or "")[:10]}
           for x in r.json().get("items", []) if x.get("description")]
    return out[:n]


def plan_tools(reel_id: int) -> dict:
    """The weekly "Free Tools Thursday" carousel (series tools). Anchored to the day-before reel only for its posting time."""
    reel = _reel(reel_id)
    with connect() as db:
        recent = json.loads(kv_get(db, "tools_jobs") or "[]")
    pick = llm.ask_json(TOOLS_PICK.format(recent=", ".join(recent[-12:]) or "(none yet)"), max_tokens=300)
    job, query = str(pick.get("job") or "automate your work")[:48], str(pick.get("query") or "automation")[:40]
    tools = github_tools(query)
    if len(tools) < 5:
        tools = github_tools("ai automation")
    raw = llm.ask_json(TOOLS_WRITE.format(n=TOOLS_N, job=job, keyword=reel["keyword"], humanizer=HUMANIZER_RULES, repos="\n".join(
        f"{i}. {t['repo']} ({_stars(t['stars'])} stars): {t['about']}" for i, t in enumerate(tools, 1))), max_tokens=2500)
    bodies = raw.get("bodies") or {}
    picked = [int(x) for x in (raw.get("pick") or []) if str(x).isdigit() and 1 <= int(x) <= len(tools)]
    numbered = [(i, tools[i - 1]) for i in dict.fromkeys(picked)][:TOOLS_N] or list(enumerate(tools[:TOOLS_N], 1))
    cover = re.sub(r"\b(10|ten)\b", str(len(numbered)), str(raw.get("cover") or ""), flags=re.I)  # the real count
    slides = [{"headline": cover or f"{len(numbered)} free tools to {job}", "accent": raw.get("accent") or []}]
    slides += [{"headline": f"{t['name']} · {_stars(t['stars'])} stars", "body": str(bodies.get(str(i)) or t["about"]),
                "kicker": t["repo"][:22], "visual": {"type": "stat", "value": _stars(t["stars"]), "label": "GitHub stars"}}
               for i, t in numbered]
    slides.append({"headline": f"Want the setup guide for all {len(numbered)}?", "body": f"Comment {reel['keyword']} below."})
    plan = clean_carousel({"slides": slides, "caption": raw.get("caption")}, reel["keyword"], max_points=TOOLS_N)
    plan["caption"] = plan["caption"] or f"Save this. Comment {reel['keyword']} for the setup guide."
    # ToolsDeck extras, added after cleaning so clean_carousel/_slide stay as they are for every other carousel:
    # the repo card facts (GitHub only), the paid tool it replaces (from the uncut body) and the issue number.
    for sl, (i, t) in zip([s for s in plan["slides"] if s["kind"] == "point"], numbered):
        sl["repo"] = {"repo": t["repo"], "about": t.get("about", ""), "stars": int(t.get("stars") or 0), "lang": t.get("lang", ""),
                      "license": t.get("license", ""), "topics": list(t.get("topics") or [])[:4]}
        body, rep = _replaces(str(bodies.get(str(i)) or t["about"]))
        if rep:
            sl["replaces"], sl["body"] = rep, _clip(body, MAX_WORDS - len(sl["headline"].split())) or sl.get("body", "")
    with connect() as db:
        issue = int(kv_get(db, "tools_issue") or 0) + 1
    plan["slides"][0]["issue"] = issue
    plan.update(reel_id=reel_id, kind="carousel", theme="dark", series="tools", job=job, deck="ToolsDeck")
    plan["extra_id"] = _save(reel_id, "carousel", plan)
    with connect() as db:
        kv_set(db, "tools_jobs", json.dumps((recent + [job])[-30:]))
        kv_set(db, "tools_issue", str(issue))
    return plan


def _replaces(body: str) -> tuple[str, str]:
    """Split "..., replaces Zapier" off a tool body: (body without it, "Zapier") or (body, "")."""
    m = re.search(r"[(,;:—-]?\s*\b(?i:replaces)\s+([A-Z0-9][\w+&'-]*(?:\.\w+)*(?:\s+[A-Z0-9][\w+&'-]*(?:\.\w+)*){0,2})\)?", body)
    if not m:
        return body, ""
    rest = body[:m.start()].strip(" ,;:.—-")
    if body[m.end():].strip(" .!)") or not rest:  # "replaces X" mid-sentence: keep the body whole
        return body, m.group(1).strip()
    return rest, m.group(1).strip()


def make(reel_id: int, kind: str, preview: bool = True, series: str | None = None) -> int:
    """Plan + render (+ send to Telegram for approval). kind = carousel | story. Returns the extra id."""
    plan = None
    if series == "tools":
        try:
            plan = plan_tools(reel_id)
        except Exception:  # noqa: BLE001  GitHub or the LLM down: Thursday still gets a normal carousel
            log.warning("Tools carousel plan failed, making the normal carousel instead", exc_info=True)
            kind = "carousel"
    if plan is None:
        plan = plan_carousel(reel_id) if kind == "carousel" else plan_stories(reel_id)
    out = RENDERS / f"reel-{reel_id:04d}-{kind}-{plan['extra_id']}"
    from .. import qc

    draw = render_carousel if kind == "carousel" else render_stories
    if plan.get("caption"):
        plan["caption"], cap_left = qc.check_text(plan["caption"], f"Instagram {kind} caption")
    else:
        cap_left = []
    plan["slides"], paths, left = qc.check_slides(plan["slides"], lambda sl: draw({**plan, "slides": sl}, plan["theme"], out),
                                                   kind)
    plan["qc"] = cap_left + left  # Huracan: redone once; whatever is left shows on the preview
    _set(plan["extra_id"], status="rendered", paths_json=to_json([str(p) for p in paths]), plan_json=to_json(plan))
    if preview:
        send_preview(plan["extra_id"])
    return plan["extra_id"]


def send_preview(extra_id: int) -> None:
    """Album of the images, then a message with Approve / Reject (albums cannot carry buttons)."""
    from .. import telegram

    x = get(extra_id)
    paths = json.loads(x["paths_json"] or "[]")
    plan = json.loads(x["plan_json"] or "{}")
    label = "Carousel" if x["kind"] == "carousel" else "Stories"
    telegram.send_photos(paths, caption=f"{label} #{extra_id} for reel #{x['reel_id']}")
    when = (f"Posts at {opts()['carousel_time']} IST the day after the reel." if x["kind"] == "carousel"
            else f"Posts {opts()['story_delay_min']} min after the reel goes live.")
    text = f"{label} #{extra_id} ({len(paths)} images). {when}"
    if plan.get("caption"):
        text += f"\n\nCaption:\n{plan['caption']}"
    if plan.get("qc"):
        from .. import qc

        text += f"\n\n🔍 QC still sees:\n{qc.summary(plan['qc'])}"
    telegram.send(text, buttons=[[("✅ Approve", f"xapprove:{extra_id}"), ("❌ Reject", f"xreject:{extra_id}")]])
    _set(extra_id, status="awaiting_approval")


def due_time(kind: str, reel_posted_at: str | None, at: datetime | None = None) -> datetime:
    """Slot in UTC. Carousel: carousel_time IST on the day after the reel (or the next slot from now).
    Story: story_delay_min after the reel posted (or now if that has passed)."""
    at = at or datetime.now(timezone.utc)
    tz = ZoneInfo(settings().get("timezone", "Asia/Kolkata"))
    posted = datetime.fromisoformat(reel_posted_at) if reel_posted_at else None
    if posted and posted.tzinfo is None:
        posted = posted.replace(tzinfo=timezone.utc)
    if kind == "story":
        return max(at, posted + timedelta(minutes=int(opts()["story_delay_min"]))) if posted else at
    hh, mm = (int(x) for x in str(opts()["carousel_time"]).split(":"))
    base = (posted or at).astimezone(tz) + timedelta(days=1 if posted else 0)
    slot = base.replace(hour=hh, minute=mm, second=0, microsecond=0)
    while slot.astimezone(timezone.utc) <= at:
        slot += timedelta(days=1)
    return slot.astimezone(timezone.utc)


def on_action(action: str, extra_id: int) -> str:
    """Handle a Telegram tap. telegram.poll() yields {"type": "xapprove"|"xreject", "reel_id": <extra_id>}."""
    x = get(extra_id)
    if not x:
        return f"Extra #{extra_id} not found."
    if action == "xreject":
        _set(extra_id, status="rejected")
        return f"❌ Rejected {x['kind']} #{extra_id}."
    reel = _reel(x["reel_id"])
    due = due_time(x["kind"], reel["posted_at"]) if (x["kind"] == "carousel" or reel["posted_at"]) else None
    _set(extra_id, status="approved", due_at=due.isoformat(timespec="seconds") if due else None)
    tz = ZoneInfo(settings().get("timezone", "Asia/Kolkata"))
    return f"✅ Approved {x['kind']} #{extra_id}. " + (f"Posting {due.astimezone(tz):%a %H:%M} IST." if due else "Posting after the reel goes live.")


def post_due(at: datetime | None = None) -> list[int]:
    """Publish approved extras whose slot has come. Stories wait for their reel to be posted. Returns posted ids."""
    from ..publish import ig_images

    at = at or datetime.now(timezone.utc)
    with connect() as db:
        ensure_tables(db)
        rows = [dict(r) for r in db.execute("SELECT * FROM extras WHERE status='approved' ORDER BY id")]
    done, posted = [], False  # one post per run: 11 stories in 3 min on 10 Dec, then Instagram blocked us for a day
    for x in rows:
        reel = _reel(x["reel_id"])
        if not x["due_at"]:
            if not reel["posted_at"]:
                continue
            _set(x["id"], due_at=due_time(x["kind"], reel["posted_at"], at).isoformat(timespec="seconds"))
            continue
        if datetime.fromisoformat(x["due_at"]) > at or posted:
            continue
        paths = json.loads(x["paths_json"] or "[]")
        ids = json.loads(x["ig_media_ids"] or "[]") if x.get("ig_media_ids") else []
        from ..publish import instagram

        if instagram.blocked_until():  # Instagram's anti-spam pause: wait, don't count it as a try
            break
        caption = json.loads(x["plan_json"] or "{}").get("caption", "")
        try:
            already = instagram.recent_post(caption, datetime.fromisoformat(x["due_at"])) if x["kind"] == "carousel" else None
        except Exception:  # noqa: BLE001
            already = None
        if already:  # an earlier run published it (Instagram answered with an error): never post it twice
            _set(x["id"], status="posted", ig_media_ids=to_json([already]))
            done.append(x["id"])
            continue
        try:
            if x["kind"] == "carousel":
                ids = [ig_images.publish_carousel(paths, caption)]
            else:
                for p in paths[len(ids):]:  # resume after the frames already posted: no duplicates on retry
                    ids.append(ig_images.publish_story(p))
                    _set(x["id"], ig_media_ids=to_json(ids))
        except Exception as e:
            log.error("Posting %s #%d failed: %s", x["kind"], x["id"], e)
            if isinstance(e, instagram.Blocked) or instagram.is_block(e):
                break  # paused for a day (instagram.block told the owner); not a failed try
            from ..db import kv_get, kv_set

            with connect() as db:
                n = int(kv_get(db, f"extra_attempts:{x['id']}", "0")) + 1
                kv_set(db, f"extra_attempts:{x['id']}", str(n))
            if n >= int(settings().get("extras", {}).get("max_attempts", 3)):
                _set(x["id"], status="failed")
                try:
                    from .. import telegram

                    telegram.send(f"⚠️ Gave up posting {x['kind']} #{x['id']} after {n} tries: {e}")
                except Exception:  # noqa: BLE001
                    pass
            continue  # stays approved: retried on the next check
        _set(x["id"], status="posted", ig_media_ids=to_json(ids))
        done.append(x["id"])
        posted = True
    return done


def wants_carousel(day: datetime | None = None) -> bool:
    """True on the weekdays listed in extras.carousel_days (IST)."""
    tz = ZoneInfo(settings().get("timezone", "Asia/Kolkata"))
    d = (day or datetime.now(timezone.utc)).astimezone(tz)
    return DAYS[d.weekday()] in [str(x).lower()[:3] for x in opts()["carousel_days"]]
