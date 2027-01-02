# game-studio plugin for Claude Code, Codex and Antigravity

A Claude Code plugin that turns one main session (the **coordinator**) and many fresh **workers**
into a small game studio. It is engine- and art-pipeline-agnostic. It bundles:

- a **coordinator agent** that runs as the main session: it plans, briefs, launches workers,
  reviews, decides and records, and delegates every task that changes files, produces content,
  researches or looks things up, however small;
- the `game-studio` **skill**: roles, model choice by task difficulty, worker briefs, handoffs, the
  coordinator review loop, parallelism caps and exclusive-tool slots (for example several art-app
  instances, one owner per instance and file), shared-tree hygiene, development, QA (layers, triage
  S0-S3), visual and release workflows, pause/resume;
- **local generation pipelines**: one ComfyUI/GPU slot for images, seamless textures and PBR sets,
  image-to-3D models, and music, SFX, ambience and voice — driven interactively over MCP or in
  batches by a reusable REST script, with a licence gate before any download or generation and a
  licence/provenance manifest travelling with every generated asset;
- **design guides** as skill references: audio design (audit, coverage matrix, nine-slot skill
  anatomy), skill animation and VFX identity (fingerprints and the distance rule), boss encounters
  (movement portfolio, attack coverage, adds law) and the fun profile (moment targets, playtests);
- **role agents**, so workers launch as named studio roles instead of a general-purpose agent;
- **coordinator commands** for briefs, reviews, pause, resume, asset setup and vault setup;
- **knowledge vault**: an Obsidian vault built by a one-time sweep of all project docs, then maintained by incremental sync, with a query-first rule for every worker and a deterministic lint script for dead links, orphans, index drift and source-hash drift (adapted llm-wiki method, no external plugin);
- **hooks** (delegation check, engine-run cap warning, review reminder, session-start pointer);
- **options** for the decision log, evidence folder, engine-process cap and delegation
  enforcement.

## Install

In Claude Code:

```text
/plugin marketplace add propanoid-jpg/game-studio-skill
/plugin install game-studio@game-studio
```

From a shell:

```bash
claude plugin marketplace add propanoid-jpg/game-studio-skill
claude plugin install game-studio@game-studio                   # user scope (all projects)
claude plugin install game-studio@game-studio --scope project   # shared with the repo's collaborators
```

### Update

Refresh the marketplace, then update the plugin, then restart Claude Code (or run
`/reload-plugins`):

```bash
claude plugin marketplace update game-studio
claude plugin update game-studio@game-studio                    # auto-detects the install scope
claude plugin update game-studio@game-studio --scope project     # if it is installed for the project
```

In Claude Code: `/plugin marketplace update game-studio`, then update `game-studio` from the
`/plugin` menu.

**Skill only (no plugin):** copy `skills/game-studio/` into `<project>/.claude/skills/game-studio/`
or `~/.claude/skills/game-studio/`. You get the process, without agents, commands, hooks or options.

### Hybrid mode

Run `python scripts/codex_adapter.py install --project PATH --mode hybrid`.
The project remembers the mode across Codex and Antigravity reinstalls.
Use `--mode direct` or `--mode studio` to switch back. For Claude Code follow the
project import and hook settings below.

Individual requests run directly. For example, `/goal Finish the inventory ledger row`
asks the current session to direct related work and review integration before closure.
In Codex use `ledger.py refill --row INVENTORY` or `refill --goal ID` for the current
acceptance task. Delegate independent work in parallel and replenish safe slots after
each return. `next --batch` still previews one related group. Explicit Studio requests
use full coordination.
See [the director workflow](skills/game-studio/references/hybrid.md).

For major-only review, put `` - `hybrid_review` `major` `` under **Worker hard limits** in
the project's `project.md`. Reviewers report ranked observations. The director handles
S0/S1 on the original task and leaves minor issues and polish in the report.
In this mode `add --from ID` requires a review waiting on that ID via `--after`.
Use `check fail` to reopen a broken criterion. For a separate requested outcome
without dependencies on an active row, supply `--independent "reason"` to `add`.
Omit the setting or use `all` for the existing workflow.

### Batch verification

Worktree writers [verify their own changes](skills/game-studio/references/worktrees.md#assign-verification)
and wait for shared resources through the project's queues. No per-run grants are needed.
The director coordinates integration, release scope and independent review.

The default `` - `verification_mode` `milestone` `` under **Worker hard limits** applies
across Studio, Hybrid and Direct. Implement the whole outcome, check it once, collect
failures, repair them together and recheck only affected cases. Solo work uses its
original task. Keep mandatory gates, immediate S0 response and independent review.
Use `acceptance` to defer optional checks to handoff or `strict` to check every real fix.

For multiple owners, plan one integration task with `--after` the contributing IDs.
For example, if task 44 waits for 42 and 43, give both builders `VERIFY: batch 44`.
As the workers return READY, run `ledger.py stage 42 --for 44` and `ledger.py stage 43 --for 44`
(or `ledger.py stage 42 43 --for 44` together). This frees worker slots while retaining the
open checks. Only task 44 can use the staged results before acceptance. `ledger.py focus 44`
groups matching criteria for one pass. Confirm inputs and coverage before sharing proof.
Requeue 44 and only the builders needing fixes, then stage their repairs for 44.
Accept verified members first, then 44. See [the worked example](skills/game-studio/references/qa.md#batch-verification).

Inspect related tasks in one call with `ledger.py focus 42 43 44`. It shows live checks,
dependencies, blocking follow-ups, ownership, holds, available slots and leases. Without IDs
it suggests active work first, then eligible tasks. Use `show ID` for full text.

- For repeat reviews, use `ledger.py focus 42 --changed tower.glb --affected 2`. Repeat
  either flag as needed. A change with no check mapping flags every check. The command
  leaves checks untouched. Inspect prior proof against current inputs and preserve
  independent review. Record a Claude verdict using `check pass 42 2 --evidence PATH
  --reviewer AGENT_ID` or `check fail 42 2 --note DEFECT --evidence PATH --reviewer AGENT_ID`.
- `evidence.py new task_42 --stream reviews --child capture` reserves a private directory
  under the project's evidence root and prints a still unused output path. Omit
  `--child capture` to return the directory itself. Keep full output on disk and use
  `evidence.py summary PATH` to locate diagnostics. Verify the original evidence.
- Use job completion notifications or join the existing job. For shared resources,
  `codex_adapter.py wait --project . --resource blender:slot_a --task 42 --timeout 240`
  checks all slot aliases. Use `--engine` instead of `--resource NAME` for engine
  capacity. The command exits unsuccessfully on hold or timeout and never claims a slot.

For Claude Code with the full plugin disabled, import `@AGENTS.md` in `CLAUDE.md` and run
`python scripts/codex_adapter.py install --runtime claude --project PATH` after configuring Hybrid.
This installs project-local `game-studio-<role>` workers and merges the light Hybrid hooks into project settings.
Start a fresh Claude session and check the project roles in `/agents`. Rerun after updates.
Model selection and delegation depend on the host runtime and permissions.

The weekly report separates direct and delegated starts from unspecified starts and counts
accepted items per coordinator. External review attempts report outcomes, elapsed seconds and
starts without a recorded end. A missing end can mean an interrupted or still running process.
Only a terminal user can transfer or clear ownership. Set `GAME_STUDIO_HARNESS=none` in a
standalone terminal if harness detection is unavailable.

### Direct mode

To work directly while tracking changes in the shared ledger, put
`<!-- game-studio:direct -->` on its own line outside the generated block in
`AGENTS.md`, then rerun the adapters you use. Request Studio mode explicitly
for coordinated work. Remove the marker and reinstall to restore coordinator defaults.
The marker controls project instructions and context reloads. It does not disable agent tools.
For Claude Code, import `@AGENTS.md` in `CLAUDE.md`, remove the project coordinator
selection and disable the project plugin to avoid automatic coordinator hooks.

### Codex installation

From a persistent clone of this repository (Python 3.11+):

```text
python scripts/codex_adapter.py install --project /absolute/path/to/game
```

This installs 15 native Codex worker roles, discoverable skill pointers and coordinator instructions
into the target project. Fill the generated studio project file, restart Codex, and verify role
discovery. Re-run installation after updating or moving the clone. Existing project instructions
are preserved; global Codex settings and permissions are not changed.

With sufficient project caps, add `--codex-workers 12` to allow up to 12 Codex
workers in a trusted project. This sets the project-local `[agents]` limit. It leaves
Astra and the director's reasoning setting unchanged. Actual concurrency also depends
on the host, resource leases and independent work within the selected goal.

See [the Codex adapter reference](skills/game-studio/references/codex.md) for launch requests,
model routing, resource preflight, exclusive-tool leases and runtime limits. Sessions without
named-agent spawning use self-contained role briefs. Claude hooks and tool allowlists do not
automatically apply in Codex; the adapter documents which checks are explicit and advisory.

### Antigravity installation

From a persistent clone of this repository (Python 3.11+):

```text
python scripts/codex_adapter.py install --runtime antigravity --project /absolute/path/to/game
```

This writes an always-on rule (`.agents/rules/game-studio.md`), 15 custom subagents
(`.agents/agents/game-studio-<role>.md`) and skill pointers (`.agents/skills/`) into the project.
Then run `agy` from the project: the session acts as the coordinator and continues from the
ledger that Claude Code or Codex sessions left. `AGENTS.md` is not changed, and a
Codex install can share the project. No studio hook runs in Antigravity and the model is fixed
per role (run the session on Gemini Neon or Carbon); see [the Antigravity adapter reference](skills/game-studio/references/antigravity.md).

### T3 Code

Use the same project and provider installs above. Add the original game checkout to the
local T3 server once with `t3 project add PATH` if it is missing. Keep directors and the live
ledger in that checkout. The default worker mode is shared. To give each writer its own Git
branch and index, follow [Git worktrees](skills/game-studio/references/worktrees.md).
After updates start a fresh provider session. Invoke `$studio-t3` or the Claude plugin
command `/game-studio:studio-t3`. Standalone Claude Hybrid gets its own project pointer.

From this clone, check the installation and active assignments without sending a prompt:

```text
python scripts/t3_adapter.py doctor --project PATH
python scripts/t3_adapter.py status --project PATH
python scripts/t3_adapter.py refill --project PATH --goal 42 --peek
```

For native T3 children the director uses `prepare`, sends the returned arguments to
`delegate_task`, saves the task ID with `bind` and validates the completion with `finish`.
Native Codex and T3 assignments share one budget. A confirmed return frees its worker
slot while the director reviews the result. Standalone threads require an explicit request.
The host provides the delegation tools. The CLI alone cannot invoke them. To route a role
automatically add a line like "- `t3_provider_feature-dev` `claude`" to project.md.
An explicit `--provider` overrides this rule. Unconfigured roles use the director's provider.

The [T3 skill](skills/studio-t3/SKILL.md) covers explicit launch, structured handoffs
and pause recovery. Requires Python 3.11+ and the [local thread CLI](https://t3.codes/docs/outside-agents)
with JSON and output schema support (tested against v0.1.17). The three built-in provider IDs
map to the existing ledger identities. Keep one director per provider. Use native roles
when their permission boundaries matter. A new T3 thread gets a role brief and the
project's T3 permissions. No remote access, background scheduling or MCP setup is required.

## What's inside

```text
.claude-plugin/plugin.json        manifest and options (userConfig)
.claude-plugin/marketplace.json   this repo is also its own marketplace
skills/game-studio/               the operating manual (SKILL.md, references/, templates/, project.example.md)
skills/studio-brief/              /game-studio:studio-brief <role> <task>
skills/studio-review/             /game-studio:studio-review <handoff>
skills/studio-pause/              /game-studio:studio-pause [reason]
skills/studio-resume/             /game-studio:studio-resume [stream ...]
skills/studio-t3/                 /game-studio:studio-t3 [doctor | status | launch | collect | pause | resume]
skills/studio-setup-assets/       /game-studio:studio-setup-assets — gated, resumable local pipeline setup
skills/studio-setup-wiki/         /game-studio:studio-setup-wiki — gated, resumable one-time vault sweep, then incremental sync
agents/                           the coordinator and one agent per studio role
settings.json                     runs the main session as game-studio:coordinator
hooks/hooks.json, scripts/        hooks
vendor/                           122 bundled third-party domain skills, one folder per source
vendor/sources.json               the pinned source commits; scripts/vendor_skills.py rebuilds vendor/ from it
THIRD_PARTY_NOTICES.md            sources, commits, licences and the changes made
```

### Bundled domain skills

The plugin ships the domain skills its workers need, so nothing else has to be installed:

| Source | Skills | Covers | Licence |
| --- | --- | --- | --- |
| [GodotPrompter](https://github.com/jame581/GodotPrompter) 1.18.0 | 58 | Godot 4.x systems in GDScript and C#: movement, UI, shaders, VFX, AI, save/load, testing, export | MIT |
| [blender-skills](https://github.com/EL4CTEO/blender-skills) 1.4.2 | 28 | Blender modeling, materials, rigging, animation, QA, optimization and engine export | MIT |
| [awesome-gamedev-agent-skills](https://github.com/gamedev-skills/awesome-gamedev-agent-skills) | 35 | engine-neutral design and technique (game feel, level design, AI, RPG, roguelike), plus a second Godot set | Apache-2.0 |
| [blender-production](https://github.com/Randroids-Dojo/skills) | 1 | building and visually verifying production game assets in Blender | MIT |

They are named `game-studio:<name>` (for example `game-studio:godot-ui`). The coordinator picks one
or two per brief from `skills/game-studio/references/skill-catalogue.md`, which indexes them by
chunk type, and the worker loads only those. Only skills are bundled: the sources' own agents and
hooks are not, so they cannot compete with the studio's roles. If you had GodotPrompter,
blender-agent-skills or these awesome-gamedev skills installed separately, uninstall them to avoid
two copies of each skill in the listing.

With this many skills, Claude Code trims descriptions in the session's skill listing (names stay
listed), which is why the catalogue, not the listing, is the index.

To update a source, set its new commit in `vendor/sources.json`, run
`python scripts/vendor_skills.py <source>`, update `THIRD_PARTY_NOTICES.md`, and run the tests.

Run the Python test files with `python scripts/run_tests.py`. It starts six files at a time,
orders them by their last recorded durations, and reports failures. Use `--workers 1` for a
serial run or `--timeout 600` to set the per-file limit in seconds. The tests require pytest.
On Windows, put Git's `bin` directory ahead of the Windows system directory in `PATH` so
shell tests use Git Bash rather than the WSL launcher.

### The coordinator (main session)

The plugin's `settings.json` sets `"agent": "game-studio:coordinator"`, so every session in a
project with the plugin enabled runs as the coordinator. Its tools are limited to managing:
Agent, SendMessage, TaskStop and Monitor for workers; Read, Glob and Grep for review; Bash and
PowerShell for read-only checks (load, logs, `git status`) and the ledger command; Edit only for the
decision log, its memory and `project.md`; Skill, WebFetch, WebSearch and AskUserQuestion. It has
no Write, notebook or MCP tools (MCP tools cannot be split into read and write tools generically,
so all are excluded). Everything else goes to a worker, however small; management questions
(priorities, status, decisions, plans, reviews) are answered directly.

**Opt out.** Plugin defaults are the lowest settings layer, so your own `agent` setting wins. To
run a normal main session in one project, add to `.claude/settings.local.json` (just you) or
`.claude/settings.json` (the team):

```json
{ "agent": "claude" }
```

Put it in `~/.claude/settings.json` to opt out everywhere, or start one session with
`claude --agent claude`. The delegation hook still warns in such a session; set
`enforce_delegation` to `warn` (the default) or disable the plugin if you do not want that either.

**Main session model.** Run the coordinator on the strongest tier (`opus` in Claude, Sol in
Codex). Its briefs and reviews set the ceiling for every worker, so the mid tier is a false
saving; the top tier is wasted on its many routine turns (accept, record, launch). For the rare
hard management problem (scoping a release, splitting a large goal, a stream that keeps failing
review) the coordinator briefs a top-tier worker to write the plan and then executes it. Game
design always goes to the top-tier `designer` worker, whatever the coordinator runs on.

**Sessions.** Use one main session per goal or release. All state lives in files (the ledger,
the decision log, `project.md`, handoffs, the coordinator's memory), so a fresh session loses
nothing, while a long one re-reads its whole history on every turn and drifts after
compactions. At a goal boundary, or once a session has been compacted, let the running workers
return (or run `/game-studio:studio-pause`), start a new session and run
`/game-studio:studio-resume`. The session-start hook reminds the coordinator of this after each
compaction.

### Agents

Launch workers with the Agent tool as `subagent_type: "game-studio:<agent>"` (or mention
`@agent-game-studio:<agent>`). Only the coordinator preloads the `game-studio` skill; every worker agent carries the hard worker
rules (targeted tests only, resource caps, off-screen windows, never kill processes it did not
start, keep the shared tree parseable, judge like a player, sketch-first visual workflow), writes a
handoff, never talks to the user and has no Agent tool, so it cannot launch sub-agents. A `model`
passed at launch overrides the default below.

Role defaults are hints: route each current chunk by complexity. Once complex design is settled, repeated validation moves to a fresh mid-tier chunk; fixed named-test runs may use the cheapest. The top tier (`fable` in Claude) is the `designer` role's default and otherwise for the hardest chunks only. See the skill routing policy.

### Runtime model mapping

Choose the launch API and model for the active runtime. Keep the coordinator on its current session model.

| Task tier | Codex model | Claude model |
|---|---|---|
| Light / cheapest | `gpt-6-luna` | `haiku` |
| Medium / mid | `gpt-6.1-terra` | `sonnet` |
| Complex / strongest | `gpt-6.2-sol` | `opus` |
| Hardest / top | `gpt-6.3-astra` | `fable` |

In Claude, launch `game-studio:<role>` with the Agent tool and pass the Claude model. The `model`
frontmatter in `agents/*.md` is Claude-specific. In Codex, use `collaboration.spawn_agent` with
`task_name`, a self-contained role brief in `message`, and the Codex `model`. Set `fork_turns: "none"`
when overriding the model; `"all"` full-history forks inherit the
coordinator's model. Codex does not accept `subagent_type` or Claude role-agent identifiers.
Read the relevant role instructions into the brief; a Claude plugin installation does not register
role agents in Codex. Never pass `haiku`, `sonnet` or `opus` as a Codex model.

In Antigravity, invoke the custom subagent `game-studio-<role>` with the brief. The tier is fixed in
the role file (`flash` runs Gemini Hydrogen, `pro` runs Gemini Helium, `inherit` runs the session model), so this
table does not apply there; see [references/antigravity.md](skills/game-studio/references/antigravity.md).

| Agent | Role | Model |
|---|---|---|
| `feature-dev` | One scoped feature or system change | opus |
| `ui-dev` | Interface change against a sketch and locked criteria | opus |
| `art-owner` | Live art-tool work on one exclusive slot; several may run in parallel | opus |
| `asset-gen` | Image, texture/PBR and 3D generation on the single ComfyUI/GPU slot | opus |
| `audio-gen` | Music, SFX, ambience and voice generation on the single ComfyUI/GPU slot | opus |
| `prep` | Captures, sketches, locked criteria, specs so exclusive tools never wait | sonnet |
| `integration` | Seed sweeps, fallbacks, campaigns, comparison near-misses | sonnet |
| `qa` | Test sweeps (only when the user asks), stale and flaky tests | sonnet |
| `designer` | Game design decisions and docs: mechanics, progression, economy, endgame, design critiques | fable |
| `balance` | Probes, tuning, before/after tables | opus |
| `visual-review` | Live-play readability review and presentation polish | opus |
| `knowledge-keeper` | Vault setup, sync, compile and lint | haiku |
| `release-manager` | Release checklist and packaging, only on user approval | sonnet |
| `surveyor` | Read-only inventories, grep audits, log summaries | haiku |
| `coordinator-helper` | Drafts briefs and pre-reviews handoffs (optional) | sonnet |
| `coordinator` | The main session (set by the plugin), not launched as a worker | the session's model |

### Hooks

Hooks are advisory and never block, except the delegation check when `enforce_delegation` is
`block`. They are bash scripts: on Windows they run under Git Bash
(Claude Code's default hook shell when Git for Windows is installed).

- **PreToolUse (Write, Edit, MultiEdit, NotebookEdit and write-like MCP tools):** the delegation
  check. Main session only: calls from workers carry `agent_id` in the hook input and pass
  silently. When the main session writes a file other than `queue_doc`, `decision_log`,
  `.claude/game-studio/project.md` (or the skill-folder copy) or its memory, or calls an MCP tool
  whose name starts with a write verb (write, create, update, edit, delete, set, execute, import,
  generate, ...), it adds "Coordinator: delegate this to a worker". With `enforce_delegation` =
  `block` it denies the call instead.
- **PreToolUse (Bash, PowerShell):** counts running processes whose name contains `engine_process`
  (`tasklist` on Windows, `pgrep` on macOS/Linux) and warns when the count has reached
  `max_engine_runs`, but only on a command that starts the engine: one that names the engine
  process or a script listed in `engine_launchers`. An empty process name or a cap of 0 turns it
  off. Also warns on a wasteful wait (a bare sleep over 590 s) and on a recursive delete outside
  the evidence folder.
- **PreToolUse and PostToolUse (the ledger gate, `scripts/gate.py`):** in studio projects it
  refuses a `game-studio:*` worker launch whose brief names no open ledger task, an edit that
  grows a configured queue doc past 10 KB, and a shell command that edits, appends to or overwrites an
  existing `.md` doc outside the evidence folder; after a launch it marks the task running.
  `enforce_ledger` = `warn` turns the refusals into warnings. It cannot see a write made from
  inside a script file.
- **PostToolUse (Agent):** after the coordinator launches a `game-studio:*` or general-purpose
  worker, reminds it to mark the task running in the ledger and fill the remaining free slots, and flags a role agent launched above its default model with no CHUNK MODEL reason.
- **UserPromptSubmit:** when a background worker reports back to the main session, reminds the
  coordinator to review the handoff, record the result and every finding in the ledger, refill
  free slots and stay silent when nothing changed; adds a commit reminder when the tree has
  uncommitted work and the last local commit is over an hour old. Silent on typed prompts and outside studio projects. (A SubagentStop
  hook is deliberately not used: its context goes to the finishing worker.)
- **Stop:** refuses, once per stop, to let the coordinator end a turn while worker slots are free
  (`<max_workers>` in `project.md` minus Claude and unassigned running tasks) and ledger tasks can launch,
  and names the slots and the tasks. Silent in a session that launched no worker, while the ledger
  is on `hold` (a pause, or the user said to start nothing), when `project.md` gives no cap, and
  with `enforce_ledger` set to `warn`.
- **SessionStart:** if the project has `.claude/game-studio/project.md` (or
  `.claude/skills/game-studio/project.md`) or the queue doc, adds a one-line reminder to read them,
  and warns when the instruction file or a configured queue doc passes 10 KB. Prints the
  absolute ledger command and its status line, and a commit reminder when a snapshot is overdue
  or the project is not a git repository.
  Silent in other projects.

### Options

Set when the plugin is enabled, or later in `/config`:

| Option | Default | Used by |
|---|---|---|
| `engine_process` | `godot` | engine-cap hook (case-insensitive substring of the process name) |
| `max_engine_runs` | `10` | engine-cap hook |
| `engine_launchers` | empty | engine-cap hook: project scripts that start the engine, separated by `\|` (for example `run_tests\|capture`) |
| `evidence_dir` | `evidence` | reference for agents and commands (`<evidence_dir>/<stream>/<task>/`) |
| `queue_doc` | empty | optional doc for dated user directions, read by the session-start, delegation and size hooks; empty: no such doc |
| `decision_log` | empty | delegation hook (the coordinator may edit it directly) |
| `enforce_delegation` | `warn` | delegation hook: `warn` adds a warning, `block` denies the call |
| `enforce_ledger` | `block` | ledger gate: `block` denies the call, `warn` adds a warning |

`project.md` stays the source of truth for agents and commands; keep the options equal to it.

## Customise

1. Copy `skills/game-studio/project.example.md` to `<project>/.claude/game-studio/project.md` and
   fill it in: engine, paths, test runner, capture tool, exclusive tools, resource caps, disk
   budget, knowledge base, worker hard limits. Delete what does not apply. Keep the plugin options
   equal to it.
2. Optional policies (no back-compat migrations, performance last, autonomy, knowledge base) apply
   only if `project.md` opts in.
3. **Project rules go in `project.md`, not in a copy of the skill.** Its "Worker hard limits"
   section holds the project's own limits and the user's durable rules (real numbers, commands,
   tool addresses, engine traps). Role agents read it themselves; any other launch gets it pasted after the skill's
   "Hard limits" block; it may tighten those limits, never loosen them. Keep one copy of the skill
   (this plugin) and update it from git; send rules any game project would want upstream.
4. A runtime using the manual without an adapter reads the same skill files from the
   marketplace clone, `~/.claude/plugins/marketplaces/game-studio/skills/game-studio/`, which
   `claude plugin marketplace update game-studio` keeps current.
5. The `art-owner` agent drives its slot through the slot client named in `project.md` and grants no
   art-tool MCP server. To use an MCP server instead, copy `agents/art-owner.md` into
   `<project>/.claude/agents/`, give it a new `name`, and add the server to `tools`.
   Any other role can be overridden the same way. The generation agents (`asset-gen`, `audio-gen`)
   grant `mcp__comfyui__*`; the server name is set in `project.md`.

## Example

> "Plan the inventory rework and start the first tasks."

The coordinator (the main session) reads `project.md` and the queue, splits tasks by independent
outcome, writes one brief per task with `/game-studio:studio-brief`, launches `game-studio:feature-dev` and
`game-studio:ui-dev` workers, and reviews each `handoff.txt` with `/game-studio:studio-review`
before recording acceptance and launching the next task.

## The ledger

Tasks, findings and scope rows live in a local SQLite database, `.claude/game-studio/ledger.db`,
driven by `scripts/ledger.py` (Python standard library only). A scope row is done only when
every task and finding on it is done or deferred by the user, so the progress percentage is
computed (`status`) and drops when a new gap is found. Tasks carry a priority (`--pri 0-3`) and
dependencies (`--after IDS`); `next` lists only tasks with nothing open to wait for, in priority
order. Workers report gaps to the director in worktree mode. In shared mode they use
`finding` when permitted. Only `defer --user "<your words>"` takes work out of the scope.
`snapshot` saves the tracked text copy `ledger.sql` locally. In shared mode it also commits
the working tree (untracked files over 20 MB are left out and listed). To move an existing scope table in, write one
`key<TAB>title<TAB>DONE|OPEN` line per row and run `row import FILE`. Run `python
scripts/ledger.py -h` for the commands.

## Estimates that learn

The studio estimates each worker run before it starts and learns from what happened. Nothing is set
up: the launch hook stores the estimate, the return hook stores the outcome in
`.claude/game-studio/ledger.db.runs`, and `scripts/estimate.py` refits `ledger.db.model` in the
background (both ignored by git with `ledger.db*`; deleting them only forgets what was learned).

- **What:** minutes at work, tool calls, tokens, follow-ups filed, and the chance the task needs another run.
- **How:** a typical value per role, pulled toward the project's own data, and gradient-boosted trees;
  whichever was closer on its own past answers is used. On mm-game's 4,690 past runs the trees were 34%
  closer than the typical value for minutes; XGBoost and LightGBM, run as references, scored within 2% of
  them. A small neural network did not train stably in that test, so it was not compared fairly.
- **From scratch:** a shipped prior answers from the first run, with a notice that estimates can be
  wrong until the project has more data of its own.
- **Use:** only estimates that passed their test change the order of `ledger.py next` (never across
  severity or priority). One launch in ten keeps the fixed order.
- **Limits:** the same task can take very different time on two runs, so a single estimate is often
  off by a factor of two; the cautious figure is the one to plan with.

Duration estimates show the median and 85th percentile of active minutes. A run may
exceed both. Each launch records its model, workflow, verification and review policies.
With 20 matching completed launches the upper estimate uses recent observed ratios of
active time to the forecast median. It uses up to 60 matching role samples or the
most recent 80 across roles in the same profile when a role has fewer than 20.
The broader estimate retains the weight of ten samples to reduce bias from early returns.
Older runs without a recorded profile stay outside that calibration. The normal
trust test still controls scheduling. Refits count distinct workers across all history
and train on the most recent 4,000.

## Overnight performance

From the game root, use the absolute path to the checkout's scripts. The dashboard's
**Overnight** section covers the latest completed local midnight to 08:00 window.
Claude worker activity or a detailed dashboard state request after the window triggers a background
read of this project's Claude transcripts and ledger. It keeps aggregate data in
the ignored `ledger.db.overnight` cache. Set `GAME_STUDIO_OVERNIGHT=off` to disable
automatic reports. No scheduler or external service is required.

```text
python /path/to/scripts/dashboard.py overnight
python /path/to/scripts/dashboard.py overnight 2026-12-24 --json
python /path/to/scripts/dashboard.py overnight 2026-12-24 --ledger-only
```

The CLI recomputes the selected window. Use `--sessions PATH` to specify the matching
Claude project transcript folder. A partial window is marked. Counts use explicit
acceptances by task ID. Tasks and findings appear separately. A start means entering
running during the window, including resumed work. Closures without a start and
accepted items with replaced checks are shown separately. Only starts with four
hours of observation enter the four-hour rate.

Tokens sum input, cache creation and output once per message ID. Cache reads are
reported separately. These are usage counts, not a bill. The report withholds rates
when worker transcripts or coordinator usage are missing. Forecast comparisons use
workers launched and finished in the window. Repeated image reads, repeated engine
commands and common error signatures are leads for inspection. Review rates use the
first attributed reviewer per task in the window, and measured resource times cover
the blocking wait command. An unavailable measure is left blank. Failed checks on
previously accepted items and linked S0/S1 findings signal potential regressions.

For a fixed named command with no design, implementation or judgement, Claude can
use `ledger.py focus 42 --mechanical prep` or `--mechanical integration`. Copy the
TRIAL line and use the assigned model if both Haiku and Sonnet are permitted. The
same task always gets the same arm. The report separates assigned arms, actual
model mismatches, usage, acceptance and failures. Keep normal review gates and
escalate substantive failures. Never run a task twice just for the comparison.

## Closing milestone scope

Use `python scripts/ledger.py milestone list` to see which milestones accept new work.
After acceptance, run `python scripts/ledger.py milestone close "Act I"` to freeze its scope.
Completion percentages still reflect the tasks. A lock prevents adding or importing rows,
reassigning rows or tasks into the milestone, and adding tasks or findings to its rows.
Existing items can still be reviewed or moved out. The lock survives a ledger restore.
Use `python scripts/ledger.py milestone reopen "Act I"` to allow additions again.

## Live dashboard

`scripts/dashboard.py` serves a live page on `127.0.0.1`. The overview shows seven totals,
milestone completion, recently opened and closed tasks, and a burndown of remaining tasks
and findings. Completed milestones start collapsed. Click an active milestone for its
outstanding work. Use the 24-hour, 7-day or 30-day view to see closures, new scope and
reopened work reflected in the remaining total. History starts at the first recorded change.

- The SessionStart hook starts it once per project, detached, and opens the browser the first time.
  Set `GAME_STUDIO_DASHBOARD=off` to keep it from starting; `python scripts/dashboard.py start`
  (from the project) starts it by hand and prints the link. It stops after six idle hours.
- Proof is shown in the page. A task's side panel lists the pictures and sounds its records point at
  (its evidence folder, each check's evidence, and media paths named in its handoff or notes) and
  the handoff text. A picture opens at full size with its pixel size; a sound plays in place. Open
  any task by number: `#1126` and Enter in the filter box, or `…/#1126` as the address. Only
  png, jpg, webp, gif, wav, ogg, mp3 and flac inside the project are served.
- The server watches the ledger and its local event log. Keep the log for burndown history.
  Use `dashboard.py state` for detailed diagnostics, `weekly` for the weekly comparison
  and `overnight` for the night report. The overview does not scan worker transcripts.

## Changelog

- **1.50.0** lets T3 workers consult Gemini Carbon High on a difficult question.
  The original worker checks the advice and remains responsible for the work.
- **1.49.0** removes manual verification grants. Writers run their own affected checks,
  wait for busy resources and repair failures before handoff.
- **1.48.0** lets isolated writers edit overlapping source paths. Path hints are optional for
  LFS and coordination. Git checks actual conflicts before integration. Shared resources,
  coordinator metadata, task isolation and dirty worktree protections remain enforced.
- **1.47.1** lets Hybrid Claude `feature-dev` and `ui-dev` start the hardest coding directly
  on Fable in native and T3 launches. Explain the implementation difficulty on the
  `CHUNK MODEL` line. Ordinary implementation stays on Opus.
- **1.47.0** blocks incomplete patch handoffs and expands ownership to companion paths.
  Adds project-specific Rust function coverage checks, paired script IDs, native build
  admission, command-variable handling and duplicate read and refill suppression.
  Bare `ledger.py hold` now inspects pause state. Use `hold --all` for a global pause,
  `hold --mine` for a personal pause and add `--off` to lift that scope.
- **1.46.1** stages eligible mm test results before worker cleanup. Migration verification
  revalidates completed cases together and schedules only missing or invalid cases.
  Update the project's mm executable with support for `cache stage-worker` and `migration reusable`.
- **1.46.0** enforces verification permissions on assigned worktree shell calls in Claude,
  Codex and Antigravity. Directors can extend the active assignment without relaunching it.
- **1.45.1** checks Hybrid Claude model eligibility during T3 preparation and native launch.
  A hardest label or an explicit model flag alone cannot authorise Fable.
- **1.45.0** adds optional migration coverage, persistent consumer decisions, focused verification
  and context restoration. Projects using the mm provider enable it with
  ``- `migration_guard` `mm``` in project.md. Mark migration tasks with `[migration]` and use
  `mm migration begin` before assignment. See `ledger.py migration --help`.
- **1.44.5** adds opt-in `worktree_lfs_skip` to skip unpacking heavy non-runtime Git LFS folders
  in linked worktrees while keeping `git status` clean and automatically hydrating skipped LFS files
  when a writer owns them on `workspace.py enter`.
- **1.44.4** makes milestone completion and in-place repairs explicit in the
  generated Hybrid `AGENTS.md` and preserves the rule across provider reinstalls.
- **1.44.3** keeps Hybrid major repairs on their original task, requires a reason
  for independent parallel work on an active row and leaves spare slots idle.
  `focus` and `show` flag a criterion with five or more failures across distinct
  defects so the director can group the remaining work without blocking launches.
- **1.44.2** retires verified ready T3 worktrees immediately on worker return under
  `worktree_cleanup` `remove` and inspects, merges or resumes their commits directly from `.git`,
  eliminating disk backlog when returned handoffs queue ahead of integration.
- **1.44.1** retires integrated and clean superseded worktrees immediately on `workspace.py integrate`
  when `worktree_cleanup` is `remove`, so large staged milestone batches do not hold dozens of
  merged LFS worktrees on disk while awaiting batch verification.
- **1.44.0** adds explicit milestone locks to the ledger and makes row imports atomic.
- **1.43.1** unlinks disposable and `.validation/` directory links before releasing worktrees,
  treats `__pycache__/` as disposable, excludes disposable `.validation/` caches from preserved
  proof, retires accepted native and clean superseded predecessor worktrees on `done`, and adds
  opt-in `worktree_cleanup` `remove` for large LFS repositories.
- **1.43.0** adds opt-in Git worktrees for T3 and native writers. Scope local commits to
  assigned files, verify returned tips, integrate reviewed commits before staging and preserve
  proof before unlocking accepted trees. The director saves its files separately from ledger.sql.
  The live dashboard now shows just totals, milestones, recent changes and burndown.
- **1.42.0** fills available Codex and T3 slots within the selected goal. Native groups
  can be reserved together. Direct work and returned handoffs stay separate from worker
  capacity. Project-local Codex limits are opt-in. Shared verification remains batched.
- **1.41.0** shares milestone verification across builders. `stage` frees workers while
  acceptance stays open. `check invalidate` reopens a stale pass without counting a defect.
- **1.40.6** Workers leave a check without a result open instead of failing it, start scripts through the project tool, and are given the one project.md that exists.
- **1.40.5** adds `done ID --dropped "WORDS"`: a task the user no longer needs closes without a claim that its checks passed.
- **1.40.4** no longer lists a chain the user dropped as not converging because of a check folded into its first task.
- **1.40.3** accepts `--reviewer` for a finished, bound native T3 review child. `bind` checks the ID against T3 and replaces a wrong ID only when its thread does not exist and the new thread matches the reservation.
- **1.40.2** accepts a native T3 child that waited for its own background work and so ended in a later run.
- **1.40.1** accepts returns of native T3 children. The T3 thread list leaves them out, so `finish`
  and `collect` rejected every one. Workers are told to name files, not folders, as evidence.
- **1.40.0** moves the Codex complex tier to `gpt-6.2-sol` and the hardest to `gpt-6.3-astra`. In T3 both run at high reasoning.
- **1.39.0** resolves T3 worker models from the shared Studio tiers and checks them against the live
  T3 catalog, with reasoning levels and explicit overrides. The Codex medium tier moves to
  `gpt-6.1-terra`, since `gpt-5.6-terra` retired on December 23, 2026.
- **1.38.0** adds native T3 child reservations, completion verification and role-based provider routing.
- **1.37.0** adds the optional T3 Code command and local adapter for studio projects.
  It checks provider profiles and hooks, reserves eligible ledger tasks, collects
  structured worker replies for review and respects personal and global holds.
  Windows ledger output uses UTF-8 even through legacy pipes.

- **1.36.0** adds compact batch review, fresh evidence paths, bounded log summaries,
  shared-resource waits, duration calibration and Claude overnight reporting.

- **1.35.1** requires batched animation captures for preview and acceptance. Reviewers
  reuse the requested frames. Launch checks reject explicit per-frame restart instructions.

- **1.35.0** groups verification by milestone and adds major-only Hybrid review.
  The dashboard separates original completions from findings over 12 hours and
  tracks requeues, failed checks, backlog change and time awaiting tools.
  Original task counts require a recorded opening. Completion time starts at the
  first recorded launch. Tool turnaround uses matched transcript calls and results.

- **1.34.2**: `feature-dev` and `ui-dev` run on opus in Claude (Codex and Antigravity keep their tiers), and the
  launch reminder knows the opus default of `visual-review`.
- **1.34.1**: the dashboard names the coordinators paused with `hold --mine`.
- **1.34.0** (quality first for Hybrid mode)
  - No limits on tool calls, images or repair rounds. Workers go on until their checks pass and change the
    method after two failures with the same cause. Machine caps and the ban on long verification stay.
  - Short briefs: role agents carry the rules and read the project's "Worker hard limits" themselves.
  - `install --runtime claude` adds light Hybrid hooks to `.claude/settings.json`: worker and engine-run
    logging, the engine cap, and no launches while on hold. They never demand delegation or keep a turn open.
  - `hold --mine` pauses one coordinator. `hold` still pauses all of them.
  - `visual-review` runs on the strongest tier in Claude and Codex.
- **1.33.0** (ledger only, fewer skills)
  - No queue document by default: `queue_doc` is empty. Pause, resume, design and vault notes live on ledger
    tasks. A project that still uses one sets the option.
  - `art-owner` drives its slot through the project's slot client and no longer grants `mcp__blender__*`.
  - The 21 TRIZ skills are gone; 122 bundled skills remain. Reinstalling an adapter removes their pointers.
  - `project.md` can give one coordinator its own worker cap: `max_workers_claude`, `max_workers_codex`,
    `max_workers_antigravity`.
  - The delegation rule says that it applies to Studio mode only. A project may keep one ledger task as its
    release approval record.
- **1.32.1** (Hybrid reliability)
  - Add standalone Claude specialists, atomic ownership checks and shared Blender slot aliases A-H.
  - Record execution method and external review results in the weekly dashboard.
- **1.32.0** (Hybrid mode)
  - Added project mode switching, scoped ledger batches and director review for autonomous goals.
- **1.31.0** (optional direct mode)
  - Codex and Antigravity preserve direct work and ledger tracking across adapter updates.
    Codex restores the project mode after compaction.
- **1.30.1** (combined worker budgets)
  - To cap the studio as well, set <max_workers> to the shared total and add `max_workers_per_coordinator` 4
    to the project limits. The smaller available budget governs launches.
- **1.30.0** (shared ledger and art retries)
  - Count worker slots per coordinator. Engine limits and exclusive leases remain shared.
  - Track repeated defects with `check fail ID N --defect stable-id --note TEXT`. Require
    evidence for corrective passes, a final designer ruling and fresh evidence after failure.
  - Inspect targeted frames before full art batches. Antigravity also checks for silent
    workers during commands and status polls.
- **1.29.0** (review and recovery)
  - Art owners inspect rendered defects before handoff. After two failures of one open check,
    worker briefs need a ROOT CAUSE line. The gate uses local check events since the last pass.
    A new defect on the same check needs an explanation. Independent review stays mandatory.
  - AGY ignores stale transcripts from previous assignments when checking for silent workers.
- **1.28.1** (studio dashboard)
  - Today's progress separates handoffs, passed checks, failed checks and completed tasks.
    Select a count to filter the timeline and a task number to inspect the evidence.
- **1.28.0** (coordinator recovery after context compression)
  - AGY and Claude Code require fresh coordinator reads after a transcript checkpoint.
    The next worker launch returns current ledger status and a lease audit for review before retry.
    Read the canonical skill, worker brief template, project configuration and AGY reference
    (in AGY) in complete chunks. Workers and emergency ledger hold are exempt.
  - Codex receives those files with its own runtime reference and the live checks directly via
    a project SessionStart hook on compact. Reinstall native adapters and review new hooks in the host.
  - Studio can expand the latest closures to show the whole day. AGY checks worker briefs,
    guards private desktop captures and recognizes abbreviated task and skill names.
- **1.27.0** (repair authority and targeted skill selection)
  - Separate required results from inherited implementation choices. Assign dependent sources
    together, iterate locally, recheck changed inputs and keep unmet requirements open.
  - Use `SKILLS: none (local example covers the fix)` for routine work. Choose references for
    specific gaps using the [review of all 150 skills](skills/game-studio/references/skill-audit.md).
  - Native briefs include worker limits, caps, tool slots and policy sections for standard
    projects. Include task-specific decisions in the filled brief. Reinstall generated roles.
- **1.26.0** (coordinator tools and desktop dashboard)
  - Use `ledger.py show ID` before accepting work. Check `codex_adapter.py lease audit --project .` before resuming.
  - Open Weekly in the dashboard or run `dashboard.py weekly` for targets, runtime coverage and role outcomes.
  - See the [tool index and recovery guide](skills/game-studio/references/tools.md) for command examples and imports.

- **1.25.0** (native skills and moving-model handoffs)
  - Codex and Antigravity workers resolve named skills through installed pointers and canonical
    sources, with a manifest fallback. Claude keeps its registered Skill calls.
  - Generated moving models go from draft to art owner to independent review before promotion.
    Guidance covers native UV preservation, all-channel transfer for replacement UVs, existing
    rigs, deformation checks and each eye's intended state and gameplay appearance. Project rules
    and budgets govern the route.
  - Claude: refresh the marketplace, update the plugin and restart or `/reload-plugins` (see Update).
    Codex and Antigravity: update the persistent clone, re-run the respective installation command
    above and start fresh sessions so generated roles and skill pointers use the new instructions.
- **1.24.1** (Antigravity: Gemini Helium)
  - Measured on agy 1.6.1: a `pro` role now runs Gemini Helium (xhigh), so the sonnet roles get a
    Sonnet-level model; `flash` stays on Hydrogen (high) and `inherit` on the session model. The role
    files do not change. The reference and the coordinator rule name the new models.
  - Re-run `codex_adapter.py install --runtime antigravity` in the project: the rule text changed.
- **1.24.0** (several coordinators on one ledger)
  - A task has an agent: the coordinator it belongs to. `ledger.py assign <id> ... --to codex` gives
    tasks to one coordinator, `--off` opens them to anyone.
  - The agent is named by the harness the command runs in (Claude Code, Codex, Antigravity), read
    from the process above it, never from what the agent says. `ledger.py whoami` shows it.
  - `next` shows a coordinator its own tasks and the unassigned ones. Starting a task claims it;
    another coordinator cannot start, requeue, block or accept it, and the launch hook refuses it.
  - A task already running cannot be started twice.
  - The dashboard shows `@agent` on tasks and who made each change.

- **1.23.0** (work against a target image)
  - `ledger.py reword ID [--title T] [--evidence PATH] --why W` rewrites an open task whose text is
    wrong, stale or too vague to build from; the old text is kept in the event log.
  - Worker rule: a task with a target image (concept sheet, plate, mockup) is done only with a
    frame from the target's viewpoint beside it and each signature element marked; code and tests
    alone are PARTIAL.
  - `visual-review` judges a match element by element and answers "not judgeable" on evidence
    that cannot show it; `prep` board labels name what was measured, not a verdict; `asset-gen`
    checks a generated concept against the written design before it becomes a target.
- **1.22.1**: an external Claude Code review no longer loads the user's own `CLAUDE.md`.
- **1.22.0** (external review by another tool and model, off by default)
  - A project file line `` `external_review` `<command with {prompt}>` `` turns it on; `codex_adapter.py
    review` then runs a `visual-review` or `qa` review through that command (`agy -p` on Claude Opus,
    `claude -p`, any CLI) and returns the verdict. See
    [antigravity.md](skills/game-studio/references/antigravity.md).
- **1.21.1** (Antigravity: snapshots, silent workers, run records)
  - On a coordinator's launch the Antigravity hook refuses once when the last local commit is over
    60 minutes old with changes in the tree, and once when a running task's worker has been silent for
    30 minutes. Finished workers are recorded in `ledger.db.runs`. A night run on agy 1.5.30 made 3
    commits in 10 hours, counted a hung worker as a live slot for 2 hours and recorded no runs.
  - A studio launch is an `invoke_subagent` call with a `game-studio-` `TypeName`; a brief that names
    the clone path no longer counts. A brief line `LEDGER: tasks #A and #B` gives task A.
  - Re-run `codex_adapter.py install --runtime antigravity` in the project: the rule gained one line.
- **1.21.0** (TRIZ problem-solving skills are bundled)
  - 21 skills of the `technical-triz` plugin of
    [truinorva/triz-skills](https://github.com/truinorva/triz-skills) (MIT) ship under
    `vendor/triz/`, as `game-studio:<name>`: contradictions and trade-offs, root causes, function
    analysis, trimming, ideality, resources, feature transfer, the system and problem operators.
    `patent-analyzer`, `innovation-checklist` and `sustainability-assessment` are left out.
  - The skills are dialogues upstream. Each bundled `SKILL.md` opens with an added note: a worker
    runs the method in one pass, answers the skill's questions from the brief and the project's
    docs, and lists those assumptions in the handoff.
  - `references/skill-catalogue.md` has a "Problem solving" section that maps stuck chunks (a
    trade-off, a recurring bug, a design that is too heavy) to these skills and says what the
    brief must carry.
  - `vendor/sources.json` accepts `preface`: a paragraph `vendor_skills.py` adds after the
    frontmatter of every skill of a source.
  - Codex and Antigravity projects get the new skill pointers on the next `codex_adapter.py install`.

- **1.20.0** (Google Antigravity)
  - `codex_adapter.py install --runtime antigravity` writes an always-on rule, 15 custom subagents and
    skill pointers into the project, so `agy` started there runs as the coordinator and continues
    from the shared ledger and queue doc. No studio hook runs there; the rule lists what the
    coordinator does by hand. Roles map to `flash`, `pro` or `inherit`, and 2D images come from the
    built-in `image-generator` instead of the local pipeline.
  - The Codex block in `AGENTS.md` now says it is for Codex only, because Antigravity reads that file too.
- **1.19.0** (the coordinator fills its worker slots)
  - A coordinator could launch three long runs and wait on them all night with a dozen slots free
    and launchable tasks in the ledger: nothing woke it, and nothing stopped it going quiet. A new
    Stop hook refuses to end such a turn and names the free slots and the tasks to launch.
  - A task that must follow a running one is ordered with `dep ID --after`, not skipped,
    so `next` moves on to work that can start.
  - `next` orders tasks to run side by side: one per scope row first, rows with no running worker
    before the ones it marks `row busy`. Nice-to-have stays last and S0 first.
  - 1.19.2: the coordinator emptied `next` by making tasks wait for running ones (48 queued, none
    launchable, 3 workers). `dep --after` a running task now needs `--why` (the shared file or the
    needed result), and the Stop hook lists every such wait that has no reason on record.
  - 1.19.2: `next` is ordered by blockers first (the task that frees the most waiting work, nice-to-have
    or not; such a task may launch beside real work), then side by side over scope rows, then priority,
    severity, shortest estimated run, the row closest to done, the oldest.
  - 1.19.4: workers still spent most of a task in engine runs. The coordinator and the designer wrote
    the long runs into the checks (six walk probes, "the tests of task N still pass"), and "unless
    the brief names it" let them through; workers ran a check again after another worker's file broke
    the tree, and raised a timeout to run again. Now a task's checks are a build/parse check and one
    focused test or capture, 10 engine runs and 10 minutes of run time at most. Long verification runs once, as the final
    check of a finished build, and only on the brief whose `LONG RUNS` line names it. A run broken
    from outside the worker's files is run once more, then reported. The gate reminds a worker of
    this on every 10th engine run.
  - 1.19.3: the coordinator launched corpus and bot runs of hours in the middle of a refactor, and the
    same checks were run again on every pass. Long QA is now one task per iteration, planned `--after`
    all its tasks; `add --after` records the planned order as the wait's reason, so the Stop hook no
    longer asks to drop it and launch. Build tasks carry short checks only, and a passed check is run
    again only when the files it covers changed. Checks are sized to the change: a swapped texture gets
    a load check and one capture, never a rerun of "the entrance still works".
  - 1.19.1: a question dialog froze a night run for an hour with four workers out. The dialog is now
    refused while any ledger task is running or can launch; the coordinator writes the question in
    its reply (`NEEDS YOU:`) and keeps working.
  - New ledger command `hold` (`hold --off`): launches are on hold, for a pause or when the user
    says to start nothing. `status` shows it; `studio-pause` sets it and `studio-resume` lifts it.
- **1.18.5** (workers: idle, lost and finished are told apart)
  - A worker that stopped while any other worker had a background run going was logged as waiting,
    so its finished run was never recorded and the estimates stopped learning. Only a background
    run of its own, read from its transcript, keeps a worker waiting now.
  - A worker idle on a background run stays idle for as long as the run takes, not 30 minutes.
  - A lost worker leaves the page once its task is requeued, closed or launched again. A worker
    that handed back is returned, even if its transcript is touched later.
- **1.18.4** (likely done: from the size of the work, not only the pace)
  - The "Likely done" tile works from the first session: with no history it gives the open work in
    worker hours, from the shipped typical values per role. After 3 working days it gives a date.
  - The date starts as the pace forecast (items closed per day) and moves, in step with how many of
    the estimates have been checked against real runs, to one from the size of the open tasks:
    estimated minutes with reruns and follow-ups counted in, against the worker hours run a day.
- **1.18.3** (dashboard: a quieter page)
  - Timeline and Engine invocations start folded. In the timeline a task number opens the task.
  - Blockers lists "Needs you" and "Waiting on dependencies" as task numbers only; each opens its task,
    which has the rest.
  - A "Likely done" tile in the top row gives the estimate for all open work.
  - An opened worker's latest tool calls run the table's whole width.
- **1.18.2** (the picture-size check covers every format)
  - The gate's check of a picture's size before it is opened now reads JPEG, GIF and WebP as well as
    PNG, so it does not depend on which format a project captures in.
- **1.18.1** (boards no longer blur what they show)
  - Cause: no board tool was shipped, so each worker wrote its own and resized captures into cells
    (two 1920 px frames squeezed into 960 px halves), and a picture over the reader's limit is shrunk
    again when an agent opens it. Judgements were made on the shrunk pixels.
  - `scripts/board.py` puts crops side by side at 1:1, labelled with source size and crop, in sheets
    of 1568 px at most; a tile that does not fit is refused, not scaled. Worker rules name it and
    forbid a resizing board; detail is judged on a 1:1 crop. Needs Pillow.
  - The gate refuses to open a PNG over 2576 px on a side (it would be seen shrunk) and warns over
    1568 px; `enforce_ledger: warn` turns the refusal into a warning.
- **1.18.0** (dashboard: see and hear the proof)
  - A task's side panel shows the pictures and plays the sounds behind it, with the handoff text:
    everything in its evidence folder, each check's evidence and the files beside it, and media
    named in the handoff or notes (sounds and previews live with the assets). Newest 60 shown.
  - A picture opens at full size, never scaled, with its pixel size, so a small or blurry proof looks
    small or blurry. Sounds can be scrubbed.
  - Any task opens by number (`#ID` and Enter in the filter box, or `…/#ID`), deferred and closed
    ones included; the coordinator now names items it reports or needs the user's word on as `#ID`.
  - The new `/file` route serves only pictures and sounds inside the project, by fixed type; no svg or
    html.
- **1.17.0** (the studio learns to estimate its own work)
  - Every worker launch stores an estimate (minutes, tool calls, tokens, follow-ups, chance of another
    run) and every return stores what happened; the studio refits from that by itself. No setup, no
    option, no added dependency: `scripts/estimate.py` is standard library only.
  - Two methods answer side by side, a typical value per role pulled toward the project's own data and
    gradient-boosted trees written for this plugin; the one with the smaller error on its own past
    answers is used. A new project is answered from a shipped prior (numbers per role only).
  - An estimate steers anything only after 50 of its answers were checked, it beats the typical value,
    and its cautious figure holds; until then it is shown with "Estimates can be wrong until the studio
    has more real data from this project". It is taken out of use again if it degrades.
  - Once trusted: `next` orders tasks of equal severity and priority by waiting work freed per expected
    minute and prints a `BUDGET N`; one launch in ten keeps the fixed rules for comparison.
  - The first launch after the upgrade reads the project's earlier worker transcripts in the background.
  - Dashboard: a Learning panel (what is estimated, by which method, how it scores over time, the latest
    estimates beside what happened) and the estimate in each worker's details.
- **1.16.3** (a release is not a task; cleanup does not ask for the user)
  - `block --for release` is gone: the user calls a release, and it is never a scope row or a task.
  - `nice ID --cleanup` makes an S3 that only removes what is unused nice to have and takes it off the
    user's list; the release manager does all of them in one pass. A nice-to-have item cannot be blocked
    and is not counted as blocked on the user.
- **1.16.2** (dashboard: compact workers, finish estimates)
  - One line per worker, with a strip of its tool calls over the last 30 minutes; select a worker to open
    its goal, requests, budget and latest calls in place.
  - Each milestone, the open findings and all open work get an estimate of when they reach zero, from a
    replay of the net change of the last working days; it says so when the pile is not shrinking.
- **1.16.1** (idle workers)
  - A returned worker was listed as idle whenever another worker was still running. Only a background
    run of its own keeps a worker idle, and for 30 minutes at most.
  - The Workers table lists who is at work; returned workers sit in a collapsed section below it.
- **1.16.0** (dashboard: what needs you, what changed, how long)
  - A banner that stays in view, the tab title and an opt-in desktop notification for tasks blocked on
    the user; nothing else interrupts.
  - A row that changed flashes; the page and the activity list keep their place while they update.
  - Ages on blockers, waiting and running work, marked when longer than 85 in 100 past items took.
  - Six headline figures with trend lines; scope and next-up share a column beside blockers.
  - Select a task number, a worker or a figure for a side panel: checks, notes, dependencies, history,
    latest tool calls. `/` filters every row; Esc closes.
  - The same tool call repeated is one entry with a count, and five in a row is listed as stalled.
  - Cumulative flow and ageing-work charts replace the hourly bars.
- **1.15.3** (dashboard order)
  - Workers and the timeline sit above scope and blockers.
- **1.15.2** (dashboard tooltips)
  - The hover pop-up on the dashboard's charts showed `[object HTMLDivElement]` instead of its rows.
- **1.15.1** (milestones on existing rows)
  - `row milestone NAME [KEY ...]` sets the milestone of scope rows already in the ledger (no KEY:
    every row that has none). The dashboard groups scope by it; rows added before had none.
- **1.15.0** (live dashboard)
  - `scripts/dashboard.py` and `dashboard.html`: a local page, pushed over server-sent events, with
    the ledger, blockers, workers, engine runs, recent items and flow metrics. Started by the
    SessionStart hook (`GAME_STUDIO_DASHBOARD=off` turns that off).
  - `ledger.py` logs opened items, status changes and check results to `ledger.db.events`; the
    gate logs worker launches, worker stops (new `SubagentStop` hook) and engine runs.
  - `gate.sh` now also passes shell commands that name the engine or a launcher script to `gate.py`.
- **1.14.0** (Lean models as regression referees; checks a worker can pass alone)
  - `proven-rules.md` names two purposes for a Lean model. The default, a regression referee, may
    follow today's code where the design doc is silent, and is done on four checks its own worker
    can pass: build, 0 disagreements on fixed seeds, a changed answer fails the run, and the
    regular gate runs it. Doc gaps are one S3 finding per rule set that holds nothing. State
    machines are compared as operation sequences, state by state.
  - The coordinator writes no check that needs another task's verdict or another artefact being
    complete.
- **1.13.2** (fewer questions for the user)
  - A review of a third-generation item is created as its own task. Before, the ledger folded it
    onto the chain's first task and the launch gate then refused it.
  - The coordinator no longer asks the user to rule on nice-to-have items, on checks, or on
    findings whose checks already passed.
- **1.13.1** (`next` lists the best task first)
  - Within a priority, `next` puts first the task that frees the most waiting work and shows the
    count (`P2 frees 63`).
- **1.13.0** (review and fix loops that converge)
  - Measured on a live project: 1 of 65 reviews had the shape that files its S2/S3 findings as nice
    to have, findings bred findings, and checks were replaced 494 times.
  - The launch gate refuses a review that is not its own task made with `--from X --after X`, and
    refuses nice-to-have work while work that holds a row can launch.
  - `finding --check`: an S2/S3 finding from a task that names no check is nice to have. `finding`
    lists what is already open on the row, and `dup ID --of ID` closes a copy.
  - After three reviews of one first task and its follow-ups, further S2/S3 findings are nice to
    have and the pile needs a root-cause brief. A pile of 20 or more follow-ups with 5 open needs
    one too.
  - `check replace` is refused after two different rulings on one task.
  - A queued parent closes with its last follow-up when its checks had passed. `status` shows
    holding work opened and closed today.
  - Reviewer and coordinator prompts: one finding per root cause, lower severity when torn, a fixed
    list of what is not reported.
- **1.12.2** (workers load the skills their brief names)
  - On 1.12.1 briefs named skills, but only 2 of 8 workers loaded them. The rule is now the first
    paragraph of every Skill-enabled role prompt, the SKILLS line must sit in the first lines of
    the brief (the launch gate refuses it lower down), and when a worker reports back the
    coordinator is told which named skills it never loaded.
  - `python scripts/smoke_skills.py [role ...]` runs roles headless from the checkout with a tiny
    brief and reports whether each one loads the named skill first. No studio session needed.

- **1.12.1** (briefs must name their skills)
  - In the first sessions on 1.12.0 the coordinator wrote briefs without a SKILLS line, so no
    worker loaded a bundled skill. The rule is now in the coordinator's own prompt, and the launch
    gate refuses a brief for a Skill-enabled role that has no `SKILLS:` line (`SKILLS: none
    (reason)` is accepted) or names a `game-studio:` skill that does not exist.

- **1.12.0** (domain skills are bundled)
  - 122 third-party skills ship with the plugin under `vendor/`, registered as
    `game-studio:<name>`: GodotPrompter (58), blender-skills (28), awesome-gamedev-agent-skills
    (35) and blender-production (1). Sources, commits, licences and changes are in
    `THIRD_PARTY_NOTICES.md`; `scripts/vendor_skills.py` rebuilds them from `vendor/sources.json`.
  - New `references/skill-catalogue.md` indexes them by chunk type; the brief's SKILLS line is
    filled from it.
  - `prep` gets the Skill tool. Only `surveyor`, `knowledge-keeper` and `coordinator-helper` have
    none.
  - The Codex adapter installs a pointer for every bundled skill, under its bare name.

- **1.11.0** (workers can load installed domain skills again)
  - `feature-dev`, `ui-dev`, `visual-review`, `balance`, `integration`, `qa`, `art-owner`,
    `audio-gen`, `asset-gen`, `designer` and `release-manager` get the Skill tool back (removed in
    1.7.0). The studio skill is still not preloaded.
  - Worker briefs gain a SKILLS line: the coordinator names one or two installed domain skills
    (for example an engine plugin's UI or shader skill) and the worker loads only those.

- **1.10.2** (a failed review is never blocked on the user)
  - `block` needs `--for licence|reserved|access` (since 1.16.3; a release is never a task) and is refused without it. After a
    diagnosis and one more failed pass, a top-tier designer's final ruling ends the item: one
    different approach, or the best version stands and the failing check is replaced, naming what
    was given up; the report lists it. Stop rules never end "goes to the user".
  - `next` prints `not converging:` for an open task whose checks were replaced 5 times or more;
    a launch under it is refused unless the brief has a `ROOT CAUSE:` line.
  - The nice-to-have message says a regression is S0 or S1.
- **1.10.1** (design choices are never put to the user)
  - The designer decides every open point from the existing design docs; a protected design
    decision is kept, never reopened. The coordinator asks the user only about releases, licence
    gates and what `project.md` reserves by name.
- **1.10.0** (chains of "improvements" stop)
  - Nice to have: an S2/S3 finding recorded from a review task (run by `visual-review`, created
    with `add --from X --after X`), or past 10 follow-ups on its first
    task, is listed last and holds neither its row nor its task. The ledger decides, never a
    worker; S0/S1 are never nice to have. `status` ends with `nice to have: N`.
  - A review's verdict goes on the built task's checks: `check fail` on a done task opens it again
    instead of a new finding being written.
  - `next` prints `not converging:` for a first task with 5 or more follow-ups of which half or
    more are open; a launch under it is refused unless the brief has a `ROOT CAUSE:` line.
  - `nice ID` demotes an open S2/S3 finding of a pile past 10 follow-ups; `confirm ID --by TASK`
    promotes a nice-to-have finding that a second, different task also reported.
  - New reference `proven-rules.md`: invariants over many seeds for code with one exact right
    answer, and a Lean model as referee where the project sets Lean up.
- **1.9.6** (a task with open defects is not done)
  - `done` is refused while an S0-S2 finding recorded `--from` the task is open, the same as for
    a follow-up task. S3 findings and items made to wait for the task (`--after`) do not hold it.
- **1.9.5** (acceptance checks: done is shown, not declared)
  - Every task carries acceptance checks, written before work starts (`add --check`, `check add`).
    The ledger gate refuses a launch for a task with none.
  - Workers record each check (`check pass --evidence`, `check fail`); `done` is refused until
    every check has passed. Checks are never edited or deleted, only replaced with a reason.
  - A follow-up folded back onto its chain's first task becomes a new check on that task.
- **1.9.4** (tasks get finished, not passed on)
  - Every finding names the task it came out of (`finding --from ID`, required; `add --from ID`).
  - `done` is refused while a follow-up task of the same work is open: finish it, or `requeue`
    the one task with what remains.
  - A third generation of follow-ups is not a new item: it is written on the first task of its
    chain, which opens again, so a fix, re-check, new-miss chain cannot run on forever.
  - `status` ends with `today: N opened, M closed`.
- **1.9.3** (broken dependencies are reported and fixed from the command line)
  - `ledger.py next` and `audit` end with a `broken dependency:` line, with its fix, for every
    dependency on a task that is gone, blocked on the user or deferred, every loop, and a queue
    where nothing can launch. New `rewire OLD NEW` moves every waiter in one step, all or none;
    `dep --drop` now removes a dependency on a task that no longer exists.
  - Fix: a lost `ledger.db` could not be rebuilt from `ledger.sql` once any task had a
    dependency, and the failed rebuild left an empty database behind.
- **1.9.2** (from 11 sessions and 1,482 worker runs since 1.8.0)
  - Waiting: long runs start in the background and the worker goes idle until the exit
    notification, with no polling (the prompt cache lives an hour, so idling is free). Blocking
    waits, for when nothing of the worker's own will exit, go up to 590 s. On a runtime with a
    5-minute cache the old 270 s chunks were cheaper for waits of 5 to 45 minutes.
  - Engine-cap warning only on commands that start the engine (new option `engine_launchers`);
    it used to fire on every shell call while the cap was reached. The coordinator sizes
    engine-heavy workers to the engine cap and fills the other slots with no-engine work.
  - Pause lets running workers finish; `/game-studio:studio-pause now` stops them at once.
  - Designer: the top tier is for design many workers build on; narrow rulings run on the
    strongest tier and are short.
  - Scripts go in files (inline heredoc and `-c` scripts broke on quotes), worker reports are
    capped at about 1,500 characters, and the two per-worker hook reminders are a third the size.

- **1.9.1** (the ledger is enforced, not only asked for)
  - Ledger gate hook: no worker launch without an open ledger task in its brief; the queue doc
    cannot grow past 10 KB; shell commands cannot rewrite an existing `.md` doc. Launched tasks
    are marked running automatically. Option `enforce_ledger` (`block` by default).
  - `ledger.py audit`: finished work still marked running, and handoffs with no ledger task.
- **1.9.0** (planning rethink after a session that lost its plan file and made little progress)
  - Work ledger in SQLite (`scripts/ledger.py`): scope rows, tasks and findings, with task
    priorities and dependencies; the percentage is computed, never typed. The queue doc keeps only user directions, the PAUSED block and
    the pending lists; plan docs hold scope and design, and rulings go to the decision log.
  - Findings are scope: a gap a worker finds is a ledger finding on its scope row and keeps the
    row open. The "polish list", "accept with follow-ups" and "Below bar" parking are gone;
    only the user defers work.
  - Git: `ledger.py snapshot` (local commit) at resume, pause and after every accepted batch,
    with a reminder hook when uncommitted work is over an hour old.
  - Docs are edited with the Edit tool only; scripts that write a file write a temporary file
    and rename it.
  - Token use: no coordinator reply when nothing changed, acceptance reviews batched on the mid
    tier (`visual-review` default is now `sonnet`; `opus` needs a CHUNK MODEL reason), and a
    lower example worker cap.

- **1.8.0** (game design on the top tier, from the Alpha 0.6 sessions)
  - New `designer` role, default `fable` (`gpt-6-astra` in Codex): mechanics, combat rules,
    progression, economy, endgame, encounter rules, scope plans and design critiques. Its
    deliverable has fixed parts: numbered proposals with evidence and cost, decisions, open
    questions for the user, gaps to the milestone and a build plan.
  - Design decisions belong to the designer or the user: the coordinator no longer rules on
    them inline, and implementers report a missing design call instead of shipping a guess.
  - Codex adapter installs 15 worker roles.
  - Quality without the user: the user no longer reviews boards. Visual work is accepted by an
    independent `visual-review` acceptance review against the project's reference set
    (`project.md` "Quality bar"), and a milestone is done only after a fresh-save player walk.
  - Locked criteria need a positive control (a known-good image must pass) and are versioned,
    never closed failing. Two failed passes on one item force a diagnosis before a third; a
    failure after that parks the item on a "Below bar" list instead of looping.
  - Probe validity: no bug report or tuning change from a bot that does not play like a player.
  - Queue doc stays a queue: launches tag the item's line, and session start warns when the doc
    passes 30 KB. After a compaction every launch is checked against finished and live work.
  - `<max_workers>` in `project.md`; caps and worker rules cannot be loosened in a brief;
    questions no longer block the loop.
  - Hooks: reminder when a launch above the role default has no CHUNK MODEL reason, and a
    warning on recursive deletes.

- **1.7.0** (token efficiency, from an analysis of 2,046 worker runs)
  - Workers no longer preload the skill and lose the Skill and Monitor tools: a smaller prompt on
    every call. Briefs for role agents paste only the project's "Worker hard limits" and name the
    skill directory.
  - Wait rule replaced: blocking chunks of at most 270 s on a done-condition (the prompt cache
    lives 5 minutes); idle waits only beyond about 45 minutes. The shell hook warns on long bare
    sleeps and idle echoes.
  - New worker rules: batch independent lookups in one message, keep run output in log files,
    an image budget, and a budget of about 80 tool calls with a PARTIAL handoff beyond it.
  - Routing: a model above the role default needs a reason in the brief; surveyor and
    knowledge-keeper run at low effort.
  - Coordinator: one queue Edit per review, vault updates batched through a "Vault pending" list,
    a fresh session at the first compaction, and a session-start warning when the project
    instruction file exceeds 10 KB.

- **1.6.0** (fixes from a month of real studio sessions)
  - Codex tiers are now Luna, Terra, Sol, Astra (cheapest to top); Sol and Astra each moved up one tier.
  - Top model tier: `fable` in Claude and `gpt-6-astra` in Codex, for the hardest chunks only (a documented strongest-tier
    failure, or foundational design many workers build on). No role defaults to it.
  - Claude-facing text names tiers, not Codex models; the coordinator prompt no longer opens with
    Codex instructions.
  - Engine-cap hook counts one Windows engine run once (skips the `_console` launcher).
  - Queue starvation and stalls: new worker-return hook (review, refill every free slot, stall
    check), launch-time reminder to fill remaining slots, `<stall_minutes>` in `project.md`.
  - Worker rules: stop only recorded process IDs, own runs until they exit, wait without polling,
    start the handoff early, "all" means all with exclusions listed.
  - The queue doc holds open work only: accepted items are deleted, not annotated.
  - Main-session guidance: strongest tier for the coordinator, one session per goal, and a
    reminder after each compaction to move to a fresh session at the next quiet point.

- **1.5.0**
  - Knowledge vault: absorbed llm-wiki method (MIT, attributed) as `references/knowledge-vault.md`
    with no external plugin dependency — Obsidian layout, query-first enforcement in the core
    skill, worker rules, brief and review templates, and the knowledge-keeper role.
  - New command `studio-setup-wiki`: phased, resumable, gated one-time sweep of all in-scope
    docs, external-source ingest to immutable `raw/`, compile to cross-linked wiki pages with
    source-path and source-hash frontmatter, lint and smoke-query proof, then incremental sync.
  - New deterministic `scripts/wiki-lint.py` (stdlib only) and tests: dead links, orphans,
    index drift, stale pages, missing gaps sections, contradiction warnings and source-hash
    drift, with `--fix` for stubs and missing sections. Repo docs are never copied into `raw/`;
    qmd is used only if already installed, never installed; vault git commits only if the
    vault is already tracked; workers never delete a vault.
  - Codex adapter now installs 7 skill pointers (game-studio plus six commands); worker count
    stays at 14.

- **1.4.0**
  - Local generation pipelines: ComfyUI topology with a single GPU slot, MCP and reusable REST
    batch routes, licence gating (`licences.md`) and a mandatory per-asset manifest; references
    for image/textures, 3D models and audio generation, plus the gated, resumable
    `studio-setup-assets` setup command and templates for manifests and audits.
  - Two new worker roles, `asset-gen` and `audio-gen` (14 Codex worker roles in total).
  - Design guides as references: audio design, skill animation identity, boss encounters and
    the fun profile, wired into the QA layers, the art workflow and release readiness
    (licence manifest audit).
  - Contradiction fixes: the lean-workflow ban on provenance manifests now excepts the
    generated-asset manifest; authorised generation batches are production work, not test
    sweeps; ComfyUI jobs are bounded by the slot lease and `<batch_cap>`, not engine-run caps.

- **1.3.0**
  - Codex project adapter: 12 native worker roles, skill discovery and coordinator activation.
  - Self-contained spawn-request composer with Luna/Sol/Astra routing and correct fork modes.
  - Resource preflight and atomic exclusive-tool/shared-source leases.
  - Documented runtime permissions, hook and concurrency limits; installer and lease regression checks.

- **1.2.0**
  - Disk budget: an evidence budget per task, pruning at handoff and a free-disk check before
    launches (`<evidence_budget>`, `<min_free_disk>` in `project.md`).
  - `project.md` "Worker hard limits" section, pasted into every brief after the skill's hard
    limits, so project rules never need a forked copy of the skill.
  - Atomic asset promotion (export and import metadata together, imported at once).
  - Locking criteria on deterministic captures: a natural-variance probe pair in every before
    set, thresholds from measured noise, references never rebuilt from after pixels.
  - Deterministic capture recipe, one-off engine refresh after class or asset changes, run caps
    stated as numbers in every brief.
  - Includes the routing by current chunk complexity across Codex and Claude, which shipped
    without a version bump after 1.1.0.
- **1.1.0** Coordinator main-session agent and delegation check.

## License

MIT, see `LICENSE`. The bundled skills under `vendor/` keep their own licences (MIT and
Apache-2.0); see `THIRD_PARTY_NOTICES.md`.
