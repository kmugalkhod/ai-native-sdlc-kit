"""The designer is only called when a change needs a NEW design.
python tests/test_design_need.py

- a new project (no DESIGN.md, no UI) designs every UI task, whatever the planner said;
- once a design exists, a UI task the planner marked "existing" is built straight from DESIGN.md: no design card,
  no approval, and its description tells the developer to reuse and not invent;
- in a mixed change only the "new" tasks wait for the designer;
- a planner that says nothing is treated as "new" (the safe side); design.mode = always still designs everything.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
S = KIT / "plugins" / "sdlc" / "scripts"
sys.path.insert(0, str(S))
fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + (f" — {str(detail)[:400]}" if detail and not ok else ""))


def project(design_md: bool):
    root = Path(tempfile.mkdtemp(prefix="sdlc-dn-")) / "repo"
    root.mkdir()
    for c in (["init", "-q", "-b", "main"], ["config", "user.email", "t@x"], ["config", "user.name", "t"]):
        subprocess.run(["git", *c], cwd=root, capture_output=True)
    subprocess.run([sys.executable, str(S / "init.py"), "--root", str(root)], cwd=root, capture_output=True)
    if design_md:
        (root / "DESIGN.md").write_text("# DESIGN\n")
    subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=root, capture_output=True)
    os.environ["SDLC_BOARD_DB"] = str(root / ".sdlc" / "state" / "board.db")
    ch = root / "sdlc" / "changes" / "2026-01-01-x"
    ch.mkdir(parents=True, exist_ok=True)
    return root, ch


def breakdown(**design):
    def task(i, ui, deps=()):
        t = {"id": i, "title": i, "files": [f"src/{i}.py"], "acceptance": ["works"], "qa": "api", "ui": ui, "depends_on": list(deps)}
        if i in design:
            t["design"] = design[i]
        return t
    return {"epic": {"title": "Export presets", "description": "d"}, "ui": True, "design_reason": "Only adds a field to the export dialog.",
            "stories": [{"id": "S1", "title": "s", "tasks": [task("T1", False), task("T2", True, ["T1"]), task("T3", True, ["T1"])]}]}


def load(root, ch, data, mode=None):
    import importlib
    import board as BM
    import sdlc_core as C
    import team as T
    importlib.reload(BM)
    cfg = C.load_config(root)
    if mode:
        cfg["team"]["design"]["mode"] = mode
    cwd = os.getcwd()
    os.chdir(root)
    try:
        T.load_breakdown(root, cfg, ch, data, 2)
    finally:
        os.chdir(cwd)
    b = BM.Board()
    tasks = {i["title"]: i for i in b.items() if i["type"] == "task"}
    designs = [i for i in b.items() if i["type"] == "design"]
    dep = lambda k: json.loads(tasks[k]["depends_on"]) if isinstance(tasks[k]["depends_on"], str) else tasks[k]["depends_on"]
    return b, tasks, designs, dep


root, ch = project(design_md=False)
b, tasks, designs, dep = load(root, ch, breakdown(T2="existing", T3="existing"))
check("a new project designs every UI task, whatever the planner said",
      len(designs) == 1 and all(designs[0]["key"] in dep(k) for k in ("T2", "T3")), (designs, dep("T2")))

root, ch = project(design_md=True)
b, tasks, designs, dep = load(root, ch, breakdown(T2="existing", T3="existing"))
check("with a design in place, tasks that reuse it get no design card", designs == [], designs)
check("…they wait only for their real dependencies", dep("T2") == [tasks["T1"]["key"]], dep("T2"))
check("…and the developer is told to reuse, not invent", "no new design" in tasks["T2"]["description"]
      and "needs design" in tasks["T2"]["description"] and "no new design" not in tasks["T1"]["description"], tasks["T2"]["description"])
need = b.meta().get("design_need") or {}
check("the board records the decision and its reason", need.get("new") == [] and len(need.get("existing") or []) == 2
      and "export dialog" in need.get("reason", ""), need)

root, ch = project(design_md=True)
b, tasks, designs, dep = load(root, ch, breakdown(T2="new", T3="existing"))
check("in a mixed change only the new screen waits for the designer", len(designs) == 1 and designs[0]["key"] in dep("T2")
      and designs[0]["key"] not in dep("T3"), (dep("T2"), dep("T3")))
check("…and the designer is given only that task", (b.meta().get("design") or {}).get("ui_tasks") == [tasks["T2"]["key"]], b.meta().get("design"))

root, ch = project(design_md=True)
b, tasks, designs, dep = load(root, ch, breakdown())
check("a planner that says nothing is treated as new", len(designs) == 1 and designs[0]["key"] in dep("T3"))

root, ch = project(design_md=True)
b, tasks, designs, dep = load(root, ch, breakdown(T2="existing", T3="existing"), mode="always")
check("design.mode = always still designs everything", len(designs) == 1 and designs[0]["key"] in dep("T2"))

root, ch = project(design_md=True)
b, tasks, designs, dep = load(root, ch, breakdown(T2="new", T3="new"), mode="never")
check("design.mode = never calls no designer", designs == [])
print("\nALL PASS" if not fails else f"\n{fails} FAILED")
sys.exit(1 if fails else 0)
