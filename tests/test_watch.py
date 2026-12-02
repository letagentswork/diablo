"""claude-video's watch (vendored): key frames read from its report; the reel lab uses it when Gemini's video
model is busy."""
import json
import types

from diablo import llm, telegram, watch


def test_frames_are_read_from_the_watch_report(tmp_path, monkeypatch):
    f1, f2 = tmp_path / "frame_0001.jpg", tmp_path / "frame_0002.jpg"
    f1.write_bytes(b"\xff\xd8a")
    f2.write_bytes(b"\xff\xd8b")
    report = f"## Frames\n\n- `{f1}` (t=00:00, reason=scene)\n- `{f2}` (t=01:05, reason=scene)\n- `{tmp_path}/gone.jpg` (t=02:00)\n"
    monkeypatch.setattr(watch.subprocess, "run", lambda *a, **k: types.SimpleNamespace(stdout=report, stderr="", returncode=0))
    assert watch.frames(tmp_path / "v.mp4") == [(0.0, f1), (65.0, f2)]


def test_see_sends_every_frame_in_order_with_the_speech(tmp_path, monkeypatch):
    f1 = tmp_path / "frame_0001.jpg"
    f1.write_bytes(b"\xff\xd8a")
    monkeypatch.setattr(watch, "frames", lambda v, n=10: [(3.0, f1), (9.0, f1)])
    monkeypatch.setattr(telegram, "transcribe", lambda v: "hello hosts")
    seen = {}

    def fake(prompt, system, model, max_tokens, want_json, image=None, chain=None, **k):
        seen.update(prompt=prompt, n=len(image), chain=chain)
        return json.dumps({"summary": "an office of robots"})

    monkeypatch.setattr(llm, "_gemini", fake)
    assert watch.see(tmp_path / "v.mp4", "What is it?") == {"summary": "an office of robots"}
    assert seen["n"] == 2 and "frame 1 at 0:03" in seen["prompt"] and "hello hosts" in seen["prompt"]
    monkeypatch.setattr(watch, "frames", lambda v, n=10: [])
    assert watch.see(tmp_path / "v.mp4", "x") is None
