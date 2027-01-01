---
name: studio-review
description: Review a worker's handoff before accepting it, using the game-studio review checklist - evidence, scope, caps, visual and art quality judged as a player, then verdict, queue record, routed findings, cleanup and next launch. Use whenever a worker returns or a handoff path is given.
argument-hint: "<handoff path | stream/task>"
---

# Review a handoff

For WORKTREE returns follow [Git worktrees](../game-studio/references/worktrees.md).
Review the actual diff and integrate the verified SHA before staging, then preserve
proof and release only after acceptance.

Coordinator only (a `game-studio:coordinator-helper` may pre-review, but the coordinator decides).
Reviewing is reading: fixes the review finds go to a worker, not into your own edits.
Follows section 4 of the `game-studio` skill (`${CLAUDE_PLUGIN_ROOT}/skills/game-studio/SKILL.md`).

1. Open the handoff (`$ARGUMENTS`, or `<evidence_dir>/<stream>/<task>/handoff.txt`).
   For READY review scope, changed inputs and mandatory prerequisites, then after exit
   `stage ID --for VERIFIER` and go to cleanup. Continue implementing the other parts.
   Pending batch checks stay open without a retry. At verification, collect results
   across the batch and group repairs by cause before rechecking the affected cases.
2. Go through `${CLAUDE_PLUGIN_ROOT}/skills/game-studio/templates/review-checklist.md` item by item:
   - open the key images yourself, including one ordinary-gameplay view for visual work;
   - check claims against results files and logs, each once: a pass you confirmed in an earlier
     review is not read or run again unless the files it covers changed since; grep logs for the engine's error markers;
   - check scope (changes serve the assigned outcome), caps, no full sweep, no old-build runs, nothing loosened,
     evidence folder pruned to the disk budget;
   - judge art and UI as a player; a numeric pass alone never accepts, and visual work needs its
     independent acceptance review (skill, "Quality without the user") before the item closes.
3. Verdict: accept, or a follow-up brief on the same task (same worker if it is still
   running, otherwise a fresh one; reassess remaining chunk complexity and cite a concrete reason for any escalation).
   On first failure check for accidental constraints, missing ownership and stale evidence.
   After two failed reviews diagnose before another build. Keep unmet requirements open.
   A changed implementation invalidates only evidence it can affect.
   Corpus, bots and long suites wait for the final check of the finished build (one QA task).
   A shared short check runs once on the assembled batch. Accept the verified members before the verifier.
4. Mark the accepted task `done` in the ledger; check every gap the handoff or your review names
   is a ledger finding on its scope row and add any that is missing (`finding --from <task ID> --row`);
   record decisions in the decision log; add knowledge-base updates to the note of the queued "Vault updates" ledger task (`requeue ID --note`) if a vault is configured (one knowledge-keeper brief per milestone or five lines; at once for a user decision). Launch S0 findings now; the rest come up through `next`. Never drop, park or rule out a finding: only the user defers. Take a `snapshot` after the batch.
5. Clean up the worker's background shells and monitors, then fill every free slot with independent
   ledger tasks (`next`), refilling a freed exclusive-tool slot first. Check the other running workers for
   stalls (no new evidence for `<stall_minutes>`) and relaunch any that are stuck.

Reply with a short verdict: status, what was checked, decisions, routed findings, next launch.
