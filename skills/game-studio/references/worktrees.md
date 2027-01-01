# Git worktrees for Studio assignments

Use this workflow when project.md sets `worker_workspace` to `worktree`. Projects without that
setting use `shared`. Keep one original checkout and one live ledger. A worker's linked checkout
contains committed files, including an old ledger.sql. Never initialise or restore its own ledger.
Use the current plugin's scripts directory. Below, `W` means `python "/absolute/path/scripts/workspace.py"`.
All director commands run at the original root. Run worker commands at the assigned tree's root.

## Enable and prepare

Add these lines to project.md, adjusting the integration branch and disk estimate for the game.

```text
- `worker_workspace` `worktree`
- `integration_branch` `main`
- `worktree_space_gib` `12`
- `worktree_cleanup` `unlock` (use `remove` to retire clean T3 trees on verified ready return and native trees on integration)
- `worktree_lfs_skip` `art_source/ art/generated/` (optional space-separated prefixes kept as Git LFS pointers in linked worktrees and hydrated automatically on `enter` when owned)
```

Use Git 2.38+ and install the project's filters, including Git LFS where applicable. Commit
the project settings, runtime profiles and required inputs before dispatch. Confirm disk space
for each full checkout, imports and builds. Keep only reproducible ignored files in the optional
space-separated `worktree_disposable` list (literal names, directories ending in /). Configure
the project's Worker hard limits for runtime setup. Private build, engine and user data belong
in the worker tree. Leases, shared hardware budgets, holds and the verification policy still apply.

## Dispatch

1. Review status, staged changes, ownership and resources. The director saves only its own
   reviewed files with `W save -m "Prepare inventory inputs" -- data/items.json`. Include
   tests and sidecars deliberately. Save before delegation, pause and handoff and at each coherent
   checkpoint. In this mode `ledger.py snapshot` saves **only ledger.sql**. Keep its ownership and
   review guards. Never sweep the checkout, rewrite history, force removal or push.
2. Assign literal project-relative paths with repeated `--own FILE` or `--own folder/`. No
   glob patterns or overlapping scopes. Claim shared resources first. A surveyor is always
   read-only. Use `--read-only` for other readers and verification without source changes.
   They use the original checkout with their own ignored evidence. Respect stricter role limits.
3. For T3 use [studio-t3](../../studio-t3/SKILL.md). Supply paths or read-only mode to
   `prepare` or `launch`. Keep the returned isolation, title, request ID and model unchanged.
   The director stays local. Bind and finish with the original IDs. Never dispatch twice.
4. For native Codex, Claude or Antigravity writers, reserve **before** invoking the worker.
   Use `ledger.py start 42 --execution delegated --owner feature-dev` or Codex group
   `reserve`. With the exact task_name RUN, use
   `codex_adapter.py brief --project . --runtime codex --role feature-dev --tier medium --task-name RUN --task-file BRIEF --own src/item.gd`.
   Use the actual runtime, role and model tier. Pass the resulting message unchanged.
   For a hand-written native brief, append the complete instructions from
   `W open --task 42 --run RUN --own src/item.gd`. For a shared reader include the exact
   `WORKSPACE: SHARED READ ONLY ABSOLUTE_ROOT` line and no source edits or ledger writes.
   The native worker must be able to work in the assigned sibling directory. If its runtime
   cannot access that path, preserve the reservation and report the limitation. Never fall back
   to writing in the original checkout or bypass sandbox rules.

## Assign verification

Use a self-contained commit for every writer. Missing owned paths require a blocked checkpoint
and a resume on the original task. Retain the original paths and add the missing paths through
`--own`. All new reservations are checked for conflicts. A required patch or diff outside the
commit blocks readiness. Keep diagnostic patches outside the task handoff directory.
For repeated dependencies add lines such as
`` - `worker_companions` `src/*.rs` `proofs/checks.rs tests/registry.py` ``
to project.md. Each matching literal path also reserves the listed companions recursively.
For Godot scripts the sidecar is reserved with the script. Projects using mm generate missing
IDs with `mm project uids PATH...` and save the files together. With `worker_function_coverage`
set to `mm`, the director's project checker matches the committed Rust diff against solver
evidence before allowing a ready handoff.

Use direct tool invocations. Worker tests and documentation alone do not unlock a baseline.
Use the native store before a native build. Grant a baseline for a required build on an
unchanged checkout. Prefer completion notifications or one blocking wait to a sleep loop.
Large identical reads in the same session are suppressed for 20 seconds and identical
refills for 60 seconds while state remains unchanged. Use a focused slice or inspect the
returned plan. Windows PowerShell 5.1 requires separate path arguments and exit status
checks between native commands. Bash supports brace expansion and conditional chains.

In a bound writer tree the shell hook checks the live reservation before recognized test,
engine and proof commands. Start with source, static checks and saved evidence. A focused
run needs a change to an owned file since the assigned base, including saved checkpoints
and new files. Checking patch applicability ends with review and an isolated apply check.
The integrator owns shared runs. Reuse valid results. Report missing gates before acceptance.

For an exceptional assignment add a repeated `--allow-run NAME` and a single
`--run-reason "specific evidence needed"` to the writer's prepare, launch, brief or open command.

| Name | Scope |
|---|---|
| baseline | Required measurement or visual reference before editing |
| integration | Verification of an assembled candidate, including before local edits |
| suite | A broad test set or verification script with no visible case selector |
| private-cli | Build a private CLI for a confirmed compiled-input mismatch or CLI work |
| fresh | Force an uncached check when reuse cannot answer the verification question |

These permissions are independent. Grant only what the assignment requires. A suite before
editing also needs baseline or integration. Never replace a shared executable from a writer.
If a missing check becomes necessary, the owning director can extend the exact live reservation
from the original root with `W authorize --task 42 --key KEY --allow-run baseline --run-reason "measure the uncached transition before changing it"`.
Use the key from the worker's enter command. A new reservation gets fresh permissions.

The hook inspects recognizable shell invocations in assigned worktrees. It cannot inspect arbitrary
program internals, establish semantic equivalence between different tests or control shells outside
the host hooks. Shared readers and directors remain responsible for their own budgets.

## Work and return

- Verify the assigned path and run the generated `enter` command before editing. It checks
  repository, branch, reservation and base and locks the linked tree against premature removal.
  Follow project setup. Use only that tree for edits, commands and evidence. Inspect new files
  and both diffs. Run `W save --task 42 --key KEY -m "Implement item stacking"` with the brief's key after coherent changes,
  before pausing (WIP if needed) and before return. It selects changed nonignored files within
  the assigned scope and refuses unexpected paths. Include new files, deletions and tests.
- Return branch, full SHA, files, proof and any missing checks. For T3 put the full SHA first
  in summary, followed by a space. A ready writer must have a clean tree and a nonempty diff.
  Report partial or blocked if this is impossible. A stopped thread does not imply a saved commit.
- After confirmed native completion use `ledger.py returned RUN`. For T3 use finish or collect.
  These releases apply to worker slots only. Preserve locks and never accept based on the reply.
  For evidence use files under ignored `.validation/`. T3 copies declared proof to the director's
  `.validation/worktrees/TASK/SHA/`. Use the returned paths on ledger checks.

## Review, integrate and clean up

1. `W inspect --task 42` shows the path, base, branch, tip and pending edits. Review
   `git diff BASE SHA` from the original checkout, individual commits and the actual worker
   evidence. With `worktree_cleanup` set to `remove`, complete required in-tree checks
   before reporting ready. T3 can retire the directory on return. Inspect the saved
   commit from the original checkout and use the preserved evidence under
   `.validation/worktrees/TASK/SHA/`. A retired directory does not imply acceptance.
2. After a ready return, use `W integrate --task 42 --commit FULL_SHA`. For native workers add
   `--evidence .validation/42/handoff.txt` and repeat for proof files. The director needs a clean
   tracked tree and index. A changed branch, unexpected files, overlapping changes or conflicts
   require review. Never reset, stash or overwrite another owner's files. The command merges
   only the pinned tip locally and verifies its ancestry. No check passes automatically.
3. Stage builders only after integration. Compare each acceptance criterion with the preserved
   evidence. Credit matching results once. A worker return, different checkout or merge commit
   alone gives no reason to repeat a run. Before a rerun name the missing case, failed assertion
   or changed dependency. Verify shared interactions once at the planned checkpoint.
   For mm migrations the adapter stages eligible test receipts before cleanup. Check
   `worker_tests` on return or integration. The normal runner verifies inputs and logs before
   reuse. Use migration verification directly, without running its individual tests first.
   Preserve independent review, required hardware checks and measurements. Record checks and
   close accepted tasks. Requeue repairs with the relevant proof and paths.
4. On `ledger.py done` the director automatically preserves non-disposable `.validation/`
   evidence, unlinks symlinks/junctions inside `worktree_disposable` and `.validation/`,
   purges disposable caches, removes accepted native trees and clean superseded predecessor
   trees, and unlocks accepted T3 trees (or removes them immediately when `worktree_cleanup`
   is `remove`). In `unlock` mode T3 handles its own unlocked trees under Settings →
   Worktrees → Cleanup. Release checks integration, clean status, ownership and ignored files
   (`__pycache__/` is always disposable) and keeps the locked tree if anything is missing,
   changed or unsafe. After review retry manual release with
   `W release --task 42 --commit FULL_SHA` (`--remove` to delete the directory). Never use a
   forced removal.

## Pause, crash or quota limit

Set the appropriate hold first on pause. Check `git worktree list`, inspect the task and
verify worker exit. Keep the worktree and its lock. Record the branch, full SHA, dirty paths and
next check in the requeue note. Use `--exited RUN` only after confirming an interrupted worker
has stopped. On authorised resume reserve the same task with the exact owned paths and
`--resume`. Native writers reuse the original directory, including unsaved edits. A T3 child
always gets a fresh tree and replays a clean scoped checkpoint there. Its predecessor stays
intact. If the old tree is dirty or the base conflicts, resume in the original native tree or
resolve ownership with the director first. Never discard a checkpoint to free a slot.
