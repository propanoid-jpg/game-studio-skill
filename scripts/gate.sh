#!/usr/bin/env bash
# PreToolUse / PostToolUse wrapper for gate.py (the ledger gate). Silent outside studio projects
# and when no Python is found. Shell commands that name neither a .md file nor the engine (or one
# of its launcher scripts; gate.py logs those runs for the dashboard) skip Python altogether.
input=$(cat 2>/dev/null)
root="${CLAUDE_PROJECT_DIR:-$PWD}"
[ -d "$root/.claude/game-studio" ] || exit 0
case "$input" in *'"tool_name":"Bash"'*|*'"tool_name": "Bash"'*|*'"tool_name":"PowerShell"'*|*'"tool_name": "PowerShell"'*)
  case "$input" in *.md*|*.MD*) ;; *)
    engine="${CLAUDE_PLUGIN_OPTION_ENGINE_PROCESS-godot}"; launchers="${CLAUDE_PLUGIN_OPTION_ENGINE_LAUNCHERS-}"
    pat="$engine${engine:+${launchers:+|}}$launchers"
    [ -n "$pat" ] && printf '%s' "${input#*\"command\"}" | grep -qiE -- "$pat" || exit 0 ;;
  esac ;;
esac
here=$(cd "$(dirname "$0")" && pwd)
for c in python python3 py; do  # the first that really runs (skips the Windows store stub)
  if "$c" -c "" >/dev/null 2>&1; then printf '%s' "$input" | "$c" "$here/gate.py"; exit 0; fi
done
exit 0
