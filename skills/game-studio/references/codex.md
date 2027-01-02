# Codex adapter

Use this reference when running the studio in Codex. The plugin's Claude manifest,
settings and hooks remain Claude-specific. The adapter uses the same canonical roles,
worker rules and templates; it does not require an API key or an MCP orchestration server.

## Install and update

Requires Python 3.11+ and a persistent plugin clone. Run from that clone:

```text
python scripts/codex_adapter.py install --project /absolute/path/to/game
```

This installs 15 standalone role files into the project's .codex/agents/, skill pointers into
.agents/skills/ (the studio's eight and one per bundled domain skill, under bare names: a brief's
`game-studio:godot-ui` is `godot-ui` in Codex), and a managed coordinator block in AGENTS.md. Existing unrelated instructions
are preserved; unmanaged destination collisions fail before writing. Re-running updates adapter
files and its block. The installer does not edit global Codex configuration or permissions.
Generated pointers use the clone's absolute path: keep the clone available and rerun installation
after moving it or updating the plugin. Install only in projects where studio coordination is wanted.

For roles that require skills first, a runtime without the Skill tool reads each named
`.agents/skills/<bare-name>/SKILL.md` pointer and its canonical source before other work;
`SKILLS: none` loads none. Without an installed pointer, use the clone's `skills/` directory
and the skill paths in `.claude-plugin/plugin.json` to find the source. Claude's original
registered Skill calls remain unchanged.

Fill .codex/game-studio/project.md if the installer created it. An existing Claude studio project
file is reused instead. Read paths in this order: .codex/game-studio/project.md,
.claude/game-studio/project.md, .claude/skills/game-studio/project.md. Keep the queue, evidence
locations, numeric caps and worker hard limits configured before starting work.

To allow up to 12 native workers in a trusted project with sufficient personal and
global caps, run `python scripts/codex_adapter.py install --project PATH --codex-workers 12`.
This sets `agents.enabled` and `agents.max_concurrent_threads_per_session` in the project's
`.codex/config.toml`. This public count excludes the director. Omit the option to leave
configuration untouched. Resolve conflicting project values explicitly. Keep the director's
model and reasoning setting. Check the host's actual capacity after starting a fresh session.

Review new or changed project hooks with `/hooks` in the Codex CLI from the game root.
The host skips any hook pending trust. Keep the manual director loop active in T3 as well.
Restart Codex and confirm discovery of game-studio-feature-dev, game-studio-surveyor and the
other roles. The two generation roles (`asset-gen`, `audio-gen`) install the same way; in Codex
they hold the ComfyUI/GPU slot with an adapter lease (resource name from `project.md`) and use
the MCP route or the REST batch script with whatever tools the runtime exposes. Standalone .codex/agents/*.toml is the current documented format. Older clients
may need an update; do not silently claim that native roles loaded. See
https://learn.chatgpt.com/docs/agent-configuration/subagents for current discovery and controls.

## Launch and review

Explicitly delegate independent work in parallel for Studio and Hybrid goals, including
Astra Persistent sessions. Use the [director loop](hybrid.md#codex-director-loop) at
selection, after each return and before waiting. Keep Studio's mandatory delegation
rules when in Studio mode. In T3 also follow [studio-t3](../../studio-t3/SKILL.md).

Select `ledger.py refill --goal ID` or `refill --row KEY` with the authorised scope.
Use `ledger.py reserve 42=feature-dev 43=ui-dev` for a native group, or `start 42
--owner feature-dev --execution delegated` for one worker. Use the exact returned
`task_ID_TOKEN` as `task_name` once. On confirmed final delivery use `ledger.py returned
NAME [NAME ...]` and act on the updated plan. With no session ID, run `start` per worker
and repeat `refill` manually. T3-managed workers use `prepare` and `finish` exclusively.
At handoff run `estimate.py codex .claude/game-studio CODEX_SESSIONS` from the game root
with the local Codex sessions directory. See [tools](tools.md) for coverage and recovery.

Use a named custom role when the exposed launch API supports it. The generated names are
 game-studio-<role>, with no Claude namespace colon. Keep the coordinator's session model.
Generated profiles deliberately omit model and effort: explicit current-chunk routing must
remain effective rather than being overridden by a fixed profile model.

If the launch tool has no agent-type field, fill templates/worker-brief.md and compose its
self-contained message with the adapter:

```text
python scripts/codex_adapter.py brief --project /absolute/path/to/game --role feature-dev --tier medium --task-name task_42_TOKEN --task-file /absolute/path/to/filled-brief.txt
```

The result is JSON for collaboration.spawn_agent: task_name, fork_turns="none", model and message.
The message embeds role instructions, canonical worker rules, project settings and the task brief.
The adapter prints a request; the coordinator invokes the available spawn tool. It does not create
agents through a shell or send messages by itself. Only "none" and "all" are supported fork modes
in this collaboration API. Choose light (gpt-6-luna), medium (gpt-6.1-terra), complex
(gpt-6.2-sol) or, for game design (the designer role) and the hardest chunks only, hardest (gpt-6.3-astra) per current chunk. Check the available model list; report unavailable models rather
than substituting silently. Respect actual runtime concurrency, including the coordinator slot.

Record returned worker IDs and ownership in the queue. Use the available agent messaging, wait,
follow-up and interrupt tools to steer workers. Interrupting a turn does not necessarily free its
thread slot: consult live status and supported close controls before refilling. Workers never delegate
their work or grant approval. The sole advisory child is the [T3 Carbon consultation](../../studio-t3/SKILL.md#worker-advice).
Follow [batch verification](qa.md#batch-verification).
Stage READY changes for one verifier after worker exit. Use templates/review-checklist.md
at acceptance. Release ownership after work has stopped.
A native surveyor requests a read-only sandbox and returns its handoff in the agent reply; it
cannot persist handoff.txt. Assign a writer when the queue needs a saved copy.

## Resource checks and ownership

Before a launch, use project-configured numeric limits, bounded by the runtime's actual cap:

```text
python scripts/codex_adapter.py preflight --project /absolute/path/to/game --min-free-gib 5 --max-workers 3 --active-workers 1 --engine-process godot --max-engine-runs 10
python scripts/codex_adapter.py lease claim --project /absolute/path/to/game --resource blender:slot_c --owner art_task_1 --task 1
python scripts/codex_adapter.py lease release --project /absolute/path/to/game --resource blender:slot_c --owner art_task_1
```

The numbers above are examples; use project values. A cap flag that is left out takes the number in the
studio project file (`<max_workers>`, `` `max_engine_runs` N ``, `` `engine_process` name ``), and
`--active-workers` the coordinator's occupied slots plus unassigned running tasks. Direct
work and verified returns awaiting review do not consume slots. Preflight returns a failing exit status when
a cap is reached or disk is low. Check machine load separately with available read-only tools.
Pass current live worker counts; preflight does not query the host agent registry. Engine counting
is an advisory snapshot, not an atomic reservation. Check per-worker timeouts, evidence budgets,
isolated user-data directories, and off-screen window requirements in every brief and review.

Leases use atomic directory creation and reject a second claimant. Claim every exclusive tool and
shared source before launch, using the same resource spelling across all coordinators. Use a resolved
absolute source path for file resources (case-normalized on case-insensitive filesystems). A lease
only coordinates participants using this adapter; it cannot block Blender or arbitrary file writes.
For Blender slots A-H on ports 9876-9883, use `blender:slot_a` through `blender:slot_h`.
For example, slot C uses `blender:slot_c` (port 9878). The adapter accepts `blender-slot-C`
and `blender_slot_9878` and stores the canonical name for new claims. Use the resource and
owner from `lease list` to release an existing record. The alias used for a new claim also
works for its owner. If an exact legacy record exists, its recorded owner takes precedence.
Never expire a lease automatically: after a crash, inspect live workers and unsaved work, then use
the recorded owner to release it. Temporary leases live in .codex/game-studio/locks/; exclude that
folder from version control in the target game project.

## Enforcement boundaries

Claude tool allowlists and hook events are not translated into invented Codex settings. The native
surveyor profile requests sandbox_mode="read-only"; parent runtime overrides can still affect
permissions, so confirm effective behavior. Other roles inherit current runtime permissions.
Available tools, MCP connections, approvals and sandbox controls remain host-owned. The art worker
uses only its assigned server/slot, even if other connectors are visible.

With trusted [Codex hooks](https://learn.chatgpt.com/docs/hooks), PreToolUse checks native
reservations and holds. SubagentStop marks
a possible return, never frees a slot or continues a child. Only a director with an
explicit `refill` scope gets a reminder before an early wait or stop. `--peek` never arms
one. Interrupt and a new user prompt clear the scope. Re-select after resuming. Hooks do
not start agents or enforce the engine cap. If hooks are unavailable, follow the loop manually.

## After compression

The project SessionStart hook on compact reloads the full studio skill, this reference, the worker brief template and the project configuration. Review the attached ledger and lease audit before launching workers. Check /hooks if this context is missing.
