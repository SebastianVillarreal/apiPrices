import os
import subprocess
import sys
import time
from pathlib import Path


def run_script(script_path: Path):
    python_exe = sys.executable  # usa el python del venv
    cmd = [python_exe, str(script_path)]

    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return result


def run_script_sync(script_path: Path, url: str, timeout_seconds: int):
    python_exe = sys.executable  # usa el python del venv
    cmd = [python_exe, str(script_path)]

    env = os.environ.copy()
    env["SCRAPE_URL"] = url

    t0 = time.time()
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        check=False,
        env=env,
    )

    elapsed_ms = int((time.time() - t0) * 1000)
    return result, elapsed_ms
