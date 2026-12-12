import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
import tomllib

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("adapter", ROOT / "scripts/codex_adapter.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name)

    def test_install_preserves_instructions_and_is_idempotent(self):
        agents = self.project / "AGENTS.md"
        agents.write_text("User's durable instructions.\n", encoding="utf-8")
        self.assertEqual(a.install(self.project)["workers"], 15)
        first = agents.read_text(encoding="utf-8")
        a.install(self.project)
        self.assertEqual(agents.read_text(encoding="utf-8"), first)
        self.assertTrue(first.startswith("User's durable instructions.\n"))
        profiles = list((self.project / ".codex/agents").glob("*.toml"))
        self.assertEqual(len(profiles), 15)
        for path in profiles:
            profile = tomllib.loads(path.read_text(encoding="utf-8"))
            self.assertTrue(profile["name"].startswith("game-studio-"))
            self.assertNotIn("model", profile)
            self.assertIn(str(a.ROOT), profile["developer_instructions"])
        surveyor = tomllib.loads((self.project / ".codex/agents/game-studio-surveyor.toml").read_text(encoding="utf-8"))
        self.assertEqual(surveyor["sandbox_mode"], "read-only")
        # game-studio plus six command skills (brief, review, pause, resume,
        # setup-assets, setup-wiki), then one pointer per bundled domain skill.
        folders = list(a.skill_folders())
        self.assertEqual(sum(f.parent == a.ROOT / "skills" for f in folders), 7)
        self.assertGreater(len(folders), 100)
        self.assertEqual(len(list((self.project / ".agents/skills").glob("*/SKILL.md"))), len(folders))
        pointer = (self.project / ".agents/skills/godot-ui/SKILL.md").read_text(encoding="utf-8")
        self.assertIn(str(a.ROOT / "vendor/godot-prompter/skills/godot-ui/SKILL.md"), pointer)
        self.assertNotIn("codex.md", pointer)

    def test_antigravity_install_shares_a_project_with_codex(self):
        (self.project / "AGENTS.md").write_text("User's durable instructions.\n", encoding="utf-8")
        self.assertEqual(a.install(self.project, "antigravity")["workers"], 15)
        # Antigravity reads AGENTS.md too, but its coordinator rules live in the rule file.
        self.assertEqual((self.project / "AGENTS.md").read_text(encoding="utf-8"), "User's durable instructions.\n")
        rule = (self.project / ".agents/rules/game-studio.md").read_text(encoding="utf-8")
        self.assertTrue(rule.startswith("---\ntrigger: always_on\n"))  # any other trigger is silently discarded
        self.assertLess(len(rule.encode("utf-8")), 24000)  # larger rule files are truncated
        self.assertIn(str(a.ROOT / "scripts/ledger.py"), rule)
        files = sorted((self.project / ".agents/agents").glob("*.md"))
        self.assertEqual(len(files), 15)
        for path in files:
            head, body = path.read_text(encoding="utf-8").split("\n---\n", 1)
            fields = dict(line.split(": ", 1) for line in head.splitlines()[2:])
            self.assertEqual(fields["name"], path.stem)
            self.assertTrue(json.loads(fields["description"]))
            self.assertIn(fields["model"], ("inherit", "flash", "pro"))  # an exact model ID drops the agent
            self.assertNotIn("invoke_subagent", fields["tools"])
            self.assertIn("ANTIGRAVITY RUNTIME", body)
            self.assertNotIn("collaboration.spawn_agent", body)
            self.assertNotIn(b"\r", path.read_bytes())
        surveyor = (self.project / ".agents/agents/game-studio-surveyor.md").read_text(encoding="utf-8")
        self.assertIn("model: flash\ntools: [read_file, run_command, send_message]\n", surveyor)
        tiers = {p.stem[12:]: p.read_text(encoding="utf-8").split("\nmodel: ")[1].split("\n")[0] for p in files}
        self.assertEqual((tiers["qa"], tiers["feature-dev"], tiers["designer"], tiers["art-owner"]),
                         ("pro", "pro", "inherit", "inherit"))
        # Both runtimes own .agents/skills: either install order works and neither rewrites the other's files.
        before = {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()}
        a.install(self.project)
        a.install(self.project, "antigravity")
        self.assertEqual({p: p.read_bytes() for p in before if p.name != "AGENTS.md"},
                         {p: b for p, b in before.items() if p.name != "AGENTS.md"})
        self.assertIn("Codex sessions only", (self.project / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertEqual(len(list((self.project / ".codex/agents").glob("*.toml"))), 15)

    def test_install_keeps_the_line_endings_of_agents_md(self):
        (self.project / "AGENTS.md").write_bytes(b"User rules.\r\nSecond line.\r\n")
        a.install(self.project)
        data = (self.project / "AGENTS.md").read_bytes()
        self.assertEqual(data.count(b"\n"), data.count(b"\r\n"))

    def test_collision_does_not_partially_install(self):
        path = self.project / ".codex/agents/game-studio-qa.toml"
        path.parent.mkdir(parents=True)
        path.write_text('name = "my-qa"', encoding="utf-8")
        with self.assertRaises(ValueError):
            a.install(self.project)
        self.assertFalse((self.project / "AGENTS.md").exists())
        self.assertEqual(list(path.parent.iterdir()), [path])

    def test_existing_project_settings_are_reused(self):
        path = self.project / ".claude/game-studio/project.md"
        path.parent.mkdir(parents=True)
        path.write_text("Existing settings", encoding="utf-8")
        a.install(self.project)
        self.assertFalse((self.project / ".codex/game-studio/project.md").exists())
        self.assertEqual(path.read_text(), "Existing settings")

    def test_brief_embeds_role_rules_and_project_limits(self):
        path = self.project / ".codex/game-studio/project.md"
        path.parent.mkdir(parents=True)
        path.write_text("Worker hard limits: run cap 2, no releases.", encoding="utf-8")
        task = self.project / "brief.txt"
        task.write_text("GOAL\nFix inventory.\nFILES\ninventory.py\nACCEPTANCE\nNamed inventory test.", encoding="utf-8")
        args = SimpleNamespace(project=self.project, task_file=task, role="feature-dev", tier="medium", task_name="inventory")
        result = a.brief(args)
        self.assertEqual(result["model"], "gpt-5.6-terra")
        self.assertEqual(result["fork_turns"], "none")
        self.assertIn("run cap 2", result["message"])
        self.assertIn("Named inventory test", result["message"])
        self.assertIn(a.read(a.ROOT / "skills/game-studio/references/worker-rules.md"), result["message"])
        task.write_text("GOAL <unfinished>", encoding="utf-8")
        with self.assertRaises(ValueError):
            a.brief(args)
        with self.assertRaises(ValueError):
            a.role("../../outside")
        with self.assertRaises(ValueError):
            a.role("coordinator")

    def test_lease_rejects_conflicts_and_wrong_owner(self):
        args = SimpleNamespace(project=self.project, action="claim", resource="blender-slot-1", owner="art1")
        a.lease(args)
        with self.assertRaises(ValueError):
            a.lease(args)
        args.action = "release"
        args.owner = "art2"
        with self.assertRaises(ValueError):
            a.lease(args)
        args.owner = "art1"
        a.lease(args)
        args.action = "claim"
        a.lease(args)

    def test_preflight_refuses_full_worker_capacity_and_low_disk(self):
        args = SimpleNamespace(project=self.project, min_free_gib=0, max_workers=3,
                               active_workers=3, engine_process="", max_engine_runs=0)
        self.assertFalse(a.preflight(args)["ok"])
        args.active_workers = 2
        self.assertTrue(a.preflight(args)["ok"])
        args.min_free_gib = 10**9
        self.assertFalse(a.preflight(args)["ok"])

    def test_release_versions_match(self):
        plugin = json.loads(a.read(a.ROOT / ".claude-plugin/plugin.json"))
        market = json.loads(a.read(a.ROOT / ".claude-plugin/marketplace.json"))
        self.assertEqual(plugin["version"], "1.20.0")
        self.assertEqual(market["plugins"][0]["version"], plugin["version"])


if __name__ == "__main__":
    unittest.main()
