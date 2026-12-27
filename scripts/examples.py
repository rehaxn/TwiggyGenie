"""Replay three isolated terminal sessions and record their stdout."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
requests = [
    "recommend me a chicken item under 200",
    "spicy veg under 300 in 30 minutes, no peanuts",
    "jain dinner under 250",
]
report = ["# Offline examples", "", "Fresh Bengaluru profile per request. No address coordinates supplied.", ""]
with TemporaryDirectory() as folder:
    for i, request in enumerate(requests):
        result = subprocess.run(
            [sys.executable, "-m", "genie", "--db", str(Path(folder) / f"{i}.db")],
            cwd=ROOT, input=f"profile city Bengaluru\n{request}\nexit\n",
            text=True, encoding="utf-8", capture_output=True,
            env={**os.environ, "COLUMNS": "120", "PYTHONUTF8": "1"},
        )
        if result.returncode or "1. " not in result.stdout:
            raise RuntimeError(result.stderr or result.stdout)
        report.extend([f"## {request}", "", "```text", result.stdout.rstrip(), "```", ""])
(ROOT / "docs" / "EXAMPLES.md").write_text("\n".join(report), encoding="utf-8")
