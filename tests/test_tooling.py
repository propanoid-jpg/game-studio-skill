import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


class Tooling(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.d = self.root / ".claude/game-studio"
        self.d.mkdir(parents=True)
        (self.d / "project.md").write_text("Workers (<max_workers>): 4")
        self.call("ledger", "row", "add", "MAP", "Town map")
        self.call("ledger", "add", "Build map", "--row", "MAP", "--check", "Town map opens at both gates")

    def call(self, tool, *args, ok=True):
        env = dict(os.environ, GAME_STUDIO_DIR=str(self.d), GAME_STUDIO_TEST_HARNESS="codex",
                   GAME_STUDIO_ESTIMATES="off")
        r = subprocess.run([sys.executable, SCRIPTS / (tool + ".py"), *args],
                           cwd=self.root, env=env, capture_output=True, text=True)
        self.assertEqual(ok, r.returncode == 0, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return r.stdout if ok else r.stderr

    def test_batch_inspection(self):
        self.call("ledger", "add", "Gate", "--row", "MAP")
        result = self.call("ledger", "show", "1", "2", "1")
        self.assertEqual(result.count("#1 queued"), 1)
        self.assertIn("#2 queued", result)

    def test_hybrid_repairs_keep_the_original_id(self):
        (self.root / "AGENTS.md").write_text("<!-- game-studio:hybrid -->\n")
        config = self.d / "project.md"
        config.write_text("## Worker hard limits\n- `hybrid_review` `major`\n")
        repair = ("ledger", "add", "Repair gate", "--row", "MAP")
        self.call("ledger", "check", "pass", "1", "1", "--evidence", "map.png")
        self.call("ledger", "done", "1", "--evidence", "map.png")
        self.assertIn("Fix on task 1", self.call(*repair, "--from", "1", ok=False))
        self.call("ledger", "check", "fail", "1", "1", "--note", "Gate is missing", "--evidence", "gate.png")
        self.assertIn("#1 queued", self.call("ledger", "show", "1"))
        self.assertIn("focus 1", self.call(*repair, "--independent", "  ", ok=False))
        self.assertIn("task 2 queued", self.call("ledger", "add", "River", "--row", "MAP",
                                                 "--independent", "Separate river crossing"))
        self.assertIn("Separate river crossing", self.call("ledger", "show", "2"))
        self.assertIn("Fix on task 1", self.call(*repair, "--from", "1", "--after", "2", ok=False))
        self.assertIn("task 3 queued", self.call("ledger", "add", "Review", "--row", "MAP",
                                                 "--from", "1", "--after", "1,2"))
        config.write_text("## Worker hard limits\n- `hybrid_review` `all`\n")
        self.assertIn("task 4 queued", self.call(*repair, "--from", "1"))

    def test_hybrid_major_review(self):
        agents = self.root / "AGENTS.md"
        agents.write_text("<!-- game-studio:hybrid -->\n")
        config = self.d / "project.md"
        config.write_text("## Worker hard limits\n- `hybrid_review` `major`\n")
        finding = ("ledger", "finding", "Kiln", "--from", "1", "--check", "Entrance gate visible", "--sev")
        for severity in ("S3", "S2"):
            self.assertIn("report only", self.call(*finding, severity, "--director", ok=False))
        for severity in ("S0", "S1"):
            self.assertIn("director", self.call(*finding, severity, ok=False))
        self.assertIn("finding 2 recorded", self.call(*finding, "S1", "--director"))
        agents.write_text("<!-- game-studio:direct -->\n")
        self.assertIn("finding 3 recorded", self.call(*finding, "S3"))
        agents.write_text("<!-- game-studio:hybrid -->\n")
        config.write_text("## Worker hard limits\n- `hybrid_review` `all`\n")
        self.assertIn("finding 4 recorded", self.call(*finding, "S2"))

    def test_agent_workflow(self):
        self.assertIn("show --help", self.call("ledger", "show", "bad", ok=False))
        self.assertIn("check(s) 1", self.call("ledger", "show", "1"))
        self.assertIn("show 1", self.call("ledger", "done", "1", ok=False))
        self.assertIn("Free slots 4", self.call("ledger", "status"))
        self.call("ledger", "check", "pass", "1", "1", "--evidence", "map.png")
        self.assertIn("ledger.py done 1", self.call("ledger", "show", "1"))
        self.call("ledger", "done", "1")
        lease = ["--project", ".", "--resource", "blender", "--owner", "task_1"]
        self.call("codex_adapter", "lease", "claim", *lease)
        self.call("ledger", "hold", "--all")
        self.call("ledger", "hold", "--all", "--off")
        report = json.loads(self.call("dashboard", "weekly"))
        self.assertEqual((report["invalid_show"], report["lease_review"], report["idle"]), (1, 1, 100))
        self.assertEqual(report["acceptance"]["refused"], 1)
        record = json.loads(self.call("codex_adapter", "lease", "audit", "--project", "."))["leases"][0]
        self.assertEqual((record["runtime"], record["task"], record["status"]), ("codex", 1, "done"))
        self.call("codex_adapter", "lease", "release", *lease[:-1], "other", ok=False)
        self.call("codex_adapter", "lease", "release", *lease)
        self.assertFalse(json.loads(self.call("codex_adapter", "lease", "list", "--project", "."))["leases"])

    def test_codex_and_dashboard(self):
        from datetime import datetime, timezone
        stamp = datetime.now(timezone.utc).isoformat()
        rows = [{"type":"session_meta","payload":{"id":"worker","cwd":str(self.root),"agent_path":"/root/task_1",
                "agent_role":"game-studio-feature-dev","timestamp":stamp}},
                {"type":"turn_context","payload":{"model":"gpt-6"}},
                {"type":"response_item","payload":{"type":"function_call"}},
                {"type":"event_msg","timestamp":stamp,"payload":{"type":"task_complete"}}]
        (self.root / "rollout-a.jsonl").write_text("\n".join(map(json.dumps, rows)))
        self.assertIn("1 runs", self.call("estimate", "codex", self.d, self.root))
        self.assertIn("0 runs", self.call("estimate", "codex", self.d, self.root))
        self.call("estimate", "fit", self.d)
        week = json.loads(self.call("dashboard", "state"))["weekly"]
        self.assertEqual(week["groups"][0]["role"], "feature-dev")
        self.assertEqual(week["groups"][0]["linked"], 1)
        self.assertEqual(week["attribution"], 100)
        self.assertIsNone(week["idle"])

    def test_invalid_usage(self):
        self.assertIn("Did you mean show", self.call("ledger", "shwo", ok=False))
        self.assertIn("--help", self.call("codex_adapter", "lease", "claim", "--project", ".", ok=False))
        self.assertIn("--help", self.call("estimate", "backfill", ok=False))
        self.assertIn("--help", self.call("board", "out.png", "--box", "bad", "a=x", ok=False))

    def test_help_is_safe_and_discoverable(self):
        for script in SCRIPTS.glob("*.py"):
            if script.stem in ("cli", "dispatch", "weekly", "migrations", "migration_mm"):  # internal modules
                continue
            with self.subTest(tool=script.stem):
                self.assertTrue(self.call(script.stem, "--help").strip())
        self.assertIn("--goal", self.call("t3_adapter", "refill", "--help"))
        for tool, commands in [("ledger", ("check", "row", "show", "done", "refill", "reserve", "returned")),
                               ("codex_adapter", ("lease", "preflight", "runs"))]:
            for command in commands:
                self.assertIn("Example:", self.call(tool, command, "--help"))

    def test_legacy_and_broken_leases_fail_closed(self):
        base = self.root / ".codex/game-studio/locks"
        for name in ("old", "broken"):
            (base / name).mkdir(parents=True)
        (base / "old/owner.json").write_text('{"owner":"task_1","resource":"slot"}')
        leases = json.loads(self.call("codex_adapter", "lease", "audit", "--project", "."))
        self.assertEqual(leases["review"], 2)
        self.assertEqual(leases["leases"][1]["status"], "queued")
        self.assertTrue((base / "broken").exists())

    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_dashboard_javascript_parses(self):
        page = (SCRIPTS / "dashboard.html").read_text(encoding="utf-8")
        js = page.split("<script>", 1)[1].split("</script>", 1)[0]
        subprocess.run(["node", "--check"], input=js.encode("utf-8"), check=True)

    def test_weekly_comparison_and_hold(self):
        import time
        now = time.time() - 1
        events = [{"kind":"acceptance_refused", "id":1, "ts":now-8*86400},
                  {"kind":"accepted", "id":1, "ts":now},
                  {"kind":"status", "id":1, "to":"done", "ts":now},
                  {"kind":"status", "id":1, "to":"running", "by":"antigravity", "ts":now},
                  {"kind":"review_start", "by":"codex", "attempt":"a", "ts":now},
                  {"kind":"review_end", "by":"codex", "attempt":"a", "outcome":"quota", "seconds":7, "ts":now},
                  {"kind":"review_start", "by":"codex", "attempt":"b", "ts":now},
                  {"kind":"capacity", "hold":True, "running":0, "ready":2, "cap":5, "ts":now}]
        (self.d / "ledger.db.events").write_text("\n".join(map(json.dumps, events)))
        week = json.loads(self.call("dashboard", "weekly"))
        self.assertEqual(week["reduction"], 100)
        self.assertEqual(week["starts"], {"agy":1})
        self.assertIsNone(week["idle"])
        self.assertEqual(week["hybrid"]["antigravity"]["unspecified"], 1)
        self.assertEqual(week["hybrid"]["codex"]["reviews"], {"quota": 1})
        self.assertEqual(week["hybrid"]["codex"]["unfinished"], 1)
        self.assertEqual(week["hybrid"]["codex"]["seconds"], 7)
