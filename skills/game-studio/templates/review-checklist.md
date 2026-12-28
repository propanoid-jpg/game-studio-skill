# Coordinator review checklist (every handoff)

For READY, check scope, changed inputs, required prerequisites and cleanup. After worker exit
use `stage ID --for VERIFIER`, release leases and continue the batch. Leave planned checks open.
Use the full evidence and quality checklist at the combined checkpoint. Review each proof
once. Collect all independent failures before routing repairs.

## Evidence

- [ ] Handoff exists at the stated path with explicit status. READY awaits verification.
- [ ] Opened the key images myself (final captures, overlays), including one ordinary-gameplay view
      for visual work. They show what the handoff claims.
- [ ] Numbers are traceable: results files, corpus tables, balance tables exist.
- [ ] Logs grep clean for the engine's error markers; timeouts are explained, not counted as passes.

## Scope and rules

- [ ] Coverage: the handoff covers the whole set the brief named ("all" means all); counts match
      and every exclusion is listed with a reason.
- [ ] Only assigned files edited; shared files changed with targeted edits; nothing reverted.
- [ ] Tests exit non-zero on failure; no coverage deleted without a note.
- [ ] No old/frozen build runs; before-data came from records.
- [ ] No long run (suite, corpus, bots, walk) outside a brief whose `LONG RUNS` line names it; no run repeated after it
      passed; no raised timeout; no unrequested performance work, migrations or
      packaging (per the project's opt-in policies).
- [ ] Resource caps respected; windows off-screen; no leftover shells, monitors or processes.
- [ ] Evidence folder within the disk budget and pruned (raw captures, old iterations, scratch and
      user-data dirs gone; handoff, criteria, references and boards kept).
- [ ] Exclusive tools: only the named owner used its slot, within scope.
- [ ] Vault query-first honoured: knowledge claims cite vault pages and source paths, or the handoff reports the vault gap; no invented wiki citation.

## Quality

- [ ] Visual work: sketch predates implementation; criteria locked before iteration and
      discriminating; nothing loosened or masked; versioning justified; manual player-view review
      written. Judged as a player, not by metrics.
- [ ] Art: matches the project's style rules; technical pass is not treated as approval; promotion
      checklist items addressed or routed; asset and import metadata promoted together and imported.
- [ ] Procedural: corpus with invalid-seed and fallback counts and showcase hash stability.
- [ ] Visual acceptance comes from an independent review (fresh `visual-review` worker, reference
      side by side at native resolution), not from the builder's verdict or my glance.
- [ ] Locked criteria have a positive control; nothing is closed with criteria failing or on PARTIAL.
- [ ] Findings and tuning from a bot or probe show the probe plays as a player would.
- [ ] Second failed pass on this item: the next brief is a diagnosis (capability, missing asset or
      tool, bad gate or capture, brief too large), not pass three.
- [ ] Protected design decisions and project policies intact.
- [ ] Owning docs updated; no task-report docs created.

- [ ] Next model follows remaining chunk complexity; settled routine validation leaves the strongest tier, with exact checks and ownership handed to a fresh mid-tier or fixed-run cheapest worker. Escalations (to the top tier included) cite concrete complexity or a documented failure.

## Decide and record

- [ ] Verdict: stage READY work, accept proven work, or group repairs on the original tasks.
- [ ] Ledger: accepted task marked `done`; decisions in the decision log; `snapshot` taken after the batch.
- [ ] Vault (when configured): any decision or system fact introduced, and any reported vault gap, is in the note of the "Vault updates" ledger task for the next batched knowledge-keeper brief; decision log updated.
- [ ] Every gap the handoff or the review names is a ledger finding on its scope row (S0 launched now); none dropped, parked or called out of scope. Only the user defers.
- [ ] Finished worker cleaned up (shells, monitors, idle tools); every free slot filled with independent
      queue items; freed exclusive-tool slot refilled first; load and free disk checked; other
      running workers checked for stalls.
