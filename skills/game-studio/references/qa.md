# QA process

QA is layered; each layer has a trigger, an owner and a required output. All runs obey the resource
caps in `worker-rules.md`. Commands come from `project.md`.

## Batch verification

In `milestone` (default), the checkpoint is the whole requested outcome, including work split
between agents. A file, task ID, worker return or free slot does not start a test round.
For one owner, use the same cycle directly on the original task. No extra task or worker is needed.

1. **Implement.** Finish all ready changes and their tests. For several owners, plan one
   integration task with the shared outcome and `--after` every contributing ID. Keep the
   original criteria on each task. Give builders and repairers `VERIFY: batch ID` naming the
   integration task and `LONG RUNS: none`. Each builder runs affected local checks, including
   formal proofs and live cases. Use automatic queues for contention. Return READY with
   changed inputs, local proof and open integration checks. Review scope and mandatory gates,
   release its leases and use `stage BUILDER --for ID`. Keep building the rest. No retest,
   independent review or failure report is triggered by READY alone.
2. **Verify together.** Once the last input is ready, inspect `focus ID` and start that task.
   Give one owner each compatible run. Match the command, inputs, build, configuration, seeds,
   scenes, views and coverage. Identical wording only suggests a match. Join an active job or
   reuse valid output. Combine compatible cases, read the log once and map proof to every
   covered task/check. Record each verdict separately. Run every independent case that can
   still produce a valid result before changing the build. Keep missing results open.
3. **Repair together.** Group observed failures by cause and owner on the original IDs under
   the project's review policy. Requeue the verifier, then requeue only builders needing edits.
   Leave other members staged. Finish the repair set before checking again. Diagnose repeated
   failures using the existing pass cap. Never retry an unchanged failure hoping for a pass.
4. **Recheck.** For a passed check whose proof went stale, use `check invalidate ID N --note
   "changed input"`. Include affected neighbours and shared dependencies. Restage repaired IDs
   for the same verifier. Rerun only failed, missing or affected cases on settled inputs. If
   impact is unclear, cover the uncertain set. Repeat steps 3–4 as needed. Once all required
   proof is valid, accept the members first and the verifier last. Required independent reviews
   still use their own review tasks and the saved evidence.

On resume, `focus` also shows queued tasks awaiting acceptance. If all their checks
already passed, inspect the saved results. They stay out of worker launch lists until
a check actually needs work. Use `check invalidate` for stale or missing proof.

Example with two independent changes to inventory and one shared gameplay scenario:

```text
ledger.py add "Verify inventory" --row UI --after 42,43 --check "Items can be equipped from the new panel"
# If the new task is 44, use VERIFY: batch 44 in both implementation briefs.
ledger.py stage 42 --for 44 --note "Slot bindings ready"
ledger.py stage 43 --for 44 --note "Panel ready"
ledger.py focus 44
```

Task 44 becomes launchable when both changes are ready. If only the panel broke, record
the observed defect on 43, requeue 44 and 43, fix the panel and stage 43 for 44 again.
Keep 42 staged and reuse its unaffected proof. A real prerequisite that must be accepted
before another change can be built gets its own earlier checkpoint.

**Exceptions.** Act immediately on S0, required safety, licence, import or promotion gates,
or a decision that genuinely prevents further work. State why and run only the minimum
needed to unblock it. Preserve pre-change references. Use the same evidence later where valid.
In `acceptance`, defer optional checks until handoff. In `strict`, check each real fix.
All modes require passing evidence on the final affected inputs before acceptance.

**Long runs.** Layers 2 and 3 are
long runs and run once, as the final check of a finished build (the milestone, act or release
candidate the user will be given): one QA task that waits (`--after`) for all of its work, on the
brief whose `LONG RUNS` line names them. A feature, a refactor or a fix gets no long run. A run
that passed remains valid until inputs affecting its result change.

## Determinism rules (all tests)

- Fixed seeds; record every seed used. Session seeds are exposed for reproduction.
- Fixed timestep. Outcome-affecting logic uses simulation time, never wall clock.
- Every test exits non-zero on any failure, normalised to `1`, on every code path.
- Isolated user-data directories per run; never a real player profile.
- A test is flaky until repeated runs agree; fix the cause (race, wall clock, window setup) rather
  than retrying until green.

## Layer 1: the short check (verification checkpoint)

- Owner: the sole implementer or the assigned batch verifier. The coordinator checks existing proof.
- Run any required build/parse check and the smallest focused check that shows the change works. A suite
  is split by argument down to the part the change touches.
- Size the check to the change. A swapped asset or value (a texture, sound, text, number) gets a
  required load/parse check where applicable and one focused check of its effect (listen, exercise the rule or inspect a
  capture) at the combined checkpoint. Never add a playthrough, walk or behaviour
  suite ("the entrance still works"). Those run on the final check of the finished build.
- Output: command lines, pass/fail counts and the results file path in the handoff.

## Layer 2: generation corpus (final check of a finished build with procedural changes)

- Owner: the feature worker for its area, or the integration worker after an art drop.
- Fixed showcase seeds plus a bounded random batch (16 to 32 per area; the brief names the number), queued within the
  caps, plus a forced-fallback run.
- Report per area: seeds passed/failed, **invalid-seed count**, **fallback count**, generation time
  (max and typical), **showcase-seed hash stability** (same seed, same layout hash before and after
  an unrelated change, or the change is explained).
- A generator that errors without retry or fallback is an S0/S1 defect.

## Layer 3: campaign and playthrough bots (final check of a finished build)

- Owner: integration or balance worker. The seeds and the time limit the brief names, real game flow (no shortcuts
  the player lacks).
- A bot pass is an engineering check, never proof of feel, pacing or balance.
- **Probe validity.** A bot or probe can be the thing that is wrong. Before reporting a game
  defect or changing tuning from one, show it plays the mechanic the way a player would (inputs,
  targeting, reach, timing); a capture verdict first shows the subject in frame at the stated
  distance. A defect that only the bot can reach is a test finding, not a game bug.
- **Milestone player walk.** Before a milestone is called done: each act on a fresh save, no
  granted levels, items, flags or debug shortcuts, recording what the game tells the player to do
  next at every step. A dead end is S0.

## Layer 4: full test-health sweep

> Never launch this layer on the studio's own initiative, including before a release. Only when
> the user explicitly asks. Otherwise use targeted suites and route single failing tests to
> focused workers.

- Owner: QA/test-health worker. Run the whole suite (headless for every test that captures no image, windowed serial for
  capture tests).
- For each failure decide: **stale test** (update to current authorised behaviour, dated comment, no
  coverage deleted), **flaky** (fix the cause), **too long** (bound or split), or **real bug** (fix
  only if trivial and unowned; else route with evidence).
- Output: per-test table (exit, time, errors, verdict) and a handoff with the routed list.

## Layer 5: live-play readability review

- Owner: visual polish/review worker. Trigger: after visual, UI or encounter milestones.
- Captures from ordinary gameplay cameras and states at the supported resolutions; review as a
  player: threat telegraphs, friend/foe distinction, text, occlusion, clutter. Findings go to polish
  lists or fixes. Metrics never replace this review.
- **Acceptance review** (SKILL.md "Quality without the user"): the same role, fresh, judges each
  art, area or UI item against the project's reference set before it is accepted. The user is
  not the reviewer.

## Layer 6: balance tables

- Owner: balance worker. Trigger: any tuning or progression change.
- Reusable probe (arithmetic from live formulas, or bot scenarios over 8+ seeds). The "before"
  column comes from recorded data or from evaluating the old table on the current build, **never
  from running an old build**.
- Output: before/after tables per level and encounter type, plus the data diff.
- No tuning change from a probe whose play was not validated (Layer 3, probe validity).

## Layer 7: generated-asset acceptance

- Owner: asset-gen / audio-gen for production, coordinator for promotion. Trigger: any generated
  batch, before promotion.
- Licence first: every asset's manifest records a licence status, and only `cleared` or
  `cleared-conditional` (condition still holding) assets may be promoted. `gated` assets wait
  for the user's gate; `prototype-only` assets never ship — they are contained in
  `<generated_dir>`, flagged, and replaced by a cleared pipeline before release.
- Pipeline verification passed (tiling/render check for visuals, post and listening check for
  audio) and the locked prep criteria pass, judged as a player, not by metrics alone.

## Layer 8: design-guide acceptance tests

- Owner: the implementing worker (feature/balance for bosses, feature/visual polish for skill
  animation, visual polish/balance for fun-profile playtests). Trigger: a boss retrofit, a new
  or reworked skill effect, a fun-profile milestone.
- Run the acceptance tests of the relevant reference as targeted tests: the boss stand-still,
  ignore-the-adds, coverage-matrix and build-matrix tests (`boss-encounters.md`); the skill
  identity and distance tests (`skill-animation.md`); the audio coverage and acceptance tests
  (`audio-design.md`); the segmented playtest protocol (`fun-profile.md`). These are the
  short check of that task, on the part it changed; the full matrix runs on the
  final check of the build. Never a full test-health sweep (Layer 4 needs the user's ask).

## Severity triage and routing

| Severity | Examples | Action |
|---|---|---|
| S0 blocker | parse/build error, crash, hang, save or data loss, generator error without fallback | ledger finding; fix worker now; message affected running workers |
| S1 major | feature broken, progression blocked, real test failure, visual regression failing locked criteria | report immediately, group with the owner's other repairs after the pass unless it blocks further work |
| S2 moderate | balance deviation, readability issue, comparison near-miss, over-long test | ledger finding on its scope row; launched from `next` |
| S3 minor | cosmetic, doc drift, nice-to-have | ledger finding on its scope row; launched from `next` |

Every routed finding carries evidence: path, seed, command, log line or probe.

## Log hygiene

- Before trusting a round, grep all logs for the engine's error markers (`project.md`). A hit fails
  the test.
- A timeout exit is a hang to investigate, not a pass. The limit is never raised to run again.
- A round voided by another worker's build break is run once more; if it breaks again the file is
  reported and the worker stops. Nobody waits in a loop for the tree to clear.

## What QA never does

- Run old or frozen builds for comparison.
- Loosen thresholds, delete coverage or label failures "pre-existing" to get green.
- Performance audits before the final performance step, if the project opted into that policy.
