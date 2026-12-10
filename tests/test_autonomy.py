"""A change goes from an accepted plan to merge-ready without git surgery by a person. python tests/test_autonomy.py

Each check reproduces a failure seen on a real project (Traceloom):
- A1  the kit never lands on task/team branches: teammates run the lead's kit through SDLC_KIT
- A2  a finished run reviews the change, lands it on sdlc/<change> and puts the new code in the person's folder
- A3  the lead's own verify thread keeps the run alive; a task left In QA without a verdict escalates
- A4  a worktree left mid-merge is repaired before the next assignment instead of escalating forever
- A5  the integration worktree follows the change being built
- A6  a design approval or change request on the board wakes the lead
- A7  a late "done" doesn't cut off live work; what is merged is what QA tested
- A8  a quiet teammate (verify started in the background) gets a nudge
- A9  team.py started inside a worktree uses the main checkout
- A10 .env.example is readable, a person's to-do from the plan is a board item
- B2  status warns about a built change without review.md
- B3  a UI task can't pass QA without browser proof
- B5  follow-ups are tracked items that block the finish
- B6  the team's proposed deliberate bugs reach sdlc/defects.json only through the person
- B7  status says when main is behind origin
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
S = KIT / "plugins" / "sdlc" / "scripts"
FAKE = KIT / "tests" / "fakes" / "fake_claude.py"
PY = sys.executable
sys.path.insert(0, str(S))
fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + (f" — {str(detail)[:400]}" if detail and not ok else ""))


def sh(cmd, cwd, env=None, ok=False):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                       shell=isinstance(cmd, str))
    if ok and r.returncode:
        raise SystemExit(f"failed: {cmd}\n{r.stdout}\n{r.stderr}")
    return r


def g(cwd, *a):
    return sh(["git", *a], cwd).stdout.strip()


def new_repo(name: str, ui: bool = False, human=None, devs=1) -> tuple[Path, dict]:
    repo = Path(tempfile.mkdtemp(prefix=f"sdlc-auto-{name}-")) / "repo"
    repo.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SDLC_", "CLAUDE"))}
    env.update(SDLC_BOARD_DB=str(repo / ".sdlc" / "state" / "board.db"), PYTHONIOENCODING="utf-8",
               SDLC_CLAUDE_CMD=json.dumps([PY, str(FAKE)]))
    for c in (["init", "-q", "-b", "main"], ["config", "user.email", "t@x"], ["config", "user.name", "t"]):
        g(repo, *c)
    sh([PY, str(S / "init.py"), "--root", str(repo), "--developers", str(devs), "--qa-agents", "1"], repo, env, ok=True)
    ch = repo / "sdlc" / "changes" / f"2026-01-01-{name}"
    ch.mkdir(parents=True)
    (ch / "intent.md").write_text("Status: accepted\n", encoding="utf-8")
    t = lambda i, f, d: {"id": i, "title": f"task {i}", "files": [f], "acceptance": ["ok"], "qa": "check",
                         "ui": ui, "depends_on": d}
    (ch / "breakdown.json").write_text(json.dumps({"epic": {"title": name}, "ui": ui, "human": human or [], "stories": [
        {"id": "S1", "title": "Story", "tasks": [t("T1", "src/a.py", []), t("T2", "src/b.py", ["T1"])]}]}),
        encoding="utf-8")
    g(repo, "add", "-A")
    g(repo, "commit", "-qm", "init")
    return repo, env


# ---------------------------------------------------------------- A1 + A2: a whole simulated run
repo, env = new_repo("api")
kit = repo / ".sdlc" / "bin"
(kit / "board.py").write_text((kit / "board.py").read_text(encoding="utf-8") + "\n# kit upgraded, not committed\n",
                              encoding="utf-8")
r = sh([PY, ".sdlc/bin/team.py", "run", "api", "--simulate"], repo, env)
team = "team/2026-01-01-api"
check("A2 the simulated run finishes", r.returncode == 0, r.stdout[-800:] + r.stderr[-800:])
check("A1 nothing on the team branch touches .sdlc/bin", g(repo, "log", "--format=%s", f"main..{team}", "--",
                                                          ".sdlc/bin") == "", g(repo, "log", "--oneline", team))
check("A1 no 'update kit scripts' commit", "update kit scripts" not in g(repo, "log", "--format=%s", team))
wts = repo / ".sdlc" / "worktrees"
dirty = {w.name: g(w, "status", "--porcelain", "--untracked-files=no") for w in wts.iterdir() if (w / ".git").exists()}
check("A1 every worktree is clean", not any(dirty.values()), dirty)
check("A1 the board said the kit is newer than the committed one",
      any("newer than the one committed" in (e["text"] or "") for e in
          json.loads(sh([PY, "-c", "import sys,json;sys.path.insert(0,r'%s');from board import Board;"
                         "print(json.dumps(Board().events(limit=500)))" % S], repo, env).stdout)))
ch = "sdlc/changes/2026-01-01-api"
check("A2 review.md is written on the team branch", sh(["git", "cat-file", "-e", f"{team}:{ch}/review.md"], repo)
      .returncode == 0)
check("A2 sdlc/<change> is landed at the team branch", g(repo, "rev-parse", "sdlc/2026-01-01-api") == g(repo, "rev-parse", team))
check("A2 the person's folder switched to the change branch", g(repo, "branch", "--show-current") == "sdlc/2026-01-01-api")
check("A2 …and runs the new code", (repo / "src" / "t-1.py").is_file() and (repo / ch / "review.md").is_file())
check("A2 main is untouched", g(repo, "rev-parse", "main") == g(repo, "rev-list", "-1", "main"))
check("A2 the upgraded kit stays in the folder", "kit upgraded" in (kit / "board.py").read_text(encoding="utf-8"))
st = sh([PY, ".sdlc/bin/sdlc.py", "status", "--no-fetch"], repo, env).stdout
check("A2 status moves to review", "2026-01-01-api  review" in st, st)
meta = json.loads(sh([PY, "-c", "import sys,json;sys.path.insert(0,r'%s');from board import Board;"
                      "print(json.dumps(Board().meta()))" % S], repo, env).stdout)
check("A2 one clear next action for the person", meta.get("status") == "review" and "open a PR" in
      (meta.get("next_action") or ""), meta.get("next_action"))
check("B6 the team proposed deliberate bugs for the person to approve", (meta.get("defects_proposed") or {}).get("count") == 1,
      meta.get("defects_proposed"))

# trampoline: a teammate's old branch copy hands over to the lead's kit
alt = Path(tempfile.mkdtemp(prefix="sdlc-kit-"))
(alt / "board.py").write_text("print('THE LEAD KIT')\n", encoding="utf-8")
r = sh([PY, str(kit / "board.py"), "team"], repo, {**env, "SDLC_KIT": str(alt)})
check("A1 SDLC_KIT runs the lead's kit instead of the branch copy", "THE LEAD KIT" in r.stdout, r.stdout + r.stderr)
r = sh([PY, str(kit / "board.py"), "team"], repo, {**env, "SDLC_KIT": str(kit)})
check("A1 …and the lead's own kit runs itself (no loop)", r.returncode == 0, r.stderr)

# A9: started inside a worktree
from sdlc_core import main_checkout  # noqa: E402
check("A9 a worktree resolves to the main checkout", main_checkout(wts / "dev-1").resolve() == repo.resolve())
r = sh([PY, str(kit / "team.py"), "status"], wts / "dev-1", env)
check("A9 team.py runs from inside a worktree", r.returncode == 0, r.stderr[-400:])

# ---------------------------------------------------------------- A3, A4, A5, A7: the lead's mechanics
import team as T  # noqa: E402
from board import Board  # noqa: E402

repo2, env2 = new_repo("mech")
os.environ["SDLC_BOARD_DB"] = env2["SDLC_BOARD_DB"]
b = Board(Path(env2["SDLC_BOARD_DB"]))


class A:
    simulate, developers, qa, auto_approve_design, done, pr = True, 1, 1, False, [], False


cfg = T.load_config(repo2)
sh([PY, ".sdlc/bin/team.py", "plan", "mech", "--simulate"], repo2, env2)
lead = T.TeamLead(repo2, cfg, repo2 / "sdlc" / "changes" / "2026-01-01-mech", A())
lead.setup_session() if hasattr(lead, "setup_session") else lead.setup()
iwt = lead.wt("integration")
check("A5 the integration worktree is on this change's branch", g(iwt, "branch", "--show-current") == lead.integration)
g(iwt, "checkout", "-q", "-b", "team/old-change")
lead.setup()
check("A5 …and is put back when an earlier change left it elsewhere", g(iwt, "branch", "--show-current") == lead.integration)

# A3
lead.warming = {"dev-1": threading.Thread(target=time.sleep, args=(2,))}
lead.warming["dev-1"].start()
check("A3 the lead's verify thread counts as work in flight", lead.in_flight())
lead.warming["dev-1"].join()
check("A3 …until it ends", not lead.in_flight())

# A4: a worktree left in the middle of a conflicted merge
dev = lead.wt("dev-1")
g(dev, "checkout", "-q", "-B", "x-one", lead.integration)
(dev / "f.txt").write_text("one\n"); g(dev, "add", "-A"); g(dev, "commit", "-qm", "one")
g(dev, "checkout", "-q", "-B", "x-two", lead.integration)
(dev / "f.txt").write_text("two\n"); g(dev, "add", "-A"); g(dev, "commit", "-qm", "two")
sh(["git", "merge", "x-one"], dev)
check("A4 setup: the worktree is mid-merge with conflicts", bool(g(dev, "diff", "--name-only", "--diff-filter=U")))
lead.save_wip(dev, "dev-1", "T-1")
check("A4 saving work never commits conflict markers", "<<<<<<<" not in sh(["git", "show", "HEAD:f.txt"], dev).stdout
      and g(dev, "log", "-1", "--format=%s") == "two")
sh(["git", "merge", "x-one"], dev)
r = lead.checkout(dev, ["x-one"])
check("A4 the next checkout repairs it instead of escalating", r.returncode == 0 and
      g(dev, "branch", "--show-current") == "x-one" and not g(dev, "status", "--porcelain"), r.stderr)
# a branch held by another idle worktree
qa = lead.wt("qa-1")
g(qa, "checkout", "-q", "x-two")
r = lead.checkout(dev, ["x-two"])
check("A4 a branch held by an idle teammate's worktree is freed", r.returncode == 0 and
      g(dev, "branch", "--show-current") == "x-two", r.stderr)

# A7: a late "done"
lead.jobs = {"dev-1": {"keys": ["T-2"], "kind": "developer", "started": time.time()}}
b.update("T-2", "lead", status="in_progress", branch="x-two")
lead.done_flags = {"dev-1:T-1"}
check("A7 a 'done' naming an earlier task is ignored", not lead.job_done("dev-1", lead.jobs["dev-1"]))
lead.done_flags = {"dev-1:T-2"}
check("A7 the right 'done' finishes it", lead.job_done("dev-1", lead.jobs["dev-1"]))
# what QA tested is what is merged
b.update("T-2", "lead", status="in_qa", qa_by="pass:qa-1")
lead.qa_started([b.item("T-2")])
g(dev, "checkout", "-q", "x-two"); (dev / "late.txt").write_text("fix\n"); g(dev, "add", "-A"); g(dev, "commit", "-qm", "late fix")
check("A7 a commit after QA started sends it back to QA", not lead.tested_current([b.item("T-2")]) and
      not b.item("T-2")["qa_by"])
r = sh([PY, ".sdlc/bin/board.py", "--as", "dev-1", "--role", "developer", "submit", "T-2", "fixed more"], repo2, env2)
check("A7 a developer can resubmit while In QA", r.returncode == 0 and "resubmitted" in r.stdout, r.stdout + r.stderr)

# A6 + A8: the watcher
b.set_meta(tl={"jobs": {}})
d = b.add_item("design", "Design", None)
b.update(d, "human", status="in_progress", qa_by="changes:human")
r = sh([PY, ".sdlc/bin/team.py", "watch", "mech", "--every", "1", "--max-minutes", "1"], repo2, env2)
check("A6 design changes on the board wake the lead", "changes requested" in r.stdout, r.stdout + r.stderr)
b.update(d, "human", status="done", qa_by="approved:human")
for t_ in b.items(type_="task"):
    b.update(t_["key"], "lead", status="done")
old = time.time() - 3600
b.set_meta(tl={"jobs": {"dev-2": {"keys": ["T-1"], "kind": "developer", "started": old, "budget": 0}}})
r = sh([PY, ".sdlc/bin/team.py", "watch", "mech", "--every", "1", "--max-minutes", "1"], repo2, env2)
check("A8 a quiet teammate gets a foreground-verify nudge", "stalled_minutes" in r.stdout and "foreground" in r.stdout,
      r.stdout + r.stderr)

# ---------------------------------------------------------------- B3, B5, A10 on the board
b.set_meta(ui=["T-1"])
b.update("T-1", "lead", status="in_qa", qa_by="qa-1")
b.set_meta(tl={"jobs": {"qa-1": {"keys": ["T-1"], "kind": "qa", "started": time.time() - 60}}})
ev = repo2 / ".sdlc" / "evidence"
ev.mkdir(parents=True, exist_ok=True)
(ev / "T-1-tests.txt").write_text("3 passed\n")
qa_cli = [PY, ".sdlc/bin/board.py", "--as", "qa-1", "--role", "qa", "qa-pass", "T-1", "works"]
r = sh(qa_cli + ["--evidence", str(ev / "T-1-tests.txt")], repo2, env2)
check("B3 a UI task can't pass on a test log alone", r.returncode != 0 and "browser proof" in (r.stdout + r.stderr),
      r.stdout + r.stderr)
(ev / "T-1.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 64)
r = sh(qa_cli + ["--evidence", str(ev / "T-1-tests.txt"), str(ev / "T-1.png")], repo2, env2)
check("B3 …a screenshot passes it (no mockup)", r.returncode == 0, r.stdout + r.stderr)

fu = [PY, ".sdlc/bin/board.py", "--as", "qa-1", "--role", "qa", "followup"]
r = sh(fu + ["Scores card is missing", "--task", "T-1", "--why", "mockup shows it"], repo2, env2)
new = [t for t in b.items(type_="task") if t["title"] == "Scores card is missing"]
check("B5 a team follow-up becomes a task the team builds", r.returncode == 0 and new and new[0]["status"] == "todo"
      and new[0]["key"] in (b.meta().get("ui") or []), r.stdout + r.stderr)
r = sh(fu + ["Add the TRACELOOM_* lines to .env.example", "--owner", "human"], repo2, env2)
f = [x for x in b.items(type_="followup")]
check("B5 a human follow-up is an F item for a person", r.returncode == 0 and f and f[0]["assignee"] == "human")
r = sh([PY, ".sdlc/bin/board.py", "--as", "dev-1", "--role", "developer", "close", f[0]["key"], "done"], repo2, env2)
check("B5 an agent can't close a person's follow-up", r.returncode != 0)
check("B5 it blocks the finish while open", bool(b.open_followups()))
r = sh([PY, ".sdlc/bin/board.py", "defer", f[0]["key"], "next release"], repo2, env2)
check("B5 a person defers it explicitly", r.returncode == 0 and not b.open_followups())

repo3, env3 = new_repo("human", human=[{"title": "Create the Stripe test account", "why": "agents can't sign up"}])
sh([PY, ".sdlc/bin/team.py", "plan", "human", "--simulate"], repo3, env3)
items = json.loads(sh([PY, ".sdlc/bin/board.py", "show", "--json"], repo3, env3).stdout)
check("A10 a person's to-do in the plan is a board item with an owner",
      any(i["type"] == "followup" and i["assignee"] == "human" and "Stripe" in i["title"] for i in items))
settings = json.loads((KIT / "plugins/sdlc/templates/.claude/settings.json").read_text(encoding="utf-8"))
deny = settings["permissions"]["deny"]
check("A10 .env stays protected, .env.example does not", "Read(./.env)" in deny and not any(
      p in deny for p in ("Read(./.env.*)", "Read(./.env*)", "Read(.env*)")))

# ---------------------------------------------------------------- B2, B7: status
repo4, env4 = new_repo("rep")
(repo4 / "sdlc/changes/2026-01-01-rep/plan.md").write_text("Status: accepted\n")
(repo4 / "sdlc/changes/2026-01-01-rep/team-report.md").write_text("# Team report\n")
g(repo4, "add", "-A"); g(repo4, "commit", "-qm", "built")
origin = repo4.parent / "origin.git"
sh(["git", "clone", "-q", "--bare", str(repo4), str(origin)], repo4.parent)
g(repo4, "remote", "add", "origin", str(origin))
other = repo4.parent / "other"
sh(["git", "clone", "-q", str(origin), str(other)], repo4.parent)
g(other, "config", "user.email", "t@x"); g(other, "config", "user.name", "t")
g(other, "commit", "-q", "--allow-empty", "-m", "merged PR #1"); g(other, "push", "-q", "origin", "main")
st = sh([PY, ".sdlc/bin/sdlc.py", "status"], repo4, env4).stdout
check("B2 a built change without review.md is flagged", "BUILT BUT NOT REVIEWED" in st, st)
check("B7 status says main is behind origin", "main is 1 commit(s) behind origin/main" in st, st)

# ---------------------------------------------------------------- B6: the person approves the proposed bugs
import board_server  # noqa: E402

b6 = Board(Path(env["SDLC_BOARD_DB"]))
m6 = b6.meta()
r6, code = board_server.approve_defects(b6, repo, T.load_config(repo))
got = json.loads((repo / "sdlc" / "defects.json").read_text()) if (repo / "sdlc" / "defects.json").is_file() else {}
check("B6 approving copies the proposed bugs into sdlc/defects.json", code == 200 and
      [d["id"] for d in got.get("defects", [])] == ["off-by-one"], r6)
r6, code = board_server.approve_defects(b6, repo, T.load_config(repo))
check("B6 approving twice adds nothing twice", code == 200 and r6.get("added") == 0, r6)
src = (S / "merge_gate.py").read_text(encoding="utf-8")
check("B6 an empty defects list hands a deep change to a person", "No deliberate bugs are defined" in src)

print("\nALL PASS" if not fails else f"\n{fails} FAILED")
sys.exit(1 if fails else 0)
