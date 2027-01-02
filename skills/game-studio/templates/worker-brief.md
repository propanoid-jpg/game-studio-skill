# Worker brief template

Before launching, choose the worker's model tier and runtime ID per SKILL.md "Runtime model mapping" and "Model choice". Copy, fill every `<...>`,
delete lines that do not apply. Give the chunk one testable outcome and split larger work by independent outcome. Set no limit on calls, images or
rounds. For a Claude role agent keep the brief to the goal, target, files, lessons and checks: the role file
carries the rules, and the worker reads the project's "Worker hard limits" itself. A model above the
role's default needs its reason on the CHUNK MODEL line. The brief must be self-contained: the worker cannot see the
coordinator's conversation or memory.

When `scripts/codex_adapter.py brief` composes the launch, omit the WORKER RULES
section and both pasted rule blocks from its filled task file. The adapter appends
the canonical worker rules and project settings itself. Their example placeholders
would otherwise fail its filled-task validation. Direct named-role launches keep
the runtime-specific rule instructions below.

For worktree projects follow [Git worktrees](../references/worktrees.md). Optional path hints
use --own for LFS and overlap notices. Use --read-only for readers. Keep the generated WORKTREE
instructions intact. The assigned root overrides any example project path. The director
records checks and findings.

```text
You are a fresh worker on <project> (workspace root <workspace_root>; engine project <engine_root>).
SKILLS: <one or two skills for distinct technical gaps, by exact name, e.g. game-studio:godot-ui, game-studio:hud-system (index: <skill_dir>/references/skill-catalogue.md) | none (<reason>) when local guidance suffices; the launch is refused without this line | delete the line only for surveyor, knowledge-keeper, coordinator-helper>  <- FIRST ACTION: Claude workers load each registered skill with the Skill tool before any other call. Native runtimes without Skill (Codex/Antigravity) read the named wrapper's SKILL.md under .agents/skills/ and its canonical path (or the installed domain skill path supplied in this brief). Keep this line in the first lines.
CHUNK MODEL: <runtime-valid model>; complexity: <light | medium | complex | hardest>; reason: <current work or concrete failure>
VALIDATION HANDOFF: <phase, shared verification task or sole owner, changed inputs, checks and existing proof to reuse>
LONG RUNS: none  <- or the runs, on exactly two kinds of task: the final check of a finished build, a sweep the user asked for (<date>)
SKILL DIR: <skill_dir>
LEDGER: python <skill_dir>/../../scripts/ledger.py (run from the project root); your task <id> on scope row <key>
ROLE: <Feature/system worker | Art owner | Prep worker | Integration/validation worker |
       QA/test-health worker | Game designer | Balance worker | Visual polish/review worker | Knowledge keeper |
       Release manager>  (definitions: <skill_dir>/references/roles.md)
Work autonomously. Do not contact the user or delegate work. This assignment permits the T3 Carbon consultation described in the worker rules.

- **Animation batches.** Animation capture is always batched, including acceptance. Submit all required times and views together. Load once per compatible scene, subject and clip, then sample in-process. Never launch per frame, even in parallel. Reuse the resulting sequence for independent review. If batching is unavailable, fix or report the capture limitation before a sweep.

For art batches require a targeted frame and visual verdict before full coverage.
For retries copy DEFECT: 1 mage-hood (check number and recorded ID). After two failures
use ROOT CAUSE: to be found by this worker for diagnosis only. For repairs put each
field on its own line starting in column one. ROOT CAUSE: diagnosis, EVIDENCE: file path,
CHANGE: different approach. After three failures only a designer may take
ROOT CAUSE: to be ruled by this worker. The fix needs RULING: file path.
After a failed ruled fix stop and report. Resuming requires NEW EVIDENCE: fresh file path.

GOAL
<one sentence: the outcome, not the steps>

CONTEXT
- User direction / ledger lines: <quote, or cite the decision log entry or ledger task and its date>
- Vault lookup (mandatory when a vault is configured; a pure code task is exempt unless it touches a documented system): <wiki/index.md, then pages consulted, or "vault does not answer: <question>" as a keeper finding>
- Docs and prior handoffs: <paths>
- Start points: <files with function names or line anchors, so the worker needs no orientation pass>
- Recorded before-data to reuse (never rerun old builds): <paths>
- Existing job or session to join: <ID, command with required reason, output path, input that must settle before retry>
- Repeat review: <changed assets and views, affected check numbers, prior passing proof paths, failed evidence and outstanding defects. Verify inputs and view required images independently>
- Worked example and lessons to apply from the start: <handoff path; what failed before and what fixed it>
- Decisions already made by the coordinator: <list, with dates>

SCOPE
- Do: <bullets>
- For repairs: <failing case, required outcome, protected contracts, implementation choices open to change, affected check to rerun>
- Do not: <non-goals; other owners' areas; performance work; packaging>

FILES
- Source hints (optional in isolated worktrees): <paths/globs>
- Shared (targeted edits only, re-read first): <paths>
- Stay within the assigned outcome and role. Isolated writers may edit required companion sources.

ACCEPTANCE
- <mandatory early gate and reason, if any>
VERIFY: <batch ID for a builder or repairer sharing verification, otherwise the focused commands, expected results and task/check numbers for one combined pass>
- <only when LONG RUNS names them: corpus areas and seeds (fixed + random batch), invalid/fallback counts, hash stability; bots; walks>
- <visual: sketch + locked criteria at <resolutions> (path), all pass, manual review as a player>
- <balance: before/after table from recorded data>
- <docs to update>

RESOURCES (a Claude role agent needs only the evidence folder and its exclusive slot)
- Evidence folder: <evidence_dir>/<stream>/<task>/ (logs, user data, captures, scratch)
- Engine runs: max <per_worker_runs, as a number> concurrent (<total_engine_runs> across all
  workers), each under <timeout>, isolated user-data dirs (absolute paths), windowed only
  off-screen and one at a time.
- Disk: evidence folder under <evidence_budget>; prune it at handoff; stop and report below
  <min_free_disk> free.
- Exclusive tools: <"You are the owner of slot <X> (<address>); check the connection and scene first;
  never close a session you did not launch." | "You do not own any exclusive-tool slot.">
- Image generation: <budget N, log prompts | none>

WORKER RULES (canonical: <skill_dir>/references/worker-rules.md)
<Only for direct launches. Omit this section and both blocks from an adapter task file.>
<Claude role agent: delete this section. Codex or general-purpose launch: paste the "Hard limits" block
 from worker-rules.md and the "Worker hard limits" section from project.md>

HANDOFF
- Write <evidence folder>/handoff.txt using <skill_dir>/templates/handoff.md.
- Next owner after you: <role and what it does next | none>.
- Docs to update: <paths | none>.
- Vault: <pages for a knowledge-keeper update brief | "none: no decision or system fact introduced">. Report any vault gap as a finding; never file a routine lookup to the vault yourself.
- Acceptance checks (paste once): verify your own changes on settled inputs, including required proof and live checks. Wait for shared resources. With `VERIFY: batch ID` leave only combined checks open. Reuse valid evidence. Record observed results with `LEDGER check pass <id> <N> --evidence <path>` or `LEDGER check fail <id> <N> --defect <stable-id> --note "<what you saw>"` unless the director records them.
- Findings: record each gap you did not fix with `LEDGER finding "<what>" --from <your task ID> --row <key> --sev <S0-S3> --evidence <path>`; never label one out of scope or for later.
- Return a report of 1,500 characters at most: status, files, decisions, numbers, test counts, image paths, finding IDs.
```

## Role-specific additions

- **Shared verification:** use e.g. `VERIFY: batch 44` in the builder and repair briefs when
  task 44 waits for them. Give the verifier the actual commands, the grouped task/check
  numbers from `focus 44` and the inputs that must match. Keep `LONG RUNS: none`. Ask for
  all independent results before any repairs. Never duplicate a run across these briefs.
- **Art owner:** asset list in queue order, prep packet paths (concepts, sketches, locked criteria,
  spec, capture cases), export manifests and wiring target. For repairs, name the failing part,
  view/clip/frame, intended contact or alignment, protected contracts and editable transforms.
  Assign the model and any required socket, clip and manifest sources together. Include local
  pose checks at the checkpoint, one owner for the final in-game capture and the remaining sweeps.
- **Moving model generation/art:** name the draft's next art owner and independent reviewer,
  supply the project's model playbook and the handoff fields from `references/models-3d.md`
  section 5.1 (reference/anatomy, component topology/rig, appearance/contact, exact export/review).
  Mark generated output DRAFT with `needs_manual_retopo: true` until those gates pass.
  Pick skills for the current stage using the catalogue map linked in that section.
  Generation is followed by art and independent motion/appearance approval.
- **Prep worker:** assets, capture environment, resolutions, stability probes, proof the current
  state fails, spec discrepancies to report.
- **Acceptance review (visual polish worker):** the reviewed task's ID and its acceptance checks
  (paste `LEDGER check list <reviewed task ID>`): the verdict is recorded on them (`check fail
  <reviewed task ID> <N> --note`), which opens that task again. The review's own task is created
  with `add --from <reviewed ID> --after <reviewed ID>`. Then the items with their paths, the reference set
  (`<quality_refs>` for the class) and each concept, the capture distance and views; "judge against
  the references, not the builder's handoff; change nothing; PASS or FAIL per item with ranked
  defects". Do not paste the builder's verdict.
  Paste the open findings of the reviewed task's pile too (`list --row <key>`), with "do not report
  these again". A review is never briefed on a finding.
- **Milestone player walk (integration worker):** the acts to walk, "fresh save, no granted levels,
  items, flags or debug shortcuts", and the output: a step log of what the game tells the player to
  do next, with every dead end as an S0 finding.
- **Diagnosis after two failed passes:** both failed handoffs, the reviewer's defects, and the
  required answer: capability, missing asset or tool, bad gate or capture, or brief too large.
- **Integration worker:** the drop's handoff path, areas, seeds, forced fallback, campaigns,
  comparison iterations and the near-miss list.
- **QA/test-health worker:** only if the user asked; suite scope, windowed/serial list, "stale test
  vs real bug" rule, routing format.
- **Game designer:** the question or system to design or challenge, the milestone to measure gaps
  against, the protected design decisions, the user's own words, the docs and recorded probe data to
  start from, the deliverable doc path, and the required parts (numbered proposals, decisions, open
  questions, gaps, build plan).
- **Balance worker:** the probe to reuse or build, scenarios, before-data source, levels/areas.
- **Resume after pause:** "Your predecessor was stopped mid-task; edits may be partial. Checkpoint:
  <path>. Verify the tree builds and your files are consistent before continuing."
