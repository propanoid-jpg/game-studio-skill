from contextlib import closing
import hashlib
from itertools import permutations
import os
import importlib.util
import json
import shutil
import sqlite3
import subprocess
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import tomllib

os.environ["GAME_STUDIO_TEST_HARNESS"] = "none"  # a person at a terminal, whatever runs the tests

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("adapter", ROOT / "scripts/codex_adapter.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)


class AdapterTests(unittest.TestCase):
    brief = ("SKILLS: none (local checks)\nCHUNK MODEL: pro; complexity: medium; reason: verifies rendering\n"
             "LEDGER: #7\nLONG RUNS: none")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name)

    def test_codex_skill_first_action_uses_pointers_or_canonical_sources(self):
        required = [name for name in a.roles() if "Skill" in [tool.strip() for tool in a.role(name)[0].get("tools", "").split(",")]]
        for name in required:
            with self.subTest(role=name):
                rendered = tomllib.loads(a.toml_role(name))["developer_instructions"]
                self.assertIn(".agents/skills/<bare-name>/SKILL.md", rendered)
                self.assertIn("then its canonical source", rendered)
                self.assertIn("If the pointer is absent", rendered)
                self.assertIn("`SKILLS: none` means load none", rendered)
                self.assertIn(str(a.ROOT / "skills"), rendered)
                self.assertIn(str(a.ROOT / ".claude-plugin/plugin.json"), rendered)
                self.assertNotIn("call the\nSkill tool once", rendered)
                self.assertIn("call the\nSkill tool once", a.role(name)[1])
                agy = a.markdown_role(name)
                self.assertIn(".agents/skills/<bare-name>/SKILL.md", agy)
                self.assertNotIn("call the\nSkill tool once", agy)
                self.assertIn(str(a.ROOT / ".claude-plugin/plugin.json"), agy)
        for name in set(a.roles()) - set(required):
            self.assertNotIn(".agents/skills/<bare-name>/SKILL.md", a.instructions(name))

        config = self.project / ".codex/game-studio/project.md"
        config.parent.mkdir(parents=True)
        config.write_text("Worker hard limits", encoding="utf-8")
        task = self.project / "brief.txt"
        task.write_text("SKILLS: game-studio:godot-ui", encoding="utf-8")
        args = SimpleNamespace(project=self.project, task_file=task, role="feature-dev", tier="medium", task_name="test")
        message = a.brief(args)["message"]
        self.assertIn(".agents/skills/<bare-name>/SKILL.md", message)
        self.assertIn(str(a.ROOT / ".claude-plugin/plugin.json"), message)
        self.assertNotIn("call the\nSkill tool once", message)
        for name in a.roles():
            for profile in (a.toml_role(name), a.markdown_role(name)):
                self.assertIn("rerun the affected focused check", profile, name)
                self.assertIn("verification_mode", profile, name)
                self.assertNotIn("repeated after each real fix", profile, name)
                self.assertNotIn("never repeat a run that passed", profile, name)
        args.role = "art-owner"
        self.assertIn("move, rotate or resize parts", a.brief(args)["message"])
        args.runtime = "Antigravity"
        self.assertIn(".agents/skills/<bare-name>/SKILL.md", a.brief(args)["message"])

    def test_skill_first_action_handles_wording_and_rejects_missing_block(self):
        metadata, body = a.role("feature-dev")
        changed = body.replace("call the\nSkill tool once", "use the\nSkill tool for each skill")
        with patch.object(a, "role", return_value=(metadata, changed)), patch.object(a, "skill_folders", side_effect=AssertionError("unexpected traversal")):
            for runtime in ("Codex", "Antigravity"):
                rendered = a.instructions("feature-dev", runtime)
                self.assertIn(".agents/skills/<bare-name>/SKILL.md", rendered)
                self.assertNotIn("use the\nSkill tool for each skill", rendered)
        with patch.object(a, "role", return_value=(metadata, body.replace("**First action", "**Initial action"))):
            with self.assertRaises(ValueError):
                a.instructions("feature-dev")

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
        # Core, seven commands and one pointer per bundled domain skill.
        folders = list(a.skill_folders())
        self.assertEqual(sum(f.parent == a.ROOT / "skills" for f in folders), 8)
        self.assertGreater(len(folders), 100)
        self.assertEqual(len(list((self.project / ".agents/skills").glob("*/SKILL.md"))), len(folders))
        pointer = (self.project / ".agents/skills/godot-ui/SKILL.md").read_text(encoding="utf-8")
        self.assertIn(str(a.ROOT / "vendor/godot-prompter/skills/godot-ui/SKILL.md"), pointer)
        self.assertNotIn("codex.md", pointer)
        for folder in folders:
            if folder.parent != a.ROOT / "skills":
                wrapper = a.read(self.project / ".agents/skills" / folder.name / "SKILL.md")
                hint = json.loads(wrapper.split("description: ", 1)[1].splitlines()[0])
                self.assertTrue(0 < len(hint) <= 160, folder.name)
                self.assertIn(str(folder / "SKILL.md"), wrapper)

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
        self.assertEqual(result["model"], "gpt-6.1-terra")
        self.assertEqual(result["fork_turns"], "none")
        self.assertIn("run cap 2", result["message"])
        self.assertIn("Named inventory test", result["message"])
        self.assertIn(a.read(a.ROOT / "skills/game-studio/references/worker-rules.md"), result["message"])
        path.write_text("## Resource caps\n2 slots\n## Worker hard limits (all)\nNo releases\n"
                        "### Nested\nKeep saves\n## Current goal\nOther work", encoding="utf-8")
        message = a.brief(args)["message"]
        for rule in ("2 slots", "No releases", "Keep saves", str(path)):
            self.assertIn(rule, message)
        self.assertNotIn("Other work", message)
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
        self.assertFalse((self.project / ".claude/game-studio/ledger.db").exists())

    def test_hybrid_milestone_rule_survives_reinstall(self):
        a.install(self.project, mode="hybrid")
        path = self.project / "AGENTS.md"
        original = path.read_text(encoding="utf-8")
        self.assertEqual(original.count("Finish the current milestone."), 1)
        self.assertIn("Do not split one outcome into tasks. Fix and verify on the original ID.", original)
        a.install(self.project, "antigravity")
        a.install(self.project)
        self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_verification_checkpoint(self):
        a.install(self.project, mode="hybrid")
        config = a.project_config(self.project)
        for mode in ("milestone", "acceptance", "strict"):
            config.write_text(f"- `verification_mode` `{mode}`")
            self.assertEqual(a.verification_mode(self.project), mode)
        config.write_text("")
        self.assertEqual(a.verification_mode(self.project), "milestone")

    def test_major_review_brief_reads_live_project_setting(self):
        a.install(self.project, mode="hybrid")
        task = self.project / "review.txt"
        task.write_text("Review the entrance")
        args = SimpleNamespace(project=self.project, task_file=task, role="visual-review",
                               tier="medium", task_name="review")
        self.assertNotIn(a.MAJOR_REVIEW, a.brief(args)["message"])
        a.project_config(self.project).write_text("## Worker hard limits\n- `hybrid_review` `major`\n")
        self.assertTrue(a.brief(args)["message"].endswith(a.MAJOR_REVIEW))
        self.assertIn(a.MAJOR_REVIEW, a.markdown_role("qa"))
        self.assertIn(a.MAJOR_REVIEW, tomllib.loads(a.toml_role("visual-review"))["developer_instructions"])

    def test_claude_hybrid_roles_only(self):
        with self.assertRaisesRegex(ValueError, "Hybrid mode"):
            a.install(self.project, "claude")
        a.install(self.project, mode="hybrid")
        original = (self.project / "AGENTS.md").read_bytes()
        for _ in range(2):
            self.assertEqual(a.install(self.project, "claude")["workers"], len(a.roles()))
        self.assertEqual(original, (self.project / "AGENTS.md").read_bytes())
        settings = json.loads((self.project / ".claude/settings.json").read_text(encoding="utf-8"))
        self.assertEqual({k: len(v) for k, v in settings["hooks"].items()},  # installed twice, registered once
                         {"PreToolUse": 1, "PostToolUse": 1, "SubagentStop": 1})
        own = {"matcher": "Bash", "hooks": [{"type": "command", "command": "mine"}]}
        merged = json.loads(a.claude_hooks({"enabledPlugins": {"x@y": False}, "hooks": {"PreToolUse": [own], "Stop": [own]}}))
        self.assertEqual((merged["enabledPlugins"], merged["hooks"]["PreToolUse"][0], merged["hooks"]["Stop"]),
                         ({"x@y": False}, own, [own]))
        shared = {"matcher": "Bash", "hooks": [*own["hooks"], *merged["hooks"]["PreToolUse"][1]["hooks"]]}
        merged["hooks"]["PreToolUse"] = [shared]
        refreshed = json.loads(a.claude_hooks(merged))
        self.assertEqual(refreshed["hooks"]["PreToolUse"][0], own)
        self.assertEqual(len(refreshed["hooks"]["PreToolUse"]), 2)
        folder = self.project / ".claude/agents"
        for role in a.roles():
            body = (folder / f"game-studio-{role}.md").read_text(encoding="utf-8")
            self.assertIn(f"name: game-studio-{role}\n", body)
            description = next(line for line in body.splitlines() if line.startswith("description: "))
            self.assertEqual(json.loads(description[13:]), a.role(role)[0]["description"])
            self.assertIn("tools: ", body)
            self.assertIn("Never spawn sub-workers", body)
            self.assertIn("T3 Carbon consultation", body)
            self.assertNotIn("never launch sub-agents", body)
            self.assertIn(a.MAJOR_REVIEW, body)
        self.assertFalse((folder / "game-studio-coordinator.md").exists())
        (folder / "game-studio-qa.md").write_text("user role")
        with self.assertRaisesRegex(ValueError, "Unmanaged"):
            a.install(self.project, "claude")

    def test_all_eight_blender_slots(self):
        for n, letter in enumerate("ABCDEFGH"):
            canonical = "blender:slot_" + letter.lower()
            for alias in (f"blender_slot_{9876+n}", "blender-slot-" + letter, f"blender-slot-{n+1}"):
                self.assertEqual(a.blender_lease_names(alias)[0], canonical)
        self.assertEqual(a.blender_lease_names("file.blend"), ("file.blend", ()))

    def test_blender_slot_aliases_contend_in_both_orders(self):
        canonical = "blender:slot_c"
        aliases = (canonical, "blender-slot-C", "blender_slot_9878")
        for held, requested in permutations(aliases, 2):
            with self.subTest(held=held, requested=requested):
                claim = SimpleNamespace(project=self.project, action="claim", resource=held, owner="art1")
                contender = SimpleNamespace(project=self.project, action="claim", resource=requested, owner="art2")
                result = a.lease(claim)
                try:
                    with self.assertRaisesRegex(ValueError, "Resource already leased"):
                        a.lease(contender)
                    self.assertEqual(result["resource"], canonical)
                    contender.action = "release"
                    for spelling in (canonical, requested):
                        contender.resource = spelling
                        with self.assertRaises((ValueError, FileNotFoundError)):
                            a.lease(contender)
                    leases = a.inspect_leases(self.project, audit=False)["leases"]
                    self.assertEqual([(item["resource"], item["owner"]) for item in leases], [(canonical, "art1")])
                    claim.action = "release"
                    self.assertEqual(a.lease(claim)["resource"], canonical)
                    self.assertEqual(a.inspect_leases(self.project, audit=False)["leases"], [])
                finally:
                    for item in a.inspect_leases(self.project, audit=False)["leases"]:
                        a.lease(SimpleNamespace(project=self.project, action="release",
                                                resource=item["resource"], owner=item["owner"]))

    def test_blender_slot_aliases_preserve_legacy_records(self):
        aliases = ("blender-slot-C", "blender_slot_9878")
        base = self.project / ".codex/game-studio/locks"
        for resource in aliases:
            with self.subTest(resource=resource):
                path = base / hashlib.sha256(resource.encode()).hexdigest()
                path.mkdir(parents=True)
                record = json.dumps({"owner": "legacy-owner", "resource": resource})
                (path / "owner.json").write_text(record, encoding="utf-8")
                letter, port = aliases
                for requested in ("blender:slot_c", letter, port):
                    contender = SimpleNamespace(project=self.project, action="claim",
                                                resource=requested, owner="art2")
                    with self.assertRaisesRegex(ValueError, "Resource already leased"):
                        a.lease(contender)
                    contender.action = "release"
                    with self.assertRaises((ValueError, FileNotFoundError)):
                        a.lease(contender)
                    self.assertEqual((path / "owner.json").read_bytes(), record.encode())
                a.lease(SimpleNamespace(project=self.project, action="release",
                                        resource=resource, owner="legacy-owner"))
                self.assertFalse(path.exists())

    def test_blender_slot_alias_release_checks_exact_legacy_owner_first(self):
        canonical, alias = "blender:slot_c", "blender_slot_9878"
        claim = SimpleNamespace(project=self.project, action="claim", resource=canonical, owner="art1")
        a.lease(claim)
        # Simulate a second record left by an older adapter.
        path = self.project / ".codex/game-studio/locks" / hashlib.sha256(alias.encode()).hexdigest()
        path.mkdir()
        (path / "owner.json").write_text(json.dumps({"owner": "legacy-owner", "resource": alias}), encoding="utf-8")
        claim.action = "release"
        claim.resource = alias
        with self.assertRaisesRegex(ValueError, "Only the recorded owner"):
            a.lease(claim)
        claim.owner = "legacy-owner"
        a.lease(claim)
        leases = a.inspect_leases(self.project, audit=False)["leases"]
        self.assertEqual([(item["resource"], item["owner"]) for item in leases], [(canonical, "art1")])

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_lease_claim_cannot_enter_a_snapshot_after_the_dump(self):
        subprocess.run(["git", "init", "-q"], cwd=self.project, check=True)
        ledger, _ = a.studio()
        studio = self.project / ".claude/game-studio"
        studio.mkdir(parents=True)
        con = ledger.connect(studio)
        self.addCleanup(con.close)
        args = SimpleNamespace(project=self.project, action="claim", resource=str(self.project / "source"), owner="art")
        connect = sqlite3.connect

        def try_claim(*_):
            self.assertTrue((studio / "ledger.sql").exists())
            # Make the competing writer fail immediately instead of waiting for this snapshot to finish.
            with patch.object(sqlite3, "connect", lambda db, **kw: connect(db, timeout=0)):
                with self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
                    a.lease(args)
            self.assertFalse((self.project / ".codex/game-studio/locks").exists())

        with patch.object(ledger, "commit_tree", side_effect=try_claim) as commit:
            ledger.snapshot(con, studio, "")
            commit.assert_called_once()
        a.lease(args)

    def test_preflight_refuses_full_worker_capacity_and_low_disk(self):
        args = SimpleNamespace(project=self.project, min_free_gib=0, max_workers=3,
                               active_workers=3, engine_process="", max_engine_runs=0)
        self.assertFalse(a.preflight(args)["ok"])
        args.active_workers = 2
        self.assertTrue(a.preflight(args)["ok"])
        args.min_free_gib = 10**9
        self.assertFalse(a.preflight(args)["ok"])

    def test_shared_studio_and_coordinator_caps(self):
        config = self.project / ".claude/game-studio/project.md"
        config.parent.mkdir(parents=True, exist_ok=True)
        for setting in ("each coordinator keeps its own budget of 4 workers", "`max_workers_per_coordinator` 4"):
            config.write_text("Workers (<max_workers>): at most 12 at once, " + setting)
            cap = a.caps(self.project)
            self.assertEqual(a.worker_slots(cap, 0, 8), 4)
            self.assertEqual(a.worker_slots(cap, 4, 8), 0)
            self.assertEqual(a.worker_slots(cap, 1, 11), 1)
            self.assertEqual(a.worker_slots(cap, 2, 12), 0)

    def test_a_coordinator_can_have_its_own_cap(self):
        config = self.project / ".claude/game-studio/project.md"
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text("Workers (`<max_workers>`): at most 20 at once: `max_workers_claude` 12, `max_workers_codex` 4.")
        for who, own in (("claude", 12), ("codex", 4), ("", 20), ("antigravity", 20)):
            with patch.object(a.studio()[0], "me", return_value=who):
                self.assertEqual(a.caps(self.project)["max_workers"], own, who)

    def test_install_removes_only_its_own_pointers_to_dropped_skills(self):
        a.install(self.project)
        skills = self.project / ".agents/skills"
        for name, text in (("dropped", "---\nname: dropped\n---\n" + a.MARK + "\n"), ("mine", "---\nname: mine\n---\nmy own\n")):
            (skills / name).mkdir()
            (skills / name / "SKILL.md").write_text(text, encoding="utf-8")
        a.install(self.project)
        self.assertFalse((skills / "dropped").exists())
        self.assertTrue((skills / "mine/SKILL.md").exists())
        self.assertTrue((skills / "game-studio/SKILL.md").exists())

    def test_caps_come_from_the_project_file_and_the_hook_denies_at_the_cap(self):
        a.install(self.project, "antigravity")
        hooks = json.loads((self.project / ".agents/hooks.json").read_text(encoding="utf-8"))
        self.assertIn(" hook --project ", hooks["game-studio-caps"]["PreToolUse"][0]["hooks"][0]["command"])
        (self.project / ".claude/game-studio/project.md").write_text(
            "- Plugin options: `engine_process` Godot, `max_engine_runs` 24, `engine_launchers` `run_tests|e2e`.\n"
            "- Workers (`<max_workers>`, user 2026-12-12): at most 4 at once.\n", encoding="utf-8")
        self.assertEqual(a.caps(self.project), {"max_workers": 4, "max_engine_runs": 24,
                                                "engine_process": "Godot", "engine_launchers": "run_tests|e2e",
                                                "external_review": ""})
        task = self.project / "review.md"
        task.write_text("Review x", encoding="utf-8")
        off = SimpleNamespace(project=self.project, role="qa", task_file=task, out=self.project / "r.md", timeout=5)
        with self.assertRaisesRegex(ValueError, "External review is off"):  # off unless the project file names a model
            a.review(off)
        config = self.project / ".claude/game-studio/project.md"
        config.write_text(config.read_text(encoding="utf-8") + "- External review: `external_review` `agy -p {prompt} --model m --add-dir {project}`.\n",
                          encoding="utf-8")
        self.assertEqual(a.caps(self.project)["external_review"], "agy -p {prompt} --model m --add-dir {project}")
        seen = []
        which, run = a.shutil.which, a.subprocess.run
        try:
            a.shutil.which = lambda name: name
            a.subprocess.run = lambda cmd, **kw: seen.append((cmd, (Path(kw["cwd"]) / "review_brief.md").read_text(encoding="utf-8"),
                                                                   kw["env"].get("CLAUDE_CODE_DISABLE_CLAUDE_MDS"))) or SimpleNamespace(
                returncode=0, stderr="", stdout="No defects.\nVERDICT: PASS\n")
            self.assertEqual(a.review(off)["verdict"], "PASS")
            self.assertEqual((seen[0][0][:2], seen[0][0][3:]), (["agy", "-p"], ["--model", "m", "--add-dir", str(self.project.resolve())]))
            self.assertIn("review_brief.md", seen[0][0][2])
            self.assertEqual(seen[0][2], "1")  # the user's CLAUDE.md stays out of a Claude Code review
            self.assertIn("TASK BRIEF\nReview x", seen[0][1])
            self.assertIn("VERDICT: PASS", (self.project / "r.md").read_text(encoding="utf-8"))
            a.subprocess.run = lambda cmd, **kw: SimpleNamespace(returncode=0, stderr="", stdout="I could not open the files.")
            with self.assertRaisesRegex(ValueError, "no verdict"):
                a.review(off)
        finally:
            a.shutil.which, a.subprocess.run = which, run
        with patch.object(a.shutil, "which", return_value="agy"):
            quota = SimpleNamespace(returncode=3, stdout="", stderr="RESOURCE_EXHAUSTED (429)")
            with patch.object(a.subprocess, "run", return_value=quota), self.assertRaises(ValueError):
                a.review(off)
            with patch.object(a.subprocess, "run", side_effect=subprocess.TimeoutExpired("agy", 5)), self.assertRaises(subprocess.TimeoutExpired):
                a.review(off)
        events = [json.loads(x) for x in (config.parent / "ledger.db.events").read_text().splitlines()]
        self.assertEqual([e["outcome"] for e in events if e["kind"] == "review_end"],
                         ["error", "PASS", "no_verdict", "quota", "timeout"])
        self.assertEqual({e["attempt"] for e in events if e["kind"] == "review_start"},
                         {e["attempt"] for e in events if e["kind"] == "review_end"})
        args = SimpleNamespace(project=self.project)
        call = lambda name, **kw: {"toolCall": {"name": name, "args": kw}}
        runs, workers = a.engine_runs, a.running_workers
        try:
            a.engine_runs, a.running_workers = lambda name: 24, lambda project: 4
            self.assertEqual(a.hook(args, call("run_command", CommandLine="tools/run_tests.sh x"))["decision"], "deny")
            for launch in ("godot --headless -s x.gd", '"C:\\e\\Godot_v4.7.1_console.exe" --path mm', "x && Godot -e"):
                self.assertEqual(a.hook(args, call("run_command", CommandLine=launch))["decision"], "deny", launch)
            for harmless in ("git status", "tools/godot_runs.sh", "cat mm/project.godot", "tasklist | grep -i godot"):
                self.assertEqual(a.hook(args, call("run_command", CommandLine=harmless)), {}, harmless)
            self.assertEqual(a.hook(args, call("invoke_subagent", TypeName='"game-studio-qa"', Prompt="x"))["decision"], "deny")
            a.engine_runs, a.running_workers = lambda name: 23, lambda project: 3
            self.assertEqual(a.hook(args, call("run_command", CommandLine="godot --headless")), {})
            self.assertEqual(a.hook(args, call("invoke_subagent", TypeName='"game-studio-qa"', Prompt=self.brief)), {})
            # a brief names the clone path (game-studio-skill): only TypeName makes a studio launch
            self.assertEqual(a.hook(args, call("invoke_subagent", TypeName='"helper"', Prompt="game-studio-skill")), {})
            a.running_workers = lambda project: 4
            self.assertEqual(a.hook(args, call("invoke_subagent", TypeName='"helper"', Prompt="game-studio-skill")), {})
            a.running_workers = lambda project, who=None: 3
            flags = SimpleNamespace(project=self.project, min_free_gib=0, max_workers=None, active_workers=None,
                                    engine_process=None, max_engine_runs=None)
            self.assertTrue(a.preflight(flags)["ok"])
            self.assertEqual((flags.max_workers, flags.max_engine_runs, flags.active_workers), (4, 24, 3))
        finally:
            a.engine_runs, a.running_workers = runs, workers

    def test_overnight_briefs(self):
        def launch(prompt, role="art-owner"):
            return a.hook(SimpleNamespace(project=self.project), {"toolCall": {"name": "invoke_subagent",
                "args": {"TypeName": json.dumps("game-studio-" + role), "Prompt": json.dumps(prompt)}}})
        self.assertEqual(launch(self.brief), {})
        self.assertEqual(launch(self.brief.replace("none (local checks)", "one, two, three"))["decision"], "deny")
        for line in self.brief.splitlines():
            self.assertIn(line.split(":")[0], launch(self.brief.replace(line, ""))["reason"])
        self.assertEqual(launch(self.brief.split("\n", 1)[1], "surveyor"), {})
        self.assertEqual(launch(self.brief.replace("#7", "none (vault upkeep)"), "knowledge-keeper"), {})
        self.assertEqual(launch("RULES\n" * 20 + "\nTASK BRIEF\n" + self.brief), {})
        features = a.studio()[1].brief_features
        for ledger in ("#4259 (row SHRINE_WP)", "task #4259", "python ledger.py; your task 4259"):
            for names, count in (("none (reason)", 0), ("blender-core, blender-asset-qa", 2),
                                 ("game-studio:godot-ui (HUD) <- FIRST ACTION", 1)):
                row = features(f"LEDGER: {ledger}\nSKILLS: {names}")
                self.assertEqual((row["task"], row["skills"]), (4259, count))

    def test_private_desktop_guard(self):
        def run(cmd):
            return a.hook(SimpleNamespace(project=self.project), {"toolCall": {"name": "run_command",
                "args": {"CommandLine": json.dumps(cmd), "Cwd": json.dumps(str(self.project))}}})
        self.assertEqual(run("godot --path mm"), {})
        (self.project / "tools").mkdir()
        for name in ("window_lock.sh", "isolated_desktop.py"):
            (self.project / "tools" / name).touch()
        script = self.project / "capture test.ps1"
        script.write_text('$godot="Godot_v4.exe"\n$args=@("--path","mm")\n& $godot @args')
        launch = f'powershell -ExecutionPolicy Bypass -File "{script}"'
        wrapper = "bash tools/window_lock.sh run --timeout 240 -- "
        for command in (launch, "python prep.py; " + launch, "godot --path mm", '& ".\\Godot_v4.exe" --position -2400,0',
                        "$env:MM_SHOW_WINDOW='1'; " + wrapper + launch, wrapper + launch + "; godot --path mm"):
            self.assertEqual(run(command).get("decision"), "deny", command)
        for command in (wrapper + launch, wrapper + "godot --path mm", "godot --headless --path mm",
                        f'Get-Content "{script}"', "tasklist | grep -i godot", "Get-ChildItem 'assets/godot'",
                        "bash tools/godot_runs.sh", '$godot = "C:\\game\\Godot_v4.exe"',
                        'Write-Output "=== DISK & GODOT ==="', 'Start-Process -FilePath godot `\n --headless'):
            self.assertEqual(run(command), {}, command)

    def test_antigravity_reminders_and_run_records(self):
        """A coordinator launch is refused once for a silent worker, then passes; finished workers are recorded."""
        import json, os, time
        d = self.project / ".claude/game-studio"
        d.mkdir(parents=True)
        con = a.studio()[0].connect(d)
        con.execute("INSERT INTO rows(key,title) VALUES('R','row')")
        try:
            con.executemany("INSERT INTO tasks(id,row,title,kind,status,created,updated) VALUES(?,'R','t','task',?,'x','x')",
                            [(7, "running"), (8, "done")])
        finally:
            con.close()
        con = a.studio()[0].connect(d)
        con.execute("UPDATE tasks SET agent='claude',status='running' WHERE id=8")
        self.assertEqual(a.running_workers(self.project), 1)
        self.assertEqual(a.running_workers(self.project, "claude"), 2)
        self.assertEqual(a.running_workers(self.project, ""), 2)
        con.execute("UPDATE tasks SET status='done' WHERE id=8")
        con.close()
        brain, root = self.project / "brain", "11111111-1111-1111-1111-111111111111"
        step = lambda **kw: json.dumps({"created_at": "2026-12-13T08:00:00Z", **kw}) + "\n"

        def worker(name, task, age_min):
            log = brain / name / ".system_generated/logs/transcript.jsonl"
            log.parent.mkdir(parents=True)
            log.write_text(step(content=f"sender={root} content=LEDGER: #{task} (ledger)") +
                           step(model="gemini-helium-tiered-xhigh", input_tokens=10, output_tokens=5, tool_calls=[{"name": "read_file"}]) +
                           json.dumps({"created_at": "2026-12-13T08:04:00Z"}) + "\n", encoding="utf-8")
            os.utime(log, (time.time() - age_min * 60,) * 2)
            return log
        done = "22222222-2222-2222-2222-222222222222"
        worker("w-old", 7, 90), worker(done, 8, 50)
        with closing(sqlite3.connect(d / "ledger.db")) as db, db:
            db.execute("UPDATE tasks SET updated=? WHERE id=7", (time.strftime("%Y-%m-%d %H:%M"),))
        self.assertEqual(a.silent_workers(self.project, brain, root), {})
        with closing(sqlite3.connect(d / "ledger.db")) as db, db:
            db.execute("UPDATE tasks SET updated='2026-01-01 00:00' WHERE id=7")
        own = brain / root / ".system_generated/logs/transcript.jsonl"
        own.parent.mkdir(parents=True)
        launch = lambda role: step(tool_calls=[{"name": "invoke_subagent", "args": {"TypeName": f'"game-studio-{role}"'}}])
        own.write_text(launch("designer") + step(type="GENERIC", content="tool call denied by pre-tool hook: x") +
                       launch("qa") +
                       step(type="GENERIC", content='Created the following subagent: {"conversationId": "' + done + '"}'),
                       encoding="utf-8")
        self.assertEqual(a.silent_workers(self.project, brain, root), {7: 90})
        worker("w-new", 7, 5)  # a fresh worker on the same task: the old transcript no longer counts
        self.assertEqual(a.silent_workers(self.project, brain, root), {})
        (brain / "w-new/.system_generated/logs/transcript.jsonl").unlink()
        data = {"toolCall": {"name": "invoke_subagent", "args": {"TypeName": '"game-studio-qa"', "Prompt": self.brief}},
                "conversationId": root, "rootConversationId": root, "transcriptPath": str(own)}
        detach = a.studio()[0].detach
        try:
            a.studio()[0].detach = lambda argv: None
            args = SimpleNamespace(project=self.project)
            poll = {**data, "toolCall": {"name": "manage_subagents"}}
            self.assertIn("task 7 is running", a.hook(args, poll)["reason"])
            self.assertEqual(a.hook(args, poll), {})
            (d / "ledger.db.agy").unlink()
            first = a.hook(args, data)
            self.assertEqual(first["decision"], "deny")
            self.assertIn("task 7 is running", first["reason"])
            self.assertEqual(a.hook(args, data), {})  # told once: the repeat launch passes
            self.assertEqual(a.hook(args, {**data, "conversationId": "a-worker"}), {})
        finally:
            a.studio()[0].detach = detach
        runs = SimpleNamespace(project=self.project, brain=brain, root=root)
        self.assertEqual(a.agy_runs(runs), {"recorded": 1})  # task 8 is done; task 7 is still running
        row = json.loads((d / "ledger.db.runs").read_text(encoding="utf-8"))
        self.assertEqual((row["task"], row["role"], row["tier"], row["tools"], row["tokens"], round(row["minutes"])),
                         (8, "qa", "helium", 1, 15, 4))  # the refused designer launch made no worker
        self.assertEqual(a.agy_runs(runs), {"recorded": 0})

    def test_release_versions_match(self):
        plugin = json.loads(a.read(a.ROOT / ".claude-plugin/plugin.json"))
        market = json.loads(a.read(a.ROOT / ".claude-plugin/marketplace.json"))
        self.assertEqual(plugin["version"], "1.50.0")
        self.assertEqual(market["plugins"][0]["version"], plugin["version"])


if __name__ == "__main__":
    unittest.main()
