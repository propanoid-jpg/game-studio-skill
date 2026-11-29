#!/usr/bin/env bash
# PreToolUse (Bash|PowerShell): warn, never block, when a command that starts the engine is
# issued while the number of running engine processes has reached the configured cap. Other
# commands pass without a process count. Config: engine_process, engine_launchers,
# max_engine_runs (plugin userConfig).
# Also warns on a wait that wastes tokens (a bare sleep over 590 s, or an idle echo used as a
# poll: a background run's exit notification wakes the worker for free), and on a recursive delete.
input=$(cat 2>/dev/null)
cmd=$(printf '%s' "$input" | tr -d '\n' | sed -n 's/.*"command"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')
secs=$(printf '%s' "$cmd" | sed -n -E 's/^[[:space:]]*(sleep|Start-Sleep( -Seconds| -s)?)[[:space:]]+([0-9]+)[[:space:]]*$/\3/p')
case "$cmd" in "echo idle"|"echo w"|"echo waiting"|"echo wait") secs=999 ;; esac
if [ -n "$secs" ] && [ "$secs" -gt 590 ]; then
  msg="game-studio: wasteful wait. Start the run in the background and go idle until its exit notification; do not poll with echo, sleep or status reads. Only when nothing of yours will exit, wait in one blocking command of at most 590 s that returns on a done-condition (timeout 590 bash -c 'until <done>; do sleep 10; done', with the tool timeout set to 600000)."
  printf '{"systemMessage":"%s","hookSpecificOutput":{"hookEventName":"PreToolUse","additionalContext":"%s"}}\n' "$msg" "$msg"
  exit 0
fi
# Recursive deletes have removed checkpoints and followed junctions into the live tree.
evid="${CLAUDE_PLUGIN_OPTION_EVIDENCE_DIR:-evidence}"
case "$cmd" in
  *'git rm '*) ;;
  *'rm -r'*[\ /]"$evid"/*|*'rm -fr'*[\ /]"$evid"/*|*'Remove-Item'*[\ /]"$evid"/*) ;;
  *'rm -rf '*|*'rm -fr '*|*'rm -r '*|*'Remove-Item'*'-Recurse'*)
  msg="game-studio: recursive delete. Delete only inside your own evidence folder, by absolute path; never through a link or junction into the live tree, and never a checkpoint named in a PAUSED block."
  printf '{"systemMessage":"%s","hookSpecificOutput":{"hookEventName":"PreToolUse","additionalContext":"%s"}}
' "$msg" "$msg"
  exit 0 ;;
esac
name="${CLAUDE_PLUGIN_OPTION_ENGINE_PROCESS-godot}"
cap="${CLAUDE_PLUGIN_OPTION_MAX_ENGINE_RUNS:-10}"
cap="${cap%%.*}"
[ -z "$name" ] && exit 0
case "$cap" in ''|*[!0-9]*|0) exit 0 ;; esac
# Only a command that starts the engine matters: it names the engine or one of the project's
# launcher scripts (engine_launchers, alternatives separated by |). Matched on the raw input after
# "command", so an escaped quote in the command cannot hide it. Everything else skips the count.
launch="${CLAUDE_PLUGIN_OPTION_ENGINE_LAUNCHERS-}"
printf '%s' "${input#*\"command\"}" | grep -qiE -- "$name${launch:+|$launch}" || exit 0

count=0
case "$(uname -s 2>/dev/null)" in
  MINGW*|MSYS*|CYGWIN*)
    # Windows under Git Bash: image names from tasklist, substring match, case-insensitive.
    # Skip *_console launchers: each Windows engine run is a console launcher plus its real child.
    count=$(MSYS_NO_PATHCONV=1 tasklist.exe /FO CSV /NH 2>/dev/null | cut -d, -f1 | grep -i -- "$name" | grep -vci -- "_console")
    ;;
  *)
    if command -v pgrep >/dev/null 2>&1; then
      count=$(pgrep -i -- "$name" 2>/dev/null | wc -l)
    else
      count=$(ps -A -o comm= 2>/dev/null | grep -ci -- "$name")
    fi
    ;;
esac
count=$(printf '%s' "$count" | tr -dc '0-9')
count=${count:-0}
[ "$count" -lt "$cap" ] && exit 0

# Keep the message free of quotes and backslashes so it is valid JSON as-is.
safe_name=$(printf '%s' "$name" | tr -d '\042\134')
msg="game-studio: $count $safe_name processes are running (cap $cap across all workers). Do not start this engine run now; wait for a free slot first. Never kill processes you did not start."
printf '{"systemMessage":"%s","hookSpecificOutput":{"hookEventName":"PreToolUse","additionalContext":"%s"}}\n' "$msg" "$msg"
exit 0
