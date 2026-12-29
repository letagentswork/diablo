"""One screen before a call: their words, honest questions and answers, his prices only. Made-up businesses."""
from diablo import callbrief, deals, llm, outreach, prices
from test_lead_alerts import lead, sent  # noqa: F401


def test_brief_has_everything_on_one_screen_and_nothing_invented(sent, monkeypatch):
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: {
        "questions": ["Who answers the phone after closing?", "How do you note bookings now?", "Who else decides?"],
        "objections": [{"they": "We have a website already", "you": "We can add the WhatsApp button to it."},
                       {"they": "Does it work?", "you": "Our clients doubled their bookings."}]})
    lid = lead(chat="We miss <calls> in the evening", msg="Hi team, shall I show you a free sample?")
    deals.command("Test Dental: 20k")
    assert outreach.command(f"brief:{lid}") == ""
    text, buttons = sent[-1]
    for part in ("Before you call Test Dental", "miss &lt;calls&gt; in the evening", "free sample", "1. Who answers the phone",
                 "3. Who else decides?", "We can add the WhatsApp button", "What does it cost?", "Next step", "20k"):
        assert part in text
    assert "doubled" not in text and "/price offdefault" in text and len(text) < 3900
    assert f"lead:proposal:{lid}" in str(buttons)
    n = len(sent)
    assert "just sent the brief" in outreach.command(f"brief:{lid}") and len(sent) == n  # a double tap
    prices.command("offdefault website: Rs 12,345 one time")
    assert callbrief.command("test dental") == "" and "• website: Rs 12,345 one time" in sent[-1][0]


def test_brief_without_brains_and_with_a_wrong_name(sent, monkeypatch):
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("busy")))
    lead()
    callbrief.command("Test Dental")
    assert callbrief.QUESTIONS[0] in sent[-1][0] and "We already have someone" in sent[-1][0]
    assert "can't find a lead" in callbrief.command("Tset Dental")
    n = len(sent)
    assert callbrief.command("") == "" and "Which lead?" in sent[-1][0] and "lead:brief:" in str(sent[-1][1]) and len(sent) == n + 1


def test_booking_a_call_offers_the_brief(sent):
    lid = lead()
    outreach.command(f"call:{lid}")
    assert f"lead:brief:{lid}" in str(sent[-1][1])
