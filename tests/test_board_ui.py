"""The board's agent cards, Needs-you inbox and messages to the lead. python tests/test_board_ui.py

- the main session's state (Working / Needs you / Idle) comes from the kit's hooks, team agents never write it;
- a message sent to the lead on the board is handed to it when its step ends (Stop hook), once;
- /api/board carries the lead's state, every review item waiting on a person, and each agent's recent steps.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
S = KIT / "plugins" / "sdlc" / "scripts"
sys.path.insert(0, str(S))
from board import Board  # noqa: E402

ENV = {k: v for k, v in os.environ.items() if k != "SDLC_AGENT"}
fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))


def repo() -> Path:
    root = Path(tempfile.mkdtemp(prefix="sdlc-ui-"))
    for c in (["git", "init", "-q", "-b", "main"], ["git", "config", "user.email", "t@x"], ["git", "config", "user.name", "K"]):
        subprocess.run(c, cwd=root)
    (root / "a.txt").write_text("x\n")
    subprocess.run(["git", "add", "-A"], cwd=root); subprocess.run(["git", "commit", "-qm", "init"], cwd=root)
    subprocess.run([sys.executable, str(S / "init.py"), "--root", str(root)], cwd=root, capture_output=True)
    return root


def hook(root, mode, env=None, **payload):
    return subprocess.run(["bash", str(KIT / "plugins/sdlc/hooks/run.sh"), mode], capture_output=True, text=True,
                          env={**(env or ENV), "CLAUDE_PROJECT_DIR": str(root)}, input=json.dumps({"cwd": str(root), **payload}))


def att(root):
    try:
        return json.loads((root / ".sdlc/state/attention.json").read_text())["lead"]
    except Exception:
        return {}


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def main():
    root = repo()
    hook(root, "attention-prompt", prompt="/sdlc:loop --team edit an expense")
    check("a prompt marks the lead as working", att(root).get("state") == "working" and "edit an expense" in att(root).get("note", ""))
    hook(root, "attention-ask", tool_name="AskUserQuestion", tool_input={"questions": [{"question": "Keep the list order?"}]})
    check("a question in the chat marks the lead as needing you", att(root).get("state") == "needs" and "Keep the list order?" in att(root)["note"])
    hook(root, "attention-tool", tool_name="Bash")
    check("the next tool call means it was answered", att(root).get("state") == "working")
    hook(root, "attention-notify", message="Claude needs your permission to use Bash")
    check("a permission prompt marks it as needing you", att(root).get("state") == "needs")
    hook(root, "attention-notify", message="Claude is waiting for your input", notification_type="idle_prompt")
    check("an idle prompt is not urgent", att(root).get("state") == "idle")

    before = att(root)
    hook(root, "attention-prompt", env={**ENV, "SDLC_AGENT": "dev-1"}, prompt="team agent work")
    hook(root, "attention-notify", agent_type="general-purpose", message="subagent")
    check("team agents and subagents never change the lead's card", att(root) == before)

    b = Board(root / ".sdlc/state/board.db")
    b.send("human", "lead", "Keep newest first.", "T-4")
    r = hook(root, "attention-stop")
    out = json.loads(r.stdout or "{}")
    check("a board message to the lead is handed over when its step ends",
          out.get("decision") == "block" and "Keep newest first." in out.get("reason", "") and "T-4" in out["reason"], r.stdout + r.stderr)
    r2 = hook(root, "attention-stop")
    check("…once: the next stop is a normal stop", not r2.stdout.strip() and att(root).get("state") == "idle", r2.stdout)

    # the board's data
    cfg = Path(tempfile.mkdtemp(prefix="cc-")) / "projects" / "p"
    cfg.mkdir(parents=True)
    step = lambda c, t: json.dumps({"type": "assistant", "cwd": str(root), "timestamp": t,
                                    "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": c}}]}})
    (cfg / "lead.jsonl").write_text("\n".join([json.dumps({"type": "user", "cwd": str(root), "message": {"content": "/sdlc:loop x"}}),
                                               step("pytest -q", "2026-11-13T10:00:00Z"), step("git status", "2026-11-13T10:00:05Z")]) + "\n")
    os.utime(cfg / "lead.jsonl")
    hook(root, "attention-notify", message="Claude needs your permission to use Bash")
    (root / "sdlc/changes/c1").mkdir(parents=True, exist_ok=True)
    (root / "sdlc/changes/c1/intent.md").write_text("# Intent\n")
    b.set_meta(change="c1", status="running")
    t = b.add_item("task", "Notes for PUT")
    b.set_meta(escalated=[t])
    port = free_port()
    srv = subprocess.Popen([sys.executable, str(S / "board_server.py"), "--port", str(port)], cwd=root,
                           env={**ENV, "CLAUDE_CONFIG_DIR": str(cfg.parent.parent)}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        d = {}
        for _ in range(40):
            try:
                d = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/board", timeout=2).read())
                break
            except Exception:
                time.sleep(0.25)
        check("the board carries the lead's state", (d.get("attention") or {}).get("lead", {}).get("state") == "needs", json.dumps(d)[:300])
        rec = ((d.get("live") or {}).get("lead") or {}).get("recent") or []
        check("…and the lead's recent steps for the Live view", [x["text"] for x in rec] == ["$ pytest -q", "$ git status"], str(rec))
        items = (d.get("review") or {}).get("items") or []
        check("…and every item waiting on a person, with what it is", any(i["kind"] == "escalation" and i["key"] == t for i in items), str(items))
        page = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2).read().decode()
        check("the page has the agent cards, the agent panel and the Needs-you inbox",
              all(x in page for x in ('id="team"', 'id="aph"', 'id="inboxBtn"', 'data-atab="live"', "function inboxItems")))
    finally:
        srv.terminate()

    print("ALL PASS" if not fails else f"{fails} FAILED")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
