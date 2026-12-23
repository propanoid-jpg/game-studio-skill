# Hybrid director workflow

Apply to autonomous goals only. Explicit Studio requests use the full Studio workflow.
Assigned workers execute their own scope and never coordinate the queue.

## Review policy

Read **Worker hard limits** in project.md before briefing or reviewing. With
`` - `hybrid_review` `major` ``, apply these rules in place of normal finding instructions,
including self-review, QA and external reviews. Omitting the setting or using `all`
keeps the usual workflow. The ledger enforces this setting project-wide while the
Hybrid marker is active, including explicit Studio sessions in that project.

- Include the policy in each brief. Workers report observations with evidence, impact
  and affected check, grouped by cause. Reviewers return a verdict only through the
  report. They make no edits, check changes or backlog entries. The director records checks.
- S0 blocks progress or risks data loss. S1 breaks a feature, causes a material
  regression or violates a required acceptance criterion. Escalate both immediately.
  S2 is a minor issue and S3 is polish or a suggestion. Keep these in the report only.
  They trigger no fixes, failed checks, retries or tasks. Never downgrade a missed
  requirement. Missing evidence stays unverified.
- Resolve related S0/S1 issues together on the original ID. Fail the affected checks,
  requeue if necessary and verify the combined result. Only for independent major work
  without a matching task may the director file a linked `finding --director` with
  severity, evidence and a check. Never bypass triage with `add`.

## Verification and scheduling

Use `ledger.py show ID ID ...` for a single read of related tasks. Give a worker one
outcome and keep it through correction and verification where possible. Prioritize
finishing started outcomes and clearing their real dependencies before opening more
work. Check leases, actual engine demand and pending jobs before filling slots.
When a shared resource is saturated, choose independent work. Wait for completion
notifications instead of polling logs or launching a duplicate job.

Specify the minimum final evidence in VERIFY. Follow `verification_mode` under
Worker hard limits. Default `milestone` groups related edits and fixes. Check earlier
only for a decision, risk or required gate. In `acceptance` defer optional verification
until handoff. In `strict` check each real fix. Use cheap previews while iterating,
combine compatible views, and reuse passing evidence until its inputs change.
Preserve final affected checks, independent review and project restrictions on suites.
For documents read back the result. For logic use a focused scenario. For art check
the assembled scene at the required views. Run regression QA at the project boundary.

- **Animation batches.** Animation capture is always batched, including acceptance. Submit all required times and views together. Load once per compatible scene, subject and clip, then sample in-process. Never launch per frame, even in parallel. Reuse the resulting sequence for independent review. If batching is unavailable, fix or report the capture limitation before a sweep.

## Plan a batch

1. The current session owns design, architecture, integration and acceptance. Read the goal,
   relevant project limits, existing decisions and the current roadmap. Check ledger status,
   ownership, launch holds and leases. Resume only your own confirmed unfinished work.
2. Use the ledger command from AGENTS.md with `next --batch` (add `--row KEY` for scoped work).
   Respect the goal boundary. The ledger ranks critical findings and blockers first and
   groups ready work by row. Inspect `show ID`, affected files, dependencies and checks.
   Compare other rows with `next` when necessary. Skip occupied, blocked and deferred work.
   Include optional cleanup only when it unblocks required work or the user requested it.
3. Pick one testable outcome and usually 3-8 related tasks. Take fewer for risky or
   isolated changes. Never pad a batch. State the outcome, IDs, constraints, owners
   and integration check before execution. Start each task only when ready to work.
   If a claim fails, refresh ownership and replan.

## Ownership and worker selection

- Leave new findings unassigned, including follow-ups to another coordinator's task.
  Link the parent with `--from`. Only a person at a terminal can transfer or clear ownership.
- Use `ledger.py start ID --execution direct --owner director` for your own work. For a successful
  worker launch use `--execution delegated --owner ROLE` unless the launch hook already started it.
- Choose a specialist from `agents/` in this checkout. Claude Code uses `game-studio:<role>` with
  the plugin enabled or `game-studio-<role>` with standalone Hybrid roles. Pass that name as
  `subagent_type`. Codex uses `agent_type` and Antigravity uses `TypeName`, both with
  `game-studio-<role>`. Use art-owner for Blender, feature-dev for game code, ui-dev for UI,
  prep for capture setup, integration for combined checks and visual-review for independent art review.
  In Claude Code give art building, generation, visual review, game code, UI and debugging to `opus`, preparation
  and combined checks to `sonnet`, and call `fable` when `opus` has failed on the same cause.
- A role file carries the worker rules and sends the worker to the project's hard limits. Keep the brief to
  the goal, target, owned files, worked example and lessons, and the check. Paste no rule blocks and set no
  limit on tool calls, images or rounds. The machine caps (engine runs, art slots, memory, disk) stay.
- Before a launch check `show ID` for another coordinator's owner, for preparation work too.
  Never silently substitute general-purpose. If a role is unavailable, report it and do permitted
  work directly. Keep independent reviews separate from the builder.
- Before a Blender launch, claim the slot with `codex_adapter.py lease claim --project . --resource
  blender:slot_a --owner OWNER --task ID` (use the actual slot). Include the lease and port in the
  brief. Release after the worker stops and the work is saved. A task title cannot reserve a slot.
- For Antigravity with external review configured, run `codex_adapter.py review` per the project
  settings. A quota error, timeout or missing verdict leaves the check open. Preserve the brief,
  record the blocker, and resume review when the configured reviewer is available.

## Execute

- Keep cross-system design, ambiguous work and risky fixes with the director. Implement
  directly whenever faster. Use the strongest available authorized reasoning model for
  complex decisions. The host controls the running model.
- Delegate only when permitted and worthwhile. Use a medium developer for bounded
  features and debugging, a light worker for mechanical edits and focused tests.
  Use the adapter's existing tier and role profiles where supported. If unavailable,
  work directly. Never invent model IDs or bypass project or runtime limits.
- Give each delegate IDs, allowed files, expected behavior, constraints and concrete
  checks. Apply required worker hard limits and launch safeguards. Parallelize only
  independent changes with disjoint writes and available resource leases. No extra
  handoff document is required by Hybrid mode. Ask for changed paths and test evidence.
- After a failure diagnose before retrying. After two failed attempts stop repeating
  the assignment, take over or escalate to a stronger permitted model for root cause.
  Preserve failed evidence. Record real blockers and continue independent work.

## Stop

When the user says stop, finish or pause, run `ledger.py hold --mine` first. From then on launch nothing,
reviewers and small follow-ups included. "Stop now": message the running workers to stop at a saved state.
"Finish": let them return. Then commit accepted work, requeue the rest with resume notes, release leases,
say what is unreviewed and end the turn. Use plain `hold` only when the user stops every coordinator.
Lift it with `hold --off` when the user says to resume.

## Review and resume

Inspect diffs and evidence, verify the combined outcome with focused integration or
gameplay checks and honor independent review gates. Only close tasks with verified
checks. Apply the review policy above to regressions (linked findings by default). Requeue unfinished work with a precise
note and release resources after workers stop. Never close on a worker report alone.

Use ledger milestones, rows, dependencies and task notes as the persistent roadmap.
At each batch boundary update them with changed priorities, outstanding decisions and
next steps. Report IDs, evidence and blockers briefly. Re-read live state and repeat
until the requested outcome is met, paused or no in-scope work can proceed. Never
expand the goal or resume a hold without authorization.
