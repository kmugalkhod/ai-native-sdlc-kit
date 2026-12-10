"""Merge conflicts on a team run are explained and can be fixed by hand. python tests/test_conflicts.py

- a conflict names the files and the already-merged task that changed them (board note, the developer's message
  and next prompt, the escalation);
- a failed merge of QA's tests takes the branch's merge back out, so the integration branch is never half-merged;
- after 3 tries it goes to a person; "Fix it myself" makes a worktree with the conflict marked, "I fixed it" refuses
  while markers are left, then moves the branch and hands the task back to the lead, which merges it;
- resuming or fixing a task resets its retry counters (before, the next conflict escalated again at once).
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
S = KIT / "plugins" / "sdlc" / "scripts"
sys.path.insert(0, str(S))
import board_server  # noqa: E402
import conflicts as CF  # noqa: E402
import team  # noqa: E402
from board import Board  # noqa: E402

fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))


def g(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True).stdout.strip()


root = Path(tempfile.mkdtemp(prefix="sdlc-conflict-"))
for c in (["init", "-q", "-b", "main"], ["config", "user.email", "t@x"], ["config", "user.name", "K"]):
    g(root, *c)
(root / "app.txt").write_text("start\n")
(root / "b.txt").write_text("b\n")
g(root, "add", "-A"); g(root, "commit", "-qm", "init")
subprocess.run([sys.executable, str(S / "init.py"), "--root", str(root)], cwd=root, capture_output=True)
g(root, "add", "-A"); g(root, "commit", "-qm", "kit")
INTO = "team/x"
g(root, "branch", INTO)
wts = root / ".sdlc" / "worktrees"
g(root, "worktree", "add", "-q", str(wts / "integration"), INTO)


def task_branch(key, path, text, qa_text=None):
    br = f"{INTO}--{key}"
    tmp = wts / f"mk-{key}"
    g(root, "worktree", "add", "-q", "-b", br, str(tmp), INTO)
    (tmp / path).write_text(text)
    g(tmp, "commit", "-qam", f"{key} work")
    if qa_text:
        g(tmp, "checkout", "-q", "-b", f"qa/{key}")
        (tmp / "app.txt").write_text(qa_text)
        g(tmp, "commit", "-qam", f"{key} QA tests")
    g(root, "worktree", "remove", "--force", str(tmp))
    return br


b = Board(root / ".sdlc" / "state" / "board.db")
for k, dev, br in (("T-1", "dev-1", task_branch("T-1", "app.txt", "one\n")),
                   ("T-2", "dev-2", task_branch("T-2", "app.txt", "two\n")),
                   ("T-3", "dev-1", task_branch("T-3", "b.txt", "b3\n", qa_text="qa three\n"))):
    b.add_item("task", f"Task {k[-1]}", key=k, status="in_qa")
    b.update(k, "lead", branch=br, assignee=dev, qa_by="pass:qa-1")


class FakeLead:
    merge_branch = team.TeamLead.merge_branch
    conflicted = team.Lead.conflicted
    title_of = team.Lead.title_of
    take_resets = team.Lead.take_resets
    escalate = team.Lead.escalate
    tested_current = team.Lead.tested_current

    def __init__(self):
        self.root, self.b, self.integration, self.attempts = root, b, INTO, {}
        self.escalated, self.devs, self.qas = set(), [], []

    def wt(self, name):
        return wts / name

    def warm(self, names):
        pass


L = FakeLead()
iwt = wts / "integration"
L.merge_branch(f"{INTO}--T-1", [b.item("T-1")])
check("a clean branch merges", b.item("T-1")["status"] == "done" and (iwt / "app.txt").read_text() == "one\n")

head = g(iwt, "rev-parse", "HEAD")
L.merge_branch(f"{INTO}--T-2", [b.item("T-2")])
c = b.meta().get("conflict:T-2")
check("a conflict records the file and the task that changed it",
      isinstance(c, dict) and c["files"][0]["path"] == "app.txt" and c["files"][0]["with"] == ["T-1"], str(c))
t2 = b.item("T-2")
check("…and goes back to its developer", t2["status"] == "in_progress" and "T-2" not in b.meta().get("escalated", []))
msg = [m for m in b.messages(item_key="T-2") if m["recipient"] == "dev-2"]
check("the developer's message names the file and the other task",
      msg and "app.txt" in msg[-1]["text"] and "T-1 (Task 1)" in msg[-1]["text"], msg and msg[-1]["text"])
check("the board history shows it", any("CONFLICT with team/x: app.txt" in e["text"] for e in b.events(item_key="T-2")))
guide = CF.guide(c, L.title_of)
check("the next prompt says what to keep", "app.txt" in guide and "T-1 (Task 1)" in guide and "BOTH" in guide)
check("the integration branch is untouched", g(iwt, "rev-parse", "HEAD") == head and not g(iwt, "status", "--porcelain"))

h3 = g(iwt, "rev-parse", "HEAD")
L.merge_branch(f"{INTO}--T-3", [b.item("T-3")])
check("QA's tests that conflict take the branch's merge back out too",
      g(iwt, "rev-parse", "HEAD") == h3 and (iwt / "b.txt").read_text() == "b\n" and b.item("T-3")["status"] == "in_progress")

for _ in range(2):
    b.update("T-2", "lead", status="in_qa")
    L.merge_branch(f"{INTO}--T-2", [b.item("T-2")])
check("after 3 tries it goes to a person", "T-2" in b.meta().get("escalated", []))
check("…with the file in the reason", "app.txt" in b.escalation_reason("T-2"), b.escalation_reason("T-2"))

# a developer's idle worktree still on the branch
g(root, "worktree", "add", "-q", str(wts / "dev-2"), f"{INTO}--T-2")
CF.open_editor = lambda *a: False  # no VS Code in tests
cfg = {"team": {"worktree_dir": ".sdlc/worktrees"}}
b.upsert_agent("dev-2", role="developer", status="working", item_key="T-2")
r, code = board_server.conflict_action(b, root, cfg, "T-2", "fix")
check("Fix it myself waits while the developer works on it", code == 409 and "dev-2" in r["error"], str(r))
b.upsert_agent("dev-2", status="idle", item_key=None)
r, code = board_server.conflict_action(b, root, cfg, "T-2", "fix")
fx = Path(r.get("path", "/nonexistent"))
check("Fix it myself makes a worktree with the conflict marked",
      code == 200 and r["files"] == ["app.txt"] and "<<<<<<<" in (fx / "app.txt").read_text(), str(r))
r, code = board_server.conflict_action(b, root, cfg, "T-2", "fix")
check("clicking it again reuses it", code == 200 and Path(r["path"]) == fx)
r, code = board_server.conflict_action(b, root, cfg, "T-2", "done")
check("I fixed it refuses while markers are left", code == 409 and "app.txt" in r["error"], str(r))
(fx / "app.txt").write_text("one\ntwo\n")
r, code = board_server.conflict_action(b, root, cfg, "T-2", "done")
check("I fixed it moves the branch", code == 200 and r.get("keys") == ["T-2"], str(r))
check("…the branch now merges cleanly", g(root, "merge-tree", "--write-tree", INTO, f"{INTO}--T-2") and
      subprocess.run(["git", "merge-tree", "--write-tree", INTO, f"{INTO}--T-2"], cwd=root,
                     capture_output=True).returncode == 0)
check("…the worktree is gone and the developer's worktree stepped off the branch",
      not fx.exists() and g(wts / "dev-2", "branch", "--show-current") == "")
t2 = b.item("T-2")
check("…the task goes back to the lead", t2["status"] == "in_qa" and "T-2" not in b.meta().get("escalated", [])
      and not b.meta().get("conflict:T-2"))

L.escalated = set()
check("counters are queued for a reset", "T-2" in b.meta().get("reset_attempts", []))
L.take_resets()
check("…and the lead resets them", f"merge:{INTO}--T-2" not in L.attempts and not b.meta().get("reset_attempts"),
      str(L.attempts))
L.merge_branch(f"{INTO}--T-2", [b.item("T-2")])
check("the lead merges the fixed task", b.item("T-2")["status"] == "done" and
      (iwt / "app.txt").read_text() == "one\ntwo\n")

b.add_item("task", "x", key="T-9", status="blocked")
b.set_meta(escalated=["T-9"])
b.resume("T-9", "try again")
check("Resume with guidance resets the counters too", "T-9" in b.meta().get("reset_attempts", []))

env = {**os.environ, "SDLC_BOARD_DB": str(root / ".sdlc" / "state" / "board.db")}
r = subprocess.run([sys.executable, str(S / "conflicts.py"), "fix", "T-1"], cwd=root, capture_output=True, text=True,
                   env=env)
check("the CLI says when there is nothing to fix", r.returncode == 2 and "no recorded merge conflict" in r.stdout,
      r.stdout + r.stderr)

page = board_server.PAGE if hasattr(board_server, "PAGE") else ""
check("the board shows the conflict and the buttons", all(x in page for x in ("conflictRow(", "Fix it myself",
                                                                             "I fixed it — merge", "api/conflict")))

print("\nALL PASS" if not fails else f"\n{fails} FAILED")
sys.exit(1 if fails else 0)
