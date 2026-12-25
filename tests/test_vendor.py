import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = json.loads((ROOT / "vendor/sources.json").read_text(encoding="utf-8"))
PLUGIN = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))


def skills(base):
    return sorted(p.parent for p in (ROOT / base).glob("*/SKILL.md"))


class VendorTests(unittest.TestCase):
    def test_every_source_is_registered_licensed_and_noticed(self):
        notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
        self.assertEqual(PLUGIN["skills"], ["./vendor/" + name + "/skills" for name in SOURCES])
        self.assertEqual({p.name for p in (ROOT / "vendor").iterdir() if p.is_dir()}, set(SOURCES))
        for name, src in SOURCES.items():
            for target in src["files"]:
                self.assertTrue((ROOT / "vendor" / name / target).stat().st_size, name)
            self.assertIn(src["commit"], notices)
            for folder in skills("vendor/" + name + "/skills") if "preface" in src else []:
                self.assertIn(src["preface"], (folder / "SKILL.md").read_text(encoding="utf-8"), folder)
            self.assertIn(src["repo"], notices)

    def test_skill_names_are_valid_and_unique(self):
        seen = {}
        for base in ["skills"] + PLUGIN["skills"]:
            for folder in skills(base):
                front = (folder / "SKILL.md").read_text(encoding="utf-8").split("---", 2)[1]
                name = re.search(r"^name:\s*[\"']?([^\"'\r\n]+)", front, re.M).group(1).strip()
                self.assertEqual(name, folder.name)
                self.assertRegex(front, r"(?m)^description:")
                self.assertNotIn(name, seen, "defined twice")
                seen[name] = folder
        self.assertEqual(len(seen), 8 + 122)
        audit = (ROOT / "skills/game-studio/references/skill-audit.md").read_text(encoding="utf-8")
        self.assertCountEqual(re.findall(r"^\| `([a-z0-9-]+)` \|", audit, re.M), seen.keys())

    def test_no_reference_to_an_unbundled_skill_or_plugin(self):
        names = {f.name for base in ["skills"] + PLUGIN["skills"] for f in skills(base)}
        for doc in (ROOT / "vendor").rglob("*.md"):
            text = doc.read_text(encoding="utf-8", errors="replace")
            self.assertNotIn("godot-prompter:", text, doc)
            self.assertNotIn("using-godot-prompter", text, doc)
            for ref in re.findall(r"game-studio:([a-z0-9-]+)", text):
                self.assertIn(ref, names, doc)

    def test_catalogue_lists_every_bundled_skill_and_nothing_else(self):
        text = (ROOT / "skills/game-studio/references/skill-catalogue.md").read_text(encoding="utf-8")
        listed = set(re.findall(r"`([a-z0-9][a-z0-9-]+)`", text))
        bundled = {f.name for base in PLUGIN["skills"] for f in skills(base)}
        self.assertEqual(bundled - listed, set())
        self.assertEqual(listed - bundled, set())


if __name__ == "__main__":
    unittest.main()
