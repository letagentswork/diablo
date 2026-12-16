"""Courthouse (founder-skill judges company briefs), Offdefault's AI website agency, shared knowledge, lead tools."""
import json

import pytest

from diablo import companies, courthouse, emailcheck, knowledge, llm, maps, officers, telegram, webtools, website_agency
from diablo import db as dbmod


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "111")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x")
    sent = []
    monkeypatch.setattr(telegram, "_call", lambda method, data, files=None: sent.append((method, data)) or {"ok": True})
    monkeypatch.setattr(webtools, "research", lambda qs, **k: "SEARCH: x\n[1] Rival - https://rival.example\n")
    return sent


def court(monkeypatch, votes, scores, buys, margin=60):
    def brain(p, **k):
        if p.startswith("You are the clerk"):
            return {"name": "PawWalk", "what": "dog walking app", "who": "busy pet parents in Chennai",
                    "sells": "Rs 299/walk", "where": "Chennai", "budget": "Rs 0", "searches": ["dog walking app Chennai"]}
        if "Competitor Scout" in p:
            return {"direct": [{"name": "Rival", "price": "Rs 350", "source": 1}], "gap": "verified walkers"}
        if "board of directors" in p:
            lens = next(l for l in ("Offers", "Monopoly", "Product") if f"ONLY the {l} lens" in p)
            i = ("Offers", "Monopoly", "Product").index(lens)
            return {"score": scores[i], "vote": votes[i], "kill": [f"{lens} risk"], "conditions": [f"{lens} condition"]}
        if "CFO" in p:
            return {"gross_margin_pct": margin, "verdict": "makes money from walk 3"}
        if "consumer panel" in p:
            return {"buyers": [{"who": f"b{i}", "buys": i < buys} for i in range(12)], "top_objections": ["trust"],
                    "best_segment": "working couples"}
        raise AssertionError(p[:80])
    monkeypatch.setattr(llm, "ask_json", brain)


def test_good_idea_is_opened_as_a_company_with_a_team(monkeypatch, setup):
    court(monkeypatch, ["FUND", "FUND IF", "PASS"], [8, 7, 6], buys=6)
    out = courthouse.hear("PawWalk: a dog walking app for busy pet parents in Chennai at Rs 299 a walk")
    c = companies.find("PawWalk")
    assert "GO" in out and c and c["ceo"] and c["goal"] == "First 10 paying customers"
    assert set(officers.active(c["id"])) == set(courthouse.STARTING_TEAM)
    assert officers.get(c["id"], "cro")["inbox"]
    assert any("Board:" in d.get("text", "") for m, d in setup if m == "sendMessage")
    assert courthouse.ideas()[0]["company"] == c["id"]


def test_weak_idea_goes_to_the_vault_with_reasons(monkeypatch):
    court(monkeypatch, ["PASS", "PASS", "FUND IF"], [4, 5, 6], buys=2)
    out = courthouse.hear("PawWalk: a dog walking app for busy pet parents in Chennai at Rs 299 a walk")
    assert "Not yet" in out and "#1" in out and companies.find("PawWalk") is None
    assert "the board did not back it" in courthouse.ideas()[0]["why"][0]
    assert "#1 PawWalk: not yet" in courthouse.vault("")
    assert "Tell me the idea" in courthouse.hear("a shop")


def test_website_agency_finds_no_website_businesses_and_sends_demos(monkeypatch, setup):
    monkeypatch.setattr(maps, "search", lambda qs, **k: [
        {"name": "Smile Dental", "category": "Dentist", "address": "T Nagar, Chennai", "phone": "+91 1", "website": "",
         "rating": 4.8, "reviews": 120, "link": "x"},
        {"name": "Has Site", "category": "Dentist", "address": "Chennai", "phone": "", "website": "https://x.in",
         "rating": 4.1, "reviews": 50, "link": "y"},
        {"name": "Insta Only", "category": "Salon", "address": "Chennai", "phone": "", "website": "https://instagram.com/a",
         "rating": 4.0, "reviews": 3, "link": "z"}])
    monkeypatch.setattr(llm, "ask", lambda p, **k: "<!doctype html><html><body>Smile Dental</body></html>"
                        if "web designer" in p else "Hi Smile Dental, we made you a free demo site.")
    assert website_agency.prospect() == 1 and website_agency.prospect() == 0  # deduplicated
    assert website_agency.make_demos() == []  # off since 5 Dec (owner: no demos, just messages)
    assert website_agency.make_demos(2) == ["Smile Dental"]
    assert any(m == "sendDocument" for m, d in setup)
    assert any("https://wa.me/911?text=" not in d.get("reply_markup", "") and "wa.me/" in d.get("reply_markup", "")
               for m, d in setup if m == "sendMessage") is False  # "+91 1" is too short a number: no button

    assert website_agency.leads("demo_sent_to_owner")[0]["name"] == "Smile Dental"
    assert "Leads found: 1" in website_agency.command("")


def test_officers_get_their_role_playbooks():
    assert knowledge.for_role("cro").startswith("- client-room")
    assert "taste-skill" in knowledge.for_role("cto")
    assert "<b>Founder (the courthouse)</b> (11)" in knowledge.catalog()


def test_email_check_without_the_mail_server(monkeypatch):
    monkeypatch.setattr(emailcheck, "_reacher", lambda e: None)
    monkeypatch.setattr(emailcheck, "_mx", lambda d: ["10 mx.example."] if d == "good.in" else [])
    assert emailcheck.check("nope")["verdict"] == "invalid"
    assert emailcheck.check("a@mailinator.com")["verdict"] == "invalid"
    assert emailcheck.check("a@nomx.in")["verdict"] == "invalid"
    assert emailcheck.check("a@good.in")["verdict"] == "risky"


def test_no_website_filter():
    rows = [{"website": "", "reviews": 9}, {"website": "https://facebook.com/x", "reviews": 9},
            {"website": "https://real.in", "reviews": 9}, {"website": "", "reviews": 1}]
    assert len(maps.without_website(rows)) == 2


def test_client_room_needs_proof_and_7_of_12_votes(monkeypatch, setup):
    from diablo import client_room

    monkeypatch.setattr(webtools, "research", lambda qs, **k: "SEARCH: x\n[1] Hill View Stay - Google reviews +91 98765 43210 - https://maps.example/a\n[2] Weather in Tirupati - https://jobs.example/b\n")

    def brain(p, **k):
        if p.startswith("From this company's knowledge"):
            return {"sells": "Airbnb listing audits", "where": "Tirupati", "price": "Rs 4,999",
                    "searches": {"reviews": ["airbnb tirupati reviews"], "jobs": ["airbnb manager wanted"]}}
        return {"leads": [{"n": 1, "name": "Hill View Stay", "need": "guests say photos look old", "source": 1,
                           "contact": "+91 98765 43210"},
                          {"n": 2, "name": "No Proof Inn", "need": "x", "source": 9},
                          {"n": 3, "name": "Few Votes", "need": "y", "source": 2}],
                "votes": {"1": 9, "2": 12, "3": 8}, "messages": {"1": "Hi, a guest wrote your photos look old..."}}
    monkeypatch.setattr(llm, "ask_json", brain)
    monkeypatch.setattr(maps, "search", lambda qs, **k: [])
    c = companies.find("stay")
    out = client_room.run(c)
    assert [t["name"] for t in out["top"]] == ["Hill View Stay"] and out["top"][0]["proof"] == "https://maps.example/a"
    assert any("Client room" in d.get("text", "") and "Hill View Stay" in d.get("text", "") for m, d in setup if m == "sendMessage")
    assert officers.work_log("stay")[0]["specialist"] == "Client Room"


def test_whatsapp_one_tap_links_and_url_buttons():
    assert telegram.wa_link("+91 98765 43210", "Hi there") == "https://wa.me/919876543210?text=Hi%20there"
    assert telegram.wa_link("98765 43210", "x") == "https://wa.me/919876543210?text=x"
    assert telegram.wa_link("123", "x") is None
    kb = json.loads(telegram._keyboard([[("Send", "https://wa.me/91987"), ("Ok", "ap:1")]]))["inline_keyboard"][0]
    assert kb[0] == {"text": "Send", "url": "https://wa.me/91987"} and kb[1]["callback_data"] == "ap:1"


def test_client_room_whatsapp_button_only_for_a_number_in_the_sources(monkeypatch, setup):
    from diablo import client_room

    monkeypatch.setattr(webtools, "research", lambda qs, **k: "")
    monkeypatch.setattr(maps, "search", lambda qs, **k: [
        {"name": "Hill View Stay", "category": "Homestay", "rating": 3.1, "reviews": 40, "website": "",
         "phone": "+91 98765 43210", "link": "https://maps.example/hv"}])

    def brain(p, **k):
        if p.startswith("From this company's knowledge"):
            return {"sells": "listing audits", "where": "Tirupati", "price": "Rs 4,999", "maps_query": "homestay in Tirupati",
                    "searches": {"reviews": ["x"]}}
        return {"leads": [{"n": 1, "name": "Hill View Stay", "need": "3.1 rating", "source": 90, "contact": "+91 98765 43210"},
                          {"n": 2, "name": "Made Up Lodge", "need": "x", "source": 90, "contact": "+91 99999 11111"}],
                "votes": {"1": 9, "2": 9}, "messages": {"1": "Hi", "2": "Hi"}}
    monkeypatch.setattr(llm, "ask_json", brain)
    out = client_room.run(companies.find("stay"))
    assert [t["name"] for t in out["top"]] == ["Hill View Stay"]  # the second reused lead 1's proof: stays in the room
    kb = [d.get("reply_markup", "") for m, d in setup if m == "sendMessage" and "Client room" in d.get("text", "")][0]
    assert "wa.me/919876543210" in kb and "9999911111" not in kb


def test_client_room_maps_first_with_real_review_quotes(monkeypatch, setup):
    from diablo import client_room

    monkeypatch.setattr(maps, "search", lambda qs, **k: [
        {"name": "Hill View Stay", "category": "Homestay", "address": "Tirupati", "rating": 4.1, "reviews": 80, "website": "",
         "phone": "+91 98765 43210", "link": "https://maps.example/hv",
         "review_texts": [{"stars": 2, "text": "Photos online look nothing like the room, very misleading", "when": "2 weeks ago"}]},
        {"name": "Fine Hotel", "category": "Hotel", "rating": 4.7, "reviews": 900, "website": "https://fine.in", "phone": "",
         "link": "https://maps.example/fh", "review_texts": [{"stars": 5, "text": "Great stay overall here", "when": "1 week ago"}]}])
    seen = {}

    def brain(p, **k):
        if p.startswith("From this company's knowledge"):
            return {"sells": "listing audits", "where": "Tirupati", "price": "Rs 4,999", "maps_queries": ["homestay in Tirupati"]}
        seen["p"] = p
        return {"votes": {"1": 10}, "needs": {"1": "guests say the photos mislead"},
                "messages": {"1": "A guest wrote your photos look nothing like the room..."}}
    monkeypatch.setattr(llm, "ask_json", brain)
    out = client_room.run(companies.find("stay"))
    assert "Fine Hotel" not in seen["p"]  # no visible need: never a candidate
    assert 'review (2*, 2 weeks ago): "Photos online look nothing like the room' in seen["p"]
    t = out["top"][0]
    assert t["name"] == "Hill View Stay" and "maps.example/hv" in t["proof"] and "misleading" in t["proof"]
    kb = [d.get("reply_markup", "") for m, d in setup if m == "sendMessage" and "Client room" in d.get("text", "")][0]
    assert "wa.me/919876543210" in kb


def test_client_room_price_must_come_from_the_notes():
    from diablo import client_room

    notes = "CFO: StayEdge Audit: Rs 4,999 one-time. Full Growth Engine: Rs 14,999 setup."
    assert client_room.checked_price("Rs 4,999 audit / Rs 14,999 growth", notes) == "Rs 4,999 audit / Rs 14,999 growth"
    assert client_room.checked_price("Rs 9,999", notes) == "not set"  # invented
    assert client_room.checked_price("Rs 999", notes) == "not set"  # a piece of a real number isn't the number
    assert client_room.checked_price("", notes) == "not set"


def test_broken_demo_html_is_rebuilt_once_then_dropped(monkeypatch):
    """12 Dec: a demo's icon box missed its </div> and the text collapsed on phones."""
    from diablo import website_agency as wa

    bad = '<!doctype html><html><body><div class="card"><div class="icon"><svg><path d="M0"/></svg><h3>Hi</h3></div></body></html>'
    good = '<!doctype html><html><body><div class="card"><div class="icon"><svg><path d="M0"/></svg></div><h3>Hi</h3></div></body></html>'
    assert wa.broken_tags(bad) and wa.broken_tags(good) == []
    asks = []
    monkeypatch.setattr(wa.llm, "ask", lambda p, **k: asks.append(p) or (bad if len(asks) == 1 else good))
    assert wa.demo_html({"name": "Test Lodge"}) == good and "never closed" in asks[1]
    asks.clear()
    monkeypatch.setattr(wa.llm, "ask", lambda p, **k: asks.append(p) or bad)
    assert wa.demo_html({"name": "Test Lodge"}) == "" and len(asks) == 2
