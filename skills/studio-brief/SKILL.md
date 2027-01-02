---
name: studio-brief
description: Write a self-contained worker brief for one task from the game-studio worker-brief template, choosing the role agent and model tier. Use before launching any studio worker.
argument-hint: "<role> <task>"
---

# Write a worker brief

For `worker_workspace` `worktree`, follow [Git worktrees](../game-studio/references/worktrees.md)
first. Reserve native assignments before launch and include the generated tree instructions.

Coordinator (or `game-studio:coordinator-helper`). Follows section 15 of the `game-studio` skill
(`${CLAUDE_PLUGIN_ROOT}/skills/game-studio/SKILL.md`).

1. Select the active runtime using the game-studio skill's "Runtime model mapping". In Claude, pick the role and its agent: `game-studio:feature-dev`, `ui-dev`, `art-owner`, `asset-gen`, `audio-gen`, `prep`,
   `integration`, `qa`, `balance`, `visual-review`, `knowledge-keeper`, `release-manager`,
   `surveyor`, `designer` or `coordinator-helper` (definitions in
   `${CLAUDE_PLUGIN_ROOT}/skills/game-studio/references/roles.md`). Choose the current chunk's complexity, never simply retain the role default;
   pass the mapped runtime `model` on every launch and record the concrete reason. In Codex,
   use a self-contained role brief with `collaboration.spawn_agent`, not Claude agent identifiers.
2. Fill `${CLAUDE_PLUGIN_ROOT}/skills/game-studio/templates/worker-brief.md` in as the Agent prompt
   (the coordinator does not save briefs to disk; a worker writes any brief file) and fill every `<...>`
   from `project.md`, the ledger task (`show ID`), the decision log, prior handoffs and recorded
   before-data. The worker sees none of your conversation: paths, decisions and limits go in the brief.
3. For repairs, distinguish protected contracts from editable choices and assign the sources
   needed for the fix together. Allow source overlap in isolated worktrees. Name the exclusive-tool slot for an
   art owner ("owner, slot X") or state that the worker owns none.
4. Evidence folder: `<evidence_dir>/<stream>/<task>/` (from project.md; plugin option `evidence_dir`).
5. Claude role agents carry the hard limits and read the "Worker hard limits" section of `project.md`
   themselves: paste neither. For a Codex or general-purpose launch paste both that section and the
   "Hard limits" block from `${CLAUDE_PLUGIN_ROOT}/skills/game-studio/references/worker-rules.md`.
   Set SKILL DIR to `${CLAUDE_PLUGIN_ROOT}/skills/game-studio` and name the outcome and start points.
   Writers run their own affected tests, proofs and live checks. State the outcome and
   dependencies. Do not prohibit verification because shared tools are busy. Queue the work.
   In `milestone` plan one integration verifier `--after` the builders.
   `VERIFY: batch ID` and ask for READY with changed paths and affected checks. Give the
   verifier or sole owner the actual focused checks, one run per compatible setup at the
   integrated checkpoint. Keep mandatory prerequisites. Set `LONG RUNS: none` except for
   final checks on a finished build or a sweep requested by the user.
   Use `SKILLS: none (reason)` when project examples suffice. Otherwise name one
   or two domain skills that match the chunk, by exact name (`game-studio:<name>`), picked from
   `${CLAUDE_PLUGIN_ROOT}/skills/game-studio/references/skill-catalogue.md` (the bundled Godot,
   Blender, engine-neutral and problem-solving skills by chunk type) or from another installed plugin; a worker
   loads only the skills its brief names. Do not load a domain skill yourself to paste it into a
   brief. The launch gate refuses a brief without
   the line. Delete the line only for `surveyor`, `knowledge-keeper` and `coordinator-helper`
   (no Skill tool). In Codex and Antigravity the same skills are installed by the adapter
   under their bare names (`godot-ui`).
6. Add the role-specific lines from the template. In Claude, launch with the Agent tool using
   `subagent_type: "game-studio:<role>"`. In Codex, use `collaboration.spawn_agent` with `task_name`,
   `message`, the mapped `model`, and `fork_turns: "none"` for a fresh worker. In Antigravity, invoke the
   custom subagent `game-studio-<role>` and run `ledger.py start <id>` yourself after the launch. Set the LEDGER line (the command printed at session start, the task ID and its scope row); the launch is refused without it, and the task is marked running automatically.

Return the brief text (or launch it, if asked to).
