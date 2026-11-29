#!/usr/bin/env bash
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
msg="game-studio: a worker reported back. Review its handoff with the checklist before accepting; visual work also needs its independent visual-review acceptance review. Record the result in the ledger: done only when accepted, and every gap the handoff or review names is a finding on its scope row (never dropped, never called out of scope; only the user defers). Then fill free slots from ledger next within the caps, unless paused. Write to the user only if something was accepted, decided or needs them; no reply for no change.${due:+ $due}"
printf '{"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":"%s"}}
' "$msg"
exit 0
