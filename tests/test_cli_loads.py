"""Every workflow runs `python -m diablo ...`: a syntax error there stops all of Diablo."""
import py_compile
from pathlib import Path


def test_every_diablo_module_compiles():
    root = Path(__file__).resolve().parents[1] / "diablo"
    for f in root.rglob("*.py"):
        py_compile.compile(str(f), doraise=True)
