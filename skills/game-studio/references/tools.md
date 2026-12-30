# Studio commands and recovery

Run from the game root. Prefix each command below with Python and the absolute path to the plugin's scripts folder. Substitute real IDs, paths and evidence. Use --help at either command level. Examples separated by | are alternatives. Never paste an example as a batch. A coordinator changes task state. Workers report findings under their own brief.

## Milestone scope

Use `ledger.py milestone list` for scope locks. Row progress is counted separately.
`ledger.py milestone close NAME` prevents additions and moves into that milestone,
including imported rows and inherited or folded findings. Existing tasks remain visible.
Choose an open destination for new work. Use `ledger.py milestone reopen NAME` only
when the scope is being reopened. Quote names containing spaces.

## Coordinator loop

In `milestone` follow [batch verification](qa.md#batch-verification). For multiple owners
plan one verification task `--after` the builders. Use `stage 42 43 --for 44` after their
READY handoffs. Task 44 is the only early consumer. Read `focus 44` for grouped checks.
Use `check invalidate 42 2 --note "Camera changed"` for stale evidence. Requeue the
verifier and affected builders for repairs, then restage. A verifier waits for its
members to be accepted before it closes. Other dependencies still require acceptance.

1. Run ledger.py whoami and status. In Codex use [the director loop](hybrid.md#codex-director-loop) with `refill --goal ID` or `refill --row KEY`. Else inspect `next`. Check actual host capacity and leases. If a resource is busy, pick independent work.
2. Run `ledger.py focus ID ...` for up to eight tasks or one larger worker group. Read full criteria with `show ID` wherever shortened or required. Respect assignment and hold. Reserve native Codex work with `reserve ID=ROLE` and release the slot after confirmed exit with `returned NAME`. T3 uses `prepare`, `bind` and `finish`. Record direct work with `start ID --execution direct`.
3. On return, refresh the affected IDs. Verify each check against the handoff. Use check pass ID N --evidence PATH or check fail ID N --note "observed defect" --evidence PATH. For an independent Claude verdict include --reviewer ID (agent ID or T3 `delegateId`) from the visual-review or QA launch. Add missing checks with check add. If its children must finish first, requeue with a note after handoff. Inspect the parent again after the last child.
4. Accept with done ID --evidence PATH only when the proof meets the checks. If ownership changed, stop editing that task and use next. For invalid IDs, list --all. To resume previously blocked work after receiving the required input, use requeue. Use dep --after for task dependencies.
5. Run audit EVIDENCE_DIR for uncovered work. Before a snapshot or resume run codex_adapter.py lease audit --project . and read each action. If another coordinator is writing, wait for handoff or commit only reviewed paths. A closed task, a missing transcript or an old timestamp cannot establish safe release.

## Tool index

| Tool | How to use it | Recovery |
| --- | --- | --- |
| ledger.py | Use --help for every subcommand and COMMAND --help for examples. init creates the local ledger. dump writes its tracked SQL copy. | Preserve the database and SQL on failure. Check whoami and status. Inspect failed changes with show before retrying. |
| evidence.py | `new run_42 --stream reviews` reserves a directory under the configured evidence root. Add `--child capture` to return an absent output inside it. `summary FILE --lines 4` samples diagnostics and the tail. | Keep the original. Check exit status, project error markers, full required proof and unresolved warnings. |
| codex_adapter.py | install generates project roles. brief reads a filled brief. preflight checks limits. review requests an external verdict. runs imports AGY workers. hook is called by AGY. lease list and audit inspect locks. | Read preflight actions. For missing permissions, return to the owner. Confirm worker exit before owner release. Never override a refused snapshot or review. |
| t3_adapter.py | In the game root, use `doctor` for installation checks and `status` for live threads. The `studio-t3` skill covers launch, collect, pause and resume. | Keep one director per provider, use the shared checkout and review handoffs before acceptance. |
| dashboard.py | start --open launches the local page. state prints JSON. weekly prints the seven-day report. `overnight [YYYY-MM-DD] [--json]` replays Claude activity from midnight to 08:00 local. serve STUDIO runs the server in foreground. | Use --ledger-only to skip transcripts. If the browser disconnects, retry start and use the printed loopback URL. |
| estimate.py | show explains model quality. fit recalculates estimates. prior prints model data. See imports below. | Verify the studio directory and transcript source. If estimates are unavailable, follow normal priority order. |
| board.py | board.py board.png target=target.png actual=frame.png builds a review sheet. | Install Pillow in the active environment. Check files, labels and crop bounds. Inspect every numbered sheet. |
| wiki-lint.py | Pass the directory containing wiki/ and optionally --project-root PATH and --report FILE. | Repair listed paths and rerun. Use --fix only for intended stub and section edits. |
| smoke_skills.py | Run with role names and optional --model NAME to launch real Claude smoke tests. | Check Claude login, plugin installation and the worker's first Skill call. This uses model quota. |
| vendor_skills.py | Maintainers only. Pass one pinned source name from --help. Omitting names refreshes all vendored sources. | Preserve local changes first. Verify the pinned revision and Git access. Review the resulting diff. |
| gate.py, skills_loaded.py and scripts/*.sh | Hook entry points consume host event JSON on stdin. See hooks/hooks.json for each event. gate, session-start, delegate-check, engine-cap, git-due, worker-return and worker-review run automatically. | Inspect the hook event, runtime and project configuration. Reproduce in a test project with the corresponding test in tests/. Never replay a production launch or edit to diagnose a hook. |

## Worker records

- Claude hooks record launches and returns. For a new ledger without history, estimate.py backfill .claude/game-studio CLAUDE_PROJECT_TRANSCRIPTS reads the matching Claude project.
- Codex coordinators name studio workers task_42 or task_42_suffix for task 42. At handoff run estimate.py codex .claude/game-studio CODEX_SESSIONS with the actual sessions directory, normally ~/.codex/sessions. It reads completed named studio workers whose cwd matches the current project, and skips known IDs. No brief text is copied.
- AGY uses codex_adapter.py runs --project . --brain BRAIN_DIR --root CONVERSATION_ID. Use the owning conversation and its brain directory. The hook normally handles this.

## Reading Weekly

Weekly uses a rolling seven days of local events and runs. It refreshes during live updates, with up to a minute of caching. Missing samples show a dash. The previous seven days provide the baseline for the reduction in rejected done calls per 100 distinct tasks started, completed or refused. Collection starts at upgrade. Interpret the first two weeks as partial coverage.

Runtime coverage counts distinct observed worker IDs from launches and imported runs. Ledger starts show task ownership separately. A worker may run several times and several workers may touch one task. Task done reflects the linked task's current status. Repeat briefs and later attempts count as rework. Failed checks can concern multiple roles. Follow the task links to inspect evidence before drawing conclusions.

Slot utilisation samples running tasks against the configured cap at status and next. Idle share is unused slots divided by available capacity across samples with eligible work. Holds and unknown caps are excluded. This is sampled demand, not elapsed idle time. Time share divides recorded worker minutes among roles. Runtime clocks differ. Codex reports elapsed duration, while Claude and AGY can subtract idle gaps. Unknown models and missing task links remain visible.
