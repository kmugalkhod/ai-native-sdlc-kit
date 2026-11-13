"""The board's setup screens and Start / Stop. python tests/test_board_setup.py

- /api/setup shows the machine check and the current choices; saving writes sdlc.yaml and marks the folder set up;
- bad input is refused (team sizes, unknown models, a gate that may never pass alone, sandbox mode without sbx);
- auto_approve lets the chosen gates pass with YOLO off, and only those;
- Start launches the lead headless (/sdlc:loop in auto permission mode, told nobody reads the chat), once;
  Stop ends it.
"""
import json
import os
import socket
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
S = KIT / "plugins" / "sdlc" / "scripts"
sys.path.insert(0, str(S))
import sdlc_core as C  # noqa: E402

fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))


def repo() -> Path:
    root = Path(tempfile.mkdtemp(prefix="sdlc-setup-"))
    for c in (["git", "init", "-q", "-b", "main"], ["git", "config", "user.email", "t@x"], ["git", "config", "user.name", "K"]):
        subprocess.run(c, cwd=root)
    (root / "a.txt").write_text("x\n")
    subprocess.run(["git", "add", "-A"], cwd=root); subprocess.run(["git", "commit", "-qm", "init"], cwd=root)
    subprocess.run([sys.executable, str(S / "init.py"), "--root", str(root)], cwd=root, capture_output=True)
    return root


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def call(port, path, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=20).read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read())


def main():
    root = repo()
    # a stand-in `claude` that records how it was started and keeps running until stopped
    fake = Path(tempfile.mkdtemp(prefix="fakebin-"))
    (fake / "claude").write_text("#!/usr/bin/env bash\nprintf '%s\\n' \"$@\" > \"$PWD/.sdlc/state/claude-args.txt\"\n"
                                 "echo '{\"type\":\"system\"}'\nexec sleep 300\n")
    (fake / "claude").chmod(0o755)
    env = {**os.environ, "PATH": f"{fake}{os.pathsep}{os.environ['PATH']}"}
    env.pop("SDLC_AGENT", None)
    port = free_port()
    srv = subprocess.Popen([sys.executable, str(S / "board_server.py"), "--port", str(port)], cwd=root, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        d = {}
        for _ in range(60):
            try:
                d = call(port, "/api/setup")
                break
            except Exception:
                time.sleep(0.25)
        names = [c["name"] for c in d.get("checks", [])]
        check("setup shows the machine check, with the optional tools", {"git", "claude CLI", "Docker Sandboxes", "browser for QA"} <= set(names), str(names))
        check("…and the current choices", not d.get("onboarded") and d["team"]["developers"] == 2 and d["team"]["mode"] == "local"
              and d["models"]["build"] and d["gates"] == list(C.GATES), json.dumps(d)[:300])

        r = call(port, "/api/setup", {"developers": 3, "qa_agents": 2, "models": {"build": "haiku", "qa": "haiku", "spec": "sonnet", "plan": "sonnet"},
                                      "yolo": False, "auto_approve": ["spec", "design"], "commands": {"start": ".venv/bin/uvicorn app:app --port {port}"},
                                      "mode": "local"})
        st = C.read_settings(root)
        check("saving writes sdlc.yaml", r.get("ok") and st["team"]["developers"] == 3 and st["team"]["qa_agents"] == 2
              and st["models"]["build"] == "haiku" and st["auto_approve"] == "spec, design"
              and st["commands"]["start"] == ".venv/bin/uvicorn app:app --port {port}", json.dumps([r, st]))
        cfg = C.load_config(root)
        check("…and drives the config", cfg["team"]["developers"] == 3 and cfg["team"]["models"]["developer"] == "haiku"
              and cfg["team"]["qa"]["start_cmd"].startswith(".venv/bin/uvicorn"))
        check("…and marks the folder as set up", call(port, "/api/setup").get("onboarded") is True)
        bad = [call(port, "/api/setup", b).get("error") for b in ({"developers": 9}, {"models": {"build": "gpt"}},
                                                                  {"auto_approve": ["release"]}, {"mode": "sandbox"})]
        check("bad choices are refused, sandbox mode needs Docker Sandboxes ready", all(bad), str(bad))

        check("auto_approve: chosen gates pass with YOLO off", C.yolo(root, "spec") and C.yolo(root, "design") and not C.yolo(root))
        check("…the others still wait", not C.yolo(root, "plan") and not C.yolo(root, "architecture") and not C.yolo(root, "escalated:T-1"))

        r = call(port, "/api/start", {"idea": "Edit an expense", "team": True})
        args = []
        for _ in range(40):
            p = root / ".sdlc/state/claude-args.txt"
            if p.exists() and p.read_text().strip():
                args = p.read_text().splitlines()
                break
            time.sleep(0.25)
        check("Start launches the lead headless on /sdlc:loop --team", r.get("ok") and args[:2] == ["-p", "/sdlc:loop --team Edit an expense"]
              and "auto" in args and "--append-system-prompt" in args, json.dumps([r, args]))
        b = call(port, "/api/board")
        check("the board knows the run it started", (b.get("run") or {}).get("alive") is True and b["run"]["idea"] == "Edit an expense")
        check("a second Start while it runs is refused", "still going" in (call(port, "/api/start", {"idea": "x"}).get("error") or ""))
        r = call(port, "/api/stop", {})
        alive = True
        for _ in range(40):
            alive = (call(port, "/api/board").get("run") or {}).get("alive")
            if not alive:
                break
            time.sleep(0.25)
        check("Stop ends it", r.get("ok") and alive is False, json.dumps(r))
        check("Start needs a description", call(port, "/api/start", {"idea": "  "}).get("error"))
        page = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read().decode()
        check("the page has Welcome, the machine checklist and the Start dialog, one screen each",
              all(x in page for x in ('id="setup"', 'id="suSave"', 'id="checks"', 'id="startDlg"', 'id="setupPill"', "Create team",
                                      "details class=\"more\"")) and "suStep" not in page)
    finally:
        srv.terminate()

    # sdlc-hq: one command in a fresh repo sets it up and opens the board; a second run finds it running
    fresh = Path(tempfile.mkdtemp(prefix="sdlc-hq-"))
    for c in (["git", "init", "-q", "-b", "main"], ["git", "config", "user.email", "t@x"], ["git", "config", "user.name", "K"],
              ["git", "commit", "-q", "--allow-empty", "-m", "init"]):
        subprocess.run(c, cwd=fresh)
    hport = free_port()
    hq = subprocess.Popen([sys.executable, str(S / "hq.py"), "--no-open", "--port", str(hport)], cwd=fresh, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        d = {}
        for _ in range(80):
            try:
                d = call(hport, "/api/setup")
                break
            except Exception:
                time.sleep(0.25)
        check("sdlc-hq sets up a fresh repo and serves its board, Welcome first",
              (fresh / ".sdlc/config.json").exists() and (fresh / "sdlc.yaml").exists() and d.get("onboarded") is False, json.dumps(d)[:200])
        again = subprocess.run([sys.executable, str(S / "hq.py"), "--no-open", "--port", str(hport)], cwd=fresh, env=env,
                               capture_output=True, text=True, timeout=60)
        check("…and a second sdlc-hq just points at it", again.returncode == 0 and "already running" in again.stdout, again.stdout + again.stderr)
        (fresh / ".sdlc/bin/board.py").write_text("# old\n")
        hq.terminate(); hq.wait(timeout=10)
        sys.path.insert(0, str(S))
        import hq as HQ
        stale = HQ.stale_bin(fresh)
        subprocess.run([sys.executable, str(S / "init.py"), "--root", str(fresh), "--upgrade-bin"], capture_output=True)
        check("…and notices the kit's scripts in .sdlc/bin are out of date", stale and not HQ.stale_bin(fresh))
        out = subprocess.run([sys.executable, str(S / "hq.py"), "--no-open"], cwd=tempfile.mkdtemp(), capture_output=True, text=True)
        check("outside a git repo it says how to start one", out.returncode and "git init" in out.stderr, out.stderr)
    finally:
        if hq.poll() is None:
            hq.terminate()

    print("ALL PASS" if not fails else f"{fails} FAILED")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
