"""The run report: was this run worth it, and what to change. python tests/test_run_report.py

Seeds a finished team run (5 tasks, 2 QA fails, a retry, an escalation, a denied `git push`, the same failing
command three times, approvals by a person and by the gate itself) and checks the numbers, the problem labels with
their advice, the CLI and the board's Report tab.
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
fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def main():
    root = Path(tempfile.mkdtemp(prefix="sdlc-report-")) / "expense-app"
    root.mkdir()
    cfg = Path(tempfile.mkdtemp(prefix="cc-"))
    for c in (["git", "init", "-q", "-b", "main"], ["git", "-c", "user.email=t@x", "-c", "user.name=K", "commit", "-q", "--allow-empty", "-m", "i"]):
        subprocess.run(c, cwd=root)
    subprocess.run([sys.executable, str(S / "init.py"), "--root", str(root)], cwd=root, capture_output=True)
    (root / ".sdlc/state").mkdir(parents=True, exist_ok=True)
    r = subprocess.run([sys.executable, str(KIT / "tests/fakes/seed_run.py"), str(root), str(cfg)], capture_output=True, text=True)
    check("seeded a finished run", r.returncode == 0, r.stderr[-300:])
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("SDLC_")}, "CLAUDE_CONFIG_DIR": str(cfg)}
    out = subprocess.run([sys.executable, str(S / "run_report.py"), "--json"], cwd=root, capture_output=True, text=True, env=env)
    try:
        d = json.loads(out.stdout)
    except ValueError:
        d = {}
        print(out.stderr[-500:])
    s = d.get("summary") or {}
    check("tasks, first-time-right and rework", s.get("tasks") == 5 and s.get("done") == 5 and s.get("first_pass") == 3
          and s.get("sent_back") == 2 and s.get("retries") == 1 and s.get("escalated") == 1, json.dumps(s))
    check("cost from Claude Code's session records, per agent and per task",
          3.0 < s.get("cost", 0) < 3.5 and d["agents"][0]["name"] == "dev-1" and d["tasks"][0]["key"] == "T-1"
          and d["tasks"][0]["cost"] > 0.5, json.dumps([s.get("cost"), d.get("agents"), d.get("tasks", [])[:1]]))
    check("time: start to last step, and per task", 40 <= s.get("minutes", 0) <= 50
          and {t["key"]: t["minutes"] for t in d["tasks"]}.get("T-4") == 34.0, json.dumps([s.get("minutes"), d.get("tasks")]))
    check("what it needed from a person vs approved itself", s.get("your_approvals") == 3 and s.get("auto_approvals") == 2
          and s.get("your_messages") == 1 and s.get("answers_to_you") == 1, json.dumps(s))
    probs = {p["id"]: p for p in d.get("problems", [])}
    check("problems from the board: QA sent back, escalated, stopped without finishing",
          probs.get("qa_failed", {}).get("count") == 2 and probs.get("escalated", {}).get("count") == 1
          and probs.get("no_finish", {}).get("count") == 1, json.dumps(list(probs)))
    check("problems from the session records: a denied tool, the same failing command 3×",
          "git push" in json.dumps(probs.get("denied")) and "3× npm run test" in json.dumps(probs.get("repeated"), ensure_ascii=False), json.dumps(probs)[:400])
    check("each problem says what to change, most frequent first",
          d["problems"][0]["id"] == "qa_failed" and all(p["hint"] for p in d["problems"]))
    txt = subprocess.run([sys.executable, str(S / "run_report.py")], cwd=root, capture_output=True, text=True, env=env).stdout
    check("the text report for the terminal", "5/5 tasks done" in txt and "Same failing command" in txt, txt[:300])

    port = free_port()
    srv = subprocess.Popen([sys.executable, str(S / "board_server.py"), "--port", str(port), "--agent-port", "0"], cwd=root, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        rep = {}
        for _ in range(60):
            try:
                rep = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/report", timeout=10).read())
                break
            except Exception:
                time.sleep(0.25)
        check("the board serves the same report", (rep.get("summary") or {}).get("done") == 5
              and len(rep.get("problems") or []) == len(d.get("problems") or []), json.dumps(rep)[:300])
        page = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read().decode()
        check("…and has a Report tab", 'data-tab="report"' in page and 'id="reportView"' in page and "function renderReport" in page)
    finally:
        srv.terminate()

    print("ALL PASS" if not fails else f"{fails} FAILED")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
