"""A run started from the board carries on after its lead session has ended.
python tests/test_board_resume.py

- nothing is resumed while the lead is alive, or when no gate changed after it ended;
- a gate decided after the lead ended resumes the SAME session (claude --resume <its id>) with a note;
- the run file then points at the new process and log, and keeps what the run was asked.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT / "plugins" / "sdlc" / "scripts"))
import board_server as B  # noqa: E402

fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + (f" — {str(detail)[:300]}" if detail and not ok else ""))


SID = "d367cd3e-46a9-40f6-93c4-33b90cfbcacc"
root = Path(tempfile.mkdtemp(prefix="sdlc-resume-"))
st = root / ".sdlc" / "state"
(st / "logs").mkdir(parents=True)
(st / "gates").mkdir()
(st / "logs" / "lead-a.jsonl").write_text('{"type":"system","session_id":"%s"}\n' % SID)
bind = root / "bin"
bind.mkdir()
fake = bind / ("claude.cmd" if os.name == "nt" else "claude")
fake.write_text(('@echo %%* > "%s"\n' if os.name == "nt" else '#!/bin/sh\necho "$@" > "%s"\n') % (root / "args.txt"))
fake.chmod(0o755)
os.environ["PATH"] = str(bind) + os.pathsep + os.environ["PATH"]


def run_file(**kw):
    (st / B.RUN).write_text(json.dumps({"idea": "voice studio", "team": True, "log": ".sdlc/state/logs/lead-a.jsonl", **kw}))


run_file(pid=os.getpid())
check("a lead that is still alive is left alone", B.resume_run(root, "x") == {})
run_file(pid=999999)
check("no gate changed since it ended: nothing to resume", B.resume_if_waiting(root) == {})
time.sleep(1.1)
(st / "gates" / "c.json").write_text('{"intent": {"status": "approved"}}')
check("a gate decided after it ended resumes the run", B.resume_if_waiting(root) == {"ok": True})
for _ in range(30):
    if (root / "args.txt").exists():
        break
    time.sleep(0.1)
args = (root / "args.txt").read_text() if (root / "args.txt").exists() else ""
check("it resumes the same session", f"--resume {SID}" in args, args)
check("headless, in auto permission mode", "--permission-mode auto" in args and args.lstrip().startswith("-p"), args)
d = json.loads((st / B.RUN).read_text())
check("the run file points at the new log", d["log"] != ".sdlc/state/logs/lead-a.jsonl" and (root / d["log"]).exists(), d)
check("…and keeps what the run was asked", d["idea"] == "voice studio" and d["team"] is True and d["resumed"] == 1, d)
# a busy lead: the person's message gets an answer now, from a short side call
from board import Board  # noqa: E402

fake.write_text('#!/bin/sh\ncase "$*" in *"Are you working"*) echo \'{"result": "{\\"reply\\": \\"Yes, writing the spec.\\", \\"handled\\": true}"}\';; '
                '*) echo \'{"result": "{\\"reply\\": \\"The lead will pick this up after its step.\\", \\"handled\\": false}"}\';; esac\n')
b = Board(st / "board.db")
m1 = b.send("human", "lead", "Are you working")
r = B.quick_reply(root, b, m1, "Are you working")
with b.conn() as c:
    rows = c.execute("SELECT sender, recipient, text, reply_to FROM messages WHERE reply_to=?", (m1,)).fetchall()
    read1 = c.execute("SELECT read FROM messages WHERE id=?", (m1,)).fetchone()[0]
check("a question is answered at once, in the thread", r.get("ok") and len(rows) == 1 and rows[0][0] == "lead"
      and "writing the spec" in rows[0][2], (r, rows))
check("…and marked read, so the lead does not answer it twice", read1 == 1, read1)
m2 = b.send("human", "lead", "Use Postgres instead")
r = B.quick_reply(root, b, m2, "Use Postgres instead")
with b.conn() as c:
    read2 = c.execute("SELECT read FROM messages WHERE id=?", (m2,)).fetchone()[0]
check("an instruction is acknowledged but stays unread for the lead", r.get("ok") and r.get("handled") is False and read2 == 0, (r, read2))
b.upsert_agent("planner", status="working", activity="splitting tasks")
m3 = b.send("human", "planner", "Are you working")
r = B.quick_reply(root, b, m3, "Are you working", "planner")
with b.conn() as c:
    rows = c.execute("SELECT sender FROM messages WHERE reply_to=?", (m3,)).fetchall()
    read3 = c.execute("SELECT read FROM messages WHERE id=?", (m3,)).fetchone()[0]
check("a message to the planner is answered in its name and closed", r.get("ok") and [tuple(x) for x in rows] == [("planner",)] and read3 == 1, (r, rows, read3))

# the watchdog: a lead that stopped is explained or restarted, never left silent
fake.write_text('#!/bin/sh\necho "$@" > "%s"\n' % (root / "args.txt"))


class Stages:
    def __init__(self, *s):
        self.s = s

    def stages(self, change=None):
        return {"stages": [{"state": x} for x in self.s]}


def dead(log_text, **kw):
    (st / "logs" / "lead-w.jsonl").write_text('{"session_id":"%s"}\n' % SID + log_text)
    (st / B.RUN).write_text(json.dumps({"idea": "x", "team": True, "pid": 999999, "log": ".sdlc/state/logs/lead-w.jsonl", **kw}))


def told():
    with b.conn() as c:
        return [r[0] for r in c.execute("SELECT text FROM messages WHERE sender='board'")]


dead("Failed to authenticate: OAuth session expired and could not be refreshed")
r1, r2 = B.watch_lead_once(root, Stages("done", "active"), b), B.watch_lead_once(root, Stages("done", "active"), b)
check("an expired login is explained once, with the command", (r1, r2) == ("auth", "auth") and len(told()) == 1
      and "claude auth login" in told()[0], (r1, r2, told()))
dead("")
check("a waiting gate is left for the person", B.watch_lead_once(root, Stages("done", "waiting"), b) == "gate")
dead("")
check("a finished change is left alone", B.watch_lead_once(root, Stages("done", "skipped", "done"), b) == "done")
dead("Traceback: boom")
check("a crash in the middle is resumed", B.watch_lead_once(root, Stages("done", "active", "pending"), b) == "resumed")
dead("Traceback: boom", auto=[time.time() - 100, time.time() - 200, time.time() - 300])
n = len(told())
check("after 3 restarts in an hour it stops and asks", B.watch_lead_once(root, Stages("done", "active"), b) == "stuck"
      and len(told()) == n + 1, told())
dead("You have hit your usage limit", auto=[time.time() - 30])
check("at the usage limit it waits 10 minutes between tries", B.watch_lead_once(root, Stages("active"), b) == "limit-wait")
dead("You have hit your usage limit", auto=[time.time() - 700])
check("…then tries again", B.watch_lead_once(root, Stages("active"), b) == "resumed")
dead("", stopped=True)
check("a run the person stopped is never restarted", B.watch_lead_once(root, Stages("active"), b) == "idle")
# a board belongs to one project
other = Path(tempfile.mkdtemp(prefix="sdlc-other-")) / "voiceloom"
(other / ".git").mkdir(parents=True)
(st / B.RUN).unlink()
r = B.start_run(root, f"Add pacing. Repo: {other} - build there", True)
check("a request naming another repository is refused, with the command to open its board",
      "another repository" in r.get("error", "") and f"cd {other}" in r.get("error", ""), r)
print("\nALL PASS" if not fails else f"\n{fails} FAILED")
sys.exit(1 if fails else 0)
