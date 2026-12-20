# Skill selection review

Reviewed all 150 registered SKILL.md entry points for the 1.27 release. The unit of review
is the entry point and its use in a brief. This is a static review, not a benchmark of model
quality or a certification of every helper script, linked reference or engine API.

For a routine fix with a clear local example, start without a domain skill. Use a reference
when it supplies a missing fact, a diagnostic technique or a project-specific constraint.
Describe the gap in the brief. A model's ability to write code does not establish which
renderer, binding, asset contract or approval applies. Where techniques differ, check the
installed version and judge by the observed result.

- **Core** covers coordination. **Event** applies only on the named workflow.
- **Reference** is a technical lookup. **Conditional** requires the matching platform or tool.
- **Example** supplies an optional pattern. **Alternate** covers a gap in a primary reference.
- **Session** is a user-led conversation. **Method** is an optional reasoning aid for a stuck task.

The audit found literal “ask the user” or “ask user” wording in 45 entry points, including
worker-mode overrides. 56 mention 4.8 or 5.3, so verify version-specific claims. These counts
are search signals, not counts of defects. For a stronger test of value, compare matched
tasks with and without a guide using the same model, inputs and budget. Track independent
first-pass acceptance, regressions, calls and time. Do not remove expertise based on size alone.

## Studio

| Skill | Use | Selection guidance |
| --- | --- | --- |
| `game-studio` | Core | Coordinator policy, permissions and leases. Workers need the limits and assigned task, not the whole manual. |
| `studio-brief` | Core | State the outcome, protected contracts and files. Avoid prescribing a method for routine fixes. |
| `studio-pause` | Event | On pause, record unfinished edits and invalidated checks. Keep process ownership safeguards. |
| `studio-resume` | Event | After interruption, compare the checkpoint with current files before restoring assumptions. |
| `studio-review` | Core | Require evidence for changed behaviour. A review cap triggers diagnosis and cannot waive a defect. |
| `studio-setup-assets` | Event | For a new or changed generation backend, reuse valid setup and retain licence gates. |
| `studio-setup-wiki` | Event | For initial vault setup or recovery. Incremental sync covers ordinary drift. |

## Godot Prompter

| Skill | Use | Selection guidance |
| --- | --- | --- |
| `2d-essentials` | Reference | Use for canvas ordering and custom drawing. Skip for routine sprite edits. |
| `3d-essentials` | Reference | Check renderer and version before using contact shadows or changing lighting. |
| `ability-system` | Example | Reuse cooldown and effect lifecycle ideas only if compatible with existing stacking rules. |
| `addon-development` | Reference | EditorPlugin lifecycle and registration. Avoid introducing a plugin for a local helper. |
| `ai-navigation` | Reference | Consult for navigation map sync and baking. Validate the actual navigation layers. |
| `animation-system` | Reference | Choose playback or blending from the existing animation graph. Preserve event timing. |
| `assets-pipeline` | Reference | Use import and remap rules. Keep generated caches out of source edits. |
| `audio-system` | Reference | Check bus routing and player lifetime. Verify effects by listening at runtime. |
| `beehave` | Conditional | Use for installed Beehave trees. Match the addon version before applying node examples. |
| `camera-system` | Reference | Check drag, limits and update order. Keep established camera feel. |
| `component-system` | Example | Signals are an option for decoupling. Direct calls can suit a stable owner. |
| `csharp-godot` | Reference | Use for .NET binding and lifecycle differences after confirming a C# build. |
| `csharp-signals` | Reference | Check connection lifetime and delegate cleanup for C# events. |
| `dedicated-server` | Conditional | Use for a headless server build. Avoid stripping resources used by shared logic. |
| `dependency-injection` | Example | Introduce injection only for a real dependency or test seam. Keep simple constructors simple. |
| `dialogue-manager` | Conditional | Use with the Dialogue Manager addon. Check syntax against its installed release. |
| `dialogue-system` | Example | For a custom dialogue runner. Reuse the existing state and persistence format. |
| `event-bus` | Example | Use for genuinely cross-scene events. Prefer local ownership for local notifications. |
| `export-pipeline` | Reference | Check export templates and presets. Signing and release still require authority. |
| `gdextension` | Conditional | Use for native extension ABI or build issues. Measure before moving code to native. |
| `gdscript-advanced` | Reference | Useful for typed containers, callables and version-sensitive language features. |
| `gdscript-patterns` | Example | Follow repository style. Avoid retyping unrelated code for a small correction. |
| `godot-brainstorming` | Session | Facilitated exploration only. Skip its interview when decisions are already recorded. |
| `godot-code-review` | Reference | Select checks relevant to the changed path. Avoid restarting a whole-project audit. |
| `godot-debugging` | Reference | Pick the diagnostic technique matching the failure. Stop once evidence isolates the cause. |
| `godot-grill` | Session | Use when the user explicitly wants design interrogation. Never make this a worker gate. |
| `godot-mentor` | Session | Teaching mode for a learner. Skip lesson scaffolding during implementation. |
| `godot-optimization` | Reference | Profile a measured hotspot. A sample frame target cannot set a project budget. |
| `godot-project-setup` | Event | Useful for a new project. Avoid resetting established settings or ignore files. |
| `godot-testing` | Reference | Use the existing harness first. Test framework examples do not require installation. |
| `godot-ui` | Reference | Use for Control sizing and theme inheritance. Check the supported viewport range. |
| `hud-system` | Example | CanvasLayer and status bindings help new HUD work. Preserve current hierarchy when fixing it. |
| `input-handling` | Reference | Check event propagation and action mapping. Preserve remaps and focus behaviour. |
| `inventory-system` | Example | Compare stack and empty slot invariants with the real inventory and save format. |
| `limboai` | Conditional | Only for LimboAI tasks. Check addon compatibility and existing blackboards. |
| `localization` | Reference | Use for locale fallback and extraction. Preserve stable translation keys. |
| `math-essentials` | Reference | Consult for basis, angle and space conversion. Verify axes with known points. |
| `mobile-development` | Conditional | Use for an actual mobile target. Keep signing material outside prompts and source. |
| `multiplayer-basics` | Reference | Verify connection lifecycle and authority for networked play. Skip for offline changes. |
| `multiplayer-sync` | Reference | Use for spawners and replication. Verify authority and synchronisation boundaries. |
| `multithreading` | Reference | Thread safety and main-thread handoff merit explicit checks against project rules. |
| `particles-vfx` | Example | Select particle backend by target support and cost. Preserve the visual language. |
| `phantom-camera` | Conditional | Only for a Phantom Camera installation. Check the active host and viewport first. |
| `physics-system` | Reference | Use for collision filtering and movement semantics. Test with the project's physics backend. |
| `player-controller` | Example | Keep physics-step movement and existing input semantics. Avoid importing a new controller. |
| `popochiu` | Conditional | Only for a compatible Popochiu project. Skip framework setup in unrelated adventures. |
| `procedural-generation` | Reference | Use for seed handling. Keep project determinism and thread boundaries. |
| `rendering-pipeline` | Reference | Check renderer support before changing effects. Respect platform and performance targets. |
| `resource-pattern` | Reference | Use for resource identity, sharing and duplication. Check persistence before mutation. |
| `responsive-ui` | Reference | Check actual stretch mode and supported aspect ratios before changing anchors. |
| `save-load` | Reference | Select safe parsing for the trust boundary. Preserve schema and failure recovery. |
| `scene-organization` | Example | Compare composition and inheritance for a concrete ownership issue. Skip layout churn. |
| `shader-basics` | Reference | Check shader stage and renderer support. Verify compiled output in the target renderer. |
| `state-machine` | Example | Use for complex transitions. Avoid turning a simple flag fix into a state framework. |
| `tween-animation` | Reference | Look up cancellation, sequencing and pause handling. Test interrupted transitions. |
| `web-export` | Conditional | Check the target engine release, hosting headers and web capabilities before export. |
| `web-services` | Reference | Use for asynchronous lifecycle and error handling. Do not infer network permissions. |
| `xr-development` | Conditional | Only for an XR target. Use the device's refresh and comfort requirements. |

## Blender Skills

| Skill | Use | Selection guidance |
| --- | --- | --- |
| `blender-addon-development` | Conditional | Use for an actual Blender addon. Check registration and packaging for the installed version. |
| `blender-animation` | Reference | Use for curves and contact timing. Correct faulty keys while preserving clip interfaces. |
| `blender-asset-qa` | Reference | Check actual geometry and motion. Passing metrics alone cannot prove fit. |
| `blender-character-rigging` | Reference | Preserve bind compatibility. A bad grip or attachment can require weights, transforms or keys. |
| `blender-clothing` | Reference | Use for cloth fit and weight transfer. Inspect layered contact during motion. |
| `blender-core` | Reference | Use for unfamiliar execution or data access. Skip recursive loading of its topic index. |
| `blender-environment-kits` | Example | Apply modular placement methods where useful. Check joins against actual neighbours. |
| `blender-export-pipelines` | Reference | Read the target engine section only. Verify exported axes, units and channels. |
| `blender-facial-shapekeys` | Conditional | Use when the design requires facial motion. Painted eyes need no new rig. |
| `blender-game-optimization` | Reference | Measure the actual bottleneck and preserve silhouette. Respect the project budget. |
| `blender-geometry-nodes` | Reference | Check instance realisation and attribute domains for the required export. |
| `blender-hair-grooming` | Conditional | Use for actual grooming work. Check engine support before choosing strands. |
| `blender-hardsurface-modeling` | Example | Adapt bevel and normal advice to the art direction. Smooth shading can break faceted styles. |
| `blender-lighting-lookdev` | Reference | Use for lighting isolation and linking. Confirm the target renderer can reproduce the effect. |
| `blender-pbr-materials` | Conditional | Use for physical materials. Avoid adding unused maps to a palette or emission workflow. |
| `blender-pipeline-automation` | Reference | Use for repeatable batch work. Preserve live ownership and isolated output paths. |
| `blender-rendering` | Reference | Tune engine-specific render settings to the requested output and evidence budget. |
| `blender-retopology-uv` | Reference | Protect deformation and UV correspondence. Require rebakes when channel mappings change. |
| `blender-scene-setup` | Reference | Audit units and scene state first. Never run bulk purge or transform fixes by default. |
| `blender-sculpting` | Reference | Verify mode and headless operator support. Keep editable source geometry. |
| `blender-simulation` | Conditional | Use for simulated motion. Confirm cached or baked results survive export. |
| `blender-stylized-npr` | Example | Choose techniques supported by the renderer. Keep the existing stylisation. |
| `blender-texture-baking` | Reference | Check ray misses, seams and channel transfer on the exact reduced mesh. |
| `blender-texturing` | Example | Use for material breakup when appropriate. Do not add noise by default. |
| `blender-time-of-day` | Example | Treat lamp values as starting points. Verify actual gameplay exposure. |
| `blender-video-editing` | Conditional | Only for sequencing or tracking. Check media paths and output settings. |
| `blender-weather-fx` | Example | Use for weather construction when supported. Check the runtime cost and readability. |
| `blender-workflow-recipes` | Example | Borrow a missing step from a recipe. Avoid rerunning a full build for a local repair. |

## Awesome Gamedev

| Skill | Use | Selection guidance |
| --- | --- | --- |
| `ai-behavior-trees-utility-ai` | Example | Compare scoring and tree selection for a specific decision. Keep the existing AI architecture. |
| `audio-design` | Reference | Use for mix and loop evaluation. Listen to the output and verify bus routing locally. |
| `camera-systems` | Example | Borrow follow and damping tests. Preserve the authored camera and accessibility options. |
| `create-game-assets` | Reference | Useful for provenance and reference handling. The local generation route governs tools. |
| `dialogue-systems` | Example | Use for branching and flag design. Retain the existing authoring format. |
| `fps-shooter` | Example | Use for weapon response and rate checks. Do not import genre defaults into another design. |
| `game-ai` | Example | Use to compare planning approaches when selecting AI. Skip for a known bug. |
| `game-feel` | Example | Select feedback for a specific gameplay cue. Respect motion and hit-stop constraints. |
| `game-ui-ux` | Example | Check focus and legibility on supported targets. Avoid expanding platform scope. |
| `godot-2d-movement` | Example | Useful for 2D movement edge cases. Keep current input and acceleration contracts. |
| `godot-3d-essentials` | Alternate | Consult for an uncovered renderer or 3D issue after 3d-essentials. |
| `godot-animation` | Alternate | Use for additional playback diagnostics. Inspect the actual animation locally. |
| `godot-audio` | Alternate | Use for scene and bus wiring gaps after audio-system. Listen to the result. |
| `godot-csharp` | Alternate | Use for command-line export details. Keep publishing separate from test exports. |
| `godot-export` | Alternate | Use for binding examples missing from csharp-godot. Check SDK compatibility. |
| `godot-gdscript` | Alternate | Use for a specific idiom missing from gdscript-patterns. Avoid blanket style edits. |
| `godot-gdscript-headless-testing` | Reference | Verify logs and explicit outcomes beyond process exit. Headless checks cannot prove rendering. |
| `godot-multiplayer` | Reference | Use for textual scene structure and resource paths. Verify by loading the scene. |
| `godot-nodes-scenes` | Alternate | Use for a replication example missing from the network guides. Preserve server authority. |
| `godot-physics` | Alternate | Check backend-specific behaviour missing from physics-system. |
| `godot-resources` | Alternate | Consult for serialized resources when resource-pattern lacks a file-level example. |
| `godot-shaders` | Alternate | Use for a concrete shader issue and verify on the target GPU path. |
| `godot-signals-groups` | Reference | Use for signal and group lifecycle questions. Match existing event scope. |
| `godot-tilemap` | Reference | Check TileMapLayer APIs for the engine version. Confirm tiles visually after import. |
| `godot-ui-control` | Alternate | Use for focus or layout gaps after godot-ui. Verify input navigation. |
| `input-systems` | Example | Use for buffering and device changes. Preserve player bindings. |
| `level-design` | Example | Use for route and encounter readability. Keep authored landmarks and scope. |
| `performance-optimization` | Alternate | Use for cross-engine profiling gaps. Measure GPU work with a renderer. |
| `physics-tuning` | Reference | Useful for timestep and tunnelling analysis. Test the relevant speed and geometry. |
| `procedural-gen` | Alternate | Use for generator structure and validation beyond deterministic seeding. |
| `roguelike` | Example | Consider floor guarantees only for games with that loop. Preserve progression rules. |
| `rpg` | Example | Treat damage formulas as hypotheses. Balance from the project's data. |
| `save-systems` | Alternate | Use for recovery or migration design where allowed. Never invent a schema change. |
| `shader-programming` | Alternate | Use for portable effect maths. Check actual shader language and colour space. |
| `survival-crafting` | Example | Use for resource flow trade-offs. Avoid importing new survival mechanics. |

## Blender Production

| Skill | Use | Selection guidance |
| --- | --- | --- |
| `blender-production` | Example | Use for multi-stage planning. Keep simple part edits local and preserve approved work. |

## TRIZ

| Skill | Use | Selection guidance |
| --- | --- | --- |
| `76-standard-solutions` | Method | For a clearly described physical interaction. Skip taxonomy for a known offset. |
| `cause-effect-chain-analysis` | Method | For a recurring symptom with multiple plausible causes. Test the chain against evidence. |
| `contradiction-solver` | Method | For two competing outcomes. Verify the conflict is real before generating options. |
| `derivative-resources` | Method | For overlooked derivatives of available resources. Avoid speculative subsystems. |
| `feature-transfer` | Method | Borrow a useful property of another solution within project constraints. |
| `function-analysis` | Method | Map responsibilities when ownership is unclear. Skip for a single known owner. |
| `function-analysis-advanced` | Method | Add temporal or spatial detail when a basic map misses the fault. |
| `function-interaction-analysis` | Method | Trace a harmful interaction between components. Skip redundant system diagrams. |
| `function-oriented-search` | Method | Explore how another domain performs the function. Check feasibility locally. |
| `ideality` | Method | Clarify the desired result before cutting cost. Keep required behaviours explicit. |
| `interactive-trimming` | Method | Use guided simplification only when alternatives matter. Worker mode skips interviews. |
| `mpv-analysis` | Method | Prioritise quality factors from player evidence. Avoid invented preference scores. |
| `physical-contradictions` | Method | Use when a parameter genuinely needs opposite values in different conditions. |
| `problem-operator` | Method | Compare prevention, mitigation and recovery for repeated failures. |
| `resource-analysis` | Method | Inventory available assets or tools when a dependency is missing. |
| `root-cause-analysis` | Method | Use for an unexplained repeat failure. Direct reproduction suffices for a known cause. |
| `root-conflict-analysis` | Method | Separate competing requirements from accidental implementation constraints. |
| `smart-little-people` | Method | Optional analogy for ideation after conventional approaches stall. Verify physically. |
| `system-description` | Method | Define boundaries for ambiguous multi-system work. Skip restating a complete brief. |
| `system-operator` | Method | Explore changes across time or scale. Skip routine corrective work. |
| `trimming` | Method | Remove redundant components only after assigning and testing their required functions. |
