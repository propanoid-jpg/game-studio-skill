# Third-party notices

The game-studio plugin itself is MIT licensed (see `LICENSE`). It bundles the third-party skills
below under `vendor/`, each under its own licence. `vendor/sources.json` is the machine-readable
record of every source and commit, and `python scripts/vendor_skills.py` reproduces `vendor/`
from it.

| Folder | Source | Version / commit | Licence | Copyright |
| --- | --- | --- | --- | --- |
| `vendor/godot-prompter/` | [jame581/GodotPrompter](https://github.com/jame581/GodotPrompter) | 1.18.0, `b24a33b742887c8001e9f7e35ce7db7c3f65a957` | MIT (`vendor/godot-prompter/LICENSE`) | (c) 2026 GodotPrompter Contributors |
| `vendor/blender-skills/` | [EL4CTEO/blender-skills](https://github.com/EL4CTEO/blender-skills) | 1.4.2, `9e2c3aa216bafc7561287b1dcd3a40a09e69f508` | MIT (`vendor/blender-skills/LICENSE`) | (c) 2026 EL4CTEO |
| `vendor/awesome-gamedev/` | [gamedev-skills/awesome-gamedev-agent-skills](https://github.com/gamedev-skills/awesome-gamedev-agent-skills) | `523eb36dee00ab9c4c1d7a5eff1406e49ea5bc10` | Apache-2.0 (`vendor/awesome-gamedev/LICENSE`, `NOTICE`) | (c) 2026 Abhishek Barali and the awesome-gamedev-agent-skills contributors |
| `vendor/blender-production/` | [Randroids-Dojo/skills](https://github.com/Randroids-Dojo/skills) (`plugins/blender-production`), adapted from [per-simmons/blender-production](https://github.com/per-simmons/blender-production) | `27c2bfd6731642bac272aac80450d3839bb36175` | MIT (`vendor/blender-production/LICENSE` and `skills/blender-production/LICENSE`) | (c) 2025 Randroids Dojo; (c) 2026 Pat Simmons |

## Changes made to the bundled files

- **All sources:** only skill folders and licence files are copied. Each source's own agents,
  hooks, tests, docs and tooling are not bundled.
- **godot-prompter:** the bootstrap skill `using-godot-prompter` is not bundled (it describes that
  plugin's own agents and session hook). In the Markdown files, the skill prefix `godot-prompter:`
  is rewritten to `game-studio:`, two references to the bootstrap skill point to
  `skills/game-studio/references/skill-catalogue.md` instead, and two sentences about the
  SessionStart hook are reworded because the hook is not bundled. Consequence: `godot-mentor`
  mode is not restored automatically in a new session; invoke the skill again.
- **awesome-gamedev:** 35 of the upstream skills are bundled (all of `skills/godot` and
  `skills/disciplines`, and four of `skills/genres`), moved from their category folders into one
  `skills/` folder. No file content is changed.
- **blender-skills:** these files were changed by the game-studio project:
  - `skills/blender-asset-qa/scripts/qa_check.py`: coplanar faces are found by their real overlap
    area, narrow strips included.
  - `skills/blender-character-rigging/scripts/bind_mesh.py`: the result reports `heat` instead of
    `auto` when heat weights succeed.
  - `SKILL.md` of `blender-character-rigging`, `blender-facial-shapekeys`,
    `blender-retopology-uv` and `blender-workflow-recipes`: some instructions are reworded.
- **blender-production:** the `agents/` and `.claude-plugin/` folders are left out. No file content
  is changed.

The exact replacement strings are the `replace` entries in `vendor/sources.json`. Changes to
scripts are in the diff named by a source's `patch` entry (`vendor/blender-skills.patch`).
