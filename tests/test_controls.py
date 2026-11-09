"""Run controls from the board: one approval point (board or chat, never both), YOLO, the model per phase, and the
board showing a run from its first stage plus earlier runs. python tests/test_controls.py
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
S = KIT / "plugins" / "sdlc" / "scripts"
FAKE = json.dumps([sys.executable, str(KIT / "tests" / "fakes" / "fake_team_claude.py")])
ENV = {**os.environ, "SDLC_GATE_POLL": "0.2", "SDLC_CLAUDE_CMD": FAKE}
ENV.pop("SDLC_AGENT", None)
fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))


def repo(name="trace-app"):
    root = Path(tempfile.mkdtemp(prefix="sdlc-ctl-"))
    for c in (["git", "init", "-q", "-b", "main"], ["git", "config", "user.email", "t@x"], ["git", "config", "user.name", "Kunal"]):
        subprocess.run(c, cwd=root)
    subprocess.run([sys.executable, str(S / "init.py"), "--root", str(root)], cwd=root, capture_output=True)
    ch = new_change(root, name, accepted=False)
    subprocess.run(["git", "add", "-A"], cwd=root)
    subprocess.run(["git", "commit", "-qm", "setup"], cwd=root)
    return root, ch


def new_change(root, name, accepted=True):
    subprocess.run([sys.executable, str(root / ".sdlc/bin/sdlc.py"), "new", name], cwd=root, capture_output=True)
    ch = next((root / "sdlc" / "changes").glob(f"*{name}*"))
    st = "accepted" if accepted else "draft"
    (ch / "intent.md").write_text(f"# Intent\n\nStatus: {st}\n\nBuild {name}.\n", encoding="utf-8")
    if accepted:
        (ch / "spec.md").write_text("# Spec\n\nStatus: accepted\n", encoding="utf-8")
    return ch


def py(root, script, *args, env=None, **kw):
    return subprocess.run([sys.executable, str(root / ".sdlc/bin" / script), *args], cwd=root, capture_output=True,
                          text=True, env=env or ENV, **kw)


def gate(root, *args, env=None):
    r = py(root, "gate.py", *args, env=env)
    try:
        return r.returncode, json.loads(r.stdout)
    except ValueError:
        return r.returncode, {"raw": r.stdout + r.stderr}


def bg_ask(root, *args):
    return subprocess.Popen([sys.executable, str(root / ".sdlc/bin/gate.py"), "ask", *args], cwd=root, env=ENV,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def wait_waiting(root, change, kind):
    for _ in range(50):
        _, st = gate(root, "status", change)
        if kind in (st.get("waiting") or {}).get(change, {}):
            return True
        time.sleep(0.1)
    return False


def main():
    root, ch = repo()
    c = ch.name
    cfg_before = (root / ".sdlc/config.json").read_text()

    # ---- models per phase
    gate(root, "models", "all=haiku", "architect=opus")
    sys.path.insert(0, str(root / ".sdlc/bin"))
    import sdlc_core
    cfg = sdlc_core.load_config(root)
    check("models: 'all' sets every phase, a phase can differ", cfg["team"]["models"]["developer"] == "haiku"
          and cfg["team"]["models"]["qa"] == "haiku" and cfg["models"]["spec"] == "haiku"
          and cfg["team"]["models"]["architect"] == "opus", json.dumps(cfg["team"]["models"]))
    check("models: config.json is never touched", (root / ".sdlc/config.json").read_text() == cfg_before)
    gate(root, "models", "build=")
    check("models: empty goes back to the config default",
          sdlc_core.load_config(root)["team"]["models"]["developer"] == "sonnet")
    code, _ = gate(root, "models", "all=sonnet", env={**ENV, "SDLC_AGENT": "dev-1"})
    check("models: an agent cannot change them", code != 0)
    gate(root, "models", *[f"{p}=" for p in sdlc_core.PHASE_KEYS])

    # ---- one gate, answered in the chat
    p = bg_ask(root, c, "intent", "--doc", f"sdlc/changes/{c}/intent.md")
    check("ask: the gate shows as waiting", wait_waiting(root, c, "intent"))
    gate(root, "decide", c, "intent", "approve")
    out = json.loads(p.communicate(timeout=20)[0])
    check("decide in chat ends the background wait with approve", out.get("decision") == "approve" and out.get("by") == "Kunal", str(out))
    code, out = gate(root, "decide", c, "intent", "approve")
    check("a gate is answered once", code != 0 and "not waiting" in out.get("error", ""), str(out))

    # ---- decided while nobody asked (after a timeout): handed over once, then a new round
    _, out = gate(root, "ask", c, "spec", "--wait", "0.005")
    check("ask times out politely", out.get("decision") == "timeout", str(out))
    gate(root, "decide", c, "spec", "changes", "split the API section")
    _, out = gate(root, "ask", c, "spec", "--wait", "0.005")
    check("a decision made between asks is not lost", out.get("decision") == "changes" and out.get("text") == "split the API section", str(out))
    _, out = gate(root, "ask", c, "spec", "--wait", "0.005")
    check("the next ask is a new round", out.get("decision") == "timeout", str(out))
    code, out = gate(root, "decide", c, "spec", "approve", env={**ENV, "SDLC_AGENT": "qa-1"})
    check("an agent cannot answer a gate", code != 0)

    # ---- YOLO
    p = bg_ask(root, c, "plan")
    wait_waiting(root, c, "plan")
    gate(root, "yolo", "on")
    out = json.loads(p.communicate(timeout=20)[0])
    check("YOLO switched on while waiting approves what waits", out.get("decision") == "approve" and out.get("yolo"), str(out))
    _, out = gate(root, "ask", c, "review")
    check("YOLO: a new gate approves at once", out.get("decision") == "approve" and out.get("yolo"), str(out))
    code, _ = gate(root, "yolo", "off", env={**ENV, "SDLC_AGENT": "dev-1"})
    check("YOLO: an agent cannot switch it", code != 0 and sdlc_core.yolo(root))

    # ---- YOLO in team mode: the architect's proposal is approved, planning goes on
    root2, ch2 = repo()
    (ch2 / "intent.md").write_text("# Intent\n\nStatus: accepted\n\nBuild a trace app.\n", encoding="utf-8")
    (ch2 / "spec.md").write_text("# Spec\n\nStatus: accepted\n", encoding="utf-8")
    gate(root2, "yolo", "on")
    r = py(root2, "team.py", "plan", ch2.name, "--simulate")
    arch = (root2 / "sdlc/ARCHITECTURE.md").read_text(encoding="utf-8")
    check("YOLO: team mode approves the architecture and plans", "Status: approved" in arch and "YOLO" in arch
          and (ch2 / "breakdown.json").is_file(), r.stdout[-300:] + r.stderr[-300:])

    # ---- guard: agents cannot reach the human-only switches from the shell
    H = S / "sdlc_hooks.py"
    blocked = []
    for cmd in ("python3 .sdlc/bin/gate.py yolo on", "python3 .sdlc/bin/gate.py decide x spec approve",
                "python3 .sdlc/bin/team.py architecture-approve x", "curl -X POST localhost:8765/api/controls -d '{}'",
                "curl -X POST http://127.0.0.1:8765/api/review/decide -d '{}'"):
        r = subprocess.run([sys.executable, str(H), "pre-bash"], capture_output=True, text=True, env={**ENV, "SDLC_AGENT": "dev-1"},
                           input=json.dumps({"cwd": str(root), "tool_name": "Bash", "tool_input": {"command": cmd}}))
        blocked.append(r.returncode == 2)
    r = subprocess.run([sys.executable, str(H), "pre-bash"], capture_output=True, text=True, env={**ENV, "SDLC_AGENT": "dev-1"},
                       input=json.dumps({"cwd": str(root), "tool_name": "Bash", "tool_input": {"command": "python3 .sdlc/bin/gate.py status"}}))
    check("guard blocks agents from YOLO, decisions and the board's control API", all(blocked) and r.returncode == 0, str(blocked))

    board_checks()


def http(port, path, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as f:
            return f.status, json.loads(f.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def board_checks():
    root, ch = repo("first-run")
    sys.path.insert(0, str(root / ".sdlc/bin"))
    from board import Board
    b = Board(root / ".sdlc/state/board.db")
    b.set_meta(change=ch.name, status="done", project=root.name)
    b.add_item("task", "Old task", key="T-1", status="done")
    time.sleep(1.1)
    ch2 = new_change(root, "second-run", accepted=False)
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    srv = subprocess.Popen([sys.executable, str(root / ".sdlc/bin/board_server.py"), "--port", str(port)], cwd=root, env=ENV,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                http(port, "/api/controls"); break
            except OSError:
                time.sleep(0.1)
        _, d = http(port, "/api/board")
        st = {x["key"]: x["state"] for x in d["stages"]["stages"]}
        check("a new run shows on the board from its first stage, before any plan",
              d["meta"]["change"] == ch2.name and d["items"] == [] and st["intent"] == "active" and st["plan"] == "pending", json.dumps(d["stages"])[:300])
        runs = {r["change"]: r for r in d["runs"]}
        check("earlier runs are listed", ch.name in runs and runs[ch2.name]["live"] and not runs[ch.name]["live"])
        _, h = http(port, "/api/history?change=" + ch.name)
        check("an earlier run still shows its board", [i["key"] for i in h["items"]] == ["T-1"], str(h)[:200])
        check("history refuses odd names", http(port, "/api/history?change=../x")[0] == 404)

        # the loop's gate shows in Review and is answered there
        p = bg_ask(root, ch2.name, "intent", "--doc", f"sdlc/changes/{ch2.name}/intent.md")
        wait_waiting(root, ch2.name, "intent")
        time.sleep(3.2)  # review list cache
        _, d = http(port, "/api/board")
        st = {x["key"]: x for x in d["stages"]["stages"]}
        check("a waiting gate lights up the stage and the Review badge", st["intent"]["state"] == "waiting"
              and d["review"]["count"] == 1, json.dumps(st["intent"]) + str(d["review"]))
        rid = f"file:sdlc/changes/{ch2.name}/intent.md"
        code, r = http(port, "/api/review/decide", {"id": rid, "action": "approve", "text": ""})
        out = json.loads(p.communicate(timeout=20)[0])
        check("approving in Review is the only approval needed", code == 200 and out.get("decision") == "approve"
              and "on the board" in out.get("by", ""), str(r) + str(out))

        # controls
        code, c = http(port, "/api/controls", {"models": {"build": "gpt-9"}})
        check("controls: unknown models are refused", code == 400)
        code, c = http(port, "/api/controls", {"yolo": True, "models": {"qa": "haiku"}})
        qa = next(m for m in c["models"] if m["phase"] == "qa")
        check("controls: YOLO and a phase model set from the board", code == 200 and c["yolo"] and qa["model"] == "haiku"
              and qa["override"] == "haiku" and "haiku" in c["choices"], str(c)[:300])

        # once the new run is planned, the old board is archived and the new one is live
        b.clear()
        hist = root / ".sdlc/state/history" / f"{ch.name}.json"
        check("clearing the board archives the run", hist.is_file() and json.loads(hist.read_text())["items"][0]["key"] == "T-1")
    finally:
        srv.terminate()
        srv.wait(5)


if __name__ == "__main__":
    main()
    print("ALL PASS" if not fails else f"{fails} FAILED")
    sys.exit(1 if fails else 0)
