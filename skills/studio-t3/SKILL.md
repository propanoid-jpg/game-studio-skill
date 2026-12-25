---
name: studio-t3
description: Use when the user asks to check or run Game Studio through local T3 Code, monitor project threads, collect a worker handoff, or recover a paused T3 assignment.
argument-hint: "doctor | status | launch | collect | pause | resume"
---

# Game Studio in T3 Code

Run from the original game checkout. Use the same scripts directory as the ledger command in
AGENTS.md, or the plugin's `scripts/` directory. In the examples below, replace `T3` with
`python "/path/to/game-studio-skill/scripts/t3_adapter.py"`. All commands accept `--project PATH`.
Use the current provider's ordinary project setup, mode, permissions and model policy. A T3
thread does not grant permission to delegate. For an individual Hybrid request work directly.

## Check the project

1. Use `T3 doctor` after installation and `T3 status` for routine checks. With no arguments
   start with doctor. These commands read local state without sending prompts.
2. Open the project folder itself in T3. Other worktrees can lack the ledger, engine and
   untracked evidence. Use the same project root for every provider. Run `ledger.py whoami`
   **inside the provider session**. Expect `codex`, `claude` or `antigravity`. Stop before
   dispatch on a mismatch. The built-in T3 instances are `codex`, `claudeAgent` and
   `antigravity`. Keep one active director per provider. Threads share its ownership and hold.
3. Check role and skill discovery in a fresh session. Doctor checks files. It cannot prove
   an account is signed in, tools have permission, a hook fired or a model is available.

## Send one authorised assignment

Prefer native named roles when their sandbox, independent review or tool restrictions are
required. A T3 top-level thread receives a self-contained role prompt and the project's
ordinary T3 permissions. It has no native role sandbox. Use the project's external reviewer
when required. Never use a thread to bypass limits or an unavailable approval.

- Inspect `ledger.py focus ID` and `show ID`. Review ownership, actual live workers, disk,
  engine load, leases and milestone order. Claim each required slot for the task first.
- Fill the usual `skills/game-studio/templates/worker-brief.md` as for `codex_adapter.py brief`.
  Include the matching LEDGER number, SKILLS, LONG RUNS, explicit owned paths, evidence
  directory, VERIFY and the exact T3 model slug on the CHUNK MODEL line before the semicolon.
- Use `T3 launch --task 42 --role feature-dev --model MODEL --task-file BRIEF`.
  Repeat `--resource NAME` for each required lease. Supply `--min-free-gib N` for additional
  disk limits. Add `--wait` for a foreground structured result. Without it, collect later.
  The adapter claims one queued task as delegated and opens a fresh thread. Do not start
  the task a second time. Keep the thread dedicated to one run.
- Use `T3 collect --task 42` or `T3 collect` for this director's running assignments. Check
  the actual handoff, files, tests, logs and images under the normal review rules. A ready
  reply is a request for review. Only the director records checks and closes or requeues
  the task. Release leases only after confirming worker exit.

## Pause and recovery

- For a personal pause, use `T3 pause` first. It sets the ledger's personal hold even if
  T3 is offline. For an explicit global pause use `ledger.py hold`. Follow studio-pause
  for returns and checkpoint notes. A hold leaves live work running. T3's Stop control
  alone does not checkpoint work. Never queue a stop message as an answer to a permission request.
- On interruption inspect `T3 status` and `T3 collect`. A lost launch reply leaves the task
  reserved. Match the unique Studio title before considering another launch. If T3 never
  started it, verify absence and requeue with a note. If identity, exit or evidence is
  uncertain, preserve the reservation and locks until resolved. For an absent thread,
  only after confirming exit and requeuing, pass `--previous-exited` to the fresh launch.
- `T3 resume` inspects only. After the user requests resume, reconcile holds, pending work,
  leases and checkpoints per the current mode. Use `T3 resume --clear-mine` for your own
  hold, then write fresh briefs for interrupted work. No command here clears a global
  hold, touches another director's tasks, creates a schedule or automatically refills slots.
