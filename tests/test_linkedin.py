"""LinkedIn AI Agent (Shion): never posts without the owner's tap, edits need a new tap, pause stops everything,
company pages always go to the owner, no token -> ready-to-paste, 401 told once, prospects deduped, QC flags."""
from datetime import date, datetime

import pytest

from diablo import db as dbmod
from diablo import linkedin as li

IST = li.IST
BRIEF = """# 02. FOUNDER
Sanjay Stephen. Voice: casual.
# 03. IDENTITIES
## Identity 03 — OFFDEFAULT
Technology studio.
## Identity 01 — Personal Brand
Founder hub.
# 06. PILLARS AND TRANSPARENCY
GREEN routine.
# 12. OFFDEFAULT ICP
SMEs 10-200 staff.
# 15. STAYEDGE ICP
Starter Growth Rs 4,999/month.
# 19. OUTREACH
Hey [Name]
"""


@pytest.fixture(autouse=True)
def mem(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    with dbmod.connect():
        pass
    sent = []
    monkeypatch.setattr(li.telegram, "send", lambda text, buttons=None: sent.append((str(text), buttons)))
    monkeypatch.setattr(li, "brief", lambda: BRIEF)
    monkeypatch.setattr(li, "_dispatch", lambda topic: True)
    return sent


def make(pid="1208p", ident="personal", day="2026-12-08", time="09:00", text="A useful post.", **kw):
    p = {"id": pid, "identity": ident, "day": day, "time": time, "hook": text, "text": text, "flags": [],
         "status": "draft", "hash": li._hash(text), "approved_hash": "", "reviewed": True, **kw}
    return li.save_post(p)


AT = datetime(2026, 12, 8, 9, 30, tzinfo=IST)


def test_brief_sections_pick_the_right_identity():
    part = li.brief_for("offdefault", BRIEF)
    assert "Technology studio" in part and "SMEs 10-200" in part and "Founder hub" not in part
    assert "Sanjay Stephen" in part  # founder + transparency always included


def test_nothing_is_posted_without_approval(mem, monkeypatch):
    calls = []
    monkeypatch.setattr(li, "_api_post", lambda text: calls.append(text) or {"url": "https://x"})
    monkeypatch.setenv("LINKEDIN_TOKEN", "t")
    make()
    assert li.publish(AT) == 0 and not calls and li.get_post("1208p")["status"] == "draft"
    li.approve("1208p")
    assert li.publish(AT) == 1 and calls == ["A useful post."]
    assert li.get_post("1208p")["status"] == "posted"


def test_edit_after_approval_needs_a_new_tap(monkeypatch):
    calls = []
    monkeypatch.setattr(li, "_api_post", lambda text: calls.append(text) or {"url": ""})
    monkeypatch.setenv("LINKEDIN_TOKEN", "t")
    make()
    li.approve("1208p")
    li.set_text("1208p", "Owner's new words.")
    assert li.get_post("1208p")["status"] == "draft"
    p = li.get_post("1208p")  # even a silent change to an approved post's text is caught
    p.update(status="approved", approved_hash=li._hash("A useful post."))
    li.save_post(p)
    li.publish(AT)
    assert not calls and li.get_post("1208p")["status"] == "draft"


def test_pause_stops_posting(monkeypatch):
    monkeypatch.setattr(li, "_api_post", lambda text: pytest.fail("posted while paused"))
    monkeypatch.setenv("LINKEDIN_TOKEN", "t")
    make()
    li.approve("1208p")
    li.command("pause")
    assert li.publish(AT) == 0 and li.tick(AT) is None
    li.command("resume")
    assert li.paused() is False


def test_company_pages_always_go_to_the_owner(mem, monkeypatch):
    monkeypatch.setattr(li, "_api_post", lambda text: pytest.fail("pages can't use the member API"))
    monkeypatch.setenv("LINKEDIN_TOKEN", "t")
    make(pid="1208o", ident="offdefault", time="09:00")
    li.approve("1208o")
    li.publish(AT)
    assert li.get_post("1208o")["status"] == "manual_sent"
    text, buttons = mem[-1]
    assert "A useful post." in text and buttons[0][0][1].startswith("https://")


def test_no_token_means_ready_to_paste(mem):
    make()
    li.approve("1208p")
    li.publish(AT)
    assert li.get_post("1208p")["status"] == "manual_sent"


def test_a_401_is_told_once_and_falls_back(mem, monkeypatch):
    from diablo.growth.platforms.base import PlatformError

    def refuse(text):
        raise PlatformError("linkedin", 401, "expired")

    monkeypatch.setattr(li, "_api_post", refuse)
    monkeypatch.setenv("LINKEDIN_TOKEN", "t")
    make()
    make(pid="1208x", text="Second post.")
    li.approve("1208p")
    li.publish(AT)
    li.approve("1208x")
    li.publish(AT)
    told = [t for t, _ in mem if "signed Diablo out" in t]
    assert len(told) == 1
    assert li.get_post("1208p")["status"] == li.get_post("1208x")["status"] == "manual_sent"


def test_missed_days_are_not_posted_late(monkeypatch):
    make(day="2026-12-07")
    li.approve("1208p")
    li.publish(AT)
    assert li.get_post("1208p")["status"] == "missed"


def test_quality_check_flags_invented_numbers_and_stories():
    f = li.check("We helped 37 hosts get 212% more bookings.", "stay", BRIEF)
    assert any("numbers not in the brief" in x for x in f) and any("personal story" in x for x in f)
    assert li.check("5 mistakes hosts make with listing titles.", "stay", BRIEF) == []
    assert any("price" in x for x in li.check("Starter is Rs 4,999/month.", "stay", BRIEF))
    assert any("pre-launch" in x for x in li.check("SnoutSync is available now!", "snout", BRIEF))


def test_approve_all_skips_flagged_drafts():
    make(pid="a")
    make(pid="b", flags=["numbers not in the brief: 37"])
    li.command("okall:20261208")
    assert li.get_post("a")["status"] == "approved" and li.get_post("b")["status"] == "draft"


def test_plan_writes_drafts_and_review_sends_them(mem, monkeypatch):
    monkeypatch.setattr(li.llm, "ask_json", lambda prompt, **k: {"posts": [
        {"hook": "Hook", "text": "**Bold** idea.\nLine two.", "pillar": "AI"} for _ in range(5)]})
    monkeypatch.setattr("diablo.pa.notes_text", lambda: "")
    li.command("pages off")  # the original plan: one account per identity
    msg = li.plan(datetime(2026, 12, 7, 8, 0, tzinfo=IST))
    ps = li.posts()
    assert "drafts written" in msg and ps and all(p["status"] == "draft" for p in ps)
    assert all("**" not in p["text"] for p in ps)
    assert {p["identity"] for p in ps} == set(li.IDENTITIES)
    assert li.review(datetime(2026, 12, 7, 8, 0, tzinfo=IST)) == sum(p["day"] == "2026-12-07" for p in ps)
    assert li.plan(datetime(2026, 12, 7, 9, 0, tzinfo=IST)).startswith("LinkedIn: nothing new")


def _activity(d):  # a LinkedIn post id made on that day (ids hold the time)
    return int(d.timestamp() * 1000) << 22


def test_real_people_and_posts_asking_for_help_then_the_lead_pipeline(mem, monkeypatch):
    """16 Dec: cards said "Find: Founder" with no person, so he sent 0 requests. Fake people only (public repo)."""
    from datetime import timedelta, timezone

    from diablo import outreach, reach

    now = datetime(2026, 12, 16, 11, 0, tzinfo=IST)
    fresh, old = _activity(datetime(2026, 12, 10, tzinfo=IST)), _activity(datetime(2026, 6, 1, tzinfo=IST))
    hits = [
        {"title": "Looking for a web developer", "url": f"https://www.linkedin.com/posts/asha-testperson-1a2b3c_web-activity-{fresh}-x",
         "text": "I run a design firm and need a website"},
        {"title": "Old ask", "url": f"https://www.linkedin.com/posts/omar-oldpost_web-activity-{old}-x", "text": "need a website"},
        {"title": "Ravi Example", "url": "https://linkedin.com/in/ravi-example-99", "text": "Founder, Example Logistics"},
        {"title": "Junk", "url": "https://junk.example/page", "text": "x"}]
    monkeypatch.setattr(reach, "search", lambda q, ch="web", limit=5: hits)
    prompts = []

    def brain(prompt, **k):
        prompts.append(prompt)
        return {"prospects": [
            {"n": 2, "name": "Ravi Example", "who": "Founder", "org": "Example Logistics", "why_them": "runs a logistics firm",
             "why_buy": "less manual work", "score": 9, "note": "Hi Ravi, we charge just Rs 5000", "hello": "Hi Ravi, thanks!"},
            {"n": 1, "name": "Asha Testperson", "who": "Owner", "org": "", "why_them": "asked for a web developer",
             "why_buy": "gets the site she asked for", "score": 7, "note": "Hi Asha, saw your post.",
             "hello": "Hi Asha, thank you for connecting!", "inmail": "Your website\n\nHi Asha"},
            {"n": 2, "name": "Invented Nobody", "who": "CEO", "note": "Hi"}, {"n": 9, "name": "Out Of Range", "note": "Hi"}]}

    monkeypatch.setattr(li.llm, "ask_json", brain)
    li._put("li:prospect_for", "offdefault")
    assert "2 new people" in li.find_prospects(now)
    assert "omar-oldpost" not in prompts[0] and "junk" not in prompts[0].lower()
    assert "no new people" in li.find_prospects(now)  # never the same person twice
    ps = {p["name"]: p for p in li.prospects()}
    assert set(ps) == {"Asha Testperson", "Ravi Example"} and "5000" not in ps["Ravi Example"]["note"]

    assert li.command("connect") == ""  # the one asking for help comes first
    text, buttons = mem[-1]
    flat = {t: d for row in buttons for t, d in row}
    assert "Asha Testperson" in text and "Why them" in text and "Why they'd buy" in text
    assert flat["🔗 2. Open profile"] == "https://www.linkedin.com/in/asha-testperson-1a2b3c"
    assert flat["📋 1. Copy note"].startswith("copy:Hi Asha")
    pid = ps["Asha Testperson"]["id"]
    li.command(f"inmail:{pid}")
    assert "Your website" in mem[-1][0]
    li.command(f"sent:{pid}")
    assert "Ravi Example" in mem[-1][0]
    assert li.accepted_check(datetime.now(IST)) == 0  # sent today: ask from tomorrow
    assert li.accepted_check(datetime.now(IST) + timedelta(days=1)) == 1 and f"li:acc:{pid}" in str(mem[-1][1])

    assert li.command(f"acc:{pid}") == ""  # accepted -> the normal lead pipeline
    assert "is now a lead" in mem[-1][0] and "thank you for connecting" in mem[-1][0]
    outreach.board()
    assert "Accepted on LinkedIn" in mem[-1][0]
    lid = next(d for row in mem[-1][1] for _, d in row if d.startswith("lead:hello:")).split(":")[2]
    outreach.command(f"sent:{lid}")
    later = datetime.now(timezone.utc).replace(hour=6) + timedelta(days=4)
    assert "1 reminders" in outreach.tick(later)
    assert "linkedin.com/in/asha" in str(mem[-1][1]) and "wa.me" not in str(mem[-1][1])


def test_requests_nobody_accepted_are_closed(mem):
    li._put("li:prospect:a1", {"id": "a1", "name": "Ravi Example", "for": "stay", "status": "contacted",
                               "profile": "https://www.linkedin.com/in/ravi", "sent_at": "2026-11-01"})
    assert li.accepted_check(datetime(2026, 12, 16, 18, 0, tzinfo=IST)) == 0
    assert li._get("li:prospect:a1")["status"] == "closed"


def test_every_company_hunts():
    assert set(li.PEOPLE) == set(li.ASKS) == set(li.PROSPECT_DEFAULT.split(",")) == set(li.IDENTITIES) - {"personal"}


def test_copy_button_is_a_telegram_copy_button():
    from diablo import telegram

    assert '"copy_text": {"text": "Hi Asha"}' in telegram._keyboard([[("Copy", "copy:Hi Asha")]])


def test_first_tick_opens_the_office_and_starts_a_plan(mem, monkeypatch):
    started = []
    monkeypatch.setattr(li, "_dispatch", lambda topic: started.append(topic) or True)
    li.tick(datetime(2026, 12, 7, 8, 0, tzinfo=IST))
    assert any("New company: LinkedIn AI Agent" in t for t, _ in mem)
    assert started == ["plan"]
    li.tick(datetime(2026, 12, 7, 8, 30, tzinfo=IST))
    assert started == ["plan"]


def test_token_expiry_reminders(mem, monkeypatch):
    monkeypatch.setenv("LINKEDIN_TOKEN", "t")
    monkeypatch.setenv("LINKEDIN_TOKEN_EXPIRES", "2026-12-15")
    li.token_reminder(datetime(2026, 12, 7, 9, 0, tzinfo=IST))
    li.token_reminder(datetime(2026, 12, 8, 9, 0, tzinfo=IST))
    li.token_reminder(datetime(2026, 12, 13, 9, 0, tzinfo=IST))
    assert sum("sign-in for Diablo ends" in t for t, _ in mem) == 2
    assert li._token_ok(datetime(2026, 12, 16, 9, 0, tzinfo=IST)) is False


def test_tap_routing_reaches_the_module():
    from diablo import telegram

    assert telegram.text_action("/li plan") == {"type": "li", "arg": "plan"}
    assert date(2026, 12, 7).weekday() == 0


def test_pages_on_profile_intros_first_then_client_posts(mem, monkeypatch):
    prompts = []
    monkeypatch.setattr(li.llm, "ask_json", lambda prompt, **k: prompts.append(prompt) or {"posts": [
        {"hook": "Hook", "text": f"Post {len(prompts)}.", "pillar": "AI"}]})
    monkeypatch.setattr("diablo.pa.notes_text", lambda: "")
    li.save_post({"id": "1214o", "identity": "offdefault", "day": "2026-12-14", "time": "10:30", "text": "old",
                  "status": "draft", "hash": "", "approved_hash": "", "reviewed": False})
    assert "company introductions first" in li.plan(datetime(2026, 12, 14, 8, 0, tzinfo=IST))
    ps = sorted((p for p in li.posts() if p.get("on_profile")), key=lambda p: p["day"])
    assert [(p["identity"], p["focus"]) for p in ps] == [(c, "intro") for c in li.COMPANIES]  # Mon-Fri, one each
    assert li.get_post("1214o")["on_profile"] and "INTRODUCTION" in prompts[0]
    assert li.get_post("1")["id"] == "1214o"  # "draft one"
    li.plan(datetime(2026, 12, 21, 8, 0, tzinfo=IST))
    nxt = sorted((p for p in li.posts() if p["day"] >= "2026-12-21"), key=lambda p: p["day"])
    assert {p["focus"] for p in nxt} == {"clients"} and len(nxt) == 5
    sent = []
    monkeypatch.setattr(li.telegram, "send", lambda text, buttons=None: sent.append(str(text)))
    li._manual(ps[0])
    assert "tag it" in sent[-1] and "on your profile" in sent[-1]


def test_invites_client_first_then_growth_paced_20_a_day_100_a_week(mem, monkeypatch):
    monkeypatch.setattr(li, "CLIENT_INVITES", 2)
    for i, name in enumerate(["Acme Test Ltd", "Beta Test Co"]):
        li._put(f"li:prospect:p{i}", {"id": f"p{i}", "company": "Co", "name": name, "who": "Founder", "for": "offdefault",
                                      "why_them": "s", "why_buy": "g", "profile": f"https://www.linkedin.com/in/p{i}", "note": "Hi", "hello": "Hi!", "inmail": "Subject\n\nHi", "status": "new",
                                      "found": f"2026-12-1{i}", "fu": 0})
    assert li.command("connect") == ""
    assert "Possible client" in mem[-1][0] and "InMail" in str(mem[-1][1]) and "Invite 1/20" in mem[-1][0]
    li.command("sent:p0")
    assert "Beta Test Co" in mem[-1][0] and "Invite 2/20" in mem[-1][0]
    li.command("sent:p1")
    assert "Network invite" in mem[-1][0] and "li:gsent:0" in str(mem[-1][1])  # client share used up
    li.command("gsent:0")
    assert li.command("gsent:0") == "Already logged."  # an old card tapped twice counts once
    u = li._invites(datetime.now(IST))
    assert (u["client"], u["growth"]) == (2, 1)
    u["days"][datetime.now(IST).date().isoformat()] = 20
    li._put(f"li:inv:{li._monday(datetime.now(IST).date())}", u)
    assert "Today's 20" in li.command("connect")
    u.update(client=60, growth=40)
    li._put(f"li:inv:{li._monday(datetime.now(IST).date())}", u)
    assert "All 100" in li.command("connect")


def test_profile_post_gets_a_carousel_pdf(mem, monkeypatch, tmp_path):
    from PIL import Image

    from diablo import media
    from diablo.production import carousel

    def render(comp, slides, theme, out, prefix, handle=None):
        out.mkdir(parents=True, exist_ok=True)
        paths = []
        for i, _ in enumerate(slides, 1):
            Image.new("RGB", (108, 135), "white").save(out / f"{prefix}-{i:02d}.jpg")
            paths.append(out / f"{prefix}-{i:02d}.jpg")
        return paths

    monkeypatch.setattr("diablo.config.ROOT", tmp_path)
    monkeypatch.setattr(carousel, "_render_deck", render)
    monkeypatch.setattr(media, "put", lambda f: "ok")
    monkeypatch.setattr(li.llm, "ask_json", lambda prompt, **k: {"keyword": "website", "slides": [
        {"headline": f"Slide {i}"} for i in range(5)]})
    p = li.make_creative(make("1214o", "offdefault", "2026-12-14", on_profile=True, focus="intro"))
    assert p["deck"]["slides"] == 5 and p["deck"]["pdf"].endswith(".pdf")
    assert "Comment WEBSITE" in p["text"] and p["hash"] == li._hash(p["text"])


def test_no_dead_links_or_made_up_experiences():
    pr = {"name": "Ravi Example", "company": "Testco Labs", "for": "offdefault", "post": "https://www.linkedin.com/posts/testco-labs_x",
          "profile": "https://www.linkedin.com/in/testco-labs", "note": "Hi Ravi, enjoyed your recent session.",
          "hello": "Hi Ravi, thank you for connecting! What are you focused on growing this quarter?"}
    r = li._ready(pr)
    assert "search/results/people" in r["profile"] and "Ravi%20Example" in r["profile"]  # posted by the company page
    assert "enjoyed" not in r["note"] and "15-minute call" in r["hello"] and "OFFDEFAULT" in r["hello"]
    ok = {**pr, "profile": "https://www.linkedin.com/in/ravi-example-9", "note": "Hi Ravi, saw your post.", "hello": "Hi Ravi, thanks!"}
    assert li._ready(ok) == ok
