"""Docker Sandbox mode (team.mode: sandbox) against a stand-in sbx. python tests/test_sandbox.py

- a teammate's sandbox is created once (clone mode), allowed to reach only the agent port and the QA/design ports;
- before a run its clone gets the agent's branch from the host worktree; the agent runs there with no permission
  prompts, MCP inline, host paths rewritten; its commits come back to the host worktree afterwards;
- board.py in the VM forwards to the board's agent port with a token: comments, submits and QA evidence land in the
  host board as if local; no token, a claimed human, or a human-only command are refused; the board's own port is
  never the one sandboxes call;
- blocked sites a sandbox asked for show in the Needs-you inbox and can be allowed;
- Agent Teams mode (team.py prepare) refuses sandbox mode: only the background runner starts sandboxes.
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
FAKES = KIT / "tests" / "fakes"
sys.path.insert(0, str(S))

fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def sh(cmd, cwd, **kw):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, **kw)


def main():
    home = Path(tempfile.mkdtemp(prefix="fakesbx-"))
    fbin = home / "bin"
    fbin.mkdir()
    for name, src in (("sbx", "fake_sbx.py"), ("claude", "fake_vm_claude.py")):
        (fbin / name).write_text(f"#!/usr/bin/env bash\nexec {sys.executable} {FAKES / src} \"$@\"\n")
        (fbin / name).chmod(0o755)
    os.environ.update({"FAKE_SBX_HOME": str(home), "PATH": f"{fbin}{os.pathsep}{os.environ['PATH']}"})
    for k in ("SDLC_AGENT", "SDLC_ROLE", "SDLC_BOARD_DB", "SDLC_BOARD_URL"):
        os.environ.pop(k, None)

    root = Path(tempfile.mkdtemp(prefix="sdlc-sbx-")) / "Expense App"
    root.mkdir()
    for c in (["git", "init", "-q", "-b", "main"], ["git", "config", "user.email", "t@x"], ["git", "config", "user.name", "K"]):
        sh(c, root)
    (root / "a.txt").write_text("x\n")
    sh(["git", "add", "-A"], root); sh(["git", "commit", "-qm", "init"], root)
    sh([sys.executable, str(S / "init.py"), "--root", str(root)], root)
    sh(["git", "add", "-A"], root); sh(["git", "commit", "-qm", "sdlc"], root)
    os.chdir(root)

    import sdlc_core as C
    import sandbox as SB
    from board import Board
    import team

    agent_port, board_port = free_port(), free_port()
    cfgp = root / ".sdlc" / "config.json"
    cj = json.loads(cfgp.read_text())
    cj.setdefault("team", {})["sandbox"] = {"agent_port": agent_port}
    cfgp.write_text(json.dumps(cj, indent=2))
    C.update_settings(root, {"team.mode": "sandbox"})
    cfg = C.load_config(root)
    check("sandbox mode is read from sdlc.yaml, developers and QA get sandboxes",
          SB.enabled(cfg) and SB.sandboxed(cfg, "developer") and SB.sandboxed(cfg, "qa") and not SB.sandboxed(cfg, "helper"))

    db = root / ".sdlc" / "state" / "board.db"
    srv = subprocess.Popen([sys.executable, str(S / "board_server.py"), "--port", str(board_port)], cwd=root,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{board_port}/api/controls", timeout=2)
                break
            except Exception:
                time.sleep(0.25)

        b = Board(db)
        st = b.add_item("story", "Edit an expense")
        key = b.add_item("task", "PUT /expenses/{id}", parent_key=st)
        branch = "team/c1--" + key
        wt = root / ".sdlc" / "worktrees" / "dev-1"
        sh(["git", "worktree", "add", "-q", "-b", branch, str(wt), "main"], root)
        b.update(key, "lead", status="in_progress", assignee="dev-1", branch=branch)
        os.environ["FAKE_TASK"] = key

        env = {"SDLC_AGENT": "dev-1", "SDLC_ROLE": "developer", "SDLC_BOARD_URL": SB.board_url(cfg),
               "SDLC_BOARD_TOKEN": SB.token(root)}
        prompt = f"Build {key}. Your own git worktree is {wt} on branch {branch}. Mockup: http://127.0.0.1:8690/x.html"
        run = team.AgentRun(b, "dev-1", wt, prompt, "sonnet", ["Read", "Bash(pytest*)"], key, 5,
                            mcp={"playwright": {"command": "npx", "args": ["-y", "@playwright/mcp", "--executable-path", "/host/chrome"]}},
                            extra_env=env, add_dirs=["/host/other"], plugin_dir="/host/plugin",
                            sandbox={"root": root, "cfg": cfg})
        run.run()
        st_ = json.loads((home / "state.json").read_text())
        name = SB.name(root, "dev-1")
        check("the agent's sandbox is created in clone mode, once", name in st_["sandboxes"] and name == "sdlc-expense-app-dev-1",
              str(st_["sandboxes"].keys()))
        check("sandboxes may reach only the agent port and the QA/design ports, never the board's own port",
              f"localhost:{agent_port}" in st_["policy"] and f"localhost:{board_port}" not in st_["policy"]
              and f"localhost:{cfg['team']['qa']['port_base']}" in st_["policy"], str(st_["policy"]))
        rec = json.loads((home / "claude-dev-1.json").read_text())
        a = rec["argv"]
        check("it ran inside, with no permission prompts, MCP inline, no host folders",
              a[0] == "-p" and a[a.index("--permission-mode") + 1] == "bypassPermissions" and "--add-dir" not in a
              and "--plugin-dir" not in a and "Bash(git push*)" in a and "/host/chrome" not in " ".join(a)
              and "playwright" in json.loads(a[a.index("--mcp-config") + 1])["mcpServers"], str(a))
        check("…in its own clone, on the task branch, with the board reached by URL and token only",
              Path(rec["cwd"]).resolve() == (home / name / "repo").resolve() and "SDLC_BOARD_DB" not in rec["env"]
              and rec["env"].get("SDLC_BOARD_TOKEN") == SB.token(root), json.dumps(rec)[:400])
        check("the prompt names the clone's folder and host.docker.internal, not this machine's paths",
              str(wt) not in rec["prompt"] and rec["cwd"] in rec["prompt"] and "http://host.docker.internal:8690" in rec["prompt"],
              rec["prompt"])
        check("the run itself reported no error", not run.error, str(run.error))
        log = sh(["git", "log", "--oneline", "-1"], wt).stdout
        check("the sandbox's commit came back to the host worktree, on the same branch",
              f"{key}: feature" in log and (wt / "feature.txt").is_file()
              and sh(["git", "rev-parse", "--abbrev-ref", "HEAD"], wt).stdout.strip() == branch, log)
        it = b.item(key)
        evs = [e["text"] for e in b.events(item_key=key, limit=50)]
        check("board.py in the VM reached the host board: comment and submit as dev-1",
              it["status"] == "in_qa" and "hello from the VM" in evs, json.dumps([it["status"], evs]))
        check("…and the agent's token stays private", oct((root / ".sdlc/state/agent-token").stat().st_mode)[-3:] == "600")

        # QA in a VM: evidence bytes go to the host and are kept there
        qdir = Path(tempfile.mkdtemp(prefix="vm-qa-"))
        (qdir / "evidence-api.txt").write_text("HTTP/1.1 200 OK\n")
        qenv = {**os.environ, "SDLC_AGENT": "qa-1", "SDLC_ROLE": "qa", "SDLC_BOARD_URL": f"http://127.0.0.1:{agent_port}",
                "SDLC_BOARD_TOKEN": SB.token(root)}
        r = sh([sys.executable, str(S / "board.py"), "qa-pass", key, "all good", "--evidence", "evidence-api.txt"], qdir, env=qenv)
        kept = list((root / ".sdlc/state/evidence" / key).glob("*evidence-api.txt"))
        check("a QA pass from a VM carries its evidence to the host", r.returncode == 0 and kept
              and kept[0].read_text() == "HTTP/1.1 200 OK\n" and (b.item(key)["qa_by"] or "").startswith("pass:qa-1"),
              r.stdout + r.stderr)

        bad = [sh([sys.executable, str(S / "board.py"), *args], qdir, env={**qenv, **e})
               for args, e in ((["comment", key, "x"], {"SDLC_BOARD_TOKEN": "wrong"}),
                               (["--as", "human", "comment", key, "x"], {}),
                               (["design-approve", key], {}))]
        check("refused: a wrong token, claiming to be the human, a human-only command",
              all(x.returncode for x in bad), " | ".join((x.stdout + x.stderr).strip()[:80] for x in bad))
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{agent_port}/api/board", timeout=3)
            only = False
        except urllib.error.HTTPError as e:
            only = e.code == 404
        check("the agent port serves board.py calls only, not the board", only)

        (home / "approvals.txt").write_text("network:abc-123  registry.example.com:443  sdlc-expense-app-dev-1  "
                                            "allow (Allow), dismiss (Dismiss)\n")
        snap = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{board_port}/api/board", timeout=5).read())
        sites = snap.get("blocked_sites") or []
        check("a blocked site a sandbox asked for is in the board's data, with which sandbox",
              sites and sites[0]["id"] == "network:abc-123" and "registry.example.com" in sites[0]["text"]
              and snap.get("sandbox_roles") == ["developer", "qa"], json.dumps(sites))
        req = urllib.request.Request(f"http://127.0.0.1:{board_port}/api/sandbox/approval", method="POST",
                                     data=json.dumps({"id": "network:abc-123", "option": "allow"}).encode(),
                                     headers={"Content-Type": "application/json"})
        ok = json.loads(urllib.request.urlopen(req, timeout=5).read()).get("ok")
        check("…and Allow answers it", ok and ["network:abc-123", "allow"] in json.loads((home / "state.json").read_text())["responses"])
        page = urllib.request.urlopen(f"http://127.0.0.1:{board_port}/", timeout=5).read().decode()
        check("the page shows sandboxed agents and blocked-site requests", "S.blocked_sites=d.blocked_sites" in page and "S.sandbox_roles=d.sandbox_roles" in page and "SANDBOX" in page)

        r = sh([sys.executable, str(S / "team.py"), "prepare", "c1"], root)
        check("Agent Teams mode refuses sandbox mode and names Background mode", r.returncode and "Background mode" in r.stderr,
              r.stderr[-300:])
        calls = (home / "calls.log").read_text().count("create ")
        run2 = team.AgentRun(b, "dev-1", wt, prompt, "sonnet", [], key, 5, extra_env=env, sandbox={"root": root, "cfg": cfg})
        b.update(key, "lead", status="in_progress")
        run2.run()
        check("the next run reuses the sandbox and builds on the branch", (home / "calls.log").read_text().count("create ") == calls
              and not run2.error and (wt / "feature.txt").read_text().count("built") == 2, str(run2.error))
    finally:
        srv.terminate()

    print("ALL PASS" if not fails else f"{fails} FAILED")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
