"""Before the engineer builds something: does Diablo already have it? (owner's list no. 46: many of his 26 failed jobs
asked for things that were there, e.g. a Groq fallback).

matches() is rule-based: the job's words against a cheap index of commands, modules, functions, CLAUDE.md and settings
(plus graphify's map when it's there). check() asks a free brain ONE question about the best matches. Only a clear "that
one already does it" stops a job; no brain, no answer or any doubt = the job goes ahead. Repairs are never checked."""
from __future__ import annotations

import ast
import json
import logging
import math
import re
from functools import lru_cache

from .config import ROOT

log = logging.getLogger("diablo.exists")

REPAIR_SOURCES = {"watchdog", "audit", "selftest", "company"}  # broken things, and other people's repos
OWNER_SOURCES = {"owner", "proposal", "reel_lab"}  # he asked or said yes: he hears why nothing gets built
BUILD = re.compile(r"^\W*(?:please\s+)?(?:add|build|create|implement|integrate|introduce|set ?up|make (?:a|an)\b|new\b|enable|"
                   r"connect|give|write (?:a|an)\b|develop|install)", re.I)
REPAIR = re.compile(r"\b(?:fix\w*|bugs?|broken|breaks?|fail\w*|errors?|crash\w*|stuck|wrong\w*|(?:is|are|do|does|did|was|has)(?:n't| not)|"
                    r"not work\w*|stop(?:s|ped)?|time ?outs?|timed out|too slow|slow|twice|duplicate\w*|missing|repair|"
                    r"\w+(?:Error|Exception))\b", re.I)
STOP = set("a an the to of for in on and or with by via from into our its it is be that this as at using use add build make "
           "create implement set up new so when can you your his him he they them their one two all any each every more most "
           "will should would could able then than also just only per if not no do does has have get gets diablo agent agents "
           "system feature automatically auto based".split())

ASK = """An engineer is about to build this for Diablo (a system of AI agents):
JOB: {what}
{detail}
What Diablo already has that looks closest:
{listed}

Does ONE of these already do ALL of what the job asks for? Say so only when you are sure. A part of it, something merely
similar, an improvement of it, or a repair of something broken = 0.
JSON only: {{"already": <its number, or 0>, "how": "<one short plain-English sentence for a non-technical owner: what
already does this and how they use it; empty when 0>"}}"""


def feature(what: str, source: str = "") -> bool:
    """A request for something new (only those are checked), never a repair."""
    return source not in REPAIR_SOURCES and bool(BUILD.search(what) or not REPAIR.search(what))


def _words(text: str) -> set[str]:
    out = set()
    for w in re.sub(r"[^a-z0-9]+", " ", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower()).split():
        if len(w) > 2 and w not in STOP:
            out.add(re.sub(r"(?:ing|ers?|ed|es|s)$", "", w) if len(w) > 5 else w.rstrip("s") if len(w) > 3 else w)
    return out


@lru_cache(maxsize=1)
def index() -> tuple[tuple[str, str, frozenset], ...]:
    """(where, what it does, its words) for everything Diablo has."""
    rows: list[tuple[str, str]] = []
    try:
        from .pa import ACTIONS

        rows += [(a["cmd"], a["does"]) for a in ACTIONS]
    except Exception as e:  # noqa: BLE001
        log.info("No command index: %s", type(e).__name__)
    for f in sorted((ROOT / "diablo").rglob("*.py")):
        if "vendor" in f.parts or f.stem == "exists":
            continue
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError, OSError):
            continue
        where = f.relative_to(ROOT).as_posix()
        rows.append((where, f"{f.stem}: {(ast.get_docstring(tree) or '')[:700]}"))
        for n in tree.body:
            if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and not n.name.startswith("_"):
                rows.append((f"{where} {n.name}()", f"{n.name.replace('_', ' ')}: {(ast.get_docstring(n) or '')[:300]}"))
            elif isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict) and isinstance(n.targets[0], ast.Name):
                keys = [str(k.value) for k in n.value.keys if isinstance(k, ast.Constant)]  # e.g. llm.DIRECT's providers
                if keys and n.targets[0].id.isupper():
                    rows.append((f"{where} {n.targets[0].id}", f"{f.stem} {n.targets[0].id}: {', '.join(keys)[:300]}"))
    try:
        head = ""
        for part in re.split(r"\n(?=#|[-*] |\d+\. )|\n\n", (ROOT / "CLAUDE.md").read_text(encoding="utf-8")):
            part = " ".join(part.split())
            if part.startswith("#"):
                head = part.lstrip("# ")[:80]
            elif len(part) > 40:
                rows.append((f"CLAUDE.md, {head}", part[:500]))
    except OSError:
        pass
    try:
        from .config import settings

        for group, val in settings().items():
            rows.append((f"settings {group}", f"{group}: {json.dumps(val, ensure_ascii=False, default=str)[:600]}"))
    except Exception as e:  # noqa: BLE001
        log.info("No settings index: %s", type(e).__name__)
    try:  # graphify's map of the code, when this machine has one
        graph = json.loads((ROOT / "graphify-out" / "graph.json").read_text(encoding="utf-8"))
        rows += [(str(n.get("source_file") or "code map"), str(n["label"])) for n in graph.get("nodes", [])
                 if n.get("label") and n.get("file_type") != "code"]
    except (OSError, ValueError, AttributeError):
        pass
    return tuple((w, t, frozenset(_words(f"{w} {t}"))) for w, t in rows)


def matches(what: str, detail: str = "", n: int = 5) -> list[dict]:
    """The things Diablo has that share the most telling words with the job, best first (score 0-1)."""
    rows = index()
    want = _words(what[:300])
    if not want or not rows:
        return []
    seen: dict[str, int] = {}
    for _, _, ws in rows:
        for w in ws & want:
            seen[w] = seen.get(w, 0) + 1
    weight = {w: math.log(1 + len(rows) / (1 + seen.get(w, 0))) for w in want}
    total = sum(weight.values())
    extra = _words(detail[:300]) - want
    out = []
    for where, text, ws in rows:
        hit = ws & want
        if len(hit) >= min(2, len(want)):
            out.append({"where": where, "text": " ".join(text.split())[:260],
                        "score": round(sum(weight[w] for w in hit) / total + 0.01 * len(ws & extra), 3)})
    return sorted(out, key=lambda m: (-m["score"], len(m["text"])))[:n]


def check(what: str, detail: str = "") -> str:
    """One plain sentence about what already does the job, '' when it should be built."""
    found = [m for m in matches(what, detail) if m["score"] >= 0.3]
    if not found:
        return ""
    from . import llm

    try:
        out = llm.ask_json(ASK.format(what=what[:500], detail=f"Details: {detail[:500]}" if detail else "", listed="\n".join(
            f"{i}. {m['where']}: {m['text']}" for i, m in enumerate(found, 1))), max_tokens=300)
        pick = int(out.get("already") or 0)
        how = " ".join(str(out.get("how") or "").split())
    except Exception as e:  # noqa: BLE001 - no brain or nonsense: build it
        log.info("Existing-feature check skipped: %s", type(e).__name__)
        return ""
    return how[:220] if 0 < pick <= len(found) and len(how) > 10 else ""


def hint(what: str, detail: str = "") -> str:
    """For the coder's prompt: where to look first."""
    try:
        found = [m for m in matches(what, detail) if m["score"] >= 0.2]
    except Exception:  # noqa: BLE001
        return ""
    return ("\nWhat Diablo already has that looks related (look here first; extend it, don't build a second one):\n"
            + "\n".join(f"- {m['where']}: {m['text'][:160]}" for m in found) + "\n") if found else ""
