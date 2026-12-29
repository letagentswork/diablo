"""Two first messages per company: even split, kept on the lead, a winner only with enough data, his tap decides.
Made-up businesses (public repo)."""
import json
from datetime import datetime, timedelta, timezone

from diablo import abtest
from diablo import digest, leadstats, outreach
from diablo.client_room import NEGATIVE, PRICE, clean_message
from test_leadstats import _ids, _rows, add, pool_lead, sent  # noqa: F401


def test_both_openings_survive_the_owners_rules_and_differ():
    for co in abtest.SECOND:
        for demo in ("", "https://example.github.io/demo/x.html") if co == "offdefault" else ("",):
            b = abtest.second(co, "Test Biz", demo)
            assert clean_message(b, "Test Biz", {}) == b and not PRICE.search(b) and not NEGATIVE.search(b)
            assert "Test Biz" in b and len(b.split()) < 80 and b.count("*") >= 2
            assert demo in b
            if co == "offdefault":
                a = outreach.message({"name": "Test Biz"}, demo, "A")
                assert a != b and a == outreach.message({"name": "Test Biz"}, demo) and len(a.split()) > 20
                assert outreach.message({"name": "Test Biz"}, demo, "B") == b


def test_leads_get_a_and_b_in_turn_and_a_card_shown_again_keeps_its_message(sent):
    for i in range(4):
        pool_lead(i, reviews=20 + i)
    outreach.serve("testcity")
    first = json.loads(_rows()[0]["detail"])
    outreach.serve("testcity")
    assert json.loads(_rows()[0]["detail"])["msg"] == first["msg"] and first["ab"] == "A"
    for _ in range(3):
        outreach.command("sent:" + str(_rows()[-1]["id"]))
    assert [json.loads(r["detail"])["ab"] for r in _rows()] == ["A", "B", "A", "B"]
    assert "after closing time" in json.loads(_rows()[1]["detail"])["msg"]


def test_client_room_text_is_a_for_its_company_but_never_in_offdefaults_test():
    assert abtest.assign("snout", {"msg": "written for them"}, "", {}) == "A"
    assert abtest.assign("offdefault", {"msg": "written for them"}, "", {}) == ""
    assert abtest.assign("sol", {}, "", {}) == ""


def test_no_winner_below_the_sample_or_when_it_could_be_luck(sent):
    add(39, ab="A"), add(30, ab="B"), add(9, "replied", ab="B")
    assert abtest.result("offdefault", leadstats.sent_rows())["winner"] == ""  # 39 each
    assert "Not enough data yet (39 and 39 of 40 each)" in leadstats.report()[0]
    add(1, ab="A", ref="x"), add(1, ab="B", ref="x")
    assert abtest.result("offdefault", leadstats.sent_rows())["winner"] == "B"
    assert abtest.luck(1, 40, 4, 40) > 0.05  # 1 against 4 replies is still luck
    assert abs(abtest.luck(0, 40, 6, 40) - 0.0255) < 0.001


def test_the_winner_is_proposed_and_only_his_tap_switches(sent):
    add(40, ab="A"), add(32, ab="B"), add(8, "replied", ab="B")
    now = datetime(2026, 12, 30, 1, 0, tzinfo=timezone.utc)
    assert abtest.task(now) == 1 and abtest.task(now + timedelta(days=1)) == 0
    t = digest.take("task")[0]
    assert "8 replies of 40" in t["text"] and t["buttons"] == [["✅ Use B", "lead:ab:offdefault-B"]]
    assert abtest.pick("offdefault") == ""
    assert outreach.command("stats") == "" and "lead:ab:offdefault-B" in _ids(sent[-1][1])
    assert "every new lead now gets message B" in outreach.command("ab:offdefault-B")
    assert "Already set" in outreach.command("ab:offdefault-B")
    assert abtest.assign("offdefault", {}, "", {}) == "B" and abtest.assign("offdefault", {}, "", {"ab": "A"}) == "A"
    assert "testing both" in outreach.command("ab:offdefault-both") and abtest.pick("offdefault") == ""
