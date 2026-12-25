import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SOURCES = json.loads((ROOT / "vendor/sources.json").read_text(encoding="utf-8"))
sys.path.insert(0, str(ROOT / "scripts"))
import vendor_skills  # noqa: E402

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

    def test_recorded_fixes_are_in_the_tree_and_in_the_notices(self):
        notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
        patched = {name: src["patch"] for name, src in SOURCES.items() if "patch" in src}
        self.assertEqual({p.name for p in (ROOT / "vendor").glob("*.patch")}, set(patched.values()))
        for name, patch in patched.items():
            text = (ROOT / "vendor" / patch).read_text(encoding="utf-8")
            files = re.findall(r"^\+\+\+ b/(\S+)", text, re.M)
            self.assertTrue(files, patch)
            for path in files:
                self.assertIn("`" + path + "`", notices)
            done = subprocess.run(["git", "apply", "--check", "--reverse", "--directory=vendor/" + name,
                                   "vendor/" + patch], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)


class RebuildTests(unittest.TestCase):
    """Rebuild a small source from a local repository, never from the network."""

    TOOL = "skills/demo/scripts/tool.py"
    PATCH = ("--- a/{0}\n+++ b/{0}\n@@ -1,3 +1,3 @@\n one\n-two\n+two fixed\n three\n").format(TOOL)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.upstream = Path(folder.name) / "plugin", Path(folder.name) / "upstream"
        for repo in (self.root, self.upstream):
            repo.mkdir()
            self.git(repo, "init", "-q")
        (self.root / "vendor").mkdir()
        self.live = self.root / "vendor/demo-source" / self.TOOL
        for patch in (mock.patch.object(vendor_skills, "ROOT", self.root),
                      mock.patch.object(vendor_skills, "VENDOR", self.root / "vendor"),
                      mock.patch("builtins.print")):
            patch.start()
            self.addCleanup(patch.stop)
        (self.root / "vendor/demo.patch").write_text(self.PATCH, encoding="utf-8", newline="\n")
        self.src = {"repo": str(self.upstream), "skills": ["skills/*"], "patch": "demo.patch"}
        self.release("one\ntwo\nthree\n")
        self.rebuild()
        self.commit(self.root)

    def git(self, repo, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                               "-c", "core.autocrlf=false", *args],
                              cwd=repo, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, repo):
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "-m", "x")
        return self.git(repo, "rev-parse", "HEAD")

    def release(self, tool):
        """Commit a new upstream version and pin it."""
        path = self.upstream / self.TOOL
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(tool, encoding="utf-8", newline="\n")
        (self.upstream / "skills/demo/SKILL.md").write_text("---\nname: demo\n---\n", encoding="utf-8")
        self.src["commit"] = self.commit(self.upstream)
        (self.root / "vendor/sources.json").write_text(json.dumps({"demo-source": self.src}), encoding="utf-8")

    def rebuild(self):
        vendor_skills.vendor("demo-source", self.src)

    def test_rebuild_and_update_keep_a_recorded_fix(self):
        self.rebuild()
        self.assertEqual(self.live.read_text(encoding="utf-8"), "one\ntwo fixed\nthree\n")
        self.release("one\ntwo\nthree\nfour\n")
        self.rebuild()
        self.assertEqual(self.live.read_text(encoding="utf-8"), "one\ntwo fixed\nthree\nfour\n")

    def test_fix_that_no_longer_applies_stops_with_the_file_name(self):
        self.release("one\nrewritten\nthree\n")
        with self.assertRaisesRegex(SystemExit, re.escape(self.TOOL)):
            self.rebuild()
        self.assertEqual(self.live.read_text(encoding="utf-8"), "one\ntwo fixed\nthree\n")

    def test_unrecorded_change_stops_a_rebuild_and_an_update(self):
        self.live.write_text("one\ntwo fixed\nthree by hand\n", encoding="utf-8", newline="\n")
        self.commit(self.root)
        with self.assertRaisesRegex(SystemExit, re.escape(self.TOOL)):
            self.rebuild()
        self.release("one\ntwo\nthree\nfour\n")
        with self.assertRaisesRegex(SystemExit, re.escape(self.TOOL)):
            self.rebuild()
        self.assertIn("three by hand", self.live.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
