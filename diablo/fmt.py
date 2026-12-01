"""Phone-friendly Telegram formatting (HTML parse mode).

Short lines, bold heads, numbers in bold, long details folded into an expandable quote.
Everything that is not already `Html` gets escaped, so agent text can never break a message.
"""
from __future__ import annotations

import html
import re

LIMIT = 3900  # Telegram allows 4096 after parsing; stay well under


class Html(str):
    """A string that is already safe Telegram HTML (telegram.send turns parse_mode on for it)."""

    def __add__(self, other):  # keep the type when joining pieces
        return Html(str.__add__(self, esc(other)))


def esc(text) -> Html:
    """Escape <, > and & (unless it is Html already)."""
    if isinstance(text, Html):
        return text
    return Html(html.escape("" if text is None else str(text), quote=False))


def join(parts, sep: str = "\n") -> Html:
    return Html(sep.join(esc(p) for p in parts if p is not None))


def b(text) -> Html:
    return Html(f"<b>{esc(text)}</b>")


def i(text) -> Html:
    return Html(f"<i>{esc(text)}</i>")


def code(text) -> Html:
    return Html(f"<code>{esc(text)}</code>")


def link(text, url: str) -> Html:
    return Html(f'<a href="{html.escape(url, quote=True)}">{esc(text)}</a>')


def h(title, icon: str = "") -> Html:
    """Bold section head, e.g. h("Today", "📅")."""
    return Html(f"<b>{esc(icon) + ' ' if icon else ''}{esc(title)}</b>")


def line(icon: str, text) -> Html:
    return Html(f"{esc(icon)} {esc(text)}".strip())


def kv(label, value) -> Html:
    """'Followers: <b>12</b>'."""
    return Html(f"{esc(label)}: {b(value)}")


def quote(lines) -> Html:
    body = join([lines] if isinstance(lines, str) else lines)
    return Html(f"<blockquote>{body}</blockquote>") if body else Html("")


def fold(title, lines) -> Html:
    """Bold title + an expandable blockquote (collapsed on the phone until tapped)."""
    body = join([lines] if isinstance(lines, str) else lines)
    if not body:
        return Html("")
    head = f"{b(title)}\n" if title else ""
    return Html(f"{head}<blockquote expandable>{body}</blockquote>")


def gist(text, limit: int = 220) -> Html:
    """Phone-first: the first sentence(s) up to `limit` chars in view, the rest folded (tap to expand)."""
    text = str(text or "").strip()
    if len(text) <= limit:
        return esc(text)
    cut = max(text.rfind(". ", 0, limit), text.rfind("\n", 0, limit))
    cut = cut + 1 if cut > limit // 3 else text.rfind(" ", 0, limit)
    head, rest = text[:cut].strip(), text[cut:].strip()
    return Html(f"{esc(head)}\n{fold('', rest.splitlines())}" if rest else esc(head))


def num(n) -> str:
    """1234 -> '1,234'; 2.50 -> '2.5'."""
    if n is None:
        return "–"
    if isinstance(n, float) and not n.is_integer():
        return f"{n:,.2f}".rstrip("0").rstrip(".")
    return f"{int(n):,}"


def money(inr, symbol: str = "₹") -> str:
    """1234.4 -> '₹1,234' (whole rupees; negative -> '-₹50')."""
    v = round(float(inr or 0))
    return f"{'-' if v < 0 else ''}{symbol}{abs(v):,}"


def strip_tags(text: str) -> str:
    """Telegram HTML -> plain text (for the fallback and for voice notes)."""
    return html.unescape(re.sub(r"<[^>]+>", "", str(text)))


# ---------------------------------------------------------------- plain English for setting names

TOKEN = r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+"
SETTING = r"[a-z][a-z0-9]*(?:[._][a-z0-9]+)+"
_ITEM = rf"(?:{TOKEN}|{SETTING})"
_SEP = r"\s*(?:,|/|\+|\band\b|&)\s*"
SERVICES = {
    "GUMROAD": "store", "LEMON": "store", "LEMONSQUEEZY": "store", "LS": "store", "PAYHIP": "store",
    "META": "Meta", "IG": "Instagram", "FB": "Facebook", "YT": "YouTube", "YOUTUBE": "YouTube",
    "GOOGLE": "Google", "GMAIL": "Gmail", "KIT": "newsletter", "CONVERTKIT": "newsletter",
    "TELEGRAM": "Telegram", "GH": "GitHub", "GITHUB": "GitHub", "BLUESKY": "Bluesky", "BSKY": "Bluesky",
    "THREADS": "Threads", "LINKEDIN": "LinkedIn", "REDDIT": "Reddit", "X": "X", "TWITTER": "X",
    "GEMINI": "Gemini", "CLOUDFLARE": "Cloudflare", "CF": "Cloudflare", "NTFY": "alarm", "CAL": "calendar",
    "CALCOM": "calendar", "RAZORPAY": "payment", "STRIPE": "payment", "PAYPAL": "payment", "R2": "storage",
}
SETTINGS = {"pricing_url": "pricing page link", "guides.pages_repo": "guides site"}
_WORDS = {"url": "link", "id": "ID", "repo": "repo"}


def _token_name(tok: str) -> str:
    first = tok.split("_")[0]
    return SERVICES.get(first, first.lower())


def _setting_name(s: str) -> str:
    if s in SETTINGS:
        return SETTINGS[s]
    return " ".join(_WORDS.get(w, w) for w in re.split(r"[._]", s))


def _plain_list(items: str) -> str:
    names, secret = [], False
    for it in re.split(_SEP, items):
        if re.fullmatch(TOKEN, it):
            n, secret = _token_name(it), True
        elif re.fullmatch(SETTING, it):
            n = _setting_name(it)
        else:
            n = it
        if n and n not in names:
            names.append(n)
    text = " and ".join(names)
    return f"{text} keys" if secret and len(names) == 1 else (f"{text} keys" if secret else text)


def plain(text: str) -> str:
    """Owner-facing English: 'waiting for GUMROAD_TOKEN, LS_KEY' -> 'waiting for store keys (see checklist)'.

    Setting/secret names stay in the docs and the checklist; phone messages say what is missing in words.
    """
    t = str(text or "")
    # "(GUMROAD_TOKEN, LS_KEY)" / "(GH_GUIDES_TOKEN + guides.pages_repo)": a list of names -> drop it
    t = re.sub(rf"\(\s*{_ITEM}(?:{_SEP}{_ITEM})*\s*\)", "", t)
    waited = False

    def _wait(m: re.Match) -> str:
        nonlocal waited
        waited = True
        return m.group(1) + _plain_list(m.group(2))

    t = re.sub(rf"(waiting for\s+)({_ITEM}(?:{_SEP}{_ITEM})*)", _wait, t, flags=re.I)
    t = re.sub(TOKEN, lambda m: _token_name(m.group(0)) + " key", t)
    t = re.sub(rf"(?<![\w/.:]){SETTING}(?![\w/])", lambda m: _setting_name(m.group(0)), t)
    # one "(see checklist)" at most
    t = re.sub(r"\s*(?:[—–-]\s*)?\(?\s*(?:see\s+)?(?:the\s+)?checklist\s*\)?", " (see checklist)", t, flags=re.I)
    if waited and "checklist" not in t:
        t += " (see checklist)"
    first = t.find("(see checklist)")
    if first >= 0:
        t = t[: first + 15] + t[first + 15:].replace(" (see checklist)", "").replace("(see checklist)", "")
    return re.sub(r"\s{2,}", " ", t).strip()


def codeify(text) -> Html:
    """Escape, then put secret/setting names in <code> so the owner can tap to copy them."""
    return Html(re.sub(rf"\b({TOKEN})\b", r"<code>\1</code>", esc(text)))


# ---------------------------------------------------------------- splitting

_TOK = re.compile(r"<[^>]*>|&#?\w+;|\n|[^<&\s]+[^\S\n]*|[^\S\n]+|[<&]")


def _tag(tok: str) -> tuple[str, bool] | None:
    """('b', opening?) for a tag token, else None."""
    m = re.match(r"<(/?)([a-zA-Z-]+)", tok)
    return (m.group(2).lower(), not m.group(1)) if m and tok.startswith("<") else None


def split(text: str, limit: int = LIMIT) -> list[str]:
    """Split into <= limit chunks, at line ends when possible, never inside a tag or entity.
    Tags still open at a cut are closed and re-opened in the next chunk."""
    text = str(text)
    if len(text) <= limit:
        return [text]
    toks = _TOK.findall(text)
    chunks: list[str] = []
    cur: list[str] = []
    stack: list[str] = []  # open tag tokens, e.g. '<blockquote expandable>'

    def stack_after(tokens: list[str], start: list[str]) -> list[str]:
        st = list(start)
        for tk in tokens:
            t = _tag(tk)
            if t and t[1]:
                st.append(tk)
            elif t and st:
                for j in range(len(st) - 1, -1, -1):
                    if _tag(st[j])[0] == t[0]:
                        del st[j]
                        break
        return st

    def closing(st: list[str]) -> str:
        return "".join(f"</{_tag(x)[0]}>" for x in reversed(st))

    def size(tokens):
        return sum(map(len, tokens))

    for tok in toks:
        while len(tok) > limit // 2:  # a monster word: hard-cut it (plain text only)
            cur.append(tok[: limit // 2])
            tok = tok[limit // 2:]
        stack = stack_after([tok], stack)
        if size(cur) + len(tok) + len(closing(stack)) + 64 > limit and cur:
            cut = len(cur)
            nl = [k for k, x in enumerate(cur) if x == "\n"]
            if nl and nl[-1] > len(cur) // 3:
                cut = nl[-1] + 1
            head, rest = cur[:cut], cur[cut:]
            st = stack_after(head, [])
            chunks.append(("".join(head) + closing(st)).strip())
            cur = list(st) + rest
        cur.append(tok)
    if cur:
        chunks.append("".join(cur).strip())
    return [c for c in chunks if strip_tags(c).strip()]


def clip(text: str, limit: int) -> str:
    """First chunk of `text` that fits `limit` (used for 1024-char media captions)."""
    parts = split(text, limit)
    return parts[0] + ("…" if len(parts) > 1 else "") if parts else ""
