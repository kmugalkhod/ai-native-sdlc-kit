"""sdlc-hq — open the team board for the git repo you are in. The one command to start with.

  sdlc-hq [--repo PATH] [--port N] [--no-open]

Sets the folder up the first time (.sdlc/, sdlc.yaml), refreshes the kit's helper scripts in .sdlc/bin when the
installed kit is newer, starts the board and opens it in the browser. The board then walks you through the rest:
Welcome (pick the team) → anything missing on this machine → Start team. Ctrl+C stops the board; a team run you
started from it keeps going.
"""
from __future__ import annotations

import argparse
import filecmp
import os
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent


def git_root(path: Path) -> Path | None:
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=path, capture_output=True, text=True)
    return Path(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None


def listening(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def stale_bin(root: Path) -> bool:
    """True when a helper script in .sdlc/bin differs from the installed kit's (or is missing)."""
    sys.path.insert(0, str(HERE))
    from init import BIN_FILES
    b = root / ".sdlc" / "bin"
    return any(not (b / f).exists() or not filecmp.cmp(HERE / f, b / f, shallow=False) for f in BIN_FILES)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=".", help="the git repo (default: this folder)")
    ap.add_argument("--port", type=int, help="board port (default: team.board_port, 8765)")
    ap.add_argument("--no-open", action="store_true", help="don't open the browser")
    a = ap.parse_args()

    root = git_root(Path(a.repo).resolve())
    if not root:
        sys.exit(f"{Path(a.repo).resolve()} is not a git repo. Start one with:\n"
                 "  git init -b main && git commit --allow-empty -m init && sdlc-hq")
    init = [sys.executable, str(HERE / "init.py"), "--root", str(root)]
    if not (root / ".sdlc" / "config.json").exists():
        print(f"Setting up {root.name} for the AI team (.sdlc/, sdlc.yaml)…", flush=True)
        r = subprocess.run(init, cwd=root, capture_output=True, text=True)
        if r.returncode:
            sys.exit(r.stdout + r.stderr)
    elif stale_bin(root):
        print("Updating the kit's scripts in .sdlc/bin…", flush=True)
        subprocess.run(init + ["--upgrade-bin"], cwd=root, capture_output=True, text=True)

    sys.path.insert(0, str(root / ".sdlc" / "bin"))
    from sdlc_core import load_config
    port = a.port or int(load_config(root)["team"].get("board_port") or 8765)
    url = f"http://127.0.0.1:{port}/"
    if listening(port):
        print(f"The board is already running: {url}")
        if not a.no_open:
            webbrowser.open(url)
        return
    env = {k: v for k, v in os.environ.items() if k not in ("SDLC_AGENT", "SDLC_ROLE")}
    srv = subprocess.Popen([sys.executable, str(root / ".sdlc" / "bin" / "board_server.py"), "--port", str(port)],
                           cwd=root, env=env)
    for _ in range(80):
        if listening(port) or srv.poll() is not None:
            break
        time.sleep(0.1)
    if srv.poll() is not None:
        sys.exit(srv.returncode or 1)
    print(f"\n  Board: {url}\n  Ctrl+C stops the board (a team run you started keeps going).\n", flush=True)
    if not a.no_open:
        webbrowser.open(url)
    try:
        srv.wait()
    except KeyboardInterrupt:
        srv.terminate()


if __name__ == "__main__":
    main()
