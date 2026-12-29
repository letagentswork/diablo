"""We Built This (Wednesday series): a MADE-UP sample business, the concept site we "built" for it, and the brief.

Never a real business or a lead: the businesses below are fictional and rotate by kv `showcase_turn`.
`site_html` writes one self-contained page (inline CSS, no network: CI renders time out on network loads); the
Showcase reel (remotion/src/Showcase.tsx) scrolls it inside a drawn browser frame, one site section per scene.
"""
from __future__ import annotations

import html as _h
import logging
import re
from pathlib import Path

log = logging.getLogger("diablo.showcase")

SECTION_H = 1000  # every section is exactly this tall (Showcase.tsx scrolls beat i to i * SECTION_H)

# Fictional small businesses (invented names; any match with a real business is a coincidence).
SAMPLES = [
    {"name": "Bloom & Brew", "kind": "café", "city": "Pune", "tagline": "Slow coffee, fresh flowers, long mornings.",
     "sections": ["Home", "Menu", "Table booking", "Gallery", "Visit us"], "items": ["Pour-over", "Rose latte", "Masala toast", "Cold brew tonic"],
     "colors": {"bg": "#FFF8F1", "ink": "#2B1D14", "accent": "#D9725B"}, "built_in": "1 day", "cost": "₹15,000"},
    {"name": "Iron Lotus Studio", "kind": "yoga studio", "city": "Bengaluru", "tagline": "Strength and stillness, six days a week.",
     "sections": ["Home", "Classes", "Booking form", "Teachers", "Find us"], "items": ["Morning flow", "Power yoga", "Breathwork", "Mobility"],
     "colors": {"bg": "#F3F6F2", "ink": "#16241C", "accent": "#3F8F6B"}, "built_in": "1 day", "cost": "₹18,000"},
    {"name": "Paws & Pals Grooming", "kind": "pet groomer", "city": "Chennai", "tagline": "Bath, trim and cuddles for happy pets.",
     "sections": ["Home", "Services", "Appointment form", "Before and after", "Contact"], "items": ["Full groom", "Bath & dry", "Nail trim", "Puppy intro"],
     "colors": {"bg": "#F4F7FF", "ink": "#141B33", "accent": "#5B7CFA"}, "built_in": "1 day", "cost": "₹14,000"},
    {"name": "Saffron Thali House", "kind": "restaurant", "city": "Ahmedabad", "tagline": "Unlimited thali, cooked the slow way.",
     "sections": ["Home", "Menu", "Reserve a table", "Reviews", "Visit us"], "items": ["Gujarati thali", "Kadhi khichdi", "Seasonal farsan", "Aamras"],
     "colors": {"bg": "#FFF7E8", "ink": "#2A1A06", "accent": "#E0901F"}, "built_in": "2 days", "cost": "₹20,000"},
    {"name": "Chalk & Code Tutors", "kind": "coaching centre", "city": "Jaipur", "tagline": "Small batches. Big clarity.",
     "sections": ["Home", "Courses", "Free demo class form", "Results", "Contact"], "items": ["Class 10 maths", "JEE physics", "Python basics", "Spoken English"],
     "colors": {"bg": "#F5F5F0", "ink": "#1B1B1B", "accent": "#2E7DD1"}, "built_in": "1 day", "cost": "₹16,000"},
    {"name": "Nimbu Salon", "kind": "hair salon", "city": "Hyderabad", "tagline": "Fresh cuts, zero waiting.",
     "sections": ["Home", "Services", "Booking form", "Lookbook", "Visit us"], "items": ["Haircut", "Hair spa", "Colour", "Beard styling"],
     "colors": {"bg": "#FBFBEF", "ink": "#1E2210", "accent": "#9DB52A"}, "built_in": "1 day", "cost": "₹15,000"},
    {"name": "Coastline Dental Care", "kind": "dental clinic", "city": "Kochi", "tagline": "Gentle dentistry for the whole family.",
     "sections": ["Home", "Treatments", "Appointment form", "Our clinic", "Contact"], "items": ["Check-up", "Cleaning", "Braces consult", "Whitening"],
     "colors": {"bg": "#F1FAFA", "ink": "#0E2A2C", "accent": "#1F9DA3"}, "built_in": "2 days", "cost": "₹22,000"},
    {"name": "Kiln & Clay", "kind": "pottery studio", "city": "Goa", "tagline": "Get your hands muddy this weekend.",
     "sections": ["Home", "Workshops", "Booking form", "Gallery", "Find us"], "items": ["Wheel basics", "Hand-building", "Glazing night", "Kids clay"],
     "colors": {"bg": "#FAF4EE", "ink": "#2C1C12", "accent": "#B8643C"}, "built_in": "1 day", "cost": "₹14,000"},
    {"name": "Pedal Point Cycles", "kind": "bike shop", "city": "Chandigarh", "tagline": "Repairs, rentals and Sunday rides.",
     "sections": ["Home", "Services", "Service booking form", "Rides", "Visit us"], "items": ["Full service", "Puncture fix", "Day rental", "Bike fitting"],
     "colors": {"bg": "#F6F6F6", "ink": "#111111", "accent": "#F05A28"}, "built_in": "1 day", "cost": "₹12,000"},
    {"name": "Little Sprouts Daycare", "kind": "daycare", "city": "Lucknow", "tagline": "A safe, playful second home.",
     "sections": ["Home", "Programs", "Visit request form", "A day with us", "Contact"], "items": ["Toddler room", "Pre-school", "After-school", "Holiday camp"],
     "colors": {"bg": "#FFF9EC", "ink": "#28230F", "accent": "#F2B705"}, "built_in": "2 days", "cost": "₹18,000"},
    {"name": "Monsoon Bakehouse", "kind": "bakery", "city": "Mumbai", "tagline": "Sourdough at sunrise, cakes on order.",
     "sections": ["Home", "Menu", "Cake order form", "Gallery", "Visit us"], "items": ["Sourdough loaf", "Banana bread", "Custom cakes", "Croissants"],
     "colors": {"bg": "#FBF5EE", "ink": "#2A1E18", "accent": "#8A5A44"}, "built_in": "1 day", "cost": "₹15,000"},
    {"name": "Summit Fitness Lab", "kind": "gym", "city": "Indore", "tagline": "Train smart. Show up. Repeat.",
     "sections": ["Home", "Plans", "Free trial form", "Coaches", "Find us"], "items": ["Strength", "HIIT", "Personal training", "Nutrition check"],
     "colors": {"bg": "#F2F2F7", "ink": "#121218", "accent": "#6C4CF5"}, "built_in": "1 day", "cost": "₹18,000"},
]


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower().replace("&", "and"))


def _with_extras(b: dict) -> dict:
    return {**b, "domain": f"{_slug(b['name'])}.offdefault.site", "sample": True}


def pick() -> dict:
    """The next made-up sample business (kv showcase_turn rotates through SAMPLES). JSON-able."""
    turn = 0
    try:
        from diablo.db import connect, kv_get, kv_set

        with connect() as db:
            turn = int(kv_get(db, "showcase_turn", "0") or 0)
            kv_set(db, "showcase_turn", str(turn + 1))
    except Exception as e:  # noqa: BLE001 - no memory: start at the first sample
        log.warning("showcase turn unavailable: %s", e)
    biz = _with_extras(SAMPLES[turn % len(SAMPLES)])
    if turn % 2:  # every second one shows the site being put together (owner, 29 Dec), the others the finished site
        biz["build"] = True
    return biz


def build_angle(biz: dict) -> str:
    """Brief for a build reel: the demo site goes up section by section, from bare outline to finished."""
    secs = list(biz.get("sections") or [])
    return (f"We Built This, the BUILD: watch a SAMPLE website for a made-up {biz.get('kind', 'small business')} called \"{biz.get('name')}\" "
            f"in {biz.get('city')} (fictional, not a client; say it is a sample) go up section by section, the way we make our demo "
            f"sites. On screen every section starts as a grey outline and fills in while you talk about it. Sections, in order: "
            f"{', '.join(secs)}. Open on the empty page. Write ONE scene per section, in that order ({len(secs)} scenes): what is being "
            f"put in and why a visitor needs it. Then one closing CTA scene. Each scene's on_screen_text is a 2-3 word label of what "
            f"goes in (e.g. \"{secs[2] if len(secs) > 2 else 'Booking form'}\"). It costs about {biz.get('cost')} with us (our sample "
            "price). No invented clients, reviews, traffic or results, and no claim about how many sites we have built.")


def angle(biz: dict) -> str:
    """Brief for the script writer: this exact sample site, nothing invented."""
    if biz.get("build"):
        return build_angle(biz)
    secs = list(biz.get("sections") or [])
    return (f"We Built This: a SAMPLE concept website Offdefault built for a made-up {biz.get('kind', 'small business')} called "
            f"\"{biz.get('name')}\" in {biz.get('city')} (fictional, not a client; say it is a sample/concept site). "
            f"The site's sections, in order: {', '.join(secs)}. Built in {biz.get('built_in')}; a site like this costs "
            f"about {biz.get('cost')} with us (our sample price). Write ONE scene per site section, in that order "
            f"({len(secs)} scenes), each scene saying what that section does for the business, then one closing CTA scene. "
            f"Each scene's on_screen_text is a 2-3 word label of what was built (e.g. \"{secs[2] if len(secs) > 2 else 'Booking form'}\", "
            f"\"Built in {biz.get('built_in')}\", \"{biz.get('cost')}\"). No invented clients, reviews, traffic or results.")


# ---------------------------------------------------------------- the page

_FONTS = """@font-face{font-family:"Space Grotesk";src:url(fonts/SpaceGrotesk.ttf);font-weight:300 700}
@font-face{font-family:"Instrument Serif";src:url(fonts/InstrumentSerif-Italic.ttf);font-style:italic}"""
# Forced on every page (ours or the model's) so the reel's scroll maths always holds.
_FRAME = (f"html,body{{margin:0;width:1280px;overflow:hidden}}section{{height:{SECTION_H}px!important;overflow:hidden!important;"
          "box-sizing:border-box!important}")

PROMPT = """You are Offdefault's web designer. Build a beautiful, modern homepage for this SAMPLE (fictional) business,
as a concept site for a "We Built This" reel. Desktop design, exactly 1280px wide.

THE BUSINESS: {name}, a {kind} in {city}. Tagline idea: {tagline}. Offerings: {items}.
Brand colours: background {bg}, text {ink}, accent {accent}.

Rules: ONE self-contained HTML file. Inline <style> only. NO <script>, NO <link>, NO @import, NO external fonts or
images, NO http urls anywhere: use gradients, shapes and inline SVG icons. Fonts: font-family "Space Grotesk" for text,
"Instrument Serif" (italic) for display accents, then sans-serif.
Exactly {n} <section> elements, one per item below and in this order, each exactly 1000px tall, nothing outside them
except a tiny footer: {sections}. The nav bar sits inside the first section. A form section shows real-looking fields
and a button. Reviews/testimonials, if any, are marked [sample]. Never invent prices, awards or reviews.
Footer text: "Concept site by Offdefault". Return only the HTML, starting with <!doctype html>."""


def _e(x) -> str:
    return _h.escape(str(x or ""))


def _icon(c: str) -> str:
    return (f'<svg width="44" height="44" viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round">'
            '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.6 2.6L16 9.5"/></svg>')


def _section(i: int, name: str, b: dict) -> str:
    c = b.get("colors") or {}
    bg, ink, acc = c.get("bg", "#FAFAF7"), c.get("ink", "#151515"), c.get("accent", "#4C8DFF")
    items = [str(x) for x in (b.get("items") or ["Signature", "Classic", "Seasonal", "Special"])][:4]
    low = name.lower()
    alt = "#FFFFFF" if i % 2 else bg
    h2 = f'<p class="k">{i + 1:02d} / {_e(name)}</p>'
    if i == 0:
        nav = "".join(f"<span>{_e(s)}</span>" for s in (b.get("sections") or [])[1:5])
        return (f'<section style="background:radial-gradient(circle at 78% 38%,{acc}33,transparent 46%),{bg}">'
                f'<nav><b>{_e(b.get("name"))}</b><div>{nav}</div><a class="btn sm">Book now</a></nav>'
                f'<div class="hero"><p class="k">{_e(b.get("kind"))} · {_e(b.get("city"))}</p>'
                f'<h1>{_e(b.get("tagline") or b.get("name"))}</h1>'
                f'<p class="lead">Welcome to {_e(b.get("name"))}. Everything you need, one tap away.</p>'
                f'<a class="btn">Book a visit</a> <a class="btn ghost">See {_e((b.get("sections") or ["", "more"])[1]).lower()}</a></div>'
                f'<div class="blob" style="background:linear-gradient(140deg,{acc},{ink})"></div></section>')
    if any(k in low for k in ("form", "book", "appoint", "reserve", "order", "trial", "request")):
        opts = "".join(f"<span class='chip'>{_e(x)}</span>" for x in items)
        return (f'<section style="background:{ink};color:{bg}">{h2}<h2>{_e(name)}</h2><div class="form">'
                f'<label>Your name<div class="in">Priya</div></label><label>Phone<div class="in">+91 ·····</div></label>'
                f'<label>Date<div class="in">Saturday, 10:30 am</div></label><label>What for?<div class="opts">{opts}</div></label>'
                f'<a class="btn" style="width:100%;text-align:center">Confirm booking</a>'
                f'<p class="note">You get a WhatsApp confirmation in seconds.</p></div></section>')
    if any(k in low for k in ("gallery", "lookbook", "before", "rides", "clinic", "day with", "work")):
        tiles = "".join(f'<div class="tile" style="background:linear-gradient({40 + 50 * k}deg,{acc},{ink if k % 2 else bg})"></div>'
                        for k in range(6))
        return f'<section style="background:{alt}">{h2}<h2>{_e(name)}</h2><div class="tiles">{tiles}</div></section>'
    if any(k in low for k in ("review", "result", "teacher", "coach")):
        cards = "".join(f'<div class="card"><p class="q">"A lovely experience, would come back."</p><p class="who">Sample review [sample]</p></div>'
                        for _ in range(3))
        return f'<section style="background:{alt}">{h2}<h2>{_e(name)}</h2><div class="grid3">{cards}</div></section>'
    if any(k in low for k in ("visit", "contact", "find")):
        return (f'<section style="background:{alt}">{h2}<h2>{_e(name)}</h2><div class="visit">'
                f'<div class="map" style="background:repeating-linear-gradient(45deg,{bg},{bg} 22px,{acc}22 22px,{acc}22 44px)">'
                f'<div class="pin" style="background:{acc}"></div></div><div><p class="big">{_e(b.get("city"))}</p>'
                f'<p>Open daily · 8 am to 9 pm</p><p>Call or WhatsApp anytime</p><a class="btn">Get directions</a>'
                f'<p class="foot">Concept site by Offdefault</p></div></div></section>')
    cards = "".join(f'<div class="card">{_icon(acc)}<h3>{_e(x)}</h3><p>Made with care, every single time.</p>'
                    f'<a class="more">Learn more →</a></div>' for x in items)
    return f'<section style="background:{alt}">{h2}<h2>{_e(name)}</h2><div class="grid2">{cards}</div></section>'


def template_html(b: dict) -> str:
    c = b.get("colors") or {}
    bg, ink, acc = c.get("bg", "#FAFAF7"), c.get("ink", "#151515"), c.get("accent", "#4C8DFF")
    secs = [str(s) for s in (b.get("sections") or ["Home", "Services", "Booking form", "Gallery", "Visit us"])][:6]
    css = f"""{_FONTS}
*{{box-sizing:border-box}}body{{font-family:"Space Grotesk",sans-serif;color:{ink};background:{bg}}}{_FRAME}
section{{padding:90px 110px;position:relative}}
nav{{display:flex;align-items:center;justify-content:space-between;font-size:22px;margin-bottom:120px}}
nav b{{font-size:30px}}nav div{{display:flex;gap:40px;opacity:.7}}
.k{{font-size:18px;letter-spacing:4px;text-transform:uppercase;opacity:.6;margin:0 0 24px}}
.hero{{max-width:700px;position:relative;z-index:1}}
h1{{font-family:"Instrument Serif",serif;font-style:italic;font-weight:400;font-size:104px;line-height:1;margin:0 0 30px}}
h2{{font-size:72px;letter-spacing:-2px;margin:0 0 60px}}.lead{{font-size:28px;opacity:.75;margin:0 0 50px;line-height:1.4}}
.btn{{display:inline-block;background:{acc};color:#fff;font-weight:700;font-size:24px;padding:22px 40px;border-radius:999px}}
.btn.sm{{font-size:18px;padding:14px 26px}}.btn.ghost{{background:transparent;color:{ink};border:2px solid {ink}}}
.blob{{position:absolute;right:90px;top:250px;width:440px;height:560px;border-radius:220px 220px 40px 40px;opacity:.9}}
.grid2{{display:grid;grid-template-columns:1fr 1fr;gap:34px}}.grid3{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:30px}}
.card{{background:#fff;border:1px solid {ink}18;border-radius:28px;padding:40px;box-shadow:0 20px 50px {ink}14}}
.card h3{{font-size:32px;margin:20px 0 10px}}.card p{{font-size:21px;opacity:.65}}.more{{color:{acc};font-weight:700;font-size:20px}}
.q{{font-family:"Instrument Serif",serif;font-style:italic;font-size:36px!important;opacity:1!important;line-height:1.2}}
.who{{font-size:18px!important}}
.form{{background:{bg};color:{ink};border-radius:32px;padding:50px;max-width:760px;display:grid;gap:26px;font-size:20px}}
.in{{margin-top:10px;border:2px solid {ink}22;border-radius:16px;padding:18px 22px;font-size:24px;background:#fff}}
.opts{{margin-top:12px;display:flex;gap:12px;flex-wrap:wrap}}.chip{{border:2px solid {acc};color:{acc};border-radius:999px;padding:10px 18px;font-weight:600}}
.chip:first-child{{background:{acc};color:#fff}}.note{{margin:0;opacity:.6;font-size:18px}}
.tiles{{display:grid;grid-template-columns:repeat(3,1fr);gap:24px}}.tile{{height:300px;border-radius:26px}}
.visit{{display:grid;grid-template-columns:1.2fr 1fr;gap:60px;align-items:center;font-size:26px}}
.map{{height:560px;border-radius:30px;position:relative}}.pin{{position:absolute;left:46%;top:40%;width:54px;height:54px;border-radius:50% 50% 50% 0;transform:rotate(-45deg)}}
.big{{font-size:64px;font-weight:700;margin:0 0 20px}}.foot{{margin-top:70px;font-size:18px;opacity:.5}}"""
    body = "".join(_section(i, s, b) for i, s in enumerate(secs))
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{_e(b.get("name"))}</title>'
            f"<style>{css}</style></head><body>{body}</body></html>")


def sanitize(raw: str) -> str:
    """The model's page with every network/script path removed. '' when it isn't a usable page."""
    m = re.search(r"<!doctype html.*</html>", raw or "", re.S | re.I)
    if not m:
        return ""
    s = m.group(0)
    s = re.sub(r"<script\b.*?</script\s*>", "", s, flags=re.S | re.I)
    s = re.sub(r"<script\b[^>]*>?", "", s, flags=re.I)  # unclosed
    s = re.sub(r"<(link|meta|base|iframe|object|embed)\b[^>]*>", lambda x: x.group(0) if re.match(r"<meta\s+charset", x.group(0), re.I) else "", s, flags=re.I)
    s = re.sub(r"@import[^;]*;?", "", s, flags=re.I)
    s = re.sub(r"\son\w+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", s, flags=re.I)
    s = re.sub(r"\s(src|srcset|href|xlink:href|action|poster|xmlns(:\w+)?)\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)",
               lambda x: "" if re.search(r"(https?:|//|javascript:|data:)", x.group(3), re.I) or x.group(1).startswith("xmlns") else x.group(0),
               s, flags=re.I)
    s = re.sub(r"url\(\s*['\"]?\s*(https?:|//|data:)[^)]*\)", "none", s, flags=re.I)
    s = re.sub(r"https?://[^\s\"'()<>]*", "#", s, flags=re.I)
    if "<body" not in s.lower() or "<section" not in s.lower() or len(s) < 1500:
        return ""
    style = f"<style>{_FONTS}{_FRAME}</style>"
    return re.sub(r"</head>", style + "</head>", s, count=1, flags=re.I) if re.search(r"</head>", s, re.I) else s.replace("<body", style + "<body", 1)


def site_html(biz: dict, out_dir: Path) -> Path:
    """Write the sample business's concept site and return its path. Never raises (last resort: the template)."""
    out_dir = Path(out_dir)
    path = out_dir / f"site-{_slug(str(biz.get('name') or 'sample')) or 'sample'}.html"
    page = ""
    try:
        from diablo import llm

        c = biz.get("colors") or {}
        secs = [str(s) for s in (biz.get("sections") or [])] or ["Home", "Services", "Booking form", "Gallery", "Visit us"]
        prompt = PROMPT.format(name=biz.get("name"), kind=biz.get("kind"), city=biz.get("city"), tagline=biz.get("tagline", ""),
                               items=", ".join(map(str, biz.get("items") or [])), bg=c.get("bg", "#FAFAF7"),
                               ink=c.get("ink", "#151515"), accent=c.get("accent", "#4C8DFF"), n=len(secs), sections=" | ".join(secs))
        page = sanitize(llm.ask(prompt, max_tokens=8000))
        if not page:
            log.warning("showcase site: model page unusable, using the template")
    except Exception as e:  # noqa: BLE001
        log.warning("showcase site: model failed (%s), using the template", e)
        page = ""
    for attempt in (page, None):
        try:
            text = attempt or template_html(biz)
            out_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            return path
        except Exception as e:  # noqa: BLE001
            log.warning("showcase site write failed: %s", e)
    try:  # bare minimum, still a page
        path = out_dir / "site-sample.html"
        path.write_text("<!doctype html><html><head><meta charset='utf-8'></head><body><section>Sample</section></body></html>",
                        encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        log.warning("showcase site: could not write anything: %s", e)
    return path
