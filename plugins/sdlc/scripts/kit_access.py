#!/usr/bin/env python3
"""Let Claude Code read the kit's own files from any project, without a permission prompt each session.

The loop reads each stage's instructions from the kit folder (outside the project). With
`permissions.blockReadsOutsideWorkingDirectories`, or outside auto mode, that read stops for a yes/no every session.
This adds the kit folder to `permissions.additionalDirectories` in a Claude Code settings file and denies edits there,
so agents can read the kit but never change it. Nothing else in the file is touched; a backup is written first.

  python3 kit_access.py --dir ~/.ai-native-sdlc                      # user settings (~/.claude/settings.json)
  python3 kit_access.py --dir ~/.ai-native-sdlc --settings PATH      # another settings file
  python3 kit_access.py --dir ~/.ai-native-sdlc --remove             # undo
"""
import argparse
import json
import shutil
import sys
from pathlib import Path


def rules(kit: Path) -> list[str]:
    p = kit.as_posix()
    p = "/" + p if not p.startswith("/") else p          # "//abs/path" means an absolute path in permission rules
    return [f"Edit(/{p}/**)"]                            # Edit rules cover every file-editing tool; a Write(path) rule only draws a warning


def legacy(kit: Path) -> list[str]:
    """Rules earlier versions wrote that Claude Code now warns about; always cleaned up."""
    return [r.replace("Edit(", "Write(", 1) for r in rules(kit)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", required=True, help="the kit folder")
    ap.add_argument("--settings", default=str(Path.home() / ".claude" / "settings.json"))
    ap.add_argument("--remove", action="store_true")
    a = ap.parse_args()
    kit = Path(a.dir).expanduser().resolve()
    path = Path(a.settings).expanduser()
    data = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8") or "{}")
        except json.JSONDecodeError as e:
            print(f"warn: {path} is not valid JSON ({e}); left unchanged. Start sessions with: claude --add-dir {kit}")
            return 0
        shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))
    perms = data.setdefault("permissions", {})
    dirs = perms.setdefault("additionalDirectories", [])
    deny = perms.setdefault("deny", [])
    deny[:] = [r for r in deny if r not in legacy(kit)]
    if a.remove:
        perms["additionalDirectories"] = [d for d in dirs if Path(d).expanduser().resolve() != kit]
        perms["deny"] = [r for r in deny if r not in rules(kit)]
        verb = "removed from"
    else:
        if not any(Path(d).expanduser().resolve() == kit for d in dirs):
            dirs.append(str(kit))
        deny += [r for r in rules(kit) if r not in deny]
        verb = "readable (not editable) via"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"kit folder {kit} {verb} {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
