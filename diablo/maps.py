"""Local business leads from Google Maps with gosom/google-maps-scraper (MIT, Docker image, free).

search(["web design agency in Tirupati", "dentist in Chennai"]) -> [{name, category, address, phone, website,
rating, reviews, link}]. Runs the scraper's Docker image on the runner (GitHub Actions has Docker); nothing to
install. Keep volumes small and polite (a few queries, depth 1): Google's terms don't welcome scraping, so this is
for finding a handful of local businesses to contact one by one after the owner's tap, never for bulk lists.
"""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

log = logging.getLogger("diablo.maps")
IMAGE = "gosom/google-maps-scraper"


def available() -> bool:
    return shutil.which("docker") is not None


def search(queries: list[str], depth: int = 1, emails: bool = False, timeout: int = 900) -> list[dict]:
    """Businesses for each query (deduplicated). [] when Docker or the scraper isn't available."""
    queries = [q.strip() for q in queries if q and q.strip()][:6]
    if not queries or not available():
        return []
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "queries.txt").write_text("\n".join(queries), encoding="utf-8")
        cmd = ["docker", "run", "--rm", "-v", f"{tmp}:/work", IMAGE, "-input", "/work/queries.txt",
               "-results", "/work/results.jsonl", "-json", "-depth", str(depth), "-exit-on-inactivity", "2m"]
        if emails:
            cmd.append("-email")
        try:
            subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as e:
            log.warning("Maps scraper stopped: %s", e)
        out = Path(tmp, "results.jsonl")
        rows = []
        if out.exists():
            for line in out.read_text(encoding="utf-8", errors="ignore").splitlines():
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
    seen, leads = set(), []
    for r in rows:
        key = r.get("place_id") or r.get("link") or r.get("title")
        if not key or key in seen:
            continue
        seen.add(key)
        leads.append({"name": r.get("title", ""), "category": r.get("category", ""), "address": r.get("address", ""),
                      "phone": r.get("phone", ""), "website": r.get("web_site", ""), "rating": r.get("review_rating"),
                      "reviews": r.get("review_count"), "link": r.get("link", ""),
                      "emails": r.get("emails") or [], "query": r.get("input_id", ""),
                      "review_texts": [{"stars": rv.get("Rating") or rv.get("rating"), "text": (rv.get("Description") or rv.get("description") or "")[:400],
                                        "when": rv.get("When") or rv.get("when") or ""}
                                       for rv in (r.get("user_reviews") or []) + (r.get("user_reviews_extended") or [])
                                       if (rv.get("Description") or rv.get("description"))][:12]})
    return leads


def without_website(leads: list[dict]) -> list[dict]:
    """The website agency's best prospects: real, reviewed businesses with no website (or only a social page)."""
    social = ("facebook.com", "instagram.com", "linktr.ee", "wa.me", "justdial.com")
    return [x for x in leads if (not x["website"] or any(s in x["website"] for s in social)) and (x["reviews"] or 0) >= 5]
