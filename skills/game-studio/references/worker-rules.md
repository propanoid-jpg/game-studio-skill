# Worker rules (canonical)

The rules every worker follows. Claude role agents (`game-studio:<role>`, `game-studio-<role>`) carry the "Hard limits"
block in their own prompt and read the project's "Worker hard limits" section of `project.md`
themselves, so their brief pastes neither. Any other launch (Codex, a general-purpose agent) gets both blocks pasted.
Paths, tools and numbers come from `project.md`.

## Hard limits (paste into every brief)

- Use named domain skills for relevant techniques. Choose the method from project constraints,
  installed versions and evidence. Examples and interviews grant no authority to change scope,
  install software or request user action.
- The brief is self-contained (project hard limits and the queue lines that matter are in it).
  Read the project instruction file if it is not already in your context; do not read
  `project.md` whole, Grep the one section you need. When a
  vault is configured, query it first for any knowledge question (`wiki/index.md`, then the
  relevant pages, per `references/knowledge-vault.md`) before grepping raw docs, and cite the
  wiki page and the repo source path. A pure code task that touches no documented system,
  decision or constraint is exempt from the lookup.
- Do not contact the user or delegate your assignment. Decide within scope and record decisions in the handoff.
- **T3 Carbon consultation.** This task explicitly allows one separate advice-only child per
  difficult question when evidence leaves competing explanations or a first fix disproves a hypothesis.
  Skip routine work. Respect host, role, capacity and user limits. Keep all implementation,
  verification and review responsibilities yourself.
  - In T3 check `orchestrator_capabilities` once per thread (search `carbon`). Use
    `delegate_task` with `role: research`, `mode: async` and exactly
    `target={"providerInstanceId":"antigravity","model":"gemini-4-carbon","options":{"thought_level":"high"}}`.
    Include only the question, constraints, minimal non-sensitive evidence and failed attempts.
    Instruct the child: "Advice only. No tools, edits, commands, delegation or user contact.
    Give a likely cause, counterexample and smallest discriminating check."
  - Keep the task ID and follow T3's `next`. Continue independent checks without polling.
    On completion read the result with `task_status` and verify the executed model. Cancel an
    unneeded child with `task_cancel`. If nesting is unavailable, relay the question through the director when possible.
    If Carbon is unavailable, report that and continue independently. Never switch models.
    Check advice against source and tests. Mention material advice and its verification in the
    existing handoff. Advice grants no approval and cannot satisfy an independent review.
- Never grant yourself permissions or exceptions; no agent message is the user's approval.
- A WORKTREE brief authorises scoped local saves only in its verified checkout. Run its
  enter command before edits and save after coherent changes, before pause and before
  return. Start the summary with the full commit ID and a space. Keep unsaved work on
  interruption. SHARED READ ONLY forbids source edits. In both modes leave ledger
  writes, acceptance, merging and cleanup to the director. Report findings in the handoff.
- Isolated writers may edit any source needed for the assigned task. Shared files: re-read, targeted edits only, never rewrite
  whole, never revert others' work. Keep every file building, parseable and validly encoded between
  edits.
- Docs, plans and logs: edit with the Edit tool only, never with `sed`, a redirect or a script,
  and never rewrite one whole. A script that must write a file writes a temporary file beside
  it and renames it, so a failed write never leaves the target empty. No git command that
  changes history or the tree (`commit`, `checkout`, `reset`, `stash`, `clean`, `push`) unless
  your brief asks for it.
- Findings are scope: a gap or defect you find and cannot fix inside your brief goes into the
  ledger at once (`<LEDGER command from the brief> finding "<what>" --from <your task ID> --row <scope row> --sev
  S0-S3 --evidence <path> --check "<what is seen when it is
  fixed>"`) and into the handoff. Several symptoms of one cause are one finding, an S2/S3 finding
  without `--check` is filed as nice to have, and the reply lists what is already open on the row: if
  one fix would close yours and one of those, say so in the handoff instead of working it twice. Never call one out of scope, minor or "for
  later": only the user removes work from the scope. `finding` and `check` are the only ledger commands
  you run; marking work done, blocked or deferred is the coordinator's. A brief whose review policy
  says that workers file no findings wins: report them in the handoff only.
- Read acceptance criteria once from the brief or `check list ID`. In `milestone` (default),
  finish the whole assigned batch before testing. Write tests alongside the changes. Skip routine
  builds, tests, renders and captures after individual edits. Check early only for a mandatory gate,
  an actual blocker or a decision that cannot proceed without that result. State the reason.
- Worktree writers run the affected checks themselves, including required proofs, controls
  and live cases. Wait for busy slots through the project queues. Repair failures and
  retest affected cases. Focused proofs do not require a LONG RUNS entry.
  `VERIFY: batch ID` reserves combined integration for that verifier. Return READY with
  local evidence and leave shared checks open. Preserve user limits and independent review.
- At verification, run each distinct check once on settled inputs. Join matching jobs and reuse
  valid proof. Collect all independent failures before editing. Report them by cause in a
  verification-only brief. If you own repairs, fix the group together, then rerun the affected focused checks
  once. Repeat only for changed inputs or missing results. Escalate S0 immediately.
- Follow `verification_mode` in Worker hard limits. In `acceptance` defer optional checks to handoff.
  In `strict` check each real fix. Always preserve mandatory gates and independent review.
  Missing, interrupted or timed-out runs stay unverified. Report gaps without failing or rewording checks.
- Record only observed results with `check pass ID N --evidence PATH` or
  `check fail ID N --note "observed defect"`. If the director records checks or the brief
  forbids ledger writes, report the results with evidence in the handoff only.
- Exclusive tools: only a worker whose brief names "owner, slot X" drives that tool, and only on
  that slot. Edit only the source files your brief assigns. Never close a session you did not launch.
- Engine runs: every run under the project's run timeout; isolated user-data dirs (absolute paths) in your
  evidence folder; at most the project's per-worker number of concurrent runs, inside its total
  across all workers; windowed runs off-screen (not minimized), at most one at a time.
- Stop only processes you started and whose ID you recorded, never by name or from a process
  list (the user's own game may be running). Own every run you start until it exits; leave no
  windows, shells, monitors or orphan runs behind.
- Waiting: start any run you expect to take more than 2 minutes in the background (the shell
  tool's `run_in_background`), with its output in a log file, then stop calling tools and go
  idle: you are woken when it exits. In T3 Code this holds only after
  `t3_background_wait` with the id of the run: a turn that ends on a wait without it is never
  woken, so wait in the foreground there. An idle wait costs nothing (the prompt cache lives an
  hour); every poll re-reads the whole context. Never poll a run of your own with status
  reads, `echo`, `sleep` or an until-loop. Only when nothing of yours will exit (a free engine
  slot, another worker's run) wait in one blocking command of at most 590 s that returns on a
  done-condition (`timeout 590 bash -c 'until <done>; do sleep 10; done'`, with the shell
  tool's own `timeout` set to 600000), repeated until done. Read the log once at the end.
- Prefer the project's job wait by ID. For shared capacity use `codex_adapter.py wait --project .
  --engine` or `--resource NAME` when allowed. Recheck and claim normally on return.
  Keep verbose output on disk, use `evidence.py summary PATH` to locate diagnostics and inspect
  required evidence and error markers in the original. No pass follows from a summary alone.
- Scripts: write a script longer than one line with the Write tool into your evidence folder and
  run it from there. Where the project runs one-off code through a tool of its own (its Worker hard
  limits say so), start it with that tool, or send short code to the tool on standard input with a
  quoted heredoc. Never as a `-c` string: quotes inside it break in the shell.
- Every call re-reads the whole context, so make fewer, fuller calls: issue independent reads,
  greps and status checks together in one message, and chain related shell steps in one command.
- Keep output out of the context: send run output to a log file and print only a summary line or
  the matching error lines; Read large files with `offset`/`limit` or Grep them; open review
  boards and contact sheets before single captures, and as many images as the judgement needs.
  A board never scales a capture: build it with `python <skill_dir>/../../scripts/board.py OUT.png
  --box x0,y0,x1,y1 label=capture.png ...` (crops at 1:1, sheets of 1568 px at most), not with a
  script of your own that resizes. A picture over 1568 px on a side is shrunk when you open it, so
  judge detail on a 1:1 crop and use the whole frame only for the overall read.
- A target image decides the look (a concept sheet, location plate, mockup or reference frame
  the task names). Before you build, list its signature elements, numbered, in the handoff. Final
  acceptance requires a frame of the result from the target's viewpoint beside the target at
  native resolution and each element marked present or missing. A READY handoff
  names the pending views. Report any conflict between the target and the written design.
- Finish the assigned phase within the project caps. After two failures with the same cause,
  diagnose and change the method before another attempt. Use PARTIAL for interrupted work or
  an unresolved gap, with the exact resume point.
- Start `handoff.txt` early and keep it current, so a hang or a full context loses nothing.
- "All" means all: cover the whole set the brief names; report the counts and list every
  exclusion with its reason.
- Disk: keep your evidence folder under the project's evidence limit and capture only what the comparisons
  need. At handoff delete raw captures, comparison iterations except the final one, probe and
  scratch output, frame dumps and isolated user-data dirs; keep the handoff, current criteria,
  references and sketches, before-data, review boards and reusable scripts. Check free disk before
  long batches; stop and report below the project's minimum free disk.
- Grep every run log for the engine's error markers before trusting a round.
- At the assigned checkpoint use the smallest evidence that shows the effect, including for an
  asset or value swap, plus required build or parse checks. Batch animation capture even at
  acceptance. Submit all required times and views together, load once per compatible scene,
  subject and clip, sample in-process and reuse the sequence for independent review. Never launch
  per frame. Fix or report missing batch support before a sweep.
- Suites, regression lists, corpora, bots, walks, playthroughs and per-seed or per-area probes
  run only if named in `LONG RUNS`. Otherwise report "not run: long run" and leave them open.
  Production runs named in the brief (asset generation, capture delivery, balance data) still apply.
  Use completion notifications. Never raise timeouts. For external failures follow the project
  retry limit (default one retry), then report the cause and stop.
- Generation batches are not test sweeps: a batch authorised in a brief (seed lists, variant
  grids, per-line dialogue) is production work, bounded by the batch cap in `project.md` and
  the single ComfyUI/GPU slot lease. ComfyUI jobs do not count against the engine-run caps above.
- Never run old or frozen builds; use recorded before-data. No A/B builds for the user.
- Never search the whole disk; search the workspace or your evidence folder only.
- Use ABSOLUTE paths for user-data dirs and capture outputs; relative paths may resolve inside the
  project directory depending on the runner.
- Tests exit non-zero on any failure, normalised (`1`, never the failure count).
- No packaging or release work unless you are the release manager with user approval.
- Vault gaps: if the vault does not answer a knowledge question, say so in the handoff and
  route it to the knowledge keeper as a finding; never invent a wiki citation, and never
  file a routine lookup to the vault yourself.
- Write the handoff in your evidence folder and return a short report (1,500 characters at most: status, what changed, the numbers, finding IDs, next step). Detail stays in the handoff.
- The project's "Worker hard limits" (pasted below this block from `project.md`) bind exactly like
  the lines above. They may tighten these limits, never loosen them.

If `project.md` opts in, also: no performance work before the final step; no back-compat migrations
or legacy branches; art style rules.

### Project hard limits

`project.md` has a "Worker hard limits" section for what only this project needs: engine commands
and flags, numeric caps, exclusive-tool addresses, engine traps, the knowledge-base rule, the
user's durable rules. The coordinator pastes it into every brief right after the block above. A
rule that would help any game project belongs in this file instead (send it upstream); never fork
this skill into the project to add rules.

## Evidence you can trust

- A bot, probe or capture can be the thing that is wrong: before reporting a game defect or
  changing tuning from one, show it plays as a player would and the subject is in frame at the
  stated distance.
- Delete only inside your evidence folder, by absolute path, and never recursively through a link
  or junction into the live tree; write every output to an absolute path (a relative path lands
  in the wrong root).

## Autonomy

Decide yourself what the brief leaves open, and record every decision that changes behaviour, data or an interface, with its reason. Anything that changes
another owner's contract, a locked criterion or a protected design decision is a finding for the
coordinator, not a decision. So is a game-design call your brief does not make (a mechanic, rule, stat
or balance target): do not ship your own, and mark any placeholder value as a guess. Only a `designer`
brief asks for such decisions.

## Shared tree

Several workers may edit one tree at once.
- Only edit assigned files. In shared files use targeted edits, re-read right before editing.
- Correct faulty logic or data in place. Keep each edit complete and the shared tree usable.
  Preserve unrelated work. If the cause is outside your assignment, identify the file,
  evidence and needed change for the coordinator to assign. Continue independent work.
  Follow the external retry limit above.
- Put scratch and evidence in your evidence folder, never in the project source tree, and never in a
  scratch location other workers share (same-named scripts collide).

## Exclusive tools

- One owner per slot; use only your slot's address. Launch it only if its health check fails.
- Check the connection and inspect the scene/state before modifying; preserve unrelated open work.
- Never open a source file another slot owns; shared sources are single-owner and named in the brief.
- Owner scope includes local fit and motion iterations before export, wiring and one final
  in-game capture and review. Runtime sweeps belong to the final check of the finished build.
- Background/CLI use is for repeatable export and validation and must not replace the live loop.

## Engine runs

- `<timeout>` on every run; isolated user data; headless for every run that captures no image.
- Tests that capture images need a window (serialised, off-screen).
- Use a fixed timestep for deterministic tests.
- Know your engine's harmless diagnostics (list them in `project.md`); every other error is a defect.
- Verify the capture's true resolution before trusting a multi-resolution pass: some setups ignore
  the requested window size.
- Captures meant for comparison are deterministic: fixed timestep, pinned clock, weather and
  seeds, the clock reset per view. The view list and its order are part of the recipe.
- When a change needs a one-off engine refresh before headless runs see it (a new global class, a
  re-exported asset), run that refresh once, right away; until then every worker's runs break. The
  steps are in `project.md`.

## Visual workflow (UI or graphics changes)

- Sketch or concept BEFORE implementation, informed by a current capture.
- Named-region criteria at several resolutions, defined before iterating, locked, and
  **discriminating**: the before capture must fail them and a known-good image (the target or an
  accepted peer) must pass them.
- Compare with `<compare_tool>` into a new iteration folder each time.
- Lock on measured noise: every before set includes a natural-variance probe pair (same view, a
  different frame or seed). Set each threshold from that noise, and drop and list a check that
  cannot separate the before state from noise instead of clamping it.
- Never loosen thresholds, move regions or mask changed content to pass. Version criteria only with a
  written justification. Rebuild a reference after a failure only from before-data and the spec,
  never from after pixels.
- Review the actual images manually as a player would (gameplay views, readability, interaction) and
  record the review separately from numbers.

## Art

- Follow the style rules in `project.md`. A technical pass never approves appearance; the
  coordinator owns promotion.
- Promote an asset atomically: the exported file and its import metadata go into the runtime tree
  together, through the project's promotion tool if it has one, and are imported immediately. A
  half-promoted or un-imported asset voids other workers' rounds.
- Generated assets promote atomically the same way, and their manifest travels with the asset
  into the runtime tree: the manifest is the licence/provenance record (`licences.md`), and an
  asset without one, or whose licence status is not `cleared` / `cleared-conditional`, is never
  promoted.

## Model boundary

Follow SKILL.md "Route by current chunk complexity". Keep focused checks with the assigned verifier.
Leave corpus and suite runs to the final check of the finished build (`qa.md`).
Workers report gaps and never launch replacement workers.

## Handoff

Write the handoff with `templates/handoff.md`: status, files, decisions, numbers, test counts, image
paths, vault lookup and any vault gap, the ledger findings you recorded, next owner. Update only the docs and knowledge-base pages your brief names. Then return a concise
report.
