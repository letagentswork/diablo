"""Sales lead lists: parsing, scoring from listing facts only, 10 diverse samples, the 100 CSV, the button."""
import csv

import pytest

from diablo import db as dbmod
from diablo import leadlist


@pytest.fixture(autouse=True)
def mem(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    with dbmod.connect():
        pass


def biz(i, cat="Dentist", web="", reviews=60, phone="+91 90000 00000", texts=()):
    return {"name": f"Biz {i}", "category": cat, "address": f"{i} Main Rd, Tirupati", "phone": phone, "website": web,
            "rating": 4.2, "reviews": reviews, "link": f"https://maps.example/{i}", "query": f"{cat.lower()} in Tirupati",
            "review_texts": [{"text": t} for t in texts]}


def test_parse():
    assert leadlist.parse("Tirupati") == {"city": "Tirupati", "full": False, "types": None}
    assert leadlist.parse("tirupati 100: dentist, gym") == {"city": "Tirupati", "full": True, "types": ["dentist", "gym"]}


def test_score_uses_only_listing_facts():
    hot = leadlist.score(biz(1, texts=["They never pick up the call, booking is hard"]))
    assert "no website" in hot["why"] and "website" in hot["sell"] and "WhatsApp booking" in hot["sell"]
    assert "CRM" in hot["sell"]
    social = leadlist.score(biz(2, web="https://facebook.com/biz2", reviews=8))
    assert "social" in social["why"] and social["score"] < hot["score"]
    assert leadlist.score(biz(3, phone=""))["score"] < leadlist.score(biz(3))["score"]


def test_sample_is_diverse_and_skips_chains(monkeypatch):
    found = [biz(i, cat="Dentist") for i in range(6)] + [biz(10 + i, cat="Gym") for i in range(6)] + \
            [biz(20 + i, cat="Hotel") for i in range(6)] + [{**biz(99), "name": "Apollo Clinic"}] + [biz(98, reviews=2)]
    from diablo import maps

    monkeypatch.setattr(maps, "search", lambda q, timeout=900: found)
    sent = {}
    monkeypatch.setattr(leadlist.telegram, "send", lambda text, buttons=None: sent.update(text=str(text), buttons=buttons))
    assert leadlist.run("Tirupati").startswith("sample sent (6")  # max 2 per type x 3 types
    assert "Apollo" not in sent["text"] and "Biz 98" not in sent["text"]
    assert sent["buttons"][0][0][1] == "lead:next:Tirupati" and sent["buttons"][1][0][1] == "leads:full:Tirupati"


def test_full_csv_best_first(monkeypatch, tmp_path):
    from diablo import maps

    found = [biz(i, cat=f"Type{i % 9}", reviews=10 + i) for i in range(140)]
    monkeypatch.setattr(maps, "search", lambda q, timeout=900: found)
    got = {}

    def doc(path, caption=""):
        with open(path, encoding="utf-8-sig") as h:
            got["rows"] = list(csv.DictReader(h))

    monkeypatch.setattr(leadlist.telegram, "send_document", doc)
    assert leadlist.run("Tirupati 100") == "csv sent (100 leads)"
    rows = got["rows"]
    assert len(rows) == 100 and rows[0]["rank"] == "1" and int(rows[0]["score"]) >= int(rows[-1]["score"])
    assert set(rows[0]) >= {"name", "phone", "sell", "why", "maps_link"}


def test_button_starts_the_full_job(monkeypatch):
    calls = []
    monkeypatch.setenv("GITHUB_TOKEN", "x")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")

    class R:
        status_code = 204

    import requests

    monkeypatch.setattr(requests, "post", lambda url, **k: calls.append(k["json"]) or R())
    assert "CSV" in leadlist.start("Tirupati 100")
    assert calls[0]["inputs"] == {"job": "leads", "topic": "Tirupati 100"}


class Page:
    def __init__(self, html, url="http://old.example", status=200):
        self.text, self.url, self.status_code = html, url, status


def test_audit_flags_an_old_site(monkeypatch):
    import requests

    old = "<html><body>Welcome <a href='mailto:info@old.example'>mail</a> Copyright 2015</body></html>"
    monkeypatch.setattr(requests, "get", lambda url, **k: Page(old))
    a = leadlist.audit("old.example", year=2026)
    assert a["status"] == "weak" and a["emails"] == ["info@old.example"]
    assert {"not mobile-friendly", "no WhatsApp button"} <= set(a["issues"])
    assert any("2015" in i for i in a["issues"])

    def boom(url, **k):
        raise requests.ConnectionError()

    monkeypatch.setattr(requests, "get", boom)
    assert leadlist.audit("gone.example")["status"] == "down"


def test_old_site_sells_a_redesign_with_contact():
    x = biz(5, web="http://old.example", phone="090000 12345")
    x["site"] = {"status": "weak", "issues": ["not mobile-friendly", "no https (browsers say 'not secure')",
                                              "no WhatsApp button"], "emails": ["a@old.example"]}
    s = leadlist.score(x)
    assert "website redesign" in s["sell"] and "old website" in s["why"]
    assert s["score"] > leadlist.score(biz(5, web="http://old.example"))["score"]
    assert "needs a redesign" in leadlist.site_line(x)
    assert "https://wa.me/919000012345" in leadlist.contact(x) and "a@old.example" in leadlist.contact(x)


def test_csv_has_website_and_contact_columns(monkeypatch):
    import requests
    from diablo import maps

    found = [biz(i, cat=f"Type{i % 9}", web="http://site.example" if i % 2 else "", reviews=10 + i) for i in range(140)]
    monkeypatch.setattr(maps, "search", lambda q, timeout=900: found)
    monkeypatch.setattr(requests, "get", lambda url, **k: Page("<p>hi</p>"))
    got = {}

    def doc(path, caption=""):
        with open(path, encoding="utf-8-sig") as h:
            got["rows"] = list(csv.DictReader(h))

    monkeypatch.setattr(leadlist.telegram, "send_document", doc)
    leadlist.run("Tirupati 100")
    rows = got["rows"]
    assert set(rows[0]) >= {"whatsapp", "email", "website", "website_check", "sell"}
    with_site = [r for r in rows if r["website"] != "none"]
    assert with_site and all("redesign" in r["website_check"] for r in with_site)
    assert all(r["whatsapp"].startswith("https://wa.me/91") for r in rows)
