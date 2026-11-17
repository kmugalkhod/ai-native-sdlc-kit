#!/usr/bin/env python3
"""A developer agent inside a fake sandbox (tests/test_sandbox.py): records how it was started, commits a change,
reports to the board through board.py (which must forward: there is no database here) and submits its task."""
import json
import os
import subprocess
import sys
from pathlib import Path

prompt = sys.stdin.read()
agent = os.environ.get("SDLC_AGENT", "?")
Path(os.environ["FAKE_SBX_HOME"], f"claude-{agent}.json").write_text(json.dumps({
    "argv": sys.argv[1:], "cwd": os.getcwd(), "prompt": prompt,
    "env": {k: v for k, v in os.environ.items() if k.startswith("SDLC_")}}))
key = os.environ.get("FAKE_TASK", "T-1")
with open("feature.txt", "a") as f:  # every run adds a line: a second run builds on the first
    f.write("built in the sandbox\n")
subprocess.run(["git", "add", "feature.txt"], check=True)
subprocess.run(["git", "commit", "-qm", f"{key}: feature"], check=True)
board = [sys.executable, ".sdlc/bin/board.py"]
c = subprocess.run(board + ["comment", key, "hello from the VM"], capture_output=True, text=True)
s = subprocess.run(board + ["submit", key, "done in the sandbox"], capture_output=True, text=True)
print(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash",
                                                                "input": {"command": "pytest -q"}}]}}), flush=True)
print(json.dumps({"type": "result", "result": f"comment:{c.returncode}:{c.stderr.strip()} submit:{s.returncode}:{s.stderr.strip()}",
                  "total_cost_usd": 0.01, "is_error": c.returncode != 0 or s.returncode != 0}), flush=True)
