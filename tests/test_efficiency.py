"""Compact coordinator reads, evidence safety and bounded resource waits."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import codex_adapter as adapter
import estimate
import evidence
import gate
import ledger


class EfficiencyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.d = self.root / ".claude/game-studio"
        self.d.mkdir(parents=True)
        (self.d / "project.md").write_text(
            "- Evidence folder: `proof/<task>/`\n"
            "- Workers (`<max_workers>`): 6 across the studio, `max_workers_claude` 3\n"
            "## Worker hard limits\n- `hybrid_review` `major`\n- `verification_mode` `milestone`\n")
        (self.root / "AGENTS.md").write_text("<!-- game-studio:hybrid -->\n")
        self.env = dict(os.environ, GAME_STUDIO_DIR=str(self.d), GAME_STUDIO_TEST_HARNESS="claude",
                        GAME_STUDIO_ESTIMATES="off", GAME_STUDIO_OVERNIGHT="off")

    def call(self, *args, ok=True, who="claude"):
        result = subprocess.run([sys.executable, str(SCRIPTS / "ledger.py"), *args], cwd=self.root,
                                env={**self.env, "GAME_STUDIO_TEST_HARNESS": who}, text=True, capture_output=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout if ok else result.stderr

    def seed(self):
        self.call("row", "add", "UI", "Interface")
        self.call("add", "Build", "--row", "UI", "--check", "The bar is visible in the game")

    def test_focus_preserves_ownership_dependencies_checks_and_leases(self):
        self.seed()
        self.call("add", "Child", "--row", "UI", "--from", "1", "--check", "The gate is loaded in game")
        self.call("add", "Consumer", "--row", "UI", "--after", "1", "--check", "The main menu still opens")
        self.call("start", "2", "--owner", "prep", who="codex")
        adapter.update_lease(SimpleNamespace(resource="blender:slot_a", action="claim", task=2, owner="task_2"), self.root)
        self.call("hold", "--mine")
        result = json.loads(self.call("focus", "1", "2", "3", "--json"))
        self.assertEqual((result["hold"], result["cap"], result["free"], result["total"]), (True, 3, 0, 1))
        self.assertTrue(result["major_review"])
        self.assertEqual(result["leases"][0]["task"], 2)
        parent, child, consumer = result["tasks"]
        self.assertEqual(parent["blockers"], [2])
        self.assertIn("leave with codex", child["warnings"])
        self.assertEqual(consumer["needs"], [1])
        self.assertEqual([t["id"] for t in json.loads(self.call("focus", "--json"))["tasks"]], [1])
        self.assertIn("launches enabled", self.call("focus", "1", "--mechanical", "prep", ok=False))
        self.assertIn("item(s) 2", self.call("done", "1", ok=False))

    def test_repeat_review_marks_missing_changed_and_failed_proofs_without_altering_checks(self):
        self.seed()
        self.call("check", "add", "1", "The gate opens under the map", "The hero renders in combat")
        self.call("check", "pass", "1", "1", "--evidence", "view.png")
        self.call("check", "pass", "1", "2", "--evidence", "gone.png")
        self.call("check", "fail", "1", "3", "--defect", "lost-helm", "--note", "Helmet is missing",
                  "--evidence", "failed.png")
        (self.root / "view.png").write_bytes(b"example")
        before = self.call("check", "list", "1")
        checks = json.loads(self.call("focus", "1", "--json"))["tasks"][0]["checks"]
        self.assertEqual([c["action"] for c in checks], ["inspect", "recheck", "verify"])
        self.assertIn("lost-helm", checks[2]["failure"])
        self.assertEqual(checks[2]["failed_proof"], "failed.png")
        self.assertIn("1 passed recheck", self.call("focus", "1", "--changed", "unknown"))
        result = self.call("focus", "1", "--changed", "actor.glb", "--affected", "1")
        self.assertIn("actor.glb", result)
        self.assertIn("1 passed recheck", result)
        self.assertEqual(before, self.call("check", "list", "1"))
        self.assertIn("live check", self.call("focus", "1", "--affected", "4", ok=False))
        self.assertIn("one task", self.call("focus", "--changed", "actor", ok=False))

    def test_independent_review_link_and_trial_assignment(self):
        self.seed()
        arm = ledger.mechanical_arm(1)
        trial = f"TRIAL: mechanical-v1 prep {arm}"
        self.assertEqual(json.loads(self.call("focus", "1", "--mechanical", "prep", "--json"))["trial"], trial)
        self.call("focus", "1", "--mechanical", "visual-review", ok=False)
        with patch.object(estimate, "head_start"), patch("overnight.request"):
            gate.worker_started(dict(tool_input=dict(subagent_type="game-studio-prep"),
                                     tool_response=dict(agentId="a1", resolvedModel=arm)), "prep",
                                trial + "\nLEDGER: your task 1", self.root)
        launch = gate.start_event(self.d, "a1")
        self.assertEqual((launch["trial"], launch["assigned"]), ("mechanical-v1", arm))
        self.assertEqual(launch["est"]["profile"], "hybrid/milestone/major")
        ledger.emit(self.d, "worker_start", agent="a12", role="visual-review", task=1)
        ledger.emit(self.d, "worker_start", agent="a123", role="visual-review", task=2)
        for agent in ("a1", "a123", "missing"):
            self.call("check", "pass", "1", "1", "--evidence", "ok.png", "--reviewer", agent, ok=False)
        self.call("check", "pass", "1", "1", "--evidence", "ok.png", "--reviewer", "a12")
        self.assertEqual(json.loads((self.d / ledger.EVENTS).read_text().splitlines()[-1])["reviewer"], "a12")

    def test_fresh_child_is_absent_even_with_concurrent_allocations(self):
        with ThreadPoolExecutor(8) as workers:
            names = list(workers.map(lambda _: evidence.reserve(self.root, "tower", "art", "capture"), range(20)))
        self.assertEqual(len(set(names)), len(names))
        for name in names:
            self.assertTrue(name.startswith("proof/art/tower_"))
            path = self.root / name
            self.assertTrue(path.parent.is_dir())
            self.assertFalse(path.exists())
        for name in ("../escape", "\\\\server", "/tmp", "C:bad", "NUL", "x."):
            with self.assertRaises(ValueError):
                evidence.reserve(self.root, "view", name)
        (self.d / "project.md").write_text("- Evidence folder: `../other/<task>/`")
        with self.assertRaises(ValueError):
            evidence.reserve(self.root, "view")

    def test_summary_reports_early_failures_without_dumping_the_whole_file(self):
        path = self.root / "capture.log"
        path.write_text("SCRIPT ERROR: crash\n" + "detail\n" * 30000 + "x" * 12000 + " Parse Error\nfinished\n")
        result = evidence.summary(path, 2)
        self.assertEqual(result["marker_lines"], 2)
        self.assertIn("Parse Error", result["first_markers"][1][1])
        self.assertLess(len(json.dumps(result)), 1100)

    def test_wait_observes_aliases_and_holds_never_takes_or_frees_a_lease(self):
        args = SimpleNamespace(project=self.root, resource="blender-slot-A", timeout=1, engine=False,
                               action="claim", owner="task_1", task=1)
        adapter.update_lease(args, self.root)
        args.resource = "blender:slot_a"
        with patch.object(adapter.time, "monotonic", side_effect=[0, 2, 2]):
            self.assertEqual(adapter.wait_for_slot(args)["outcome"], "timeout")
        self.assertEqual(len(adapter.inspect_leases(self.root, False)["leases"]), 1)
        args.action = "release"
        adapter.update_lease(args, self.root)
        self.assertTrue(adapter.wait_for_slot(args)["ok"])
        self.assertEqual(adapter.inspect_leases(self.root, False)["leases"], [])
        (self.d / ledger.HOLD).touch()
        self.assertEqual(adapter.wait_for_slot(args)["outcome"], "hold")
        args.engine = True
        with self.assertRaises(ValueError):
            adapter.wait_for_slot(args)

    def test_calibration_uses_launched_forecasts_and_matching_profiles(self):
        features = dict(profile="hybrid/milestone/major", model="opus-5-6", role="art-owner")
        rows = [dict(features, minutes=15, forecast=[10, 40]) for _ in range(22)]
        for attr, value in (("model", "opus-5-5"), ("profile", "studio/strict/all"), ("role", "prep")):
            rows.extend(dict(features, minutes=90, forecast=[10, 40], **{attr: value}) for _ in range(50))
        p = {"p50": 10, "p85": 40}
        estimate.calibrate_minutes(p, rows, features)
        self.assertEqual(p, dict(p50=10, p85=22.812, calibration=dict(scope="role", n=22)))
        p = {"p50": 10, "p85": 40}
        estimate.calibrate_minutes(p, rows, {**features, "role": "new"})
        self.assertEqual(p["calibration"]["scope"], "profile")
        self.assertAlmostEqual(p["p85"], (72 * 90 + 10 * 40) / 82, places=3)

    def test_refit_uses_history_count_and_one_request(self):
        model = dict(seen=9447, runs=4000)
        self.assertFalse(estimate.refit_due(9448, model))
        self.assertTrue(estimate.refit_due(9547, model))
        with patch.object(ledger, "detach") as detached:
            estimate.background_fit(self.d)
            estimate.background_fit(self.d)
            detached.assert_called_once()

    def test_unchanged_install_does_not_reformat_settings_or_rewrite_roles(self):
        adapter.install(self.root, "claude")
        settings = self.root / ".claude/settings.json"
        original = json.dumps(json.loads(settings.read_text(encoding="utf-8")))
        settings.write_text(original)
        with patch.object(Path, "write_bytes", side_effect=AssertionError("unexpected rewrite")):
            adapter.install(self.root, "claude")
        self.assertEqual(settings.read_text(), original)
