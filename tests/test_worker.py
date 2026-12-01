"""The Cloudflare Worker (diablo/worker/worker.js): Node runs tests/worker_test.mjs, and the deployed script
(with the HQ page baked in) must parse."""
import shutil
import subprocess
from pathlib import Path

import pytest

from diablo import relay

ROOT = Path(__file__).resolve().parents[1]
node = shutil.which("node")


@pytest.mark.skipif(not node, reason="Node.js not installed")
def test_worker_logic():
    r = subprocess.run([node, str(ROOT / "tests" / "worker_test.mjs")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "worker tests passed" in r.stdout


@pytest.mark.skipif(not node, reason="Node.js not installed")
def test_deployed_script_parses(tmp_path):
    js = relay.worker_js()
    assert '"__HQ_HTML__"' not in js and "Tempest <span>HQ</span>" in js
    f = tmp_path / "worker.mjs"
    f.write_text(js, encoding="utf-8")
    r = subprocess.run([node, "--check", str(f)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
