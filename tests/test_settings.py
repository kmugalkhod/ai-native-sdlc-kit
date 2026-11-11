"""sdlc.yaml: the one settings file a person edits (YOLO, model per phase, team size, ports, commands).
Init creates it filled in; it drives the config; the board and gate.py write into it keeping comments; the main session
may edit it when asked, agents working on their own may not. python tests/test_settings.py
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
import sdlc_core as C  # noqa: E402

ENV = {**os.environ}
ENV.pop("SDLC_AGENT", None)
fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))


def repo(*init_args):
    root = Path(tempfile.mkdtemp(prefix="sdlc-set-"))
    for c in (["git", "init", "-q", "-b", "main"], ["git", "config", "user.email", "t@x"], ["git", "config", "user.name", "Kunal"]):
        subprocess.run(c, cwd=root)
    r = subprocess.run([sys.executable, str(S / "init.py"), "--root", str(root), *init_args], cwd=root, capture_output=True, text=True)
    return root, r


def hook(root, mode, tool_input, tool="Edit", env=None, **payload):
    return subprocess.run([sys.executable, str(S / "sdlc_hooks.py"), mode], capture_output=True, text=True, env=env or ENV,
                          input=json.dumps({"cwd": str(root), "tool_name": tool, "tool_input": tool_input, **payload}))


def gate(root, *args, env=None):
    r = subprocess.run([sys.executable, str(root / ".sdlc/bin/gate.py"), *args], cwd=root, capture_output=True, text=True,
                       env=env or ENV)
    return r.returncode, r.stdout + r.stderr


def main():
    # ---- the parser handles what people write
    text = """# top comment
yolo: yes   # on
models:
  spec: haiku  # a comment
  build: "sonnet"
team:
  developers: 3
commands:
  test: .venv/bin/python -m pytest -q
  start: ".venv/bin/uvicorn app.main:app --port {port}"   # quoted, with a colon
  lint:
ports:
  board: 8766
"""
    s = C.parse_settings(text)
    check("parser: booleans, numbers, quoted and bare strings, comments, empty values",
          s == {"yolo": True, "models": {"spec": "haiku", "build": "sonnet"}, "team": {"developers": 3},
                "commands": {"test": ".venv/bin/python -m pytest -q", "start": ".venv/bin/uvicorn app.main:app --port {port}",
                             "lint": ""}, "ports": {"board": 8766}}, json.dumps(s))

    # ---- init creates it, filled with the detected values, and keeps it out of git
    root, r = repo("--test", ".venv/bin/python -m pytest -q", "--qa-start", ".venv/bin/uvicorn app.main:app --port {port}")
    y = root / "sdlc.yaml"
    out = json.loads(r.stdout or "{}")
    check("init creates sdlc.yaml", y.is_file() and "sdlc.yaml" in out.get("created", []), r.stdout[-300:] + r.stderr[-300:])
    st = C.read_settings(root)
    check("it holds the detected commands and the defaults",
          st.get("commands", {}).get("test") == ".venv/bin/python -m pytest -q"
          and st["commands"].get("start") == ".venv/bin/uvicorn app.main:app --port {port}"
          and st.get("yolo") is False and st.get("models", {}).get("build") == "sonnet"
          and st.get("ports", {}).get("board") == 8765 and st.get("team", {}).get("developers") == 2, json.dumps(st))
    ign = subprocess.run(["git", "check-ignore", "-q", "sdlc.yaml"], cwd=root).returncode == 0
    check("it is ignored by git (personal settings)", ign)
    again = json.loads(subprocess.run([sys.executable, str(S / "init.py"), "--root", str(root)], cwd=root, capture_output=True,
                                      text=True).stdout or "{}")
    check("init never overwrites it", "sdlc.yaml" in again.get("skipped_existing", []))

    # ---- editing the file by hand drives the config
    y.write_text(y.read_text().replace("build: sonnet", "build: haiku").replace("board: 8765", "board: 8799")
                 .replace("yolo: false", "yolo: true"), encoding="utf-8")
    cfg = C.load_config(root)
    check("a hand edit sets the build model for developers, helpers and the single-agent build",
          cfg["models"]["build"] == cfg["team"]["models"]["developer"] == cfg["team"]["models"]["helper"] == "haiku")
    check("a hand edit sets the board port and YOLO", cfg["team"]["board_port"] == 8799 and C.yolo(root))
    check("the start command reaches QA and the holdout run",
          cfg["team"]["qa"]["start_cmd"] == cfg["holdout"]["start_cmd"] == ".venv/bin/uvicorn app.main:app --port {port}")
    check("the board shows the hand edit as an override",
          next(m for m in C.phase_models(root) if m["phase"] == "build")["override"] == "haiku")

    # ---- the board / gate.py write into the same file, keeping comments
    code, _ = gate(root, "models", "all=sonnet", "review=opus")
    code2, _ = gate(root, "yolo", "off")
    body = y.read_text()
    st = C.read_settings(root)
    check("gate.py models / yolo write into sdlc.yaml", code == code2 == 0 and st["models"]["review"] == "opus"
          and st["models"]["build"] == "sonnet" and st["yolo"] is False, json.dumps(st))
    check("writes keep the comments and layout", "# writing the code (developers)" in body and "# AI-native SDLC settings" in body
          and body.count("models:") == 1, body[:400])
    c = C.write_controls(root, by="Kunal on the board", models={"qa": "haiku"}, yolo=True)
    check("the board's switches land in sdlc.yaml too", C.read_settings(root)["models"]["qa"] == "haiku" and c["yolo"] is True
          and C.read_controls(root).get("updated_by") == "Kunal on the board")
    C.write_controls(root, models={"qa": ""})
    check("clearing a board pick puts the default back", C.read_settings(root)["models"]["qa"] == "sonnet")

    # ---- an older project: board picks in controls.json move into the new file
    root2, _ = repo()
    (root2 / "sdlc.yaml").unlink()
    C.state_path(root2, C.CONTROLS).parent.mkdir(parents=True, exist_ok=True)
    C.state_path(root2, C.CONTROLS).write_text(json.dumps({"yolo": True, "models": {"build": "haiku"}, "updated_by": "x"}))
    C.ensure_settings(root2)
    st2, ctl2 = C.read_settings(root2), C.read_controls(root2)
    check("older board picks move into sdlc.yaml once", st2["yolo"] is True and st2["models"]["build"] == "haiku"
          and "models" not in ctl2 and "yolo" not in ctl2 and ctl2.get("updated_by") == "x", json.dumps([st2, ctl2]))

    # ---- who may change it
    target = {"file_path": str(root / "sdlc.yaml"), "old_string": "yolo: true", "new_string": "yolo: false"}
    check("the main session may edit sdlc.yaml when the person asks", hook(root, "pre-edit", target).returncode == 0)
    check("a subagent may not", hook(root, "pre-edit", target, agent_type="general-purpose").returncode == 2)
    check("a team agent may not", hook(root, "pre-edit", target, env={**ENV, "SDLC_AGENT": "dev-1"}).returncode == 2)
    blocked = [hook(root, "pre-bash", {"command": c}, tool="Bash", env={**ENV, "SDLC_AGENT": "dev-1"}).returncode == 2
               for c in ("sed -i 's/yolo: false/yolo: true/' sdlc.yaml", "echo 'yolo: true' >> sdlc.yaml",
                         "cp /tmp/x sdlc.yaml", "python3 .sdlc/bin/gate.py models all=haiku")]
    ok = hook(root, "pre-bash", {"command": "cat sdlc.yaml"}, tool="Bash", env={**ENV, "SDLC_AGENT": "dev-1"}).returncode == 0
    check("agents can't change it from the shell either, but can read it", all(blocked) and ok, str(blocked))

    print("ALL PASS" if not fails else f"{fails} FAILED")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
