"""A finished team run with some rework, for tests/test_run_report.py (and board screenshots). python seed_run.py <project> [<claude config dir>]"""
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

root = Path(sys.argv[1])
sys.path.insert(0, str(root / ".sdlc" / "bin"))
from board import Board  # noqa: E402

db = root / ".sdlc/state/board.db"
b = Board(db)
t0 = datetime.now(timezone.utc) - timedelta(minutes=46)
T = lambda m: (t0 + timedelta(minutes=m)).strftime("%Y-%m-%dT%H:%M:%SZ")
b.set_meta(change="2026-11-17-edit-expense", status="done", created_at=T(0), escalated=["T-5"])
st = b.add_item("story", "Edit an expense")
st2 = b.add_item("story", "Keep the list right after edits")
tasks = [("PUT /api/expenses/{id} with the POST validation", st, "dev-1"),
         ("Edit button fills the form; Save updates the row", st, "dev-2"),
         ("Shared amount/date/note validation", st, "dev-1"),
         ("Re-sort the list after an edited date", st2, "dev-2"),
         ("Update the API notes for PUT", st2, "dev-1")]
keys = [b.add_item("task", t, parent_key=p) for t, p, _ in tasks]
for k, (_, _, who) in zip(keys, tasks):
    b.update(k, "lead", assignee=who)
for name, role, cost, runs in (("dev-1", "developer", 1.12, 5), ("dev-2", "developer", 0.71, 3), ("qa-1", "qa", 0.46, 4),
                               ("lead", "lead", 0.93, 1)):
    b.upsert_agent(name, role=role, status="idle")
    with b.conn() as c:
        c.execute("UPDATE agents SET cost=?, runs=? WHERE name=?", (cost, runs, name))
ev = []
def e(m, key, actor, kind, text): ev.append((T(m), key, actor, kind, text))
e(1, None, "lead", "system", "plan loaded: 2 stories, 5 tasks")
for i, k in enumerate(keys):
    e(2 + i, k, "lead", "assign", f"assigned to {tasks[i][2]}")
    e(3 + i, k, tasks[i][2], "status", "To Do → In Progress")
e(14, keys[0], "qa-1", "qa", "FAIL: PUT accepts a negative amount; POST rejects it")
e(15, keys[0], "dev-1", "status", "In QA → In Progress")
e(22, keys[0], "qa-1", "qa", "PASS: negative and empty amounts rejected, same messages as POST")
e(23, keys[0], "lead", "status", "In QA → Done")
e(19, keys[1], "qa-1", "qa", "PASS: Edit fills the form, Save updates the row")
e(20, keys[1], "lead", "status", "In QA → Done")
e(12, keys[2], "lead", "status", "In QA → Done")
e(27, keys[3], "qa-1", "qa", "FAIL: list order not refreshed after saving a new date")
e(31, keys[3], "dev-2", "system", "dev-2 stopped without submitting — retrying")
e(38, keys[3], "qa-1", "qa", "PASS: list re-sorted by date after save")
e(39, keys[3], "lead", "status", "In QA → Done")
e(33, keys[4], "lead", "status", "stuck: review sent it back twice — the notes describe a PATCH endpoint that does not exist")
e(41, keys[4], "human", "status", "escalated:T-5: resume — PUT only, no PATCH")
e(45, keys[4], "lead", "status", "In QA → Done")
e(44, None, "lead", "system", "integration verify: PASS")
with sqlite3.connect(db) as c:
    c.executemany("INSERT INTO events(ts,item_key,actor,kind,text) VALUES(?,?,?,?,?)", ev)
    c.execute("UPDATE items SET status='done' WHERE type='task'")
    c.execute("UPDATE items SET status='done' WHERE type='story'")
with open(root / ".sdlc/audit.jsonl", "a") as f:
    for m, kind, by in ((0.5, "intent", "kunal"), (0.8, "spec", "YOLO (kunal)"), (1.0, "plan", "kunal"), (40, "escalated:T-5", "kunal"),
                        (45.5, "review", "YOLO (kunal)")):
        f.write(json.dumps({"ts": T(m), "event": "gate", "kind": kind, "decision": "approve", "by": by}) + "\n")
b.send("human", "dev-1", "Use integer cents for amounts.", keys[0])
b.send("dev-1", "human", "Done: stored as cents, converted at the API edge.", keys[0])
print("seeded", keys)

# Claude Code session records (cost per agent and task, failed tool calls)
if len(sys.argv) > 2:
    proj = Path(sys.argv[2]) / "projects" / "demo"
    proj.mkdir(parents=True, exist_ok=True)
    n = 0
    def session(agent, key, start, calls, errors=()):
        global n
        n += 1
        lines = [{"type": "user", "cwd": str(root), "timestamp": T(start),
                  "message": {"content": f"You are {agent} on the team. YOUR TASK {key}: build it." if agent != "lead" else "/sdlc:loop --team Edit an expense"}}]
        for i in range(calls):
            m = start + i * 0.6
            lines.append({"type": "assistant", "cwd": str(root), "timestamp": T(m), "message": {
                "id": f"m{n}-{i}", "model": "claude-sonnet-5-5", "usage": {"input_tokens": 20000, "output_tokens": 2000,
                "cache_read_input_tokens": 80000, "cache_creation_input_tokens": 0},
                "content": [{"type": "tool_use", "id": f"tu{n}-{i}", "name": "Bash", "input": {"command": "pytest -q"}}]}})
        for j, (cmd, err) in enumerate(errors):
            tid = f"te{n}-{j}"
            lines.append({"type": "assistant", "cwd": str(root), "timestamp": T(start + 1 + j), "message": {"id": f"x{n}-{j}",
                          "model": "claude-sonnet-5-5", "usage": {"input_tokens": 1, "output_tokens": 1},
                          "content": [{"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": cmd}}]}})
            lines.append({"type": "user", "cwd": str(root), "timestamp": T(start + 1 + j), "message": {"content": [
                {"type": "tool_result", "tool_use_id": tid, "is_error": True, "content": err}]}})
        (proj / f"{agent}-{key}.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    session("lead", "-", 0, 14)
    session("dev-1", keys[0], 2, 9, [("npm run test", "npm error Missing script: \"test\"")] * 3)
    session("dev-1", keys[2], 4, 3)
    session("dev-1", keys[4], 6, 4, [("git push origin main", "Permission to use Bash with command git push origin main has been denied.")])
    session("dev-2", keys[1], 3, 6)
    session("dev-2", keys[3], 5, 5)
    session("qa-1", keys[0], 13, 4)
    session("qa-1", keys[3], 26, 3)
    print("transcripts in", proj)
