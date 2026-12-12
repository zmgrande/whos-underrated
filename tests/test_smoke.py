"""Smoke test — does the pipeline script run at all without crashing?"""

import subprocess
import sys


def test_run_pipeline_help():
    result = subprocess.run(
        [sys.executable, "code/run_pipeline.py", "--help"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "pipeline" in result.stdout
