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
    assert sent["buttons"][0][0][1] == "leads:full:Tirupati"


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
