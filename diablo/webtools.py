"""Free research tools for Tempest's officers and specialists: search the web, read a page.

Agent Reach first (installed on GitHub's machines, see reach.py), then free fallbacks that need no key:
DuckDuckGo's HTML results for search, and the Jina reader (r.jina.ai) or the raw page for reading.
Read-only, never logged in, never posts anything. Every failure returns empty results, not an error.
"""
from __future__ import annotations

import html
import logging
import re
from urllib.parse import parse_qs, quote_plus, unquote, urlparse

import requests

from . import reach

log = logging.getLogger("diablo.tools")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}


def _clean(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def _ddg(query: str, n: int) -> list[dict]:
    r = requests.post("https://html.duckduckgo.com/html/", data={"q": query}, headers=UA, timeout=20)
    out = []
    for m in re.finditer(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a[^>]+class="result__a"|$)',
                         r.text, re.S):
        href, title, rest = m.groups()
        if "uddg=" in href:  # DuckDuckGo wraps links: //duckduckgo.com/l/?uddg=<real url>
            href = unquote(parse_qs(urlparse(href).query).get("uddg", [href])[0])
        snip = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', rest, re.S)
        if href.startswith("http") and "duckduckgo.com/y.js" not in href:
            out.append({"title": _clean(title), "url": href, "snippet": _clean(snip.group(1)) if snip else ""})
        if len(out) >= n:
            break
    return out


def _bing(query: str, n: int) -> list[dict]:
    import base64

    r = requests.get("https://www.bing.com/search", params={"q": query}, headers=UA, timeout=20)
    out = []
    for block in re.findall(r'<li class="b_algo".*?</li>', r.text, re.S):
        a = re.search(r'<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not a:
            continue
        href = html.unescape(a.group(1))
        u = parse_qs(urlparse(href).query).get("u", [""])[0]
        if u.startswith("a1"):  # bing.com/ck/a?...&u=a1<base64url of the real link>
            try:
                href = base64.urlsafe_b64decode(u[2:] + "=" * (-len(u[2:]) % 4)).decode("utf-8", "ignore")
            except ValueError:
                continue
        snip = re.search(r"<p[^>]*>(.*?)</p>", block, re.S)
        if href.startswith("http"):
            out.append({"title": _clean(a.group(2)), "url": href, "snippet": _clean(snip.group(1)) if snip else ""})
        if len(out) >= n:
            break
    return out


def search(query: str, n: int = 5) -> list[dict]:
    """[{title, url, snippet}] for a web search."""
    try:
        items = reach.search(query, "web", limit=n)
        hits = []
        for i in items:
            t, u = reach.title_url(i)
            if u:
                hits.append({"title": t, "url": u, "snippet": _clean(str(i.get("text") or i.get("snippet") or ""))[:300]})
        if hits:
            return hits[:n]
    except Exception as e:  # noqa: BLE001
        log.info("Agent Reach search failed: %s", e)
    for engine in (_bing, _ddg):
        try:
            hits = engine(query, n)
            if hits:
                return hits
        except Exception as e:  # noqa: BLE001
            log.info("%s search failed: %s", engine.__name__, e)
    return []


def read(url: str, limit: int = 4000) -> str:
    """Readable text of a page (first `limit` characters)."""
    if not url.startswith("http"):
        return ""
    try:
        text = reach.read(url, timeout=45)
        if len(text) > 200:
            return text[:limit]
    except Exception:  # noqa: BLE001
        pass
    try:
        r = requests.get("https://r.jina.ai/" + url, headers=UA, timeout=30)
        if r.ok and len(r.text) > 200:
            return r.text[:limit]
    except Exception:  # noqa: BLE001
        pass
    try:
        r = requests.get(url, headers=UA, timeout=20)
        body = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", r.text)
        return _clean(body)[:limit]
    except Exception:  # noqa: BLE001
        return ""


def research(queries: list[str], per_query: int = 4, read_top: int = 2, page_chars: int = 2500) -> str:
    """Search each query, read the best pages; one text block with numbered sources for a prompt."""
    lines, seen, n = [], set(), 0
    for q in [q for q in queries if str(q).strip()][:3]:
        hits = search(str(q), per_query)
        lines.append(f"SEARCH: {q}")
        for h in hits:
            if h["url"] in seen:
                continue
            seen.add(h["url"])
            n += 1
            lines.append(f"[{n}] {h['title']} - {h['url']}\n    {h['snippet']}")
        for h in hits[:read_top]:
            page = read(h["url"], page_chars)
            if page:
                lines.append(f"PAGE {h['url']}:\n{page}")
    return "\n".join(lines) if n else "(no results found)"


def quote(query: str) -> str:
    return quote_plus(query)
