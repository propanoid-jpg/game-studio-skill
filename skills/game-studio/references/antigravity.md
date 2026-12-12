# Antigravity adapter

Use this reference when the studio runs in Google Antigravity (the `agy` CLI or the app). The
process, the ledger, the queue doc and the evidence folders are the same as in Claude Code and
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
project's `CLAUDE.md` and the top of the queue doc, run `ledger.py status`, and follow the `studio-resume` skill. Tasks that the
ledger shows as running belong to a session that has ended: read the evidence folder, then accept or
requeue each one.

## Launch a worker

Invoke the custom subagent `game-studio-<role>` with a brief filled from
`templates/worker-brief.md`. A subagent starts with a clean context, so the brief must be
self-contained. Workers have no `invoke_subagent` tool; `surveyor` has no edit or write tool.

The model is fixed in the role file. Measured on agy 1.5.30: the field accepts only `inherit`, `flash`
and `pro` (an exact model ID makes the agent undiscoverable), and the `Model` parameter of
`invoke_subagent` does not override it.

| Claude model of the role | Role file | Runs on | Roles |
|---|---|---|---|
| haiku | `flash` | Gemini 4 Hydrogen (high) | surveyor, knowledge-keeper |
| sonnet | `pro` | Gemini 4 Hydrogen (xhigh) | feature-dev, ui-dev, integration, prep, qa, visual-review, release-manager, coordinator-helper |
| opus, fable | `inherit` | the session model | designer, art-owner, balance, asset-gen, audio-gen |

Neon and Carbon reach a worker only through `inherit`, so run the session on Gemini 4 Neon or Carbon
(`agy --model gemini-4-neon-high`, or `/model`). In an Orchestrator session `inherit` workers run on
the executor (Hydrogen, high). The per-chunk tiers of the Claude and Codex table do not apply.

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

No studio hook runs in Antigravity. The coordinator does these itself:

- launch only a ledger task that has an acceptance check, and name it in the brief's `LEDGER` line;
- `ledger.py start <id> --owner <role> --evidence <folder>` right after the launch;
- review the handoff evidence before `ledger.py done <id>`, then refill the slot from `ledger.py next`;
- `codex_adapter.py preflight` before launches and `codex_adapter.py lease claim|release` for shared
  sources and exclusive tool slots (same commands and lock folder as in [codex.md](codex.md));
- the dashboard is not started; run `python scripts/dashboard.py start --open` from the project if wanted.

## Limits

- Workers get five tools: `read_file`, `edit_file`, `write_file`, `run_command`, `send_message`. The docs
  give no full tool list and do not say what an empty `tools` list means, so MCP tools (Blender, Godot,
  ComfyUI) are not granted. Add their names to `tools:` in the role file when a role needs them; a
  re-install overwrites the edit.
- Checked on agy 1.5.30 (Windows): the rule loads, the 15 subagents and the skills are discovered, a
  session told only "Continue the studio work" ran the resume steps, launched `game-studio-feature-dev`
  on the open ledger task, reviewed its handoff and check log, and closed the task with `ledger.py done`.
  Not checked: several workers at once, leases, and a project with MCP tools.
- All 129 skill descriptions count toward Antigravity's shared 20,000-token customization budget
  (about half of it). If rules get demoted to pointers, delete unused `.agents/skills/<name>` folders.
