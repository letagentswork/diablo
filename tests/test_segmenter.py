import json

from diablo import llm
from diablo.growth.veyron_parts import segmenter


def test_clean_drops_bad_short_and_overlapping_cuts():
    cuts = [{"start": 10, "end": 40, "score": 9}, {"start": 30, "end": 60, "score": 5},
            {"start": 100, "end": 105, "score": 10}, {"start": 70, "end": 100, "score": 7}, {"start": "x"}]
    got = segmenter.clean(cuts, duration=120)
    assert [(c["start"], c["end"]) for c in got] == [(10.0, 40.0), (70.0, 100.0)]


def test_run_writes_cut_list(tmp_path, monkeypatch):
    segs = [{"start": 0, "end": 50, "text": "hello"}]
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: {"cuts": [{"start": 5, "end": 35, "score": 8, "hook": "h"}]})
    cuts = segmenter.run(tmp_path / "talk.mp4", tmp_path, segments=segs)
    assert cuts[0]["hook"] == "h"
    assert json.loads((tmp_path / "talk.cuts.json").read_text())[0]["end"] == 35.0
    assert (tmp_path / "talk.cuts.csv").exists()
