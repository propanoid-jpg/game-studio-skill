# Development workflow

How work goes from a user direction to accepted, recorded changes. Applies to features, systems,
content, UI, art and tuning at any stage. Paths and tools come from `project.md`.

## 1. From direction to queue (coordinator)

1. Record the user's direction in the decision log with its date (a standing rule in `project.md`). Latest explicit corrections override
   older plans within their scope; move superseded items to history rather than restoring them.
2. Check the knowledge base (if any) for current state, owners and past decisions.
3. If the direction needs a design decision nobody has made (a mechanic, rule, curve, economy or
   endgame question), brief a `designer` first and build from its accepted doc.
4. Break the direction into scope rows and tasks with independent outcomes, in the ledger
   (SKILL.md "The ledger"). For a large programme write one plan doc with the scope and design;
   reuse existing plan docs. Status, rulings and progress never go into the plan doc: status is
   the ledger, rulings are short dated entries in the decision log.
5. Order: data and logic before presentation; prep before exclusive-tool work; that work before the final check of the build. Pull non-exclusive parts of later phases forward.
6. Plan [batch verification](qa.md#batch-verification) before launching. Use one owner per exclusive-tool slot.

## 2. Implementation order (every worker)

1. **Data model and deterministic logic.** Typed data, tuning values data-driven, seeded randomness,
   generators separate from rendering.
2. **Test harness.** A focused test that exercises the logic deterministically and exits non-zero on
   failure.
3. **Integration.** Wire into runtime without rewriting unrelated systems.
4. **UI and feedback.** Progressive disclosure, readable information, visual workflow below.
5. **Tuning and art polish.** Balance tables; art through the art owner.

Keep the game runnable at every step. If the project opted into the pre-release policy, remove
obsolete compatibility paths in the system you change (not unrelated ones).

## 3. Visual workflow (every UI or graphics change)

1. **Capture current state** at the target viewports with the real UI state, camera and content.
2. **Sketch before implementation**, informed by that capture (full viewport, same camera/state).
3. **Define criteria before iterating:** named regions per resolution (three or more common
   sizes) with a similarity metric for concept comparisons or an exact-pixel metric for stable
   regions. Explain what each region measures and which render differences are expected.
4. **Prove the criteria discriminate:** the before capture must fail them; self-comparison and
   stability probes (small exposure change, small shift, a second run) must pass. **Positive
   control:** the target itself (the concept, the sketch or an accepted peer, shown the way the
   game will render it) must pass too, and it must be reachable under the project's own render
   limits (brightness rules, budgets, resolution). A lock that no acceptable result can pass is
   not a lock. Coarsen grids
   rather than raise thresholds if probes are unstable, and record it. On deterministic captures,
   where a repeat run shows no noise, include a natural-variance probe pair (another frame or
   seed, same view) in every before set and derive each threshold from that measured noise; drop
   and list a check that cannot separate the before state from noise instead of clamping it.
5. **Lock** the criteria. Implement.
6. **Compare** the assembled changes at the checkpoint in a new folder. Inspect crops, overlay and diff at full size.
7. **Group corrections** before rechecking affected views. Never loosen thresholds, move regions or mask
   changed content. If the requirement genuinely changes, version the reference and criteria with a
   written justification. Rebuild a reference after a failure only from before-data and the spec
   (same regions and formula, written reason), never from after pixels. **Unreachable
   criteria:** when a diagnosis shows no acceptable result can pass the lock, the coordinator
   versions it with the reason in the decision log and it is re-locked with a positive control.
   An item is never closed with its locked criteria failing.
8. **Manual review as a player** of the actual images, including ordinary-gameplay views:
   readability, silhouette, lighting, occlusion, text overflow, interaction. Numbers never
   establish quality. Record the review separately.

## 4. Art workflow

For new and resumed repairs, the coordinator checks old instructions such as “keep the
fitted weapon” against the approved reference. State which design features and gameplay
interfaces must stay fixed. Leave placement, orientation, scale and pose keys editable
unless a specific contract requires them. Lease the affected sources together before launch.
If a bound conflicts with the reference, establish what it protects and route any justified
metadata correction to its owner with evidence. Never widen a check just to pass.

1. **Prep worker:** current capture, concepts, sketches, locked criteria, spec (bounds, pivot,
   clips, budgets, gameplay contract), capture cases.
2. **Art owner (live tool session):** check connection, inspect scene, build in the project's style;
   check proportions against the reference early; save sources under `<art_source_dir>`.
3. **Export** through the project's pipeline into a fresh output folder; a clean export is a
   technical pass only.
4. **Promote and wire in:** move the export and its import metadata into the runtime tree in one
   step (the project's promotion tool, if any) and import immediately, then wire in at the
   consumer named in the brief and take one in-game capture. Moving models require the independent
   staged review in step 6 before this runtime promotion.
5. **Integration worker:** captures and comparisons at several resolutions, acceptance checks, seed
   sweeps and campaigns for affected content on the final check of the finished build, near-miss fixes.
6. **Acceptance review:** a fresh visual polish worker judges the item against the project's
   reference set and its concept (SKILL.md "Quality without the user"); the builder's verdict
   does not count and the user is not asked. For moving models, perform this review on the
   exact export after step 3, before step 4.
7. **Coordinator promotion:** only after a PASS; run the project's acceptance checklist; record
   accepted, needs-iteration with the reviewer's defects, or, after the pass cap, sent to a designer's final ruling (SKILL.md section 4, step 2); never blocked on the user.

**Generation branch** (local pipelines, static models and nonmodel batches replace steps 2–3,
then join at step 4): the prep worker's locked criteria gate generated output exactly like sketches —
output that has not been compared against them is a draft.

1. **Prep worker:** as step 1, plus the generation inputs (prompts or line lists, references,
   job file for batch work).
2. **Asset-gen / audio-gen (the single ComfyUI/GPU slot):** licence gate (`licences.md`), then
   generate via the MCP route or the reusable REST batch script; run the pipeline post contract
   and verification; deliver into `<generated_dir>` with the manifest.
3. **Moving models:** generation hands off a DRAFT with `needs_manual_retopo: true` to
   the named art owner, returning to art steps 2–3 for completion.
   Fill the existing model playbook/acceptance records with the handoff in
   [models-3d.md section 5.1](models-3d.md#51-moving-model-handoff).
   Select this chunk's skills from the [catalogue stage map](skill-catalogue.md#moving-model-stages).
   The exact staged moving model needs independent visual/motion review before promotion.
4. **Promote and wire in:** as step 4 — asset and manifest together, imported at once.
   Static models retain their post/review route. Nonmodel generation follows its existing contract.

## 5. Procedural generation work

- Seeds, layout, validation and scene instantiation stay separate and testable without rendering.
- Keep connectivity, reachability of critical content, spawn clearance, bounded size/time, limited
  retries and a known-valid fallback. Every generated result is reproducible from its seed.
- Validate with a corpus (see `qa.md`; once, on the final check of the finished build): fixed showcase seeds plus a bounded random batch.

## 6. Docs and knowledge

- Update the existing doc that owns the behaviour; do not create task reports. The handoff is the
  delivery record; the coordinator records acceptance in the queue and briefs a knowledge-keeper
  vault update for any decision or system fact the handoff introduces.
- When a vault is configured, query it first (index, then pages, per `knowledge-vault.md`)
  before grepping raw docs for a knowledge question. Repo docs stay the authority, cited by
  path with their hash; they are never copied into the vault's `raw/` folder.

## 7. Handoff and acceptance

- A builder assigned `VERIFY: batch ID` hands off READY for that verification task after the
  full edit or repair set. Include changed inputs and affected checks. Keep mandatory prerequisites.
  For interrupted or blocked work give the exact resume point. At acceptance require all of the following.
- Changed code builds/parses; affected scenes/levels load; the task's short check passes; logs grep clean.
- Visual changes: locked criteria pass on final captures at every resolution, plus a written manual
  review as a player.
- Owning docs updated; handoff written; every gap you found and did not fix recorded as a ledger
  finding on its scope row.
