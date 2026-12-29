"""The proposal PDF: only the lead's words, our own offer and the owner's prices; to the owner only. Made-up businesses."""
import os
import re
from pathlib import Path

import pytest

from diablo import llm, outreach, prices, proposal, telegram
from diablo.publish import guide_pdf
from test_lead_alerts import lead

GOOD = {"summary": "You run a dental clinic with 2 chairs and miss calls in the evening.",
        "items": [{"title": "Mobile Website", "text": "A page that opens fast on phones. We built this for 40 clinics."},
                  {"title": "WhatsApp Button", "text": "Patients reach you in one tap, like at Zenith Smiles."},
                  {"title": "Enquiry replies", "text": "Every question gets an answer. Ready in 5 days for Rs 9,999."}],
        "steps": ["Tell us what to change.", "Pay 50% by Friday.", "Send us your photos."]}


@pytest.fixture
def out(monkeypatch):
    box = {"sent": [], "docs": [], "pages": [], "prompts": []}
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None: box["sent"].append((str(text), buttons)))
    monkeypatch.setattr(telegram, "send_document", lambda path, caption="": box["docs"].append((Path(path).name, caption)))
    monkeypatch.setattr(guide_pdf, "_print", lambda src, dst: (box["pages"].append(src.read_text(encoding="utf-8")),
                                                               dst.write_bytes(b"%PDF")))
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: box["prompts"].append(p) or GOOD)
    return box


@pytest.mark.parametrize("bad", [
    "It costs Rs 5,000.", "We offer a 20% discount.", "Our clients love it.", "We have helped many clinics.",
    "Trusted by top brands.", "Ready in two weeks.", "It goes live by Friday.", "You get 30 more bookings.",
    "Results are guaranteed.", "Your reviews are bad.", "We partnered with Google.", "Double your bookings.", "Get twice the enquiries.", "Thirty more guests.",
    "Zenith doubled its bookings.", "Ready in no time.", "You will get more customers.", "Grow 10x.", "It works like Taj Dental does."])
def test_claims_nobody_told_us_are_dropped(bad):
    assert proposal.honest(f"You get a simple page. {bad}", "we are a clinic") == "You get a simple page."


def test_their_own_numbers_and_names_stay():
    said = "We have 12 rooms near Lotus Temple"
    assert proposal.honest("You have 12 rooms near Lotus Temple.", said) == "You have 12 rooms near Lotus Temple."
    line = "Guests ask on WhatsApp and Google, and a CRM keeps it all."
    assert proposal.honest(line, "") == line
    assert proposal.honest("You have 2 rooms.", said) == ""  # a piece of a number is not the number


def test_pdf_goes_to_the_owner_with_checked_words_and_no_price_until_set(out):
    lid = lead("Test Dental", chat="We are a dental clinic with 2 chairs, we miss calls <b>evenings</b>", said="x")
    assert outreach.command(f"proposal:{lid}") == ""
    page = out["pages"][0]
    assert out["docs"][0][0] == "offdefault-proposal-test-dental.pdf" and "only you send it" in out["docs"][0][1]
    assert "Proposal for Test Dental" in page and "2 chairs" in page and page.count("To be agreed with you.") == 2
    for invented in ("40 clinics", "Zenith", "9,999", "5 days", "Pay 50", "Friday"):
        assert invented not in page
    assert "Mobile website" in page and "Enquiry replies" in page and "Send us your photos." in page
    text, buttons = out["sent"][-1]
    assert "forward the PDF" in text and "/price offdefault" in text
    assert buttons[0][0][1].startswith("https://wa.me/91") and f"lead:propsent:{lid}" in str(buttons)
    assert "/price" not in buttons[0][0][1]
    assert "just sent the proposal" in outreach.command(f"proposal:{lid}") and len(out["docs"]) == 1  # a double tap


def test_his_prices_are_in_word_for_word(out):
    prices.command("offdefault website: Rs 12,345 <one time>")
    lead("Test Dental")
    assert proposal.command("test dental") == ""
    assert "<td>Website</td><td>Rs 12,345 &lt;one time&gt;</td>" in out["pages"][0]
    assert "12,345" not in out["prompts"][0] and "to be agreed" not in out["sent"][-1][0]


def test_company_notes_reach_the_model_without_prices_and_never_the_page(out, monkeypatch):
    from diablo import companies

    real = companies.all()
    monkeypatch.setattr(companies, "all", lambda: [
        {**c, "kb": "We make websites.\nStarter tier Rs 4,999.\nTarget: 77 leads"} if c["id"] == "offdefault" else c for c in real])
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: out["prompts"].append(p) or {
        **GOOD, "summary": "We plan 77 leads."})
    lead("Test Dental")
    proposal.command("test dental")
    assert "We make websites." in out["prompts"][0] and "4,999" not in out["prompts"][0] and "77" not in out["pages"][0]


def test_a_wrong_name_never_makes_a_proposal_for_someone_else(out):
    a = lead("Lotus Hotel")
    lead("Lotus Clinic")
    outreach.command(f"replied:{a}")  # the lead he marked last must not be the fallback
    assert "can't find a lead" in proposal.command("Lotas Hotel") and not out["docs"]
    assert proposal.command("lotus") == "" and "Which lead?" in out["sent"][-1][0] and not out["docs"]
    assert proposal.command("") == "" and f"lead:proposal:{a}" in str(out["sent"][-1][1]) and not out["docs"]


def test_brains_and_chrome_down_he_still_gets_the_words(out, monkeypatch):
    def no(*a, **k):
        raise RuntimeError("busy")

    monkeypatch.setattr(llm, "ask_json", no)
    monkeypatch.setattr(guide_pdf, "_print", no)
    lead("Test Dental")
    proposal.command("test dental")
    assert not out["docs"] and "A WhatsApp button" in out["sent"][-2][0] and "To be agreed" in out["sent"][-2][0]


def test_a_number_only_chat_has_no_number_as_its_name(out):
    lead("+91 90000 00001")
    proposal.command("+91 90000 00001")
    assert "Proposal for you" in out["pages"][0] and "+91 90000 00001" in out["docs"][0][1]
    text, buttons = out["sent"][-1]
    assert "Hi, thank you" in text and "Hi%2C%20thank" in buttons[0][0][1]


@pytest.mark.skipif(not os.environ.get("REMOTION_BROWSER"), reason="needs a local Chrome")
def test_the_longest_proposal_fits_two_pages(monkeypatch, tmp_path):
    x = outreach._get(lead("A Rather Long Business Name For A Clinic", chat="hello"))
    for i in range(8):
        prices.command(f"offdefault item number {i}: Rs 1{i},000 one time, then a small yearly fee for hosting")
    f = proposal.facts(x)
    w = {"summary": "word " * 80, "items": [{"title": "A title of some length here", "text": "word " * 44}] * 5,
         "steps": ["word " * 24] * 4}
    src, pdf = tmp_path / "p.html", Path(os.environ.get("PROPOSAL_OUT") or tmp_path / "p.pdf")
    src.write_text(proposal.page(x, w, f, "30 December 2026"), encoding="utf-8")
    guide_pdf._print(src, pdf)
    assert 1 <= len(re.findall(rb"/Type\s*/Page\b", pdf.read_bytes())) <= 2
