"""Word-by-word captions as an ASS subtitle file, burned in by ffmpeg.

- A few words on screen at once; the word being spoken turns mint and pops slightly.
- The comment keyword turns pink.
- Each scene's on-screen text sits at the top (the hook bigger, in mint).
- Everything stays out of the bottom 14% and the right edge, where Reels buttons sit.
"""
from __future__ import annotations

import re

from ..config import settings

W, H = 1080, 1920


def ass_color(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


def ts(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _clean(text: str) -> str:
    return text.replace("{", "(").replace("}", ")").replace("\n", " ")


def chunk_words(words: list[dict], size: int) -> list[list[dict]]:
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= size or re.search(r"[.!?,:;]$", w["word"]):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def build_ass(words: list[dict], scenes: list[dict], durations: list[float], keyword: str = "") -> str:
    s = settings()
    pal = s["brand"]["palette"]
    p = s["production"]
    text_c, mint, pink = ass_color(pal["text"]), ass_color(pal["primary"]), ass_color(pal["accent"])
    font = p.get("font", "Anton")
    upper = p.get("caption_uppercase", True)

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},112,{text_c},{text_c},&H00000000&,&H96000000&,0,0,0,0,100,100,1,0,1,8,3,2,90,150,360,1
Style: Hook,{font},128,{mint},{mint},&H00000000&,&H96000000&,0,0,0,0,100,100,1,0,1,8,3,8,80,80,120,1
Style: Head,{font},88,{text_c},{text_c},&H00000000&,&H96000000&,0,0,0,0,100,100,1,0,1,6,2,8,80,80,150,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    # Top text per scene
    t = 0.0
    for i, (scene, dur) in enumerate(zip(scenes, durations)):
        txt = _clean(scene.get("on_screen_text") or "")
        if txt:
            style = "Hook" if i == 0 else "Head"
            intro = r"{\fad(0,120)\fscx70\fscy70\t(0,180,\fscx100\fscy100)}"  # pops in from frame 0
            events.append(f"Dialogue: 1,{ts(t)},{ts(t + dur)},{style},,0,0,0,,{intro}{txt.upper() if upper else txt}")
        t += dur

    # Spoken words, a few at a time, active word highlighted
    kw = keyword.lower().strip()
    last_scene = len(scenes) - 1
    for chunk in chunk_words(words, p.get("caption_words", 3)):
        for j, active in enumerate(chunk):
            start = active["start"]
            end = chunk[j + 1]["start"] if j + 1 < len(chunk) else active["end"]
            parts = []
            for w in chunk:
                word = _clean(w["word"].upper() if upper else w["word"])
                is_kw = kw and w.get("scene", last_scene) == last_scene and re.sub(r"\W", "", w["word"]).lower() == kw
                if w is active:
                    color = pink if is_kw else mint
                    parts.append(r"{\c" + color + r"\fscx112\fscy112}" + word + r"{\r}")
                elif is_kw:
                    parts.append(r"{\c" + pink + "}" + word + r"{\r}")
                else:
                    parts.append(word)
            events.append(f"Dialogue: 2,{ts(start)},{ts(max(end, start + 0.08))},Cap,,0,0,0,,{' '.join(parts)}")
    return header + "\n".join(events) + "\n"
