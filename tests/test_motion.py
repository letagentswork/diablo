"""Motion-graphics props are built correctly from a script and voice timings."""
from diablo.production import motion


def test_build_props_marks_accents_and_cta():
    script = {"scenes": [
        {"narration": "Your agents find clients.", "section": "the hook", "counter": "AGENTS 3", "accent": ["agents"],
         "visual": {"type": "agents", "count": 3, "label": "hq"}},
        {"narration": "It costs nothing.", "section": "the hook", "counter": "COST $0", "accent": ["nothing"],
         "visual": {"type": "bogus"}},
        {"narration": "Comment LEADS.", "section": "your turn", "counter": "DM", "accent": [], "visual": {"type": "terminal"}},
    ]}
    words = [("Your", 0), ("agents", 0), ("find", 0), ("clients.", 0), ("It", 1), ("costs", 1), ("nothing.", 1), ("Comment", 2), ("LEADS.", 2)]
    voiced = {"durations": [1.5, 1.2, 1.0], "total": 4.1,
              "words": [{"word": w, "start": i * 0.4, "end": i * 0.4 + 0.3, "scene": sc} for i, (w, sc) in enumerate(words)]}
    p = motion.build_props(script, voiced, "LEADS", "voice.wav")
    assert [w["w"] for w in p["words"] if w.get("accent")] == ["agents", "nothing."]
    assert p["beats"][1]["visual"]["type"] == "orbit"          # unknown type falls back to Orbit
    assert p["beats"][2]["visual"] == {"type": "cta", "keyword": "LEADS"}  # last scene is always the CTA
    assert (p["beats"][0]["first"], p["beats"][0]["last"]) == (0, 3)
    assert p["beats"][1]["start"] == 1.5 and p["duration"] == 4.1


def test_sfx_kit(tmp_path):
    motion.write_sfx(tmp_path)
    assert (tmp_path / "pop.wav").stat().st_size > 1000 and (tmp_path / "whoosh.wav").stat().st_size > 1000


def test_themes_alternate(tmp_path, monkeypatch):
    from diablo import db as dbmod
    from diablo.production import produce

    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    picked = []
    with dbmod.connect() as db:
        for i in (1, 2, 3):
            db.execute("INSERT INTO reels (id, topic_id, keyword, status, created_at) VALUES (?,1,'K','scripted',?)", (i, dbmod.now()))
            reel = db.execute("SELECT * FROM reels WHERE id=?", (i,)).fetchone()
            t = produce.pick_theme(db, reel)
            db.execute("UPDATE reels SET production_json=? WHERE id=?", (dbmod.to_json({"theme": t}), i))
            picked.append(t)
        db.execute("INSERT INTO reels (id, topic_id, keyword, status, parent_id, created_at) VALUES (4,1,'K','variant_planned',2,?)", (dbmod.now(),))
        variant = produce.pick_theme(db, db.execute("SELECT * FROM reels WHERE id=4").fetchone())
    assert picked == ["dark", "light", "dark"]
    assert variant == "light"  # same theme as its parent
