#!/usr/bin/env bash
# Prints one reminder line when the project tree has uncommitted work and the last local commit
# is older than an hour, or when the project is not a git repository at all. Silent otherwise.
# Usage: git-due.sh <project root>. The age check runs first; git status only when overdue.
root="$1"
command -v git >/dev/null 2>&1 || exit 0
if ! git -C "$root" rev-parse --git-dir >/dev/null 2>&1; then
  echo "game-studio: this project is not a git repository, so nothing here has a backup. Brief a worker to run git init and take a first snapshot."
  exit 0
fi
last=$(git -C "$root" log -1 --format=%ct 2>/dev/null | tr -dc '0-9')
age=$(( ( $(date +%s) - ${last:-0} ) / 60 ))
[ "$age" -lt 60 ] && exit 0
[ -z "$(git -C "$root" status --porcelain 2>/dev/null | head -n 1)" ] && exit 0
if [ -z "$last" ]; then when="there is no commit yet"; else when="the last local commit is $age minutes old"; fi
if [ -f "$root/.git" ]; then
  echo "game-studio: uncommitted work and $when. Follow the assigned workspace.py save command. Never snapshot a worker tree."
  exit 0
fi
if grep -q '^- `worker_workspace` `worktree`' "$root/.claude/game-studio/project.md" 2>/dev/null; then
  echo "game-studio: uncommitted work and $when. Save only reviewed director files with workspace.py save. Ledger snapshot covers ledger.sql only."
  exit 0
fi
echo "game-studio: uncommitted work and $when. Run the ledger snapshot command now (local commit, never a push), before any launch."
exit 0
