---
name: studio-t3
description: Use for Game Studio goals in T3 Code, shared Codex and T3 worker slots, project checks, delegation, handoffs and pause recovery.
argument-hint: "doctor | status | refill | model | prepare | bind | finish | launch | collect | pause | resume"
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
2. Open the original project folder as a local T3 director. Use this root for every director.
   Run `ledger.py whoami`
   **inside the provider session**. Expect `codex`, `claude` or `antigravity`. Stop before
   dispatch on a mismatch. The built-in T3 instances are `codex`, `claudeAgent` and
   `antigravity`. Keep one active director per provider. Threads share its ownership and hold.
3. Check role and skill discovery in a fresh session. Doctor checks files. It cannot prove
   an account is signed in, tools have permission, a hook fired or a model is available.

## Worker checkout

Check `worker_workspace` in status. In `shared` mode keep the shared checkout.
In `worktree` mode follow [Git worktrees](../game-studio/references/worktrees.md) for
every reservation, return, integration and release. Writers need no path grants. Optional hints for LFS and overlap notices
use `--own FILE` or `--own folder/` during prepare or launch.
Use `--read-only` for reviewers and other non-writers. Writers use T3 isolation
`worktree` for delegated children or `--worktree BASE --branch NAME` on the CLI.
Preserve the generated enter and save instructions. A ready writer starts summary with the
exact full SHA followed by a space. Review the returned workspace, diff and preserved
proof, then integrate that SHA before staging or closing the task. On verified interruption
include `--resume` with the same scope. Never drop an unmerged or dirty checkout.

## Keep the director supplied with work

In Codex `/goal` and autonomous backlog work, explicitly delegate independent tasks in
parallel. Follow the [director loop](../game-studio/references/hybrid.md#codex-director-loop).
Use `T3 refill --goal 42` for the current gate or `T3 refill --row MAP` for scoped work.
This reads the shared ledger locally. It does not poll T3. Repeat on resume, after returns
and before waiting. Use `--peek` for inspection only, `T3 refill --clear` when finished.

- Native Codex workers and T3 children consume the **same** director and global worker
  budgets. Compare with actual native availability and untracked work. Keep roles and
  provider routing. Use the host's native tool for supported same-provider work. Use
  `delegate_task` for extra slots when permitted by T3, other providers, requested options
  and explicit T3 child assignments. Never bypass a role restriction or a runtime refusal.
- Send all independent assignments that fit before waiting. Keep independent replacements
  ready. On each validated `finish` use the returned `refill` plan when present. Freeing a
  slot leaves the task running for director review. No check passes, lease releases or
  dependency changes until the director acts. Keep milestone verification grouped.
- Never ask T3 to open a batch of top-level threads for this loop. Respect the tool's
  `next` instruction, including a required yield. Resume on a delivered completion.
  A pending question, child run, background job or unverified reply still holds its slot.

## Send one authorised assignment

Prefer native named roles when their sandbox, independent review or tool restrictions are
required. A T3 top-level thread receives a self-contained role prompt and the project's
ordinary T3 permissions. It has no native role sandbox. Use the project's external reviewer
when required. Never use a thread to bypass limits or an unavailable approval.

- Inspect `ledger.py focus ID` and `show ID`. Review ownership, actual live workers, disk,
  engine load, leases and milestone order. Claim each required slot for the task first.
- Fill the usual `skills/game-studio/templates/worker-brief.md` as for `codex_adapter.py brief`.
  Include the matching LEDGER number, SKILLS, LONG RUNS, relevant inputs, evidence
  directory, VERIFY and a CHUNK MODEL line as described under "Choose the model".
- Choose the provider first. Explicit `--provider codex`, `--provider claude`
  or `--provider antigravity` takes precedence over an optional project.md line such as
  "- `t3_provider_feature-dev` `claude`". With neither, use the director's provider.
  The director keeps the ledger assignment and spends its worker slot. Both holds apply.
  Never substitute a different provider when one is unavailable, except as "Usage limits" allows.

### Choose the model

For Hybrid Claude workers apply the role and escalation rules in
[Hybrid](../game-studio/references/hybrid.md) before choosing a tier. T3 checks both
automatic and exact model requests before reserving a slot. A refusal leaves the task queued.

The tiers in the game-studio skill's "Model choice" section apply here too. Judge the complexity
of the current chunk and write `CHUNK MODEL: auto; complexity: medium; reason: WHY`. Leave out
`--model`. The adapter picks the model and puts its exact slug in the worker's brief:

| Complexity | Codex | Claude | Antigravity |
|---|---|---|---|
| light | the light model of the Studio table | newest `haiku` | Gemini Hydrogen, high |
| medium | the medium model | newest `sonnet`, `opus` for feature-dev and ui-dev | Gemini Helium, xhigh |
| complex | the complex model, high | newest `opus` | Gemini Neon, high |
| hardest | the hardest model, high | newest `fable` | Gemini Carbon, high |

- Claude `feature-dev` and `ui-dev` can start directly on Fable for the hardest coding.
  Use `CHUNK MODEL: auto; complexity: hardest; reason: WHY` with the engineering difficulty.
  No prior Opus attempt or failure evidence is required. Ordinary coding stays on Opus.
- Save the `orchestrator_capabilities` result as JSON in the evidence or scratch directory once
  per thread and pass it as `--capabilities FILE`. The entry of the target provider inside
  `providers` is enough. The default list is short. If the adapter reports a missing model, call the
  tool with `search` and save that result. Report a model that is still missing. Never replace it silently.
- `T3 model --provider antigravity --role designer --tier complex --capabilities FILE` shows the
  choice without starting anything.
- For an exact model pass `--model SLUG` and write the same slug on the CHUNK MODEL line. Add
  `--capabilities` to check it. `--effort LEVEL` overrides the reasoning level. Without a level
  in the policy the provider's default applies.
- After a failed review, diagnose, raise the complexity in a fresh brief and give the reason.

### Usage limits

T3's **Fallback model** covers new threads on the default model. It does not move a worker with an
explicit model or a thread that has already started. If project.md has a line such as
"- `t3_limit_order` `claude codex antigravity`", the user allows this switch:

1. Act only on a reported usage limit. A login error, an overload or a failed task is not one.
2. Confirm that the worker stopped and review its partial work. Requeue the task with a note that
  names the limited provider, its reset time if reported, and what is left. For a
  reservation without a valid handoff include `--exited "TITLE"` after exit is confirmed.
3. Write a fresh brief for the rest at the same complexity. Launch it with `--provider` set to the
   next provider in the order that has no hold and no known limit. Pass `--previous-exited` once the exit
   is confirmed.
4. Skip the limited provider until its reset. Tell the user about each switch.

Never move an independent review (`qa`, `visual-review`) to another provider: leave its check open until the reviewer is
back. Without the line, or with no provider left, requeue the task and wait for the reset.

### Worker advice

Include the [T3 Carbon consultation rule](../game-studio/references/worker-rules.md#hard-limits-paste-into-every-brief)
in worker assignments. A worker can ask Gemini Carbon High a focused technical question.
When the host prevents nested calls, the director can relay the same question through
`delegate_task` and return the answer to the original worker. Respect provider limits and
holds. Keep this advice in the original task. It needs no writer checkout, new ledger item
or integration step. Never treat a suggestion as acceptance evidence.

### Native T3 children

For assignments routed to `delegate_task` inside T3,
use the host's native tools and the following reservation sequence. Respect host routing
rules and role restrictions. Never use an extra top-level thread for a child.

1. Read `orchestrator_capabilities` once per thread before delegation. Verify the target
   supports the requested child, model and options. Use its parentThreadId for PARENT.
2. Run `T3 prepare --parent-thread PARENT --task 42 --role feature-dev --capabilities FILE --task-file BRIEF`
   with the selected provider and required resource flags. This claims the task. Keep
   the generated brief local and free of secrets. Recheck holds before sending.
3. Pass the returned arguments to `delegate_task` once. Keep the returned isolation, title
   and clientRequestId. Immediately run `T3 bind --task 42 --title "TITLE" --delegate-id TASK_ID`
   with the generated title and the returned T3 taskId. Follow the tool's next instruction.
   Wait for the completion notification. Never poll a running child.
4. After completion, pipe the original structured `task_status` result as JSON to
   `T3 finish --task 42`. Refill safe slots and review the validated handoff independently. Use `collect` to
   reopen a verified return. Only the director may record checks or change ledger status.
5. On interruption use `status` and the parent's original tool response to recover the
   taskId and repeat bind if needed. For authorised cancellation use `task_cancel` with
   that taskId, confirm exit and review partial work before requeue. Keep reservations
   and leases when uncertain. Never launch a second worker to recover a missing reply.

### Explicit standalone CLI threads

- Use `T3 launch --task 42 --role feature-dev --capabilities FILE --task-file BRIEF`.
  Repeat `--resource NAME` for each required lease. Supply `--min-free-gib N` for additional
  disk limits. Add `--wait` for a foreground structured result. Without it, collect later.
  The adapter claims one queued task as delegated and opens a fresh thread. Do not start
  the task a second time. Keep the thread dedicated to one run.
- Use `T3 collect --task 42` or `T3 collect` for this director's running assignments. Check
  the actual handoff, files, tests, logs and images under the normal review rules. A ready
  reply is a request for review. With `VERIFY: batch ID`, review the changed files and
  stage the task for that verifier. Shared checks remain open. Only the director records
  checks and stages, closes or requeues tasks. Release leases only after confirming worker exit.

## Pause and recovery

- For a personal pause, use `T3 pause` first. It sets the ledger's personal hold even if
  T3 is offline. For an explicit global pause use `ledger.py hold`. Follow studio-pause
  for returns and checkpoint notes. A hold leaves live work running. T3's Stop control
  alone does not checkpoint work. Never queue a stop message as an answer to a permission request.
- On interruption inspect `T3 status` and `T3 collect`. A lost launch reply leaves the task
  reserved. Match the unique Studio title before considering another launch. If T3 never
  started it, verify absence and run `ledger.py requeue ID --exited "TITLE" --note REASON`.
  Use the exact saved T3 title. If identity, exit or evidence is
  uncertain, preserve the reservation and locks until resolved. For an absent thread,
  only after confirming exit and requeuing, pass `--previous-exited` to the fresh launch.
- `T3 resume` inspects only. After the user requests resume, reconcile holds, pending work,
  leases and checkpoints per the current mode. Use `T3 resume --clear-mine` for your own
  hold, then write fresh briefs for interrupted work. No command here clears a global
  hold, touches another director's tasks, creates a schedule or launches a replacement on its own.
