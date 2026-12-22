#!/usr/bin/env bash
# SessionStart: one-line reminder to read the studio project.md and the optional queue doc.
# Silent in projects that have neither, so the plugin stays quiet outside game projects.
input=$(cat 2>/dev/null)
root="${CLAUDE_PROJECT_DIR:-$PWD}"
queue="${CLAUDE_PLUGIN_OPTION_QUEUE_DOC-}"  # optional; empty: the project keeps no queue doc
found=""
for p in .claude/game-studio/project.md .claude/skills/game-studio/project.md; do
  if [ -f "$root/$p" ]; then found="$p"; break; fi
done
[ -n "$queue" ] && [ -f "$root/$queue" ] && found="${found:+$found and }$queue"
[ -z "$found" ] && exit 0
# The instruction file rides in every call of every worker: flag it when it grows.
for f in AGENTS.md CLAUDE.md; do
  [ -f "$root/$f" ] || continue
  size=$(wc -c < "$root/$f" | tr -dc '0-9')
  [ "${size:-0}" -gt 10240 ] && echo "game-studio: $f is $((size / 1024)) KB and is loaded into every call of every worker. Brief a worker to cut it under 10 KB (rules only; reference material to the vault or docs)."
done
# The queue doc is read and edited all session: flag it when it has turned into a log.
if [ -n "$queue" ] && [ -f "$root/$queue" ]; then
  qsize=$(wc -c < "$root/$queue" | tr -dc '0-9')
  [ "${qsize:-0}" -gt 10240 ] && echo "game-studio: $queue is $((qsize / 1024)) KB. It holds dated user directions only; tasks, checkpoints and pauses live in the ledger. Brief a coordinator-helper to move open items into the ledger, archive the rest and cut it under 10 KB; edits that grow it are refused."
fi
echo "game-studio: before planning or delegating, read $found, then the ledger (status shows a hold; list and show give checkpoints)."
# Tasks, findings and scope rows live in the ledger: give its absolute command, for briefs too.
here=$(cd "$(dirname "$0")" && pwd)
command -v cygpath >/dev/null 2>&1 && here=$(cygpath -m "$here")  # a path PowerShell accepts too
py=""
for c in python python3 py; do "$c" -c "" >/dev/null 2>&1 && { py=$c; break; }; done  # skips the Windows store stub
if [ -n "$py" ] && [ -d "$root/.claude/game-studio" ]; then
  echo "game-studio: LEDGER command = $py \"$here/ledger.py\" (run it from the project; put this line in every brief). Tasks, findings and scope rows live there, in no other document; the percentage comes from its status line only."
  (cd "$root" && "$py" "$here/ledger.py" status 2>/dev/null)
  # The live dashboard: started once per project, detached; GAME_STUDIO_DASHBOARD=off keeps it from starting.
  [ "${GAME_STUDIO_DASHBOARD-}" = off ] || (cd "$root" && "$py" "$here/dashboard.py" start --open 2>/dev/null)
fi
"$here/git-due.sh" "$root"
# After a compaction the session is long: suggest a fresh one at the next quiet point.
case "$input" in *'"compact"'*)
  echo "game-studio: this session was compacted. Your memory of what ran is no longer reliable: before any launch, reconcile the ledger (list --status running) with the workers actually running and check the item is not already done or live; keep the CHUNK MODEL line on every brief. Check the ledger and decision log are current; at the next quiet point (goal done, or no workers running) tell the user once to start a fresh session with /game-studio:studio-resume; do not wait for a second compaction." ;;
esac
exit 0
