# Hybrid director workflow

Apply to autonomous goals only. Explicit Studio requests use the full Studio workflow.
Assigned workers execute their own scope and never coordinate the queue.

When project.md sets `worker_workspace` to `worktree`, apply
[Git worktrees](worktrees.md) throughout this loop. Reserve native assignments before
launch on all providers. Save named director files separately. Require a clean worker
commit, inspect and integrate it before stage or done, then release after acceptance.
Read-only workers share the original checkout.
Writers independently run affected tests, formal proofs, mutation controls and live checks.
Directors must not prohibit those checks because a slot is busy. Use resource queues.
Keep combined integration, hardware acceptance order and independent review separate.

In T3 Code use the original game checkout and one director per provider. For T3 thread
management see [studio-t3](../../studio-t3/SKILL.md). A separate worker thread requires
the same assignment checks as a native worker. Never dispatch the same task both ways.
For permitted T3 assignments, including extra workers beyond the native slots, use
the skill's native prepare, bind (verifies T3; replaces an ID only when the old thread is absent and the new matches) and finish sequence. Check project role routing before
choosing a model. A T3 reservation already claims the ledger task.

## Codex director loop

For `/goal` and autonomous backlog work, **explicitly delegate independent work to
subagents in parallel**. Keep the current director model and reasoning setting, including
Astra Persistent. The director owns scope, decisions, integration and acceptance. Assigned
workers never run this loop. Handle ordinary individual requests directly.

1. Select the first authorised open gate. Run `ledger.py refill --goal 42` for that
   gate, its open dependencies and blocking follow-ups. For a row goal use `refill
   --row MAP --row UI` with just the requested rows. Repeat on resume and on a new turn.
   In T3 use the same plan through `T3 refill`. Never expand scope to keep workers busy.
2. Use safe slots for existing independent outcomes from `fill`, substituting from `reserve` for conflicts. Inspect
   the IDs together with `focus` and `show`. Confirm actual host availability, shared
   resources and separate writer trees. Keep implementation, diagnosis and repairs for one
   outcome on one ID. File boundaries, symptoms, failed tests and spare slots do not
   justify new tasks. Leave excess slots idle. Do not dispatch duplicate QA.
3. For native Codex run `ledger.py reserve 42=feature-dev 43=ui-dev` for the selected
   group. Send each returned `task_name` **once** with its ID, role and self-contained
   brief. A single worker can use `start ID --execution delegated --owner ROLE`.
   With `armed=false` use this single-worker command for each selected task and
   repeat `refill` manually. For T3-managed children use `prepare`, `delegate_task` and `bind` instead.
4. On a confirmed final native reply run `ledger.py returned NAME [NAME ...]` with
   the exact reservation names. For T3 use `finish`. Read the returned plan and fill
   newly available slots before waiting for the rest of the group. Review handoffs,
   stage READY builders, release owned leases only after exit and refill again when
   dependencies change. Neither a stop signal nor an idle thread proves completion.
5. Before waiting, after compaction or if the plan is absent, rerun `refill`. Respect
   the host's next instruction. If a launch failed, verify that no worker started before
   `requeue ID --exited RUN --note REASON`. RUN is the native task_name or T3 title.
   Never retry blindly. If below capacity, report the specific
   constraint (scope, conflict, runtime, hold or quota) and continue the available work.
   On completion or change of objective use `refill --clear`. A pause always starts with
   `hold --mine`. See [Codex controls](codex.md#launch-and-review) for hook limits.

## Review policy

Read **Worker hard limits** in project.md before briefing or reviewing. With
`` - `hybrid_review` `major` ``, apply these rules in place of normal finding instructions,
including self-review, QA and external reviews. Omitting the setting or using `all`
keeps the usual workflow. The ledger enforces this setting project-wide while the
Hybrid marker is active, including explicit Studio sessions in that project.

- This overrides splitting by file ownership. Before planning, inspect open work on the
  row. Finish existing blockers, then complete their parent. Preserve assignments and
  evidence. Give the current owner all related corrections in one brief. Use `check fail`
  on a broken criterion (also reopens done) or `check add` for a missing criterion on open work.
  Requeue the same ID if another worker needs to continue.
- `add --from ID` is reserved for a required review waiting on ID via `--after`.
  Reuse an existing review or batch verifier. For a separate requested outcome on an
  active row with no dependencies, give `add --independent "why this outcome is separate"`.
  Never remove the parent, invent dependencies or change rows to bypass a refusal.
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

Use `ledger.py focus ID ID ...` for one compact read of up to eight tasks or a larger worker group, ownership,
checks, acceptance blockers, slots, holds and leases. Use `show ID` for unabridged
criteria, ambiguous state or explicit project requirements. Give a worker one
outcome and keep it through correction and verification where possible. Prioritize
finishing started outcomes and clearing their real dependencies before opening more
work. Check leases, actual engine demand and pending jobs before filling slots.
When a shared resource is saturated, choose independent work. Wait for completion
notifications instead of polling logs or launching a duplicate job. Join an existing
project job by ID. When there is no notification or independent work, use one
`codex_adapter.py wait --project . --resource NAME --task ID` or `--engine`.
An available slot still needs the normal checks and claim. A timeout grants nothing.

Follow [batch verification](qa.md#batch-verification) under `verification_mode`. In
`milestone` (default), finish the whole outcome before running routine checks. For multiple
owners plan one verifier `--after` the builders. Give them `VERIFY: batch ID`, review their
READY handoffs and `stage BUILDER --for ID`. A solo director does the cycle directly.
Collect every independent result in one pass, fix the group and recheck only affected cases.
Only S0, a mandatory gate or a real dependency warrants an early check. Keep required
evidence, independent reviews and suite limits. In `acceptance` defer optional checks to
handoff. In `strict` check each real fix.

- **Animation batches.** Animation capture is always batched, including acceptance. Submit all required times and views together. Load once per compatible scene, subject and clip, then sample in-process. Never launch per frame, even in parallel. Reuse the resulting sequence for independent review. If batching is unavailable, fix or report the capture limitation before a sweep.

## Evidence and repeat reviews

Use the project's job and evidence tools first. Point workers to saved outputs and
the exact affected checks. Include the immediate question a command answers when
the project requires a reason. If verification reports repeated edits, inspect the
changed input and let the relevant owner finish before retrying. Confirm reuse
against the current project. Preview the batch or retry plan when supported,
rerun only affected cases and review retained and replacement frames together.
For fresh outputs, `evidence.py new task_42 --stream reviews`
reserves a unique directory. Add `--child capture` for tools requiring an absent path.
Keep verbose output on disk. Read `evidence.py summary PATH` for a diagnostic sample,
then inspect necessary slices, exit status and all mandatory error markers. Summaries
cannot establish a pass. Return numbers, paths and a short verdict instead of raw logs.

For a repeat review run `ledger.py focus 42 --changed tower.glb --affected 2`.
Repeat flags as needed. Brief the independent reviewer with the change, exact prior
proofs, remaining defects and affected views. Check the asset, pose, camera, light,
resolution, build and locked criteria against the evidence. Unknown dependencies,
missing proof or changed inputs require fresh verification. Reuse unchanged captures,
never a builder's judgement. Inspect every required image at the required quality.
Keep failed proof for diagnosis. For a Claude review or a finished, bound T3 review child, add `--reviewer ID` (agent ID or `delegateId`)
to each applicable director `check pass` or `check fail` and cite `--evidence PATH`.
Only attribute verdicts actually received. Missing or inconclusive verdicts stay open.

## Plan a batch

1. The current session owns design, architecture, integration and acceptance. Read the goal,
   relevant project limits, existing decisions and the current roadmap. Check ledger status,
   ownership, launch holds and leases. Resume only your own confirmed unfinished work.
2. For Codex goals use the director loop above. For a single related group use
   `next --batch` (add `--row KEY` for scoped work).
   Respect the goal boundary. The ledger ranks critical findings and blockers first and
   groups ready work by row. Inspect `focus ID ...`, affected files, dependencies and checks.
   Compare other rows with `next` when necessary. Skip occupied, blocked and deferred work.
   Include optional cleanup only when it unblocks required work or the user requested it.
3. Group related tasks by testable outcome. Run independent groups side by side.
   Never pad a batch. State the outcome, IDs, constraints, owners
   and integration check before execution. Include all related ready changes in the outcome.
   A limit on how many rows a command shows is not a verification boundary.
   Start each task only when ready to work.
   If a claim fails, refresh ownership and replan.

## Ownership and worker selection

- Leave new findings unassigned, including follow-ups to another coordinator's task.
  Link the parent with `--from`. Only a person at a terminal can transfer or clear ownership.
- Use `ledger.py start ID --execution direct --owner director` for your own work. Codex and
  T3 reserve before sending. For other runtimes record a successful worker launch with
  `--execution delegated --owner ROLE` unless the launch hook already started it.
- Choose a specialist from `agents/` in this checkout. Claude Code uses `game-studio:<role>` with
  the plugin enabled or `game-studio-<role>` with standalone Hybrid roles. Pass that name as
  `subagent_type`. Codex uses `agent_type` and Antigravity uses `TypeName`, both with
  `game-studio-<role>`. Use art-owner for Blender, feature-dev for game code, ui-dev for UI,
  prep for capture setup, integration for combined checks and visual-review for independent art review.
  In Claude Code and Claude through T3, default to `opus` for game code, UI, debugging,
  art building, generation and visual review. Use `sonnet` for preparation and combined checks.
  For the hardest implementation work, `feature-dev` and `ui-dev` may start directly on
  `fable` without any Opus attempt, failure record or DEFECT line. Explain the engineering
  difficulty, for example `CHUNK MODEL: fable; complexity: hardest; reason: implement atomic rollback across UI, inventory and save state`.
  Use `auto` in place of `fable` for automatic T3 selection. Use `complex` for ordinary
  cross-system changes, unknown-cause debugging and visual judgement. Severity, priority
  and timeouts alone never justify `hardest`. For other roles escalating after an Opus failure, record it
  with `check fail ID N --defect KEY --evidence FILE --note WHY` on the same task and put
  `DEFECT: N KEY` in the new brief. The prior Opus assignment must have returned. Fable also
  supports foundational design by a designer with a `FOUNDATION: dependent systems` line
  and an explicitly required Fable review recorded on that task. All Fable briefs include
  a hardest CHUNK MODEL line with a reason. Return implementation to the appropriate role.
  For the mechanical trial only, when both models are permitted, use `ledger.py focus ID
  --mechanical prep` or `--mechanical integration` for an already warranted delegation
  of fixed commands with explicit expected results. Use the assigned `haiku` or `sonnet`
  and copy the TRIAL line into the brief. Exclude implementation, diagnosis, design,
  acceptance decisions and all independent reviews. Never launch extra work to fill
  a sample. Stop on ambiguity or failure, then return to normal routing.
- A role file carries the worker rules and sends the worker to the project's hard limits. Keep the brief to
  the goal, target, relevant files, worked example and lessons, and the check. Paste no rule blocks and set no
  limit on tool calls, images or rounds. The machine caps (engine runs, art slots, memory, disk) stay.
- Before a launch check `focus ID` for another coordinator's owner, for preparation work too.
  Never silently substitute general-purpose. If a role is unavailable, report it and do permitted
  work directly. Keep independent reviews separate from the builder.
- Before a Blender launch, claim the slot with `codex_adapter.py lease claim --project . --resource
  blender:slot_a --owner OWNER --task ID` (use the actual slot). Include the lease and port in the
  brief. Release after the worker stops and the work is saved. A task title cannot reserve a slot.
- For Antigravity with external review configured, run `codex_adapter.py review` per the project
  settings. A quota error, timeout or missing verdict leaves the check open. Preserve the brief,
  record the blocker, and resume review when the configured reviewer is available.

## Execute

- Keep cross-system decisions and risky integration with the director. Use the strongest available authorized reasoning model for
  complex decisions. The host controls the running model.
- For Codex goals use the director loop. Else delegate where permitted and useful. Use a medium developer for bounded
  features and debugging, a light worker for mechanical edits and focused tests.
  Use the adapter's existing tier and role profiles where supported. In T3 `studio-t3` resolves them. If unavailable,
  work directly. Never invent model IDs or bypass project or runtime limits.
- Give each delegate IDs, allowed files, expected behavior, constraints and concrete
  checks. Apply required worker hard limits and launch safeguards. Parallelize only
  independent changes with separate worktrees and available resource leases. No extra
  handoff document is required by Hybrid mode. Ask for changed paths, affected checks and existing proof.
- After a failure diagnose before retrying. After two failed attempts stop repeating
  the assignment, take over or escalate to a stronger permitted model for root cause.
  Preserve failed evidence. Record real blockers and continue independent work.

## Stop

When the user says stop, finish or pause, run `ledger.py hold --mine` first. From then on launch nothing,
reviewers and small follow-ups included. "Stop now": message the running workers to stop at a saved state.
"Finish": let them return. Then commit accepted work, requeue the rest with resume notes, release leases,
say what is unreviewed and end the turn. Use plain `hold` only when the user stops every coordinator.
Lift it with `hold --mine --off` (use `hold --all --off` only for an authorised global resume) when the user says to resume.

## Review and resume

Resume staged work from `focus` on its verifier. Inspect diffs and evidence, verify the combined outcome with focused integration or
gameplay checks and honor independent review gates. Only close tasks with verified
checks. Apply the review policy above to regressions (linked findings by default). Requeue unfinished work with a precise
note and release resources after workers stop. Never close on a worker report alone.

Use ledger milestones, rows, dependencies and task notes as the persistent roadmap.
At each batch boundary update them with changed priorities, outstanding decisions and
next steps. Report IDs, evidence and blockers briefly. Re-read live state and repeat
until the requested outcome is met, paused or no in-scope work can proceed. Never
expand the goal or resume a hold without authorization.
