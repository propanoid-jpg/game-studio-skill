# Antigravity adapter

Use this reference when the studio runs in Google Antigravity (the `agy` CLI or the app). The
process, the ledger and the evidence folders are the same as in Claude Code and
Codex, so a session started with `agy` in the project continues the work the last session left.

## Install

From a persistent clone of this repository (Python 3.11+):

```text
python scripts/codex_adapter.py install --runtime antigravity --project /absolute/path/to/game
```

It writes, inside the project:

| Path | What |
|---|---|
| `.agents/rules/game-studio.md` | always-on rule: the main session is the coordinator, how to resume, how to launch |
| `.agents/agents/game-studio-<role>.md` | 15 custom subagents, one per worker role |
| `.agents/skills/<name>/SKILL.md` | pointers to the studio skills and the bundled domain skills (shared with Codex) |
| `.claude/game-studio/project.md` | only when the project has no studio project file yet (the ledger lives in that folder) |

`AGENTS.md` is not changed. A Codex install can live in the same project; either order works.
Re-run the install after updating or moving the clone: generated files hold its absolute path.
Check by asking the session to list its custom subagents: the 15 `game-studio-<role>` names are
there. `agy agents` printed nothing for workspace agents in agy 1.5.30, so it is not a check.

The rule sends the session to files of this clone, which is outside the workspace, and to
`ledger.py`. An interactive session asks for each permission; approve them. A headless run
(`agy --print`) cannot ask and stops, so give it allow-rules, for example
`--settings '{"permissions":{"allow":["read_file(<clone path>)"]}}'`, plus `command(...)` rules for
the ledger commands.

## Continue the work

Run `agy` from the project root. The rule tells the session to read the studio project file, the
project's `CLAUDE.md`, run `ledger.py status`, and follow the `studio-resume` skill. For running tasks, inspect
`ledger.py show ID` and `codex_adapter.py lease audit --project .`. Verify ownership and worker exit.
Review the evidence before accepting or requeueing your own work. Leave other active sessions alone.

## Launch a worker

Invoke the custom subagent `game-studio-<role>` with a brief filled from
`templates/worker-brief.md`. A subagent starts with a clean context, so the brief must be
self-contained. Workers have no `invoke_subagent` tool; `surveyor` has no edit or write tool.

The model is fixed in the role file. Measured on agy 1.6.1: the field accepts only `inherit`,
`flash_lite`, `flash` and `pro` (an exact model ID or a display name such as `Gemini Helium (High)`
makes the agent undiscoverable), and the `Model` parameter of `invoke_subagent` does not override it.
`flash_lite` runs the older `gemini-3.5-flash-lite`; no role uses it.

| Claude model of the role | Role file | Runs on | Roles |
|---|---|---|---|
| haiku | `flash` | Gemini Hydrogen (high) | surveyor, knowledge-keeper |
| sonnet; opus for feature-dev, ui-dev, visual-review | `pro` | Gemini Helium (xhigh) | feature-dev, ui-dev, integration, prep, qa, visual-review, release-manager, coordinator-helper |
| other opus roles, fable | `inherit` | the session model, one for all five (Neon is opus level, Carbon is fable level) | designer, art-owner, balance, asset-gen, audio-gen |

Neon and Carbon reach a worker only through `inherit`, and all `inherit` roles share the one session
model, so run the session on Gemini Neon or Carbon (`agy --model gemini-4-neon-high`, or `/model`).
In an Orchestrator session (Neon or Carbon) `inherit` workers run on Neon (high). The per-chunk tiers
of the Claude and Codex table do not apply.

## Images

For 2D images (sprites, icons, concept art, UI art) use the built-in subagent `image-generator`
(Nano Banana) instead of the local ComfyUI pipeline. Measured on agy 1.5.30:

- Only the main session can invoke it; a worker's call fails, even with `invoke_subagent` granted.
- It saves a PNG under `~/.gemini/antigravity-cli/brain/<conversation>/`, not in the project, and
  replies with the path. It cannot copy the file.
- A 256x256 request returned 1024x1024 RGBA with a transparent background: the size is not honoured.

So the coordinator generates, then puts the path in the brief of an `asset-gen` or `art-owner` worker,
which copies the file into the project, resizes it, checks the background and updates the asset
manifest with the source `Antigravity image-generator`. Seamless textures, PBR sets, image-to-3D
models and audio have no built-in generator and still use the local pipeline.

## What the hooks do in Claude Code, by hand here

One studio hook runs in Antigravity: `install` adds `game-studio-caps` to `.agents/hooks.json` (other
hooks in that file are kept). Before `run_command` and `invoke_subagent` it runs `codex_adapter.py hook`,
which reads the caps from the studio project file and denies the call at the cap:

- an engine launch (the command names `engine_process` or matches `engine_launchers`) while
  `max_engine_runs` engine runs are live; a Windows `_console` launcher is not counted as a second run;
- a `game-studio-<role>` launch when Antigravity reaches `<max_workers>` including unassigned running tasks.

The project file must carry the numbers in this form: `` `engine_process` Godot ``,
`` `max_engine_runs` 24 ``, optionally ``` `engine_launchers` `run_tests|e2e` ```, and the
`<max_workers>` line of the template. A cap that is not there is not enforced. A launch is an
`invoke_subagent` call whose `TypeName` holds `game-studio-`.

The hook also checks SKILLS, CHUNK MODEL with reason, LEDGER and LONG RUNS from
the worker brief template, including after a checkpoint. Upkeep roles can omit SKILLS
and use `LEDGER: none (reason)`.

In projects with both tools/window_lock.sh and tools/isolated_desktop.py, run windowed Godot
through `bash tools/window_lock.sh run --timeout 240 -- <command and arguments>`.
This includes generated capture scripts. The guard checks direct calls and common script
invocations. It cannot inspect every nested or dynamically constructed launch. Keep headless
checks separate and leave MM_SHOW_WINDOW unset.

On a coordinator's launch the same hook does the work of the Claude Code worker-return hook:

- it refuses the launch once when the tree has changes and the last local commit is over 60 minutes old;
  the reason says to run `ledger.py snapshot`;
- it warns once after 30 minutes of worker silence. Coordinator commands and manage_subagents
  also check every five minutes during activity. While waiting, poll at least every five minutes.
  Retry the interrupted call and inspect the worker and evidence before any requeue.
- it records the finished workers in `ledger.db.runs` (role, model, minutes at work, tool calls, tokens),
  so the estimates learn from Antigravity runs. The tier of a Gemini or GPT worker is the model family
  (`neon`, `helium`, `hydrogen`), not opus or sonnet.

The same reminder comes back after 30 minutes at the earliest, so the repeated launch passes. A fault
in this part lets the launch through.

Checked on agy 1.5.30 (Windows): the hook fires for the coordinator's and for a subagent's commands
(`conversationId` differs from `rootConversationId` in a subagent), a `deny` stops the call, and the model
reads the reason as `tool call denied by pre-tool hook: <reason>`.

The coordinator does the rest itself:

- launch only a ledger task that has an acceptance check, and name it in the brief's `LEDGER` line;
- `ledger.py start <id> --owner <role> --evidence <folder>` right after the launch; the ledger
  records the task as yours by the harness (`ledger.py whoami` must print `antigravity`), and
  tasks marked `@claude` or `@codex` are not yours;
- review the handoff evidence before `ledger.py done <id>`, then refill the slot from `ledger.py next`;
- `codex_adapter.py preflight --project .` before launches (caps and running workers come from the
  project file and the ledger; a flag overrides one) and `codex_adapter.py lease claim|release` for shared
  sources and exclusive tool slots (same commands and lock folder as in [codex.md](codex.md));
- the dashboard is not started; run `python scripts/dashboard.py start --open` from the project if wanted.

## External review (off unless the project file turns it on)

A custom subagent cannot be pinned to a model id: its file takes `inherit`, `flash_lite`, `flash` or `pro` only, and a
role file with a Claude id is not loaded. To have another tool and model do the independent reviews, add
one line to the studio project file:

```
- External review: `external_review` `agy -p {prompt} --model claude-opus-5-5-high --add-dir {project} --add-dir {plugin}`
```

Then the coordinator runs a `visual-review` or `qa` review as

```
python scripts/codex_adapter.py review --project . --role visual-review --task-file <brief> --out <evidence>/review.md
```

The command checks that the line is there, builds the role's brief, starts the tool in an empty folder
(so it loads neither this project's coordinator rule nor its hooks), saves the reply to `--out` and prints
`{"verdict": "PASS"|"FAIL", ...}`. No verdict line in the reply is an error. The coordinator records the
check and files the findings itself. Any CLI tool fits: `{prompt}` marks where it takes its prompt,
`{project}` and `{plugin}` are the two folders it must be able to read. With Claude Code:

```
`external_review` `claude -p {prompt} --model claude-fable-5-2 --tools Read,Glob,Grep --setting-sources project --no-session-persistence --add-dir {project} {plugin}`
```

Checked on agy 1.5.30 and Claude Code (Windows): both commands read the brief and the PNG boards of a
real task and returned a verdict; the agy reviewer ran on `claude-opus-5-5-high`. In agy's print mode a
shell command is refused and ends the run with no reply, so the reviewer only reads. The command sets
`CLAUDE_CODE_DISABLE_CLAUDE_MDS=1` for the tool, so a Claude Code reviewer does not load the user's own
`CLAUDE.md` (checked: with it a persona set there is not seen; a separate `CLAUDE_CONFIG_DIR` loses the sign-in). Not recorded in
`ledger.db.runs`, and not counted by the worker cap.

The coordinator runs on the model the session was started with: `agy --model <id>` (`agy models` lists
the ids, Claude models among them; checked with `claude-sonnet-5-5-medium`). Roles whose file says `model: inherit` run on that model too;
`flash` and `pro` roles stay on Gemini.

## Limits

- Workers get five tools: `read_file`, `edit_file`, `write_file`, `run_command`, `send_message`. The docs
  give no full tool list and do not say what an empty `tools` list means, so MCP tools (Blender, Godot,
  ComfyUI) are not granted. Add their names to `tools:` in the role file when a role needs them; a
  re-install overwrites the edit.
- Checked on agy 1.5.30 (Windows): the rule loads, the 15 subagents and the skills are discovered, a
  session told only "Continue the studio work" ran the resume steps, launched `game-studio-feature-dev`
  on the open ledger task, reviewed its handoff and check log, and closed the task with `ledger.py done`.
  Not checked: several workers at once, leases, and a project with MCP tools.
- Antigravity shares a 20,000-token customization budget across descriptions and rules.
  On agy 1.5.30 the original 150 descriptions left about two dozen skills listed by name only.
  The adapter now shortens domain discovery hints to 160 characters and links the full sources.
  Use `skill-catalogue.md` for selection even if other customizations crowd out a description.

## After compression

After CHECKPOINT, use read_file on the canonical studio SKILL.md, this reference, templates/worker-brief.md and the project configuration. Read every line in chunks of up to 80 lines. The first launch returns a ledger and lease audit. Reconcile it before retrying. The emergency ledger hold command remains available.
