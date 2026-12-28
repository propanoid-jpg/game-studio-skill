#!/usr/bin/env bash
# The reminder is short on purpose: it lands in the coordinator's context on every worker
# report, and the coordinator agent prompt carries the full rule.
# UserPromptSubmit: fires in the main session when a background worker reports back (as well as
# on typed prompts, which pass silently). Reminds the coordinator to review the handoff, record
# the result in the ledger, refill free slots and commit when a snapshot is due. Silent outside
# studio projects.
input=$(cat 2>/dev/null)
case "$input" in *'"agent_id"'*) exit 0 ;; esac
case "$input" in *'task-notification'*|*'agent-message from='*) ;; *) exit 0 ;; esac
root="${CLAUDE_PROJECT_DIR:-$PWD}"
[ -f "$root/.claude/game-studio/project.md" ] || [ -f "$root/.claude/skills/game-studio/project.md" ] || exit 0
due=$("$(dirname "$0")/git-due.sh" "$root" 2>/dev/null | tr -d '"\
')
msg="game-studio: worker report. Stage READY changes for their verifier. Collect failures before repairs. Review proof once, keep independent visual-review and mark done only when accepted. Record gaps, only the user defers. Refill from ledger next unless paused. No reply for no change.${due:+ $due}"
# Did the worker load the skills its brief named? (silent when it did, or when it cannot tell)
for c in python python3 py; do
  if "$c" -c "" >/dev/null 2>&1; then
    skills=$(printf '%s' "$input" | "$c" "$(dirname "$0")/skills_loaded.py" 2>/dev/null | tr -d '"\\\n\r')
    [ -n "$skills" ] && msg="$msg $skills"
    break
  fi
done
printf '{"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":"%s"}}
' "$msg"
exit 0
