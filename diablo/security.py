"""Weekly security check with Strix (Apache-2.0, github.com/usestrix/strix): AI pentest agents in a Docker sandbox.

- Every week it reads Diablo's own code (white-box, nothing is attacked).
- A live site is only tested when the owner starts it by hand, and only sites listed in settings security.sites
  (the owner's own). Never anyone else's.
- The model: the backup brain when it's on, otherwise a Gemini model the reels don't use (security.model).
- Result: one short Telegram message; the full report is kept with the GitHub run (artifact "strix-report").
"""
from __future__ import annotations

import logging
import os
import re
import subprocess
from pathlib import Path

from .config import env, settings

log = logging.getLogger("diablo.security")
GEMINI_OPENAI = "https://generativelanguage.googleapis.com/v1beta/openai/"
SEVERITY = re.compile(r"(?i)\b(critical|high|medium|low)\b")


def _cfg() -> dict:
    return settings().get("security") or {}


def resolve_target(target: str) -> str:
    t = (target or "repo").strip()
    if t in ("", "repo", "code"):
        return "./"
    sites = [s.rstrip("/") for s in _cfg().get("sites", [])]
    if t.rstrip("/") in sites:
        return t
    raise ValueError(f"Not one of your sites ({', '.join(sites) or 'none listed'}): {t}")


def strix_env() -> dict:
    e = dict(os.environ, STRIX_TELEMETRY="0", STRIX_API_TYPE="chat_completions")
    if os.environ.get("LLM_FALLBACK_URL") and os.environ.get("LLM_FALLBACK_KEY"):
        e.update(STRIX_LLM="openai/" + (os.environ.get("LLM_FALLBACK_MODEL") or "auto"),
                 LLM_API_BASE=os.environ["LLM_FALLBACK_URL"], LLM_API_KEY=os.environ["LLM_FALLBACK_KEY"])
    else:
        e.update(STRIX_LLM="openai/" + _cfg().get("model", "gemini-2.5-flash"), LLM_API_BASE=GEMINI_OPENAI,
                 LLM_API_KEY=env("GEMINI_API_KEY"))
    return e


def findings(run_dir: Path) -> list[str]:
    """Short 'SEVERITY: title' lines from the Strix report files."""
    out: list[str] = []
    for f in sorted(run_dir.rglob("*.md")):
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("#") and SEVERITY.search(line) and len(out) < 12:
                out.append(re.sub(r"^#+\s*", "", line).strip()[:140])
    return out


def scan(target: str = "repo") -> dict:
    from . import fmt, telegram

    where = resolve_target(target)
    label = "Diablo's code" if where == "./" else where
    timeout = int(_cfg().get("timeout_min", 70)) * 60
    log_path = Path("strix_runs/diablo-console.log")
    log_path.parent.mkdir(exist_ok=True)
    try:
        p = subprocess.run(["strix", "-n", "--target", where, "--scan-mode", "quick"], env=strix_env(),
                           capture_output=True, text=True, timeout=timeout)
        code, output = p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired as e:
        code, output = 1, f"timed out after {timeout // 60} min\n{(e.stdout or '')[-2000:] if isinstance(e.stdout, str) else ''}"
    log_path.write_text(output, encoding="utf-8")
    runs = sorted((d for d in Path("strix_runs").iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime)
    found = findings(runs[-1]) if runs else []
    if code == 0:
        msg = fmt.join([fmt.h(f"Security check: {label}", "🛡"), fmt.esc("No problems found this week.")])
    elif code == 2:
        lines = [fmt.h(f"Security check: {label}", "🛡"),
                 fmt.esc(f"Strix found {len(found) or 'some'} problem(s). Nothing was changed. "
                         "The full report is saved with the GitHub run (strix-report); ask me to fix them.")]
        lines += [fmt.esc(f"• {f}") for f in found[:8]]
        msg = fmt.join(lines)
    else:
        tail = output.strip().splitlines()[-3:] if output.strip() else ["no output"]
        msg = fmt.join([fmt.h(f"Security check: {label}", "🛡"),
                        fmt.esc("Couldn't finish this time: " + " | ".join(t[:120] for t in tail))])
    telegram.send(msg)
    return {"target": label, "exit": code, "findings": found}
