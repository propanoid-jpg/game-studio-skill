# Bundled domain skills

The plugin bundles third-party domain skills (sources, commits and licences: `THIRD_PARTY_NOTICES.md`
at the plugin root). This page is the index: the session's skill listing drops descriptions when
many skills are installed, so pick from here, not from the listing.

For routine work use `SKILLS: none (local example covers the fix)`. Name one skill for a
concrete gap in technique, tooling or evidence. Add a second only for a distinct gap.
See the [per-skill review](skill-audit.md). Treat recipes and sample numbers as examples.
Verify version-sensitive advice locally. Skip requests for user interaction, extra
deliverables or unassigned edits. Preserve permissions and safety checks.

- The coordinator names one or two on the brief's SKILLS line, as `game-studio:<name>`. A worker
  loads only the skills its brief names. Pick by the chunk, not by the role title.
- A domain skill gives engine or tool technique. The project's own docs, decisions and worker rules
  win wherever they differ.
- Godot has two families. Prefer the first-listed name in each row; the `godot-*` name after it
  is a second source on the same topic, useful when the first does not cover the question.
- Engine-neutral skills apply to any engine. Godot and Blender skills apply only when the project
  uses that tool.
- The problem-solving skills are methods, not tool technique: name one when a chunk is stuck on a
  trade-off, a root cause or a design that is too heavy, next to at most one tool skill.
- Skills marked (session) ask the user questions. They are for a user-driven main session, never
  for a worker brief, and never a way to put design choices to the user.

## Code and systems (feature-dev, integration, qa, balance)

| Chunk | Godot | Engine-neutral |
| --- | --- | --- |
| GDScript style and idioms | `gdscript-patterns`, `gdscript-advanced`, `godot-gdscript` | |
| C# | `csharp-godot`, `csharp-signals`, `godot-csharp` | |
| Scene tree, composition | `scene-organization`, `component-system`, `godot-nodes-scenes` | |
| Signals, events, dependencies | `event-bus`, `dependency-injection`, `godot-signals-groups` | |
| Data containers | `resource-pattern`, `godot-resources` | |
| State machines | `state-machine` | |
| Player movement | `player-controller`, `godot-2d-movement` | |
| Input | `input-handling` | `input-systems` |
| Physics, collision | `physics-system`, `godot-physics` | `physics-tuning` |
| Cameras | `camera-system`, `phantom-camera` (addon) | `camera-systems` |
| Abilities, buffs, stats | `ability-system` | `rpg` |
| Inventory | `inventory-system` | |
| Save and load | `save-load` | `save-systems` |
| Enemy and NPC AI | `ai-navigation`, `beehave` (addon), `limboai` (addon) | `game-ai`, `ai-behavior-trees-utility-ai` |
| Procedural generation | `procedural-generation` | `procedural-gen` |
| Dialogue | `dialogue-system`, `dialogue-manager` (addon) | `dialogue-systems` |
| Point-and-click adventure | `popochiu` (addon) | |
| 2D: tile maps, parallax, lights | `2d-essentials`, `godot-tilemap` | |
| Game math | `math-essentials` | |
| Threads | `multithreading` | |
| Multiplayer | `multiplayer-basics`, `multiplayer-sync`, `dedicated-server`, `godot-multiplayer` | |
| Web APIs and backends | `web-services` | |
| Localization | `localization` | |
| Editor plugins, native extensions | `addon-development`, `gdextension` | |
| XR | `xr-development` | |
| New project scaffold | `godot-project-setup` | |

## Tests, debugging, review, performance (qa, integration, feature-dev, review)

| Chunk | Godot | Engine-neutral |
| --- | --- | --- |
| Writing and running tests | `godot-testing`, `godot-gdscript-headless-testing` | |
| Debugging | `godot-debugging` | |
| Code review | `godot-code-review` | |
| Frame rate, memory | `godot-optimization` | `performance-optimization` |

## UI (ui-dev)

| Chunk | Godot | Engine-neutral |
| --- | --- | --- |
| Menus, Control layout, themes | `godot-ui`, `godot-ui-control` | `game-ui-ux` |
| HUD | `hud-system` | `game-ui-ux` |
| Resolutions, scaling | `responsive-ui` | |
| UI motion | `tween-animation` | `game-feel` |

## Presentation: shaders, VFX, animation, audio (visual-review, feature-dev, audio-gen)

| Chunk | Godot | Engine-neutral |
| --- | --- | --- |
| Shaders | `shader-basics`, `godot-shaders` | `shader-programming` |
| Particles and VFX | `particles-vfx` | `game-feel` |
| 3D lighting, materials, environment | `3d-essentials`, `godot-3d-essentials` | |
| Renderer choice, frame budget | `rendering-pipeline` | |
| Animation players, trees, tweens | `animation-system`, `tween-animation`, `godot-animation` | |
| Audio buses, players, mixing | `audio-system`, `godot-audio` | `audio-design` |
| Asset import settings | `assets-pipeline` | |

## Design (designer, balance)

Engine-neutral: `game-feel`, `level-design`, `rpg`, `roguelike`, `fps-shooter`, `survival-crafting`,
`game-ai`, `audio-design`, `game-ui-ux`, `camera-systems`.

(session) `godot-brainstorming`, `godot-grill`, `godot-mentor`.

## Problem solving: trade-offs, root causes, simplification (designer, balance, feature-dev, integration, qa)

Engine-neutral methods from TRIZ. Upstream they are dialogues with a user; the bundled copies open
with a note that makes a worker run them in one pass and decide by itself. So the brief must carry
what the dialogue would ask for: the system (a mechanic, feature, code path, pipeline or content
set), the problem or goal in one sentence, and the constraints that must hold. The worker returns
the analysis and ranked solution directions in its handoff; who decides does not change.

| Chunk | Skills |
| --- | --- |
| Two requirements pull against each other: improving one worsens the other | `contradiction-solver` |
| One value must be both high and low (fast and slow, dense and readable) | `physical-contradictions` |
| Why a bug, defect or bad playtest result happens | `cause-effect-chain-analysis`; `root-cause-analysis` when the result is a fix plan and report |
| A tangled problem whose causes also do something useful | `root-conflict-analysis` |
| Write down a system and its problem before any analysis | `system-description` |
| What each part of a system does to which other part | `function-analysis`, `function-interaction-analysis`; `function-analysis-advanced` for timing and place |
| Cut parts, scope or cost and keep the function | `trimming`, `interactive-trimming`, `ideality` |
| Solve it with what the game already has | `resource-analysis`, `derivative-resources` |
| Borrow a solution from another game, genre or field | `feature-transfer`, `function-oriented-search` |
| A problem that keeps coming back: prevent, soften, recover | `problem-operator` |
| Where a system is heading across versions | `system-operator` |
| What players value most, where to improve first | `mpv-analysis` |
| A harmful or too weak interaction between two parts | `76-standard-solutions` |
| A fresh view when the obvious ideas are used up | `smart-little-people` |

## Art in Blender (art-owner, prep, asset-gen)

### Moving model stages

Generated moving models pass from asset-gen to an art owner before independent staged
review and promotion under [models-3d.md section 5.1](models-3d.md#51-moving-model-handoff).
Use this map when a stage needs specialist help.

| Stage | Skill |
| --- | --- |
| Topology and UVs | `blender-retopology-uv` |
| Skin and rig | `blender-character-rigging` |
| Eyes, lids and expressions | `blender-facial-shapekeys` |
| Appearance transfer | `blender-texture-baking` |
| Technical review | `blender-asset-qa` |
| Engine export | `blender-export-pipelines` |

A static painted eye needs no facial rig.
In native runtimes without Skill, read the named skill's installed wrapper and canonical file.
Claude workers load it with Skill. Project-specific source, rig and review rules win.

### Other Blender chunks

| Chunk | Skills |
| --- | --- |
| Unfamiliar environment, production planning or recipes | `blender-core`, `blender-production`, `blender-workflow-recipes` |
| Scene setup and audit | `blender-scene-setup` |
| Attachment fit or pose beyond local guidance | `blender-character-rigging`, `blender-animation` |
| Modeling | `blender-hardsurface-modeling`, `blender-sculpting`, `blender-retopology-uv`, `blender-geometry-nodes` |
| Materials and textures | `blender-pbr-materials`, `blender-texturing`, `blender-texture-baking`, `blender-stylized-npr` |
| Characters | `blender-character-rigging`, `blender-facial-shapekeys`, `blender-clothing`, `blender-hair-grooming` |
| Animation and simulation | `blender-animation`, `blender-simulation` |
| Environments | `blender-environment-kits`, `blender-time-of-day`, `blender-weather-fx` |
| Lighting and renders | `blender-lighting-lookdev`, `blender-rendering`, `blender-video-editing` |
| Review gate for every mesh | `blender-asset-qa` |
| Engine budgets, LODs | `blender-game-optimization` |
| Export to the engine | `blender-export-pipelines` |
| Batch and headless runs | `blender-pipeline-automation` |
| Blender add-ons | `blender-addon-development` |
| Planning and sourcing game art | `create-game-assets` |

## Release (release-manager)

`export-pipeline`, `godot-export`, `web-export`, `mobile-development`.
