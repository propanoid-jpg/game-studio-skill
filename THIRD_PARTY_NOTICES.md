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
| `vendor/triz/` | [truinorva/triz-skills](https://github.com/truinorva/triz-skills) (`technical-triz`) | 1.2.0, `11cdf716206bcf65b67802742afa9443c2e04bae` | MIT (`vendor/triz/LICENSE`) | (c) 2025-2026 truinorva and the individual authors named in the header comment of each SKILL.md |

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
- **blender-skills:** no file content is changed.
- **blender-production:** the `agents/` and `.claude-plugin/` folders are left out. No file content
  is changed.
- **triz:** only the `technical-triz` plugin is bundled, without its `assets/` folder and without
  three skills: `patent-analyzer` (works on uploaded patent documents), `innovation-checklist`
  (an Excel questionnaire) and `sustainability-assessment` (production waste and emissions). Every
  `SKILL.md` gets one added paragraph after its frontmatter, marked "Added by game-studio", that
  tells a worker to run the method in one pass without asking the user (the `preface` entry in
  `vendor/sources.json`). In `physical-contradictions` the clause that points to `patent-analyzer`
  is removed.

The exact replacement strings are the `replace` entries in `vendor/sources.json`.
