#!/usr/bin/env python3
"""Stand-in for Docker Sandboxes' `sbx` CLI, enough for tests/test_sandbox.py.

A "sandbox" is a folder $FAKE_SBX_HOME/<name>/ holding a real git clone; the host repo gets a remote sandbox-<name>
pointing at it (real sbx serves the clone over a git daemon). `exec` runs the command in the clone with the env file,
the host repo visible at /run/sandbox/source, and host.docker.internal reaching this machine (as sbx's proxy does).
"""
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

HOME = Path(os.environ["FAKE_SBX_HOME"])
STATE = HOME / "state.json"


def state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, json.JSONDecodeError):
        return {"sandboxes": {}, "policy": [], "responses": []}


def save(s: dict) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(s, indent=2))


def main(a: list[str]) -> int:
    s = state()
    with open(HOME / "calls.log", "a") as f:
        f.write(" ".join(a) + "\n")
    if a[:1] == ["ls"]:
        print(json.dumps([{"name": n, "status": "running"} for n in s["sandboxes"]]))
        return 0
    if a[:1] == ["create"]:
        name, src = a[a.index("--name") + 1], a[-1]
        clone = HOME / name / "repo"
        r = subprocess.run(["git", "clone", "-q", src, str(clone)], capture_output=True, text=True)
        if r.returncode:
            print(r.stderr, file=sys.stderr)
            return 1
        for k, v in (("user.email", "agent@vm"), ("user.name", name)):
            subprocess.run(["git", "config", k, v], cwd=clone)
        subprocess.run(["git", "remote", "add", f"sandbox-{name}", str(clone)], cwd=src)
        s["sandboxes"][name] = {"source": src, "clone": str(clone)}
        save(s)
        return 0
    if a[:2] == ["policy", "ls"]:
        print("\n".join(f"allow  network  {x}" for x in s["policy"]))
        return 0
    if a[:3] == ["policy", "allow", "network"]:
        s["policy"].append(a[3])
        save(s)
        return 0
    if a[:3] == ["policy", "approval", "ls"]:
        p = HOME / "approvals.txt"
        print(p.read_text() if p.exists() else "")
        return 0
    if a[:3] == ["policy", "approval", "respond"]:
        s["responses"].append([a[3], a[a.index("--option") + 1]])
        save(s)
        return 0
    if a[:1] == ["rm"]:
        s["sandboxes"].pop(a[-1], None)
        save(s)
        return 0
    if a[:1] == ["exec"]:
        i, wd, envf = 1, None, None
        while a[i] != "--" and a[i].startswith("-"):
            if a[i] == "-w":
                wd, i = a[i + 1], i + 2
            elif a[i] == "--env-file":
                envf, i = a[i + 1], i + 2
            elif a[i] == "-e":
                i += 2
            else:
                i += 1
        name, cmd = a[i], a[a.index("--") + 1:]
        sb = s["sandboxes"].get(name)
        if not sb:
            print(f"no sandbox {name}", file=sys.stderr)
            return 125
        env = {**os.environ}
        for line in (Path(envf).read_text().splitlines() if envf else []):
            k, _, v = line.partition("=")
            env[k] = v.replace("host.docker.internal", "127.0.0.1")
        env.pop("SDLC_BOARD_DB", None)  # the host's database is not visible in a VM
        src = shlex.quote(sb["source"]) if cmd[0] == "sh" else sb["source"]  # a shell script needs it quoted
        cmd = [x.replace("/run/sandbox/source", src) for x in cmd]
        return subprocess.run(cmd, cwd=wd or sb["clone"], env=env).returncode
    print(f"fake sbx: unsupported {a}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
