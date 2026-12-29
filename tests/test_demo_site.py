"""Demo sites: the "they opened it" signal and the owner's footer (29 Dec). Invented names and numbers only."""
import json
import shutil
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from diablo import digest, relay, website_agency as wa
from diablo.money import ledger

PAGE = "<!doctype html><html><head></head><body><h1>Hill Test Stay</h1></body></html>"
NOW = datetime(2026, 12, 29, 6, 0, tzinfo=timezone.utc)
ms = lambda d: int(d.timestamp() * 1000)  # noqa: E731


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(relay, "_settings_url", lambda: "https://relay.example.dev")


def lead(stage="contacted", did="ab12cd34", **detail):
    return ledger.upsert_lead("outreach", "offdefault", did, name="Hill Test Stay", contact="90000 12345", stage=stage,
                              detail=json.dumps({"demo": f"https://x.github.io/g/demo/hill-{did}.html",
                                                 "sent_at": NOW.isoformat(), **detail}))


def test_published_page_has_the_signal_and_the_footer(live):
    wa.set_number("+91 90000 12345")
    html = wa.finish(PAGE)
    assert wa.broken_tags(html) == [] and html.index("<h1>") < html.index("Make it yours") < html.index("</body>")
    assert "https://relay.example.dev/seen?d=" in html and "wa.me/919000012345" in html and "calendly.com" in html
    assert "cookie" not in html and "userAgent" not in html


def test_no_relay_no_signal():
    assert wa.with_beacon(PAGE) == PAGE


def test_without_a_number_only_the_booking_link_and_he_is_asked_once():
    html = wa.with_footer(PAGE)
    assert "wa.me" not in html and "calendly.com" in html
    wa.with_footer(PAGE)
    asks = digest.take("task")
    assert len(asks) == 1 and "/mynumber" in asks[0]["text"]
    wa.with_footer(PAGE)
    assert digest.take("task") == []


def test_mynumber_takes_mobiles_only():
    for bad in ("0877 222 3333", "12345", "call me", "+91 90000 12345 <script>"):
        assert "isn't a mobile" in wa.set_number(bad) and wa.public_number() == ""
    assert "Saved: +919000012345" in wa.set_number("90000 12345") and wa.public_number() == "+919000012345"
    assert "+919000012345" in wa.set_number("")
    wa.set_number("off")
    assert wa.public_number() == ""


def test_told_at_the_first_open_and_once_more_on_another_day():
    lead()
    lead(did="ffffffff", stage="won")
    assert wa.demo_ids() == ["ab12cd34"]
    see = lambda d: wa.opened({"ab12cd34": {"n": 1, "last": ms(d)}, "ffffffff": {"last": ms(d)}, "00000000": {"last": 1}})  # noqa: E731
    assert see(NOW - timedelta(minutes=5)) == 0  # before he sent it: that was him
    assert see(NOW + timedelta(hours=1)) == 1 and see(NOW + timedelta(hours=1)) == see(NOW + timedelta(hours=2)) == 0
    t = digest.take("task")[0]
    assert "Hill Test Stay opened their demo" in t["text"] and t["buttons"][0][1].startswith("https://wa.me/919000012345")
    assert "open" not in t["buttons"][0][1]  # the lead is never told that we saw it
    assert see(NOW + timedelta(days=2)) == 1 and "again" in digest.take("task")[0]["text"]
    assert see(NOW + timedelta(days=4)) == 0


def test_a_strange_answer_from_the_worker_is_ignored():
    lead()
    assert wa.opened({"ab12cd34": "x"}) == wa.opened({"ab12cd34": {"last": None}}) == wa.opened({}) == 0


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_the_owners_device_never_counts(live, tmp_path):
    js = wa.with_beacon(PAGE).split("<script>")[1].split("</script>")[0]
    (tmp_path / "t.js").write_text("""
const sent = [], store = {};
globalThis.setTimeout = (f) => f();
globalThis.window = {localStorage: {getItem: (k) => store[k] || null, setItem: (k, v) => { store[k] = v; }}};
globalThis.history = {replaceState() { location.hash = ""; }};
Object.defineProperty(globalThis, "navigator", {value: {sendBeacon: (u) => sent.push(u)}, configurable: true});
globalThis.location = {hash: "", pathname: "/g/demo/hill-ab12cd34.html"};
const run = () => { %s };
run(); console.log(sent.join());
location.hash = "#me"; run(); run(); console.log(sent.length, "hash" + location.hash);
delete store.offdefault_me; location.pathname = "/g/demo/index.html"; run(); console.log(sent.length);
""" % js, encoding="utf-8")
    out = subprocess.run(["node", str(tmp_path / "t.js")], capture_output=True, text=True, timeout=30)
    assert out.stdout.split("\n")[:3] == ["https://relay.example.dev/seen?d=ab12cd34", "1 hash", "1"], out.stderr
