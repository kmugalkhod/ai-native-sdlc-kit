"""Design fidelity: a UI task can't pass QA while the live page differs from the approved mockup.
python tests/test_fidelity.py   (needs Python Playwright with Chromium; skipped without it)

- each tagged mockup frame is screenshotted next to the live page at the same size and scored;
- a matching frame passes, a different one fails, and the report says which;
- a frame that needs seed data fails while no seed command is set (empty page vs full mockup);
- the board refuses a PASS for a UI task without the report, or with a failing one; the designer can sign a
  difference off, and then the PASS goes through.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
S = KIT / "plugins" / "sdlc" / "scripts"
PY = sys.executable
sys.path.insert(0, str(S))
fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + (f" — {str(detail)[:500]}" if detail and not ok else ""))


try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        pw.chromium.launch().close()
except Exception as e:  # no browser here: nothing to check
    print(f"SKIP design fidelity: Python Playwright with Chromium is not available ({str(e)[:120]})")
    sys.exit(0)

BOX = "width:600px;height:300px;margin:0;background:#1e40af;color:#fff;font:28px sans-serif;padding:20px;box-sizing:border-box"
PAGES = {"/a": f'<!doctype html><body style="margin:0"><div style="{BOX}">Scores</div></body>',
         "/b": '<!doctype html><body style="margin:0;background:#fff"><p>nothing like it</p></body>'}


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES.get(self.path, "not found").encode()
        self.send_response(200 if self.path in PAGES else 404)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_address[1]}"

repo = Path(tempfile.mkdtemp(prefix="sdlc-fid-")) / "repo"
repo.mkdir()
env = {k: v for k, v in os.environ.items() if not k.startswith(("SDLC_", "CLAUDE"))}
env.update(SDLC_BOARD_DB=str(repo / ".sdlc" / "state" / "board.db"), PYTHONIOENCODING="utf-8")
for c in (["init", "-q", "-b", "main"], ["config", "user.email", "t@x"], ["config", "user.name", "t"]):
    subprocess.run(["git", *c], cwd=repo, capture_output=True)
subprocess.run([PY, str(S / "init.py"), "--root", str(repo)], cwd=repo, capture_output=True, env=env)
mock = repo / "sdlc" / "changes" / "2026-01-01-ui" / "design" / "mockup.html"
mock.parent.mkdir(parents=True)
mock.write_text(f"""<!doctype html><body style="margin:0">
<section data-frame="Scores" data-route="/a" data-task="T-1" data-width="600" data-theme="light" style="{BOX}">Scores</section>
<section data-frame="Queues" data-route="/b" data-task="T-1" data-width="600" data-theme="light" style="{BOX};background:#7c2d12">Queues</section>
<section data-frame="Evaluators – populated" data-route="/a" data-state="populated" data-task="T-2" data-width="600"
         data-theme="light" style="{BOX}">Evaluators</section>
</body>""", encoding="utf-8")

fid = [PY, ".sdlc/bin/fidelity.py"]
r = subprocess.run(fid + ["T-1", "--url", url, "--mockup", str(mock)], cwd=repo, capture_output=True, text=True, env=env)
out = repo / ".sdlc" / "evidence" / "fidelity-T-1.html"
check("a frame that differs fails the check", r.returncode == 1 and "Queues" in r.stdout, r.stdout + r.stderr)
import fidelity  # noqa: E402

rep = fidelity.read_report(out) or {}
fr = {f["name"]: f for f in rep.get("frames", [])}
check("the matching frame passes", fr.get("Scores", {}).get("ok") is True and fr["Scores"]["score"] < 0.02, fr.get("Scores"))
check("the different frame fails with its score", fr.get("Queues", {}).get("ok") is False and fr["Queues"]["score"] > 0.12,
      fr.get("Queues"))
html = out.read_text(encoding="utf-8")
check("the report shows mockup, live and difference side by side", html.count("data:image/png;base64") >= 6)
check("only the task's frames are compared", "Evaluators" not in fr)
r = subprocess.run(fid + ["T-2", "--url", url, "--mockup", str(mock)], cwd=repo, capture_output=True, text=True, env=env)
check("a frame needing seed data fails while no seed command is set", r.returncode == 1 and "seed_cmd" in r.stdout,
      r.stdout + r.stderr)

# the board
from board import Board  # noqa: E402

os.environ["SDLC_BOARD_DB"] = env["SDLC_BOARD_DB"]
b = Board(Path(env["SDLC_BOARD_DB"]))
e = b.add_item("epic", "UI")
st = b.add_item("story", "Screens", e)
t1 = b.add_item("task", "Scores page", st, key="T-1", status="in_qa")
d1 = b.add_item("design", "Design", e, key="D-1", status="done")
b.set_meta(ui=["T-1"], design={"key": "D-1"}, tl={"jobs": {"qa-1": {"keys": ["T-1"], "kind": "qa",
                                                                   "started": time.time() - 120}}})
b.update("T-1", "lead", qa_by="qa-1")
shot = repo / ".sdlc" / "evidence" / "T-1.png"
shot.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 64)
qa = [PY, ".sdlc/bin/board.py", "--as", "qa-1", "--role", "qa", "qa-pass", "T-1", "looks right"]
r = subprocess.run(qa + ["--evidence", str(shot)], cwd=repo, capture_output=True, text=True, env=env)
check("with a mockup, a screenshot alone is not enough", r.returncode != 0 and "fidelity" in (r.stdout + r.stderr),
      r.stdout + r.stderr)
r = subprocess.run(qa + ["--evidence", str(out)], cwd=repo, capture_output=True, text=True, env=env)
check("a failing report is refused, naming the frame", r.returncode != 0 and "Queues" in (r.stdout + r.stderr),
      r.stdout + r.stderr)
r = subprocess.run([PY, ".sdlc/bin/board.py", "--as", "dev-1", "--role", "developer", "fidelity-ok", "T-1", "Queues",
                    "x"], cwd=repo, capture_output=True, text=True, env=env)
check("only the designer signs a difference off", r.returncode != 0)
r = subprocess.run([PY, ".sdlc/bin/board.py", "--as", "designer", "--role", "designer", "fidelity-ok", "T-1", "Queues",
                    "the colour moved to DESIGN.md v2"], cwd=repo, capture_output=True, text=True, env=env)
check("the designer signs it off", r.returncode == 0, r.stdout + r.stderr)
r = subprocess.run(fid + ["T-1", "--url", url, "--mockup", str(mock)], cwd=repo, capture_output=True, text=True, env=env)
check("the check passes with the sign-off", r.returncode == 0, r.stdout + r.stderr)
r = subprocess.run(qa + ["--evidence", str(out)], cwd=repo, capture_output=True, text=True, env=env)
check("…and so does the PASS", r.returncode == 0, r.stdout + r.stderr)
r = subprocess.run(fid + ["shot", url + "/a", str(repo / ".sdlc" / "evidence" / "a.png")], cwd=repo,
                   capture_output=True, text=True, env=env)
check("QA's screenshot fallback works", r.returncode == 0 and (repo / ".sdlc" / "evidence" / "a.png").stat().st_size > 100,
      r.stdout + r.stderr)
srv.shutdown()
print("\nALL PASS" if not fails else f"\n{fails} FAILED")
sys.exit(1 if fails else 0)
