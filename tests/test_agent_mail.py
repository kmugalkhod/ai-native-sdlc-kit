"""Messages to teammates from the board reach them. python tests/test_agent_mail.py

- background teammates (SDLC_AGENT): the kit's hook hands board mail over after their next tool call, or before
  they stop; nothing (not even Python) runs while there is no new mail;
- a teammate between assignments gets a short run to answer (read-only tools + the board), with the messages;
- agent-teams runs: `team.py watch` wakes the lead with the person's messages, per teammate (a role or `all`
  reaches each of them), so it relays them with SendMessage.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
S = KIT / "plugins" / "sdlc" / "scripts"
sys.path.insert(0, str(S))
from board import Board  # noqa: E402

BASE = {k: v for k, v in os.environ.items() if not k.startswith("SDLC_")}
fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))


def repo() -> Path:
    root = Path(tempfile.mkdtemp(prefix="sdlc-mail-"))
    for c in (["git", "init", "-q", "-b", "main"], ["git", "config", "user.email", "t@x"], ["git", "config", "user.name", "K"]):
        subprocess.run(c, cwd=root)
    (root / "a.txt").write_text("x\n")
    subprocess.run(["git", "add", "-A"], cwd=root); subprocess.run(["git", "commit", "-qm", "init"], cwd=root)
    subprocess.run([sys.executable, str(S / "init.py"), "--root", str(root)], cwd=root, capture_output=True)
    return root


def hook(root, mode, agent="dev-1", role="developer", db=None):
    env = {**BASE, "CLAUDE_PROJECT_DIR": str(root)}
    if agent:
        env.update(SDLC_AGENT=agent, SDLC_ROLE=role, SDLC_BOARD_DB=str(db))
    r = subprocess.run(["bash", str(KIT / "plugins/sdlc/hooks/run.sh"), mode], capture_output=True, text=True, env=env,
                       input=json.dumps({"cwd": str(root), "tool_name": "Bash"}))
    return json.loads(r.stdout) if r.stdout.strip() else {}


def main():
    root = repo()
    db = root / ".sdlc/state/board.db"
    b = Board(db)
    b.upsert_agent("dev-1", role="developer"); b.upsert_agent("dev-2", role="developer"); b.upsert_agent("qa-1", role="qa")
    check("no mail yet: the hook does nothing", hook(root, "agent-mail-tool", db=db) == {})
    mid = b.send("human", "dev-1", "Use cents, not floats, for amounts.", "T-2")
    out = hook(root, "agent-mail-tool", db=db)
    ctx = (out.get("hookSpecificOutput") or {}).get("additionalContext", "")
    check("a board message reaches the working teammate after its next tool call",
          out.get("hookSpecificOutput", {}).get("hookEventName") == "PostToolUse" and "Use cents" in ctx
          and f"#{mid}" in ctx and "board.py reply" in ctx and "T-2" in ctx, json.dumps(out))
    check("…once", hook(root, "agent-mail-tool", db=db) == {} and b.messages()[-1]["read"] == 1)
    seen = (root / ".sdlc/state/mail-seen-dev-1").stat().st_mtime
    hook(root, "agent-mail-tool", db=db)
    check("…and with no new mail the hook stays in bash (nothing reads the board)",
          (root / ".sdlc/state/mail-seen-dev-1").stat().st_mtime == seen)
    b.send("human", "dev-1", "Also keep the old endpoint.")
    out = hook(root, "agent-mail-stop", db=db)
    check("mail that arrives at the end keeps the teammate going to answer it",
          out.get("decision") == "block" and "keep the old endpoint" in out.get("reason", ""), json.dumps(out))
    b.send("human", "developer", "Pair on T-3 if you are free.")
    check("a message to a role reaches a teammate in that role", "Pair on T-3" in json.dumps(hook(root, "agent-mail-tool", db=db)))
    b.send("human", "qa-1", "Retest T-1 in Firefox.")
    check("the main session is not a teammate: no mail handed to it", hook(root, "agent-mail-tool", agent=None) == {}
          and "Retest" in json.dumps(hook(root, "agent-mail-tool", "qa-1", "qa", db)))

    # a teammate between assignments: a short run to answer, read-only
    import team
    calls = []

    class Fake:
        pass
    f = Fake()
    f.b, f.models = b, (lambda: {"helper": "haiku"})
    f.wt = lambda a: root / ".sdlc/worktrees" / a
    f.launch = lambda *a, **k: calls.append(a)
    b.send("human", "dev-2", "Why did T-4 take so long?", "T-4")
    team.Lead.start_reply(f, "dev-2", "developer")
    a = calls[0] if calls else ()
    check("an idle teammate gets a short run to answer, read-only, with the messages",
          a and a[0] == "dev-2" and a[1] == "helper" and a[2] == "reply" and a[3] == {"key": "T-4"}
          and "Why did T-4 take so long?" in a[4] and "reply <id>" in a[4] and "Do not start new work" in a[4]
          and a[6] == "haiku", str(a)[:300])
    check("…and the messages count as delivered", not b.inbox("dev-2", "developer", mark_read=False))

    # agent-teams: the lead relays
    b.set_meta(tl={"jobs": {}})
    b.send("human", "developer", "Stop using print for logging.")
    b.send("human", "lead", "Ship T-1 before T-3.")
    env = {**BASE}
    r = subprocess.run([sys.executable, str(S / "team.py"), "watch", "--every", "5", "--max-minutes", "1"], cwd=root,
                       capture_output=True, text=True, env=env, timeout=90)
    try:
        w = json.loads(r.stdout)
    except ValueError:
        w = {}
    to = sorted(m["to"] for m in w.get("messages", []))
    check("agent-teams: watch wakes the lead with the person's messages, one per teammate",
          to == ["dev-1", "dev-2", "lead"] and all("--as " + m["to"] + " reply" in m["message"] for m in w["messages"]),
          r.stdout[-400:] + r.stderr[-300:])
    r2 = subprocess.run([sys.executable, str(S / "team.py"), "watch", "--every", "5", "--max-minutes", "0"], cwd=root,
                        capture_output=True, text=True, env=env, timeout=90)
    check("…once", "messages" not in r2.stdout, r2.stdout[-200:])

    print("ALL PASS" if not fails else f"{fails} FAILED")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
