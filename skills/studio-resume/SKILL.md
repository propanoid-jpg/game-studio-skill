---
name: studio-resume
description: Resume the game studio after a pause or crash - verify the tree builds, then relaunch every paused stream as a fresh worker from the checkpoint on its ledger task. Use when the user says resume, continue or carry on after a pause.
argument-hint: "[stream ...]"
---

# Resume the studio

In worktree projects follow [Git worktrees](../game-studio/references/worktrees.md).
Inspect and retain interrupted trees. Use --resume for those reservations after exit
is confirmed. The director saves its own named files. Snapshot covers only ledger.sql.

Coordinator only. Follows section 12 of the `game-studio` skill
(`${CLAUDE_PLUGIN_ROOT}/skills/game-studio/SKILL.md`).

1. Read `project.md`, the project instruction file and the ledger: `status` shows a hold, and the
   queued tasks whose note starts with PAUSED carry the checkpoints (`list --status queued`,
   `show ID`). With arguments, resume only the named streams.
   Run `codex_adapter.py lease audit --project .` from the game root before the snapshot.
   Check every flagged owner against the worker and its handoff. Leave uncertain locks intact.
   If the snapshot is refused, audit again and wait for handoff or commit only reviewed paths.
2. Run the ledger `snapshot` first, so whatever is on disk is in local git before anything is
   relaunched, and read `status`, `next` and `audit <evidence_dir>` (clear every line the audit prints
   before launching). **If the ledger is empty, migrate before any other
   launch:** brief one worker to list the scope rows from the plan doc as
   `key<TAB>title<TAB>DONE|OPEN` lines (leave out release, packaging and release-notes rows: a release is the user's to call, never scope) and every open item of any old task list with its row; then
   run `row import` and add each open item (`add --row`, or `finding --from none --row` for a defect). Archive the
   old list; the ledger replaces it.
   Verify the tree builds: one small targeted test or parse check under the project's timeout, then
   grep the log for the engine's error markers (a worker runs it; the coordinator only reads the log).
   Route any break, however small, to a fresh fix worker first. Check machine load and the engine-run cap.
3. For each paused stream, read its checkpoint handoff and write a fresh brief with
   `/game-studio:studio-brief` (template `${CLAUDE_PLUGIN_ROOT}/skills/game-studio/templates/worker-brief.md`).
   Reconcile the checkpoint with current requirements, ownership and evidence. Carry forward
   protected decisions and verified work. Drop obsolete workarounds and refresh affected checks.
   Add the resume line: "Your predecessor was stopped mid-task; edits may be partial. Checkpoint:
   <path>. Verify the tree builds and your files are consistent before continuing."
4. Run the ledger `hold --mine --off` (use `hold --all --off` only for an authorised global resume) (the pause set the hold). Launch each as a FRESH worker of its role agent (`game-studio:<role>`), refilling exclusive-tool
   slots first, within the caps. Never resume the old worker's context.
5. The launch marks each task running with its new evidence folder. Nothing else has to be cleared.
