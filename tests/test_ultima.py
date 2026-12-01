"""Offline tests for Ultima (LLM, Chrome, GitHub and store HTTP are mocked)."""
import json
import zipfile
from datetime import datetime, timedelta, timezone

import pytest

from diablo import db as dbmod
from diablo import llm
from diablo.money import ledger, ultima
from diablo.money.stores import gumroad, razorpay
from diablo.money import stores
from diablo.publish import guide_pdf, guides


class Resp:
    def __init__(self, status=200, data=None, headers=None):
        self.status_code, self._data, self.headers = status, data or {}, headers or {}

    def json(self):
        return self._data


def _old(days):
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(ultima, "PRODUCTS_DIR", tmp_path / "products")
    for k in ("GUMROAD_TOKEN", "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "PAYHIP_STORE_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(ultima, "_opts", lambda: dict(ultima.DEFAULTS))
    monkeypatch.setattr(guides, "_pdf_url", lambda rid: None)
    monkeypatch.setattr(guides, "provider", lambda: "pages")
    monkeypatch.setattr(guides, "_site_root", lambda: "https://letagentswork.github.io/guides/")
    pages = {}
    monkeypatch.setattr(guides, "_gh_put", lambda path, content, msg: pages.__setitem__(path, content) or True)
    monkeypatch.setattr(ultima, "_gh_put_bytes", lambda path, data, msg: pages.__setitem__(path, data) or True)

    def fake_print(html_path, out):
        pages["pdf_html"] = html_path.read_text(encoding="utf-8")
        out.write_bytes(b"%PDF-1.4 fake")
    monkeypatch.setattr(guide_pdf, "_print", fake_print)
    with dbmod.connect() as db:
        for rid, kw, saves in ((1, "INBOX", 50), (2, "CRM", 40), (3, "LEADS", 5), (4, "NEW", 999)):
            md = tmp_path / f"{rid:04d}-{kw.lower()}.md"
            md.write_text(f"# {kw.title()} agent\nIntro.\n\n## Steps\n1. Do it\n\n```\nPrompt for {kw}\n```\n",
                          encoding="utf-8")
            db.execute("INSERT INTO reels (id, keyword, status, guide_path, script_json, insights_json, posted_at, "
                       "created_at) VALUES (?,?,'posted',?,?,?,?,?)",
                       (rid, kw, str(md), json.dumps({"title": f"{kw} reel", "hook": "h"}),
                        json.dumps({"saved": saves, "shares": 1, "comments": 2}),
                        _old(1 if rid == 4 else 20), dbmod.now()))
    calls = []

    def fake_ask_json(prompt, **kw):
        calls.append(prompt)
        if "package free Instagram guides" in prompt:
            return {"reel_ids": [1, 2], "topic": "Inbox", "title": "Inbox Agent Starter Kit",
                    "positioning": "For solo founders drowning in email.", "contents": ["Inbox triage", "CRM sync"],
                    "price_usd": 12}
        return {"summary": "Two agents that clear your inbox.", "description": "Para.", "bullets": ["Save hours"],
                "faq": [{"q": "Code?", "a": "No."}]}
    monkeypatch.setattr(llm, "ask_json", fake_ask_json)
    return {"pages": pages, "llm": calls, "tmp": tmp_path}


def _built():
    pid = ultima.pick_next_product(force=True)
    ultima.build_product(pid)
    return pid


def test_pick_groups_best_guides_and_skips_fresh_reels(setup):
    cands = ultima.candidates()
    assert [c["reel_id"] for c in cands] == [1, 2, 3]  # reel 4 is too fresh
    pid = ultima.pick_next_product(force=True)
    p = ultima.get_product(pid)
    assert p["title"] == "Inbox Agent Starter Kit" and p["tier"] == "starter"
    assert json.loads(p["source_reel_ids"]) == [1, 2] and p["price_usd"] == 12 and p["price_inr"] == 999
    assert ultima.pick_next_product() is None  # weekly gate
    assert [c["reel_id"] for c in ultima.candidates()] == [3]  # used guides drop out


def test_build_makes_pdf_zip_covers_copy(setup):
    pid = _built()
    p = ultima.get_product(pid)
    assert p["status"] == "built"
    names = zipfile.ZipFile(p["file_path"]).namelist()
    assert "inbox-agent-starter-kit.pdf" in names and "prompts-and-templates.md" in names
    html = setup["pages"]["pdf_html"]
    assert "Starter kit · $12" in html and "Inbox agent" in html and "Crm agent" in html
    from PIL import Image
    folder = ultima.PRODUCTS_DIR / p["slug"]
    assert Image.open(folder / "cover-1280x720.png").size == (1280, 720)
    assert Image.open(folder / "cover-1080x1080.png").size == (1080, 1080)
    assert "Prompt for INBOX" in (folder / "prompts.md").read_text()
    assert "## FAQ" in p["description_md"] and "₹999" in p["description_md"]


def test_launch_without_keys_files_manual_tasks(setup):
    pid = _built()
    aid = ultima.queue_launch(pid)
    a = ledger.pending_approvals()[0]
    assert a["id"] == aid and a["title"] == "Launch 'Inbox Agent Starter Kit' at $12 / ₹999"
    assert "Contents:" in a["detail"] and json.loads(a["payload"]) == {"pid": pid}
    assert ledger.decide(aid, True) == "done"
    tasks = ultima.listing_tasks()
    assert {t["store"] for t in tasks} == {"gumroad", "payhip", "razorpay"}
    assert all(t["task"].startswith("manual upload needed") for t in tasks)
    assert ultima.get_product(pid)["status"] == "approved"
    assert "manual listing" in ultima.morning() and "waiting for store keys" in ultima.morning()
    ultima.complete_listing(next(t["id"] for t in tasks if t["store"] == "payhip"), "https://payhip.com/b/AbCd")
    assert ultima.get_product(pid)["status"] == "listed"
    assert "https://payhip.com/b/AbCd" in setup["pages"]["shop/index.html"]
    cta = ultima.cta_for_reel(1)
    assert cta["url"].startswith("https://payhip.com/b/AbCd?") and "utm_campaign=reel-1" in cta["url"]
    assert cta["text"].startswith("Want the full kit? →")
    assert ultima.cta_for_reel(3) is None


def test_gumroad_create_and_sales_sync(setup, monkeypatch):
    monkeypatch.setenv("GUMROAD_TOKEN", "tok")
    sent = []

    def fake_request(method, url, **kw):
        sent.append((method, url, kw))
        if url.endswith("/files/presign"):
            return Resp(data={"success": True, "upload_id": "u", "key": "k", "file_url": "https://f/x",
                              "parts": [{"part_number": 1, "presigned_url": "https://s3/part1"}]})
        if url == "https://s3/part1":
            return Resp(headers={"ETag": '"abc"'})
        if url.endswith("/files/complete"):
            return Resp(data={"success": True, "file_url": "https://f/x"})
        if url.endswith("/products") and method == "POST":
            return Resp(data={"success": True, "product": {"id": "P1", "short_url": "https://lagw.gumroad.com/l/inbox"}})
        if "/covers" in url:
            return Resp(data={"success": True})
        if url.endswith("/sales"):
            return Resp(data={"success": True, "sales": [
                {"id": "s1", "price": 1200, "currency": "usd", "product_name": "Inbox Agent Starter Kit",
                 "custom_permalink": "inbox-agent-starter-kit", "created_at": _old(1), "utm_campaign": "reel-2"},
                {"id": "s2", "price": 1200, "currency": "usd", "product_name": "Inbox Agent Starter Kit",
                 "created_at": _old(1), "refunded": True}]})
        raise AssertionError(url)
    monkeypatch.setattr(stores.requests, "request", fake_request)
    pid = _built()
    ultima.launch({"pid": pid})
    p = ultima.get_product(pid)
    assert p["status"] == "listed" and json.loads(p["store_urls_json"])["gumroad"] == "https://lagw.gumroad.com/l/inbox"
    body = next(kw["json"] for m, u, kw in sent if u.endswith("/products"))
    assert body["price"] == 1200 and body["files"] == [{"url": "https://f/x"}] and body["custom_permalink"] == p["slug"]
    complete = next(kw["json"] for m, u, kw in sent if u.endswith("/files/complete"))
    assert complete["parts"] == [{"part_number": 1, "etag": "abc"}]
    assert "gumroad" not in {t["store"] for t in ultima.listing_tasks()}
    lines = ultima.sync_sales()
    assert lines == ["Ultima: 2 new gumroad sales"]
    assert ultima.sync_sales() == []  # dedupe
    with dbmod.connect() as db:
        rows = [dict(r) for r in db.execute("SELECT kind, amount, reel_id, ref FROM revenue ORDER BY id")]
    assert rows[0] == {"kind": "sale", "amount": 12.0, "reel_id": 2, "ref": "s1"}
    assert {r["ref"] for r in rows} == {"s1", "s2", "s2:refund"}
    assert ultima.get_product(pid)["sales"] == 1
    assert "2 sales ($12) this week" in ultima.morning()


def test_razorpay_sales(setup, monkeypatch):
    monkeypatch.setenv("RAZORPAY_KEY_ID", "k")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "s")
    monkeypatch.setattr(stores.requests, "request", lambda m, u, **kw: Resp(data={"items": [
        {"id": "pay_1", "amount": 99900, "currency": "INR", "status": "captured", "created_at": 1764400000,
         "notes": {"product": "inbox-agent-starter-kit"}, "description": "Inbox Agent Starter Kit"},
        {"id": "pay_2", "amount": 5000, "currency": "INR", "status": "failed", "created_at": 1764400000}]}))
    sales = razorpay.list_sales(_old(2))
    assert len(sales) == 1 and sales[0]["amount"] == 999.0 and sales[0]["currency"] == "INR"


def test_retire_flops_and_contract(setup, monkeypatch):
    pid = _built()
    with dbmod.connect() as db:
        db.execute("UPDATE products SET status='listed', listed_at=?, store_urls_json=? WHERE id=?",
                   (_old(50), json.dumps({"payhip": "https://payhip.com/b/x"}), pid))
    assert ultima.retire_flops(force=True) == [pid]
    assert ultima.retire_flops(force=True) == []  # already queued
    aid = next(a["id"] for a in ledger.pending_approvals() if a["action"] == "ultima.retire")
    assert ledger.decide(aid, True) == "done" and ultima.get_product(pid)["status"] == "retired"
    title, header, rows = ultima.sheet_tab()
    assert title == "Products" and rows[0][1] == "Inbox Agent Starter Kit"
    assert len(ultima.launch_content(pid)) == 3
    checks = {h["check"]: h["status"] for h in ultima.health()}
    assert checks["ultima.gumroad"] == "amber"
    assert any("waiting for store keys" in line for line in ultima.tick())


def test_pack_after_three_starters(setup):
    with dbmod.connect() as db:
        ultima.ensure_tables(db)
        for i in range(3):
            db.execute("INSERT INTO products (slug, title, tier, price_usd, price_inr, source_reel_ids, status, "
                       "store_urls_json, sales, created_at) VALUES (?,?,'starter',12,999,?,'listed','{}',0,?)",
                       (f"k{i}", f"K{i} Agent Starter Kit", json.dumps([i + 1]), _old(40)))
    pid = ultima.pick_next_product(force=True)
    p = ultima.get_product(pid)
    assert p["tier"] == "pack" and 29 <= p["price_usd"] <= 49 and json.loads(p["source_reel_ids"]) == [1, 2, 3]


def test_reel_from():
    assert stores.reel_from(None, "reel-12") == 12
    assert stores.reel_from("https://letagentswork.github.io/guides/0007-inbox/") == 7
    assert gumroad.configured() is False
