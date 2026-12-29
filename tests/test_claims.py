"""Unproven claims: what counts as "done", what is only a plan, and whose facts prove it. Invented names only."""
import pytest

from diablo import claims
from diablo.money import ledger

KB = "Pilot clinic Happy Paws signed in October.\nWe sell to clinics; no LOI signed yet.\nGoal: 5 paying clinics by March"

CLAIMS = [
    "First LOI signed, move to phase two",
    "Happy Tails signed, plan the visit",           # Happy Paws did, Happy Tails didn't
    "Use the signed Happy Tails LOI in the deck",
    "Send a thank-you note to the signed clinics in Pune",
    "3 clinics signed this week",
    "Blue Lagoon is now a client",
    "We have 12 clients across two cities",
    "Closed two deals on Friday",
    "Blue Lagoon agreed to a pilot",
    "Raised ₹5 lakh from angels",
    "We raised a seed round",
    "Secured Blue Lagoon for the launch",
    "Ask our paying customers for a referral",
    "Partnered with Blue Lagoon for the launch",
    "Pilot is live with Blue Lagoon",
]
FINE = [
    "Happy Paws signed, plan the visit",
    "Draft LOI for three clinics",
    "Get a signed LOI from Happy Tails",
    "No paying customers yet",
    "None of them signed",
    "Happy Tails hasn't signed yet",
    "LOI not signed yet, follow up with Happy Tails",
    "After the LOI is signed, send the welcome pack",
    "Goal: 3 LOIs signed",
    "First paying clinic by Friday",
    "Has Happy Tails signed?",
    "Send the LOI template to Happy Tails",
    "Show a banner to signed-in visitors",
    "Raised the upload limit to 20 MB",
    "Raised a ticket for the broken form",
    "Secured the login endpoint",
    "They won't answer before Monday",
    "Self-funded launch plan",
    "Write 3 posts about listing mistakes",
    "Find 10 paying customers in Tirupati",
    "Turn 2 hosts into paying customers this week",
    "0 paying customers so far",
]


@pytest.mark.parametrize("text", CLAIMS)
def test_claims_are_caught(text):
    assert claims.unproven(text, KB)


@pytest.mark.parametrize("text", FINE)
def test_plans_denials_and_tech_words_pass(text):
    assert not claims.unproven(text, KB)


def test_one_companys_facts_never_prove_anothers(monkeypatch):
    from diablo import companies, pa

    monkeypatch.setattr(companies, "all", lambda: [{"name": "Alpha", "kb": "Blue Lagoon signed"}, {"name": "Beta", "kb": ""}])
    monkeypatch.setattr(pa, "notes_text", lambda: "Green Hill signed on Monday")
    item = {"agent": "diablo", "action": "diablo.proposal", "detail": ""}
    assert not claims.flag({**item, "title": "[Alpha] Welcome pack: Blue Lagoon signed"})
    assert claims.flag({**item, "title": "[Beta] Welcome pack: Blue Lagoon signed"})
    assert not claims.flag({**item, "title": "[Beta] Welcome pack: Green Hill signed"})  # his own note counts for all
    assert not claims.flag({**item, "action": "engineer.ship", "title": "Code fix: signed webhooks, secured"})


def test_the_approve_all_button_counts_only_what_it_approves(monkeypatch):
    from diablo import team, telegram

    ledger.queue_approval("diablo", "nothing.x", "Write the FAQ page", "saves time")
    ledger.queue_approval("diablo", "nothing.x", "Use the signed Blue Lagoon LOI in the deck", "")
    monkeypatch.setattr(claims, "known", lambda: "")
    sent = []
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None: sent.append((str(text), buttons)))
    assert team.send_digest(force=True) == 2
    assert "not confirmed" in sent[0][0] and sent[0][1][0][0][0] == "✅ Approve all (1)"
