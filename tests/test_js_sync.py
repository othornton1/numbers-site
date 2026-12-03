import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed (dev-only check)")
def test_browser_rules_and_python_fixtures_are_in_sync():
    r = subprocess.run(["node", "tools/gen_golden.cjs", "--check"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr + "\nRun: node tools/gen_golden.cjs  (then check the Python tests still pass)"
