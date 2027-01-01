---
name: studio-pause
description: Pause the game studio cleanly - stop launching, let running workers finish (or, with "now", stop them at a building state with a partial handoff), then record each checkpoint on its ledger task and hold launches. Use when the user says pause, stop for now or end of session.
argument-hint: "[now] [reason]"
---

# Pause the studio

In worktree projects follow [Git worktrees](../game-studio/references/worktrees.md).
After the hold, checkpoint each writer in its assigned tree and record its SHA and any
dirty paths. The director saves its own named files. Snapshot covers only ledger.sql.

Coordinator only. Follows section 12 of the `game-studio` skill
(`${CLAUDE_PLUGIN_ROOT}/skills/game-studio/SKILL.md`).

Before snapshotting, check `codex_adapter.py lease audit --project .`. Verify worker exit and
review files before the owner releases a lease. Preserve all uncertain locks.

1. List every running worker, background shell and monitor you launched, and which exclusive-tool
   slot each worker owns.
2. Launch nothing new, and run the ledger `hold --mine` (`hold --all` when the user pauses every coordinator) so nothing starts. Unless `$ARGUMENTS` starts with `now` (or the user said to stop at once),
   let the running workers finish: tell the user how many are finishing and that "pause now"
   stops them at once, then review each return as usual without refilling slots. An interrupted
   worker costs a cold relaunch, so only a worker still running after 30 minutes gets the message
   below. With `now`, message every running worker straight away.
   The message: "Pause now. Stop at a building, parseable state; do not start new
   runs; write a PARTIAL handoff in your evidence folder (done, half-done, files touched, files
   mid-edit, exact next step); save and keep your exclusive-tool session open unless your brief says
   otherwise; then return." Wait for the reports. A worker that does not answer: stop it and note
   that its files may be mid-edit.
3. Put each interrupted task back in the ledger with its checkpoint as the note (leave out workers
   that finished; never write the pause to a TODO or queue document):

   ```text
   requeue ID --note "PAUSED <YYYY-MM-DD>, <reason>; checkpoint: <evidence folder>/handoff.txt; state: <one line>; files mid-edit: <paths or none>; checks invalidated by edits: <names or none>"
   ```

   Then run the ledger `snapshot` (a local commit; it never pushes) so the paused state is in git.
4. Stop the background shells and monitors you started. Close only tools you launched, and only
   after checking there is no unsaved work. Never kill processes you did not start.
5. If a knowledge base is configured, brief a knowledge-keeper worker to update its status page.
6. Report to the user: what was paused, the checkpoints, anything left running and why.

Resume later with `/game-studio:studio-resume`.
