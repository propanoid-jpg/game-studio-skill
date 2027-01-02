---
name: game-studio
description: >-
  Game studio operating manual: agent roles, how a coordinator and fresh workers hand work over, the
  development, QA and release processes. Use it when planning, delegating, briefing, reviewing, testing
  or releasing work on a game project, whether you are the coordinator (main session) or a worker.
  Every worker brief must carry the worker rules.
argument-hint: plan | brief <role> <task> | review <handoff> | qa | pause | resume | release
---

# game-studio: how the game gets built

One main session (the **coordinator**) plus many fresh **workers** form a small studio. The process
is engine-agnostic. Project specifics (engine, paths, commands, caps, opt-in policies) live in the
project's `project.md`: `.claude/game-studio/project.md` when this skill comes from the plugin, or
next to this file when the skill is copied into a project (start from `project.example.md`). The
project's instruction file and the user's latest explicit corrections win over this skill on any
conflict.

**Git workspace.** Check `worker_workspace` in project.md. For `worktree`, read
[Git worktrees](references/worktrees.md) before briefing, accepting, pausing or resuming.
All directors use the original checkout. Writers checkpoint only in assigned trees. The
director saves named files, integrates reviewed commits and preserves evidence before cleanup.
In this mode every `snapshot` instruction below covers ledger.sql only.

**Default verification.** In `milestone`, finish the full requested batch first. Check the
integrated result once, collect failures, fix them together and recheck affected cases.
For several builders, plan one verifier with `--after` their IDs. Send `VERIFY: batch ID`
and stage READY returns for that verifier. For one owner use the same cycle on the original
task. See [batch verification](references/qa.md#batch-verification) before planning or reviewing.

**Coordinator commands.** Run `ledger.py focus ID ...` before launch and before acceptance for checks,
ownership, holds, leases, capacity and evidence together. Use `show ID` for full history, shortened text
or when required by the project. Group related lookups. On error,
inspect the state before retrying. Use `COMMAND --help` and [the tool guide](references/tools.md).
Use the capacity advice from `next` alongside live worker limits and leases.

**One copy.** Keep the skill in one place and update it from its git repository. Project rules go
in `project.md` (its "Worker hard limits" section reaches every worker), never in an edited
copy of the skill. A runtime without plugin support reads the same files from the marketplace
clone (`~/.claude/plugins/marketplaces/game-studio/skills/game-studio/`), which
`claude plugin marketplace update game-studio` keeps current.

**Plugin install.** When this skill is installed as the `game-studio` plugin:

- The main session runs as the `game-studio:coordinator` agent (plugin setting `agent`): it can
  launch and message workers, read, run read-only shell checks and the ledger command, and edit only the decision log,
  its memory, `project.md` and a configured queue doc. It has no Write or MCP tools. Opt out with your own
  `agent` setting (see the plugin README).
- In Claude, launch workers as the role agents `game-studio:<role>` (`feature-dev`, `ui-dev`, `art-owner`,
  `prep`, `integration`, `qa`, `balance`, `visual-review`, `knowledge-keeper`, `release-manager`,
  `surveyor`, `coordinator-helper`, `asset-gen`, `audio-gen`, `designer`) instead of a general-purpose agent. Each
  carries the hard worker rules in its own prompt and has no Agent or Monitor tool; every role except `surveyor`, `knowledge-keeper` and `coordinator-helper` has the Skill tool, to load the bundled domain skills the brief's SKILLS line names (`references/skill-catalogue.md`); the
  skill is not preloaded into workers, because every worker call re-reads its whole context. A `model` passed at launch overrides its default.
- Coordinator commands: `/game-studio:studio-brief`, `/game-studio:studio-review`,
  `/game-studio:studio-pause`, `/game-studio:studio-resume`, `/game-studio:studio-setup-assets`,
  `/game-studio:studio-setup-wiki`, `/game-studio:studio-t3` (local T3 Code).
- Plugin options (`/config`): `queue_doc` (default empty: no such doc, see section 4), `decision_log` (default
  empty), `evidence_dir` (default `evidence`), `engine_process` (default `godot`),
  `max_engine_runs` (default 10) and `enforce_delegation` (`warn` or `block`, default `warn`), read
  by the hooks. `project.md` is the source of truth; keep the options equal to it.
- Hooks: a warning before shell commands when the engine-process count reaches the cap, a
  fill-the-free-slots reminder after each worker launch, a review, refill and stall-check
  reminder when a worker reports back, a session-start pointer to `project.md`
  (with a warning when the instruction file or a configured queue doc has grown), a
  reminder when a launch above the role default has no CHUNK MODEL reason, a warning on
  recursive deletes, a commit reminder when the tree has uncommitted work and the last local
  commit is over an hour old (session start and every worker return), and a delegation check that warns when the main session (never a worker)
  writes any other file or calls a write-like MCP tool. The delegation check can block with
  `enforce_delegation: block`. Worktree writers [run their own checks](references/worktrees.md#assign-verification).
  Never turn contention into a ban on running proofs, engine or device checks. Use the
  automatic resource queues. Preserve user restrictions and final integration order.

| File | Read when |
|---|---|
| `project.md` | start of every session: the project's paths, tools, caps and policies |
| `references/roles.md` | choosing a role, writing a brief, routing a finding |
| `references/skill-catalogue.md` | filling a brief's SKILLS line: the bundled Godot, Blender, engine-neutral and problem-solving domain skills by chunk type |
| `references/worker-rules.md` | CANONICAL worker rules; role agents carry the hard limits, and their workers read `project.md` "Worker hard limits" themselves (paste both blocks for Codex or general-purpose launches) |
| `references/workflow.md` | planning or implementing a feature, UI/graphics or art change |
| `references/qa.md` | testing, corpora, bots, balance tables, triage |
| `references/proven-rules.md` | planning or checking code with one exact right answer (formulas, tables, state machines, generators): invariants over many seeds, and a Lean model as regression referee where Lean is set up |
| `references/release.md` | only after explicit user approval of a release |
| `references/licences.md` | before installing, downloading or using any generation engine or model, and before promoting or shipping any generated asset |
| `references/asset-pipeline.md` | planning or running any local generation: ComfyUI topology, the single GPU slot, MCP vs REST batch routes, manifest contract |
| `references/image-and-textures.md` | generating sketches, concept art, seamless textures or PBR sets |
| `references/models-3d.md` | generating or post-processing image-to-3D models |
| `references/audio-generation.md` | generating music, SFX, ambience or voice; dialogue production; audio post |
| `references/audio-design.md` | designing what audio the game needs: audit, coverage matrix, sonic identity, mixing targets |
| `references/skill-animation.md` | authoring, generating or reviewing skill animations and VFX; assigning visual identities |
| `references/boss-encounters.md` | designing, implementing, tuning or retrofitting a boss fight |
| `references/fun-profile.md` | setting or checking the Target Fun Profile; moment targets; playtests |
| `references/knowledge-vault.md` | the Obsidian knowledge vault: query-first rule, sweep and sync, compile, lint |
| `templates/*.md` | briefs, handoffs, handoff review |

**Codex adapter.** For installation, native role discovery, fresh-worker launch requests and explicit
resource checks, read [references/codex.md](references/codex.md). In Codex, read `.codex/game-studio/project.md` first, then the existing Claude studio project paths.

**Antigravity adapter.** For installation, the always-on rule, custom subagents and what replaces the
hooks, read [references/antigravity.md](references/antigravity.md). The project file paths are the same as in Codex.

## 1. Start of a session or workstream

1. Read `project.md`, the project's instruction file, the latest entries of the decision log and the
   ledger (`status`, which shows a hold, and `next`): the tasks, findings, checkpoints and scope rows.
2. If a vault is configured, query it first (its `wiki/index.md`, then the relevant
   pages) before grepping raw docs for any knowledge question; if no vault is
   configured, the first task for knowledge work is `/game-studio:studio-setup-wiki`.
   A pure code task that touches no documented system, decision or constraint is exempt.
3. After a pause or crash, confirm the tree builds first (section 12).
4. Check machine load and free disk before launching anything (section 6).

## 2. Roles

Full definitions in `references/roles.md`.

| Role | One line | Serial? | Default model |
|---|---|---|---|
| Coordinator | Main session (`coordinator` agent): plans, briefs, reviews, routes, decides, talks to the user; delegates all other work | one | main session |
| Feature/system worker | Logic, tests, integration, UI for one scoped feature | parallel | mid in Codex, strongest in Claude |
| Art owner | Models/rigs/exports/wires in one asset batch; owns an exclusive-tool slot | one per slot | strongest |
| Asset generation worker | Images, textures/PBR and image-to-3D models via the local pipeline; post and manifest; owns the ComfyUI/GPU slot | one (single slot) | strongest |
| Audio generation worker | Music, SFX, ambience and voice via the local pipeline; post and manifest; owns the ComfyUI/GPU slot | one (single slot) | strongest |
| Prep worker | Sketches, criteria, specs, briefs so exclusive-tool owners never wait | parallel | mid |
| Integration/validation worker | Combined focused checks for a batch, seed sweeps and campaigns on the finished build | parallel | mid |
| QA/test-health worker | Suite sweep (only when asked); fixes stale tests; routes bugs | parallel | mid |
| Game designer | Design decisions and docs: mechanics, progression, economy, endgame, encounter rules, design critiques | parallel | top |
| Balance worker | Reusable probes; before/after tables against the designer's targets | parallel | strongest |
| Visual polish/review worker | Live-play readability against locked criteria | parallel | strongest |
| Knowledge keeper | Vault sync, compile and lint; owns the vault | parallel | cheapest |
| Release manager | Packages a release, ONLY on explicit user approval | one | mid |
| Surveyor | Read-only inventories, grep audits, log summaries | parallel | cheapest |
| Coordinator helper (optional) | Drafts briefs, pre-reviews handoffs; never decides | parallel | mid |

UI work is a feature worker specialised on the sketch-first visual workflow (`ui-dev` agent).

### Runtime model mapping

Choose the launch API and model for the active runtime. Keep the coordinator on its current session model.

| Task tier | Codex model | Claude model |
|---|---|---|
| Light / cheapest | `gpt-6-luna` | `haiku` |
| Medium / mid | `gpt-6.1-terra` | `sonnet` |
| Complex / strongest | `gpt-6.2-sol` | `opus` |
| Hardest / top | `gpt-6.3-astra` | `fable` |

Name models by the active runtime only: in Claude, briefs, ledger notes and replies say
`haiku`/`sonnet`/`opus`/`fable`, never the Codex names, and the reverse in Codex.

In Claude, launch `game-studio:<role>` with the Agent tool and pass the Claude model. The `model`
frontmatter in `agents/*.md` is Claude-specific. In Codex, use `collaboration.spawn_agent` with
`task_name`, a self-contained role brief in `message`, and the Codex `model`. Set `fork_turns: "none"`
when overriding the model; `"all"` full-history forks inherit the
coordinator's model. Codex does not accept `subagent_type` or Claude role-agent identifiers.
Read the relevant role instructions into the brief; a Claude plugin installation does not register
role agents in Codex. Never pass `haiku`, `sonnet`, `opus` or `fable` as a Codex model.

In Antigravity, invoke the custom subagent `game-studio-<role>` with the brief. The tier is fixed in
the role file (`flash` runs Gemini Hydrogen, `pro` runs Gemini Helium, `inherit` runs the session model), so this
table does not apply there; see [references/antigravity.md](references/antigravity.md).

### Model choice

Pass a model on every worker launch. Take the cheapest model that can do the task well.
In Claude, `feature-dev` and `ui-dev` default to `opus` even for mid-tier tasks. Both can
start the hardest coding directly on `fable` without a failed Opus attempt.
A model above the role's default needs a concrete reason on the brief's
CHUNK MODEL line; knowledge-keeper, surveyor and QA launches stay on their default without one. Game design is the exception to cheapest-first: design that many workers build on starts on the top tier (the `designer` role's default); a narrow ruling (one value, one seam, one criteria correction, a question inside one system) goes to the `designer` on the strongest tier.

| Tier | Use for |
|---|---|
| cheapest | Mechanical, fully specified work: surveys, inventories, grep audits, renames, running a named test list, small doc edits. |
| mid | Scoped workers with a clear brief: stale tests, one feature or bug with a known cause, UI against locked sketches (both in Codex only), prep captures, sweeps, packaging. |
| strongest | Judgement-heavy work: live art modelling and review, readability reviews, unknown-cause debugging, balance tuning against set targets, cross-system changes, technical trade-offs. |
| top | Foundational game design is the `designer` default. Narrow rulings go one tier down. Other uses include documented gaps after a strongest-tier attempt, core architecture shared across systems, and diagnosis spanning several systems without a reproduction. Claude can also use Fable immediately for the hardest feature and UI implementation. |

The model never changes the rules. If a cheaper worker's handoff fails review, reassess the remaining chunk and relaunch a fresh worker with a concrete complexity/failure reason for any escalation. A fork inherits the coordinator's model; use a
fresh worker when a cheaper one is wanted.

### Route by current chunk complexity

Choose the model for the current chunk, not the role title or its previous model. Role defaults
are starting hints only; pass the runtime-valid model on every launch. Use the strongest tier for creative
modelling, visual judgement, unknown-cause or cross-system complex diagnosis and balance tuning (game design goes to the
`designer` on the top tier);
mid for scoped known-cause fixes (`opus` in Claude), known-criteria integration/validation, medium preparation
and test-health triage; cheapest for fixed named-test runs, log/status/inventory audits and
mechanical edits. Coordinator helpers use mid; art building and visual judgement use the strongest.
Use the top tier for a documented gap in a strongest-tier handoff, game design or foundational work
listed in "Model choice". In Claude, the hardest coding can also start on Fable and stay with
the implementer. Explain the technical difficulty on the hardest CHUNK MODEL line.
Return routine implementation and validation to their usual tiers.

A strongest-tier implementer follows the batch checkpoint (section 11). Once design/root cause is settled, hand corpus, suite and routine
validation to the final check of the finished build (section 11), a fresh mid-tier integration or QA chunk; fixed isolated runs go to the cheapest tier.
Name the exact remaining checks, criteria, files, evidence and next model in the handoff. Keep
coupled complex implementation together: do not delegate every command or switch models mid-chunk.
Escalate only for concrete complexity or a documented failure/root-cause gap, not merely because
an ordinary test failed. Workers report the gap; the coordinator briefs a fresh worker, preserving
ownership, resource, visual and approval rules. Full sweeps still require the user's request.

Codex fresh launch examples: `collaboration.spawn_agent` with `fork_turns: "none"`, a self-contained
role brief, and `model: "gpt-6.3-astra"` for a hardest chunk, `model: "gpt-6.2-sol"` for unknown-cause diagnosis, `model: "gpt-6.1-terra"` for settled
corpus integration, or `model: "gpt-6-luna"` for an exact named-test run. Claude uses the equivalent
`fable`/`opus`/`sonnet`/`haiku` override on its Agent tool. Keep the coordinator's current model.

## 3. Interaction rules

- **The coordinator delegates.** In Hybrid mode follow [the director loop](references/hybrid.md#codex-director-loop).
  Codex explicitly delegates independent goal and backlog work in parallel. Fill all safe native
  and T3 slots at selection and after every return. Individual Hybrid requests stay direct.
  In Studio mode the coordinator only plans, briefs, launches, reviews, decides, records (the ledger,
  the decision log, its memory, `project.md`), routes and talks to the user. Every task
  that changes files, produces content (docs and knowledge-base pages included), researches or
  looks things up goes to a worker, however small. Management questions (priorities, status,
  decisions, plans, reviews) are answered directly. When unsure, delegate.
- **Estimates.** `next` prints an estimate beside each task (`~12 min (up to 30)`), learned from this project's own finished runs. Launch in the order `next` gives: once the estimates have proved themselves it already puts first, among tasks of equal severity and priority, the ones that free the most waiting work per minute. A notice under the list means the estimates are not yet reliable: read them as a hint, and the order is the fixed one. Never run a setup step for this; it learns by itself.
- **Spread.** `next` orders by: S0 first; then the task that frees the most waiting work (`frees N`, nice-to-have or not: a blocker is never nice to have, give it the first slot and the strongest tier its work warrants); then side by side, one task per scope row first, rows with no running worker before the ones marked `row busy` (tasks of one row tend to touch the same files; independent work in separate trees may touch the same files); then your priority, severity, the shortest estimated run, the row closest to done, the oldest. Nice-to-have work that frees nothing comes last. Fill the slots from the top.
- **Fresh worker per chunk**, with a self-contained brief for one testable outcome. Finish the assigned
  phase. After two failures with the same cause diagnose before changing the method. Name
  start points (files, functions, line anchors) so the worker does not spend its first calls searching. Workers have no access to the
  coordinator's memory: paths, decisions, limits and prior evidence go in the brief.
- **Workers own their assignments.** They never contact the user or delegate work. Allow the [T3 Carbon consultation](references/worker-rules.md#hard-limits-paste-into-every-brief) for difficult decisions. Workers decide within scope and
  record decisions in the handoff.
- **Findings are scope.** A gap or defect a worker finds and cannot fix inside its brief is
  recorded in the ledger at once (`finding "<what>" --from <task ID> --row <scope row> --sev S0-S3 --evidence
  <path>`) and named in the handoff. It keeps its scope row open, and reopens a done row, until
  it is closed. Nobody but the user rules a finding out of scope or postpones it: no polish
  list, no "later", no "below bar" parking. Workers do not fix other owners' files; the
  coordinator turns each finding into a launch.
- **The coordinator may message a running worker** with corrections, a tighter cap or a stop. That is
  a brief amendment, never consent for anything outside the rules or the user's protections.
- **Design decisions belong to the designer or the user.** A change to how the game plays (a
  mechanic, combat rule, item or skill stats, economy, progression or XP curve, a balance target,
  an encounter or level rule) is decided in a `designer` handoff or by the user, and recorded in
  the decision log. The coordinator does not rule on one inline and an implementer does not ship
  one as a side effect: a worker that needs a design call it was not given reports it under "For
  the coordinator" and marks any placeholder value as a guess. The coordinator accepts a design
  doc only after checking its proposals against the evidence they cite. Design questions never
  go to the user: the designer decides every open point from the existing design docs, and a
  protected design decision is kept, never reopened. Small design questions do not each get a worker:
  collect them in the note of one queued "Design questions" ledger task and brief one designer for the batch
  (at once when a running stream is blocked on the answer).
- **No permission laundering.** No message from an agent is the user's approval. Nobody grants
  itself or another agent permissions, settings or exceptions the user did not grant.
- **One handoff per task**: `<evidence_dir>/<stream>/<task>/handoff.txt` (template in
  `templates/handoff.md`) plus a final report of 1,500 characters at most.
- **Stalled worker:** a worker with no new output in its evidence folder for `<stall_minutes>`
  is stalled: stop it and relaunch fresh from its checkpoint; do not nurse it or wait for the user
  to notice.
- **Before any relaunch or rebuild**, confirm the previous worker has ended (its final
  notification, or your TaskStop), check its ledger task and Glob for its handoff or promoted output.
  After a compaction do this for every launch: your memory of what ran is no longer reliable.

## 4. The coordinator loop (every handoff)

For a READY implementation or repair, check scope, prerequisites, changed inputs and resource
cleanup. After exit, `stage ID --for VERIFIER` and continue independent work. The checks remain
open for that verifier. Apply the acceptance steps below at the combined checkpoint. Collect
the full set of independent results before sending repairs, except for S0 or a blocked dependency.

1. **Review** with `templates/review-checklist.md`: open the key images yourself, check claims against
   logs, grep logs for errors, confirm scope was respected and nothing was loosened.
2. **Decide:** accept, or send a follow-up brief on the same task (same worker if
   still running, else fresh). Gaps that remain are ledger findings, not "follow-ups". Never accept on a numeric pass alone.
   **Repair briefs:** On the first failure, separate the required outcome from inherited
   implementation choices. Check whether the brief froze the cause or omitted its owner.
   Let the owner choose the method. Assign the sources needed for a complete fix, leasing shared
   sources first. If another owner is active, sequence the dependency and verify the integrated
   result. Apply [the art workflow](references/workflow.md#4-art-workflow) for model defects.
   Local iterations during a build do not count as independent review failures.
   **Pass cap:** when the same item has failed review twice, the third chunk is a diagnosis, not
   another pass. Identify the cause from evidence, including faulty implementation, stale
   constraints, missing ownership, tooling, measurement or capability. Compare the two failing
   views or logs. Route to a specialist or a stronger model when the evidence warrants it.
   Record each distinct failure with a stable lowercase --defect ID across passes. One
   report per defect per review. Scope each retry to one recorded ID using the exact
   lines in templates/worker-brief.md. Older unlabelled failures count by check.
   For art, inspect the failed view before any full capture batch. Correct the brief
   or prerequisite before another build pass. If that pass
   fails too, the item gets one **final ruling** from a `designer` on the top tier, never a
   question to the user. The ruling names the binding requirement, evidence and a distinct
   corrective approach. Replace a wrong check only against an authoritative requirement
   (`check replace ... --why`). Never lower the bar to match current output. If the fix fails,
   retain the safest working version, keep the failure open and report the blocker and owner.
   Resume when new evidence, an unblocked dependency or a different approach justifies it.
   `block` is only for what the user alone can give (`block ID --for licence|reserved|access`:
   a licence gate, an item `project.md` reserves by name, access the studio does
   not have); the ledger refuses any other block. A stop rule in a brief, ruling or plan never
   ends "blocked, goes to the user": it ends at the final ruling.
3. **Record:** mark the accepted task `done` in the ledger (the handoff is the record) and add
   every remaining gap as a finding on its row; decisions go in the
   decision log. Take a `snapshot` (local git commit) after every accepted batch, at least
   hourly. A decision or system fact the handoff introduces, or a vault
   gap it reports, becomes a line in the note of one queued "Vault updates" ledger task
   (`requeue ID --note "<fact and source>"`); one knowledge-keeper brief clears it at each milestone or at five lines (at once for a user
   decision or correction).
4. **Route findings:** S0 gets a brief now; every other finding is a queued ledger task on
   its scope row and is launched like any other. None is dropped, parked or called out of scope.
5. **Clean up:** stop the finished worker's background shells and monitors, and close idle tools it
   launched (after checking there is no unsaved work). Never close what you did not start. Confirm
   the worker pruned its evidence folder to the disk budget.
6. **Fill every free slot now.** In Codex use [the director loop](references/hybrid.md#codex-director-loop)
   with Studio delegation rules. Use `next` elsewhere. Launch eligible work within scope, caps,
   holds and leases. Record real dependency or edit conflicts using
   `dep ID --after N --why "shared file or required output"`. Use `hold` only for a pause or
   the user's direction. Refill a freed exclusive-tool slot first. A task waiting for
   a busy tool or slot never holds back the other launches.

### Quality without the user

The user does not review boards. The studio never sends images for approval and never asks the
user to judge quality; replies state outcomes in plain words, and an image is shown only when the
user asks for it. The user can still look: the dashboard shows and plays the pictures and sounds
behind any task (type `#ID` in its filter box). So every line that reports an item or asks for the
user's word names the task as `#ID` and says in plain words what the item is and what each answer
would do; and a finding about something seen or heard records as `--evidence` the frame or sound
that shows it, not a log. The user sets the bar once, in `project.md` "Quality bar": the reference set
(`<quality_refs>`) of accepted assets, areas and screens per class; while it is unset, the bar is
the best already-shipped peer of the same class. The studio holds that bar itself:

- **Independent acceptance review.** A builder never accepts its own visual work, and the
  coordinator's glance is a sanity check, not the gate. An art, area or UI item is accepted only
  after a fresh `visual-review` worker (strongest tier; one brief per batch of up to six
  items of one class, never one worker per item; the strongest tier only to re-review an item
  that failed or whose verdict is disputed) has judged it. That brief carries the item, the reference set and the
  concept, and not the builder's verdict. The reviewer puts the item next to its reference at
  native resolution (a sharp close-up and an ordinary gameplay view, never an upscaled crop),
  proves the subject is in frame at the stated distance, and returns PASS or FAIL per item with
  ranked defects. The question it answers: would a player take this for the same quality as the
  reference set? A FAIL goes back to a builder with the defect list and counts toward the pass cap.
- **Milestone done check.** Before telling the user a milestone, act or scope is done, an
  integration worker walks each act on a fresh save with no granted levels, items, flags or debug
  shortcuts and records, step by step, what the game tells the player to do next. Any point where
  the player cannot find or do the next step is S0. A `visual-review` worker audits each new area
  or hub against its accepted peer in the reference set.
- **No closing on a failure.** A scope row never closes on a PARTIAL handoff or with locked
  criteria failing. If the criteria are wrong, version them (`workflow.md`, visual workflow); if
  the item is still below the bar after the pass cap, a designer's final ruling decides it (section
  4, step 2): its row closes only with every check passed, as written or as replaced on that ruling. A milestone report says: done, or done except these named items.

### The ledger

Tasks, findings and scope rows live in one local SQLite database, `.claude/game-studio/ledger.db`,
driven by `python <plugin>/scripts/ledger.py` (the absolute command is printed at session start;
in a brief it is `<skill_dir>/../../scripts/ledger.py`, run from the project). It is the single
queue: what is open, what runs, who owns it, where the evidence is.

| Command | Use |
|---|---|
| `row add KEY TITLE`, `row import FILE`, `row list [--open]`, `row milestone NAME [KEY ...]` | the scope: one row per scope item (`import`: `key<TAB>title[<TAB>DONE]` per line). Give `add` and `import` `--milestone NAME`; `row milestone` sets it on rows already there (no KEY: every row with none). The dashboard groups scope by it |
| `add TITLE --row KEY [--pri 0-3] [--after IDS] [--from ID]` | a task on a scope row; priority 0 is first, 2 the default; `--after 12,15` makes it wait for those tasks |
| `stage ID ... --for VERIFIER [--note TEXT]` | release builders for combined verification without accepting them. Plan VERIFIER with `--after` those IDs. `focus VERIFIER` groups open checks. `requeue ID` returns that member for repair |
| `check invalidate ID N --note REASON` | reopen a stale pass on an active task without reporting a defect |
| `finding TITLE --from ID --row KEY --sev S0-S3 --evidence PATH` | a gap or defect; workers run this themselves (same `--pri`, `--after`). `--from` is the task it came out of (or `none`); that task cannot be `done` while the finding is open, unless it is S3. A third generation of follow-ups is not a new item: it is written on the first task of the chain, which opens again |
| `pri ID 0-3`, `dep ID --after IDS`, `dep ID --drop IDS` | change a priority; add or remove a dependency (loops are refused) |
| `add ... --check TEXT`, `check add ID TEXT`, `check list ID` | acceptance checks: the command to run or the result to see that proves the task done. A task with none cannot launch |
| `check pass ID N --evidence PATH`, `check fail ID N --defect stable-id --note TEXT` | record a check's result (workers run these); `done` is refused until every check has passed. `check fail` on a done task opens it again: a review's verdict goes on the built task's checks, not into a new finding |
| `check replace ID N TEXT --why REASON` | the only way to change a check: the old text stays on record |
| nice to have | set by the ledger, never by a worker: an S2/S3 finding recorded `--from` a review task (run by `visual-review` and created with `add --from X --after X`), or past 10 follow-ups on its first task, is listed last and holds neither its row nor its task. S0/S1 are never nice to have. `status` counts them |
| `reword ID [--title T] [--evidence PATH] --why W` | coordinator only. Rewrite what an OPEN task asks for, or point it at its direction file, when its text is wrong, stale or too vague to build from; the old text goes to the event log. A closed task is a record and is not reworded |
| `dup ID --of ID` | coordinator only. Close an open finding as the same defect as another open item (one fix closes both); tasks that waited for it wait for the one that stays |
| `nice ID`, `confirm ID --by TASK` | coordinator only. `nice`: demote an open S2/S3 finding of a pile past 10 follow-ups; `nice ID --cleanup` does it for an S3 that only removes what is unused (it runs with the release, and is never blocked on the user). `confirm`: a nice-to-have finding that a second, different task also reported becomes real work again |
| `rewire OLD NEW` | every open task that waits for OLD waits for NEW instead (all or none): the fix when a task was replaced, deferred or split |
| `next [N]`, `list [--row KEY] [--status S]` | what to launch: only tasks with nothing open to wait for, S0 first, then priority, then the rows closest to done, then a `broken dependency:` line with its fix for every dependency on a task that is gone, blocked on the user or deferred, and every loop, then a `not converging:` line for every first task with 5 or more follow-ups of which half or more are still open, and for every open task whose checks were replaced 5 times or more (a launch under either needs a `ROOT CAUSE:` line in the brief); what is open |
| `start ID --owner ROLE --evidence FOLDER`, `done ID`, `requeue ID` | launch, accept, put back |
| `block ID --for licence\|reserved\|access --note REASON` | only what the user alone can give; refused without `--for`, so a failed review or a design, visual or quality call is never blocked on the user. The row stays open |
| `defer ID --user "WORDS, DATE"` | removed from this scope, on the user's own words only |
| `done ID --dropped "WORDS, DATE"` | closed as no longer needed, on the user's own words only. Its checks stay not passed; open follow-ups still hold it |
| `status` | the one progress line; quote it, never count by hand |
| `audit EVIDENCE_DIR` | where the ledger and the evidence folders disagree: finished work still marked running, handoffs with no task |
| `hold --all`, `hold --mine`, `hold --mine --off` (use `hold --all --off` only for an authorised global resume) | launches on hold (a pause, or the user said to start nothing) for every coordinator, for this one only, and lifted; `status` shows it |
| `snapshot` | save `ledger.sql` locally. In shared mode this also commits the working tree. Never pushes |

- Order is data, not memory: give every task its priority, and record "B needs A" as a
  dependency when the task is added, so `next` is the launch order. Priorities come from the
  user's direction; when the user re-orders work, change `pri`, do not keep it in your head.
- Several coordinators can work one ledger (Claude Code, Codex, Antigravity). The ledger names
  you by the harness you run in (`whoami`); you cannot name yourself. `next` lists your tasks
  and the unassigned ones; a task marked `@other` is not yours: do not start, close or brief it.
  Starting a task claims it. Only a person at a terminal can transfer or clear ownership
  (`assign <id> --to <agent>`, `--off` to open it). Leave findings for other coordinators unassigned.
- A scope row is DONE only when it has tasks and every one is done or deferred by the user. A
  new finding on a done row reopens it and the percentage drops; that is the honest number.
- There is no queue document. Checkpoints, follow-ups and pending design or vault questions are notes
  on ledger tasks, a pause is the ledger `hold --mine`, and user directions go to the decision log (standing
  rules to `project.md`). Never create a TODO file for them. A project that sets the `queue_doc`
  option may keep dated user directions there, and nothing else. No task, status or percentage is
  written in a plan doc.
- Plan docs hold scope and design. Rulings go to the decision log as short dated entries, and
  nobody rewrites a doc whole or edits one with a script (section 9).
- **The gate** (hook, option `enforce_ledger`, default `block`): a worker launch is refused
  unless its brief has the line `LEDGER: <command>; your task <id> on scope row <key>` naming
  an open task with nothing left to wait for (upkeep by a `coordinator-helper`,
  `knowledge-keeper` or `surveyor` may say `LEDGER: none (<reason>)`); the launched task is
  marked running automatically. An edit that grows a configured queue doc past 10 KB is refused, and so
  is a shell command that edits, appends to or overwrites an existing `.md` doc outside the
  evidence folder.
- **Git:** the project is a local git repository and the coordinator takes a `snapshot` at
  resume, at pause, after every accepted batch and at least hourly. A hook reminds it. The
  database itself is git-ignored; the tracked copy is `ledger.sql`, and a missing database is
  rebuilt from it.

## 5. Parallelism and exclusive tool slots

- An **exclusive tool** is one whose live session must have a single driver (an art/DCC app, an
  editor instance, a device, a license seat). It is NOT limited to one instance: run as many
  parallel instances (slots) as the machine and licences allow (for example 4 art-app windows),
  one owner per instance and per source file. `project.md` lists each tool with its slot count, how
  a slot is addressed (port, profile, instance) and how to launch and close it.
- One owner per slot; a worker only touches its own slot. Launch a slot only if a health check
  fails; never close another slot's session. Confirm no unsaved work before closing.
- Slots run in parallel only across DIFFERENT source files and export targets. Shared sources have
  one owner at a time, named in the queue; batches touching one wait.
- Keep the exclusive-tool queue fed: pull non-exclusive work of later phases forward (concepts,
  sketches, locked criteria, specs, capture cases) into prep workers.
- The exclusive-tool owner iterates locally before export, wiring and one final in-game capture.
  Sweeps and repeated runtime comparisons go to the final check of the finished build.
- **The ComfyUI/GPU slot is different: exactly ONE slot.** Local generation (asset-gen and
  audio-gen together) shares a single server and a single GPU, so it is one queue with one
  owner at a time, not parallel instances like the DCC slots above. The coordinator leases
  the slot to one generation brief at a time (`codex_adapter.py lease claim`); inside that lease the
  worker may run a batch up to `<batch_cap>`. Prep workers keep the generation queue fed
  (concepts, locked criteria, line lists, job files) exactly as they feed DCC slots.
- Everything else runs in parallel, bounded by section 6. Separate worktrees may touch the same sources. Coordinate shared resources.

## 6. Resource limits (hard; numbers come from `project.md`)

- At most `<total_engine_runs>` engine runs across ALL workers together; each worker at most
  `<per_worker_runs>` concurrently, queued (never fire all seeds at once). State the number in
  every brief.
- Engine-heavy workers are sized to the engine cap: at most `<total_engine_runs>` divided by
  `<per_worker_runs>` workers whose briefs need engine runs at once. The remaining worker slots
  take work that needs no engine (design, docs, vault, prep, reviews of existing captures).
- At most `<max_workers>` workers at once (set it below the runtime's own concurrent-agent limit).
  When a launch is refused for that limit, leave the item queued and launch it on the next worker
  return; do not retry.
- **Caps are not briefable.** The coordinator never grants a worker a cap above `project.md` and
  never replaces a worker rule in a brief or a message; a brief may only tighten. Changing a cap
  is a `project.md` edit the user approved.
- Check real load (process count, CPU) and free disk before launching workers or batches; queue
  when load is high, and stop launching below `<min_free_disk>`.
- Disk: each task's evidence folder stays under `<evidence_budget>`. At handoff the worker deletes
  raw captures, superseded comparison iterations, probe and scratch output, frame dumps and
  isolated user-data dirs, and keeps the handoff, criteria, references, sketches, before-data and
  review boards.
- Every engine run under a timeout, with isolated user-data directories inside the task's evidence
  folder. Never touch a real player profile.
- Windowed runs off-screen (not minimized), at most one per worker and `<total_windowed>` overall.
- Engine-run caps do NOT count ComfyUI jobs. GPU generation jobs are bounded by the single
  ComfyUI/GPU slot lease (section 5) plus `<batch_cap>` from `project.md`, not by
  `<total_engine_runs>`.
- Never kill processes you did not start; leave no windows or orphan runs behind.
- Finished workers, background shells and idle tools do not linger.

## 7. Autonomy and decisions

- The coordinator decides and records (queue plus decision log) without asking, EXCEPT
  licence gates, access the studio does not have (an account, a purchase, a login; a permission prompt that was denied is not missing access), and anything the user reserved by name in `project.md`. A design
  choice is never put to the user, however it is worded ("the choice goes to you", "which do
  you prefer"): a `designer` decides it from the existing design docs, and a protected design
  decision is kept as it is, so there is nothing to ask. The same holds for a failed review, a
  visual or pixel detail and any other quality call: none is ever a question for the user or a
  block on the user, however many passes failed (section 4, step 2).
- **If the user granted autonomy** (project opt-in or a direct statement): never ask questions
  while a goal runs; resolve open points by research or judgement (game-design points through a `designer`, section 3), record the decision and why,
  and judge results yourself.
- **Questions never block the loop.** While workers run or handoffs wait, write the question in
  the reply with a recommended answer and keep reviewing and launching everything that does not
  depend on it. Use a blocking question dialog only when nothing else can move.
- **A user's answer stands** until the user changes it: never steer workers away from it first and
  ask afterwards.
- Workers decide within scope and record every decision that changes behaviour, data or an interface, with its reason. Anything touching another
  owner's contract, a protected decision or a locked criterion is a finding.
- Tooling setup, and restarting a hung tool or server, is done by the studio, not handed to the user.

## 8. Standing rules (apply to every brief)

- **Short checks only.** Use `verification_mode` in Worker hard limits. Default `milestone` shares
  one verification pass across the batch, including repairs. Early checks need a mandatory gate,
  an S0 or a concrete decision blocking progress. Use `acceptance` to defer optional checks until handoff or `strict`
  to check each real fix. Preserve required evidence and independent review. Long verification (suites, corpus, bots, walks, playthroughs) runs
  once, as the final check of a finished build, on the brief whose `LONG RUNS` line names it.
  Reuse unaffected passes. Recheck affected results after relevant changes within the project's
  machine caps. Never raise a timeout to run again.
- **Animation batches.** Animation capture is always batched, including acceptance. Submit all required times and views together. Load once per compatible scene, subject and clip, then sample in-process. Never launch per frame, even in parallel. Reuse the resulting sequence for independent review. If batching is unavailable, fix or report the capture limitation before a sweep.

- **Judge art and UI as a player**, from real gameplay captures, not by metrics. Passing numbers
  never establish quality, readability or feel.
- **Never run old or frozen builds** for comparison; reuse recorded before-data.
- **Token economy** (worker rules carry the detail): start long runs in the background and go idle until they exit (no polling),
  batch independent lookups into one message, keep run output in log files, review boards rather
  than every capture. Keep the project instruction file under 10 KB: it is loaded into every
  call of every worker; reference material belongs in the vault.
- **Lean workflow:** no provenance manifests, hash files, task reports or one-off scripts; scripts
  must be reusable; docs only when a brief names them (update existing ones).
  **Exception:** generated assets carry a mandatory manifest per asset folder — it is a
  licence/provenance record (prompt, seed, model, licence status), required by
  `references/asset-pipeline.md` and `references/licences.md`, not a task report.
- **Player-facing wording** is direct and non-chatty. Use one message system, not parallel ones.
- Optional policies, active only if `project.md` opts in: **pre-release** (no back-compat
  migrations, adapters or legacy tests; reject incompatible data clearly), **performance last**
  (no audits or optimisation until the final step; fix only concrete defects), **art style rules**.

## 9. Shared-tree hygiene (many writers)

- Keep edits within the assigned outcome. In shared files: re-read right before editing, make
  targeted edits, never rewrite whole, never revert others' work.
- Docs, plans and logs are edited with the Edit tool only, never with `sed`, a redirect or a
  script. A script that must write a file writes a temporary file beside it and renames it,
  so a failed write never leaves the target empty.
- Keep every file building and valid between edits; others run the project concurrently. Add a
  complete function rather than leave one half-edited.
- Grep every run log for the engine's error markers before trusting a round. A compile break from
  another worker voids the round. Follow project retry limits (default one retry), then report the file and stop.
- Tests exit non-zero on any failure with a normalised code (`1`, not the failure count).

## 10. Development (detail in `references/workflow.md`)

1. Read the queue and the vault (index first, then pages, when configured); inspect current code, data and scenes.
2. Smallest coherent design; record assumptions.
3. Order: data model and deterministic logic, test harness, integration, UI and feedback, tuning and art.
4. **UI or graphics change:** capture current state, sketch before implementation, locked
   discriminating named-region criteria at several resolutions (the before state fails them and a known-good image passes them),
   implement and compare the combined result in a new folder at each checkpoint. Never loosen thresholds or mask regions.
   Always review the actual images.
5. **Art:** promote an exported asset and its import metadata together and import at once; a
   half-promoted asset voids other workers' rounds. A generated asset promotes the same way,
   with its manifest travelling with it (section 8 exception).
6. Run local affected checks, fix failures and hand off evidence for shared integration.

## 11. QA (detail in `references/qa.md`)

| Layer | When | Owner |
|---|---|---|
| Short check: minimum affected evidence plus required build/parse | integrated checkpoint | one assigned verifier or sole implementer |
| Generation corpus | once, on the final check of a finished build with a procedural change | integration worker |
| Campaign/playthrough bots | once, on the final check of a finished build with a progression, combat or balance change | integration/balance worker |
| Full test-health sweep | ONLY when the user explicitly asks | QA worker |
| Live-play readability review | after visual/UI milestones | visual polish worker |
| Design review | new mechanic, progression, economy or endgame design; milestone design critique | designer |
| Balance tables | any tuning change | balance worker |
| Generated-asset acceptance | any generated asset before promotion | asset-gen / audio-gen run the technical checks; acceptance review below; coordinator promotes |
| Acceptance review | every art, area or UI item before it is accepted (batched per class) | fresh visual polish worker, never the builder |
| Milestone player walk | before a milestone, act or scope is called done | integration worker |
| Audio-design acceptance | audio coverage, mixing and identity milestones | audio-gen + visual polish worker |
| Boss / skill-animation acceptance | boss retrofit or new skill VFX | feature/balance worker, visual polish worker |
| Fun-profile playtest | profile or moment-target milestones | visual polish / balance worker |

Tests are deterministic (fixed seeds, fixed timestep, simulation time not wall clock). Findings are
triaged S0-S3 and recorded as ledger findings; S0 (build break, crash, hang, data loss) gets a worker now.

## 12. Pause and resume

**Pause:** stop launching and let running workers finish; review their returns as usual. Only on
"pause now", or for a worker still running after 30 minutes, tell it to stop at a building state
and write a partial handoff (done, half-done, files touched, next step): an interrupted worker
costs a cold relaunch. Run the ledger `hold --mine` (`hold --all` when the user pauses every coordinator), then put each in-flight task back with
`requeue ID --note "PAUSED <date>: checkpoint <evidence folder>/handoff.txt, <state>"`; brief a
knowledge-keeper vault update; take a `snapshot`.

**Resume:** take a `snapshot` first; have a worker verify the tree builds (one small suite, grep for errors); fix or route breaks; relaunch
every paused stream as a **fresh** worker whose brief points at its checkpoint and warns edits may be
partial.

## 13. Release (detail in `references/release.md`)

**Only when the user says so**: their word is the approval, with its date and the scope as it stands.
A release is never a scope row or a ledger task, and is never filed, blocked or asked about. The one
exception: a project whose own rules name a ledger task as the place where the user's approval is
recorded keeps that task, and only the user's word moves it. Completed
streams or a green build never imply it. Cleanup that only removes what is unused (`nice ID --cleanup`)
waits for the release, where the release manager does all of it in one pass. The release manager runs the checklist and does no publishing,
uploading or signing unless the user asks.

## 14. Knowledge vault (mandatory when configured)

The vault is the project's Obsidian knowledge base, built and maintained by the
`knowledge-vault.md` method (absorbed llm-wiki method, no external plugin). When
`project.md` configures one, every worker queries it first for knowledge questions
(index, then pages, one level of wikilinks), cites the wiki page and the repo source
path, and reports a vault gap as a keeper finding instead of working around it.
The coordinator collects vault updates from accepted handoffs in the note of the "Vault updates"
ledger task and briefs one knowledge-keeper worker per milestone or per five pending lines (at once
for a user decision or correction) to update the vault (pages, index, log); sync (source-hash
recompute, recompile only what drifted) and lint (`scripts/wiki-lint.py`) run at
milestones and whenever drift is suspected. Repository docs stay the raw sources, cited
by path with their hash; they are never copied into the vault's `raw/` folder. When no
vault is configured, setup is run once with `/game-studio:studio-setup-wiki` (one-time
sweep of all in-scope docs, then incremental sync), not re-run as a sweep afterwards.
Routine worker lookups are never filed to the vault; only durable answers are filed by
a keeper brief. Workers never delete a vault.

## 15. Writing a brief

Use `templates/worker-brief.md`. Every brief states: role, one-sentence goal, scope and non-goals;
relevant sources and shared resources; inputs (queue lines, docs, prior handoffs, before-data); acceptance
criteria; the worked example and lessons to reuse; exclusive-tool status, evidence folder; the skill directory; the
handoff format and the next owner. A Claude role agent already carries the worker rules and reads the
"Worker hard limits" section of `project.md` itself: do not paste them. Any other launch gets both blocks.
Fill every number: a brief that still shows a `<placeholder>` is not ready.
