"""Huracan (quality control): catches the 12 Dec misses, redoes once, never blocks on its own failure."""
from diablo import qc


def scene(n, t):
    return {"narration": n, "on_screen_text": t}


REEL_58 = {"caption": "Comment TEMPLATE for the guide.", "scenes": [
    scene("Hyperframes manages exact timeline placement using web tech and clean code.", "Timeline placement"),
    scene("Hyperframes manages exact timeline placement using web tech and clean code!", "Timeline again"),
    scene("Comment TEMPLATE and I will send you the guide.", "Comment TEMPLATE")]}


def test_rules_catch_repeats_placeholders_and_cta_mismatch():
    assert any("say nearly the same" in i for i in qc.rules_script(REEL_58))
    bad = {"caption": "Comment GUIDE now", "scenes": [scene("Hi [Name], the the best tool.", "â€œBest"),
                                                      scene("Comment WORKFLOW for it.", "Comment WORKFLOW")]}
    found = " ".join(qc.rules_script(bad))
    assert "placeholder" in found and "repeated word" in found and "broken characters" in found
    assert "CTA keyword differs" in found


def test_script_redo_fixes_then_clean(monkeypatch):
    script = {"caption": "4 free styles. Comment PROMPT.", "scenes": [scene("Here are 4 free styles.", "4 styles"),
              scene("Type Rembrandt.", "Rembrandt"), scene("Comment PROMPT.", "Comment PROMPT")]}
    calls = []

    def ask_json(prompt, **k):
        calls.append(prompt[:20])
        if "Fix ONLY" in prompt:
            return {"caption": "3 free styles. Comment PROMPT.", "scenes": [scene("Here are 3 free styles.", "3 styles"),
                    scene("Type Rembrandt.", "Rembrandt"), scene("Comment PROMPT.", "Comment PROMPT")]}
        return ({"passed": False, "issues": ["hook promises 4, shows 3 -> say 3"]} if "4 free" in prompt
                else {"passed": True, "issues": []})

    monkeypatch.setattr(qc.llm, "ask_json", ask_json)
    fixed, left = qc.check_script(script)
    assert left == [] and fixed["scenes"][0]["narration"] == "Here are 3 free styles."
    assert fixed["scenes"][1] == script["scenes"][1]


def test_no_brain_still_runs_rules_and_keeps_work(monkeypatch):
    def down(*a, **k):
        raise RuntimeError("No free brain answered")

    monkeypatch.setattr(qc.llm, "ask_json", down)
    fixed, left = qc.check_script(REEL_58)
    assert fixed == REEL_58 and any("nearly the same" in i for i in left)
    text, left = qc.check_text("A clean post about our work.", "LinkedIn post")
    assert text == "A clean post about our work." and left == []


def test_text_fix_that_drops_half_the_post_is_refused(monkeypatch):
    monkeypatch.setattr(qc.llm, "ask_json", lambda p, **k: {"text": "short"} if "Fix ONLY" in p
                        else {"passed": False, "issues": ["typo 'teh' -> 'the'"]})
    text, left = qc.check_text("We built teh agent that answers every lead in a minute, every day.", "post")
    assert text.startswith("We built teh") and left


def test_slides_redo_once_with_fixed_text(monkeypatch, tmp_path):
    renders = []

    def render(slides):
        renders.append([s["headline"] for s in slides])
        return [tmp_path / f"s{i}.jpg" for i in range(len(slides))]

    looks = iter([[{"item": 2, "problem": "headline cut off at the right edge", "field": "headline",
                    "text": "Save 3 hours"}], []])
    monkeypatch.setattr(qc, "review_images", lambda *a, **k: next(looks))
    slides = [{"kind": "cover", "headline": "Cover"},
              {"kind": "point", "number": 1, "headline": "Save three hours every single week with this", "body": "a b c d"}]
    out, paths, left = qc.check_slides(slides, render)
    assert left == [] and len(renders) == 2 and out[1]["headline"] == "Save 3 hours"
    assert out[1]["body"] == "a b c d" and out[1]["number"] == 1  # code never trims words; other keys kept


def test_reel_frames_expect_spoken_words_and_fix_on_screen_text_only():
    scenes = [{"narration": "Type Rembrandt lighting.", "on_screen_text": "Type Rembrant"}]
    assert "spoken caption words: Type Rembrandt lighting." in qc.reel_expect(scenes)[0]
    assert qc.reel_fix(scenes, [{"item": 1, "field": "on_screen_text", "text": "Type Rembrandt"}])
    assert scenes[0] == {"narration": "Type Rembrandt lighting.", "on_screen_text": "Type Rembrandt"}



def test_stats_are_counted():
    qc._stat("reel", "passed"); qc._stat("reel", "redone")
    assert "1 redone" in qc.morning() and "2 checked" in qc.morning()
