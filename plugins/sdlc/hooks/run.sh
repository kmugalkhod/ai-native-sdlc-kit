#!/usr/bin/env bash
# Thin launcher: finds a Python 3 interpreter (python3 on Linux/macOS, python on Windows Git Bash)
# and runs the hook. If no Python is found the hook fails open with a warning on stderr.
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ST="${CLAUDE_PROJECT_DIR:-$PWD}/.sdlc/state"
case "$1" in attention-*)  # the board's agent cards: free when there is no board, and on every tool call unless an answer is awaited
  [ -d "${CLAUDE_PROJECT_DIR:-$PWD}/.sdlc" ] || exit 0
  if [ "$1" = "attention-tool" ]; then grep -q '"state": "needs"' "$ST/attention.json" 2>/dev/null || exit 0; fi ;; esac
case "$1" in agent-mail-*)  # board mail for a background teammate: free unless a message arrived since it last looked
  [ -n "$SDLC_AGENT" ] && [ -n "$SDLC_BOARD_DB" ] || exit 0
  D="${SDLC_BOARD_DB%[/\\]*}"
  [ -f "$D/mail.stamp" ] || exit 0
  NEW=""; SEEN=""; read -r NEW < "$D/mail.stamp"; [ -f "$D/mail-seen-$SDLC_AGENT" ] && read -r SEEN < "$D/mail-seen-$SDLC_AGENT"
  [ "$NEW" = "$SEEN" ] && exit 0 ;; esac
if [ "$1" = "activity" ] && [ ! -d "${CLAUDE_PROJECT_DIR:-$PWD}/.sdlc/worktrees" ]; then exit 0; fi  # no team: free
case "$1" in pre-read|post-read)  # no hidden holdout scenarios in this project: nothing to fence, free
  [ -d "${CLAUDE_PROJECT_DIR:-$PWD}/sdlc/holdout" ] || exit 0 ;; esac
for PY in python3 python; do
  if command -v "$PY" >/dev/null 2>&1 && "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' 2>/dev/null; then
    exec "$PY" "$HERE/../scripts/sdlc_hooks.py" "$@"
  fi
done
echo "sdlc hooks: no Python 3.8+ found; gates are NOT enforced" >&2
exit 0
