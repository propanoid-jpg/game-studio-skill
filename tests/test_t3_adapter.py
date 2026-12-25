"""Local T3 contract tests. Real studio files, SQLite, holds and leases. No provider sessions."""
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
import t3_adapter as t
import ledger
import codex_adapter as studio


class T3Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="t3 project ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.d = self.root / ".claude/game-studio"
        self.d.mkdir(parents=True)
        self.enterContext(patch.dict(os.environ, GAME_STUDIO_DIR=str(self.d), GAME_STUDIO_TEST_HARNESS="codex"))
        self.enterContext(patch.object(ledger, "_me", []))
        self.enterContext(patch.object(ledger, "_studio", []))
        self.config = self.d / "project.md"
        self.config.write_text("Workers (<max_workers>): 3, `max_workers_codex` 2\n")
        (self.root / "AGENTS.md").write_text(studio.HYBRID + "\n")
        self.con = ledger.connect(self.d)
        self.addCleanup(self.con.close)
        self.con.execute("INSERT INTO rows (key,title) VALUES ('ROW','Town')")
        for i in range(1, 4):
            ledger.add_task(self.con, f"Repair gate {i}", "ROW", checks=["Town gate opens from each side"])
        self.args = self.brief(1)
        self.rows = {}
        self.calls = []
        self.handoff = {"task": 1, "role": "feature-dev", "result": "ready", "summary": "Gate repaired",
                        "next": "Review proof", "evidence": ["proof.txt"]}
        (self.root / "proof.txt").write_text("existing proof")
        self.cli = self.enterContext(patch.object(t, "t3", side_effect=self.server))

    def brief(self, task):
        path = self.root / f"brief {task}.txt"
        path.write_text(f"SKILLS: none (local check)\nCHUNK MODEL: test-model; complexity: medium; reason: logic\n"
                        f"LEDGER: #{task}\nLONG RUNS: none\nVERIFY: Check the gate.\n", encoding="utf-8")
        return SimpleNamespace(task=task, task_file=path, model="test-model", role="feature-dev",
                               resource=[], min_free_gib=0, wait=False, previous_exited=False)

    def server(self, project, *args, message=None, wait=False):
        if project == self.root.parent:
            raise ValueError("No T3 Code project matches '.'.")
        self.assertEqual(project, self.root)
        if args == ("--version",):
            return "t3 v0.1.17"
        if "--help" in args:
            return "--provider --model --option --output-schema --wait --json"
        if args[1] == "list":
            return [row for row in self.rows.values() if not row.get("parentThreadId")]  # as the CLI does
        if args[1] == "show":
            return {"thread": self.rows[args[2]], "error": None,
                    "messages": [{"role": "assistant", "text": json.dumps(self.handoff), "runId": "run"}]}
        self.assertEqual(args[:4], ("thread", "start", ".", "-"))
        self.assertNotIn("--worktree", args)
        self.assertEqual(wait, "--wait" in args)
        self.assertEqual(wait, "--output-schema" in args)
        self.calls.append((args, message))
        get = lambda flag: args[args.index(flag) + 1]
        identity = f"thread:{len(self.calls)}"
        self.rows[identity] = {"threadId": identity, "projectId": "project", "model": get("--model"),
                               "title": get("--title"), "providerInstanceId": get("--provider"),
                               "worktreePath": None, "status": "completed", "latestRunId": "run", "runCount": 1}
        return {"threadId": identity, "projectId": "project", "runId": "run",
                **({"output": self.handoff, "status": "completed"} if wait else {})}

    def test_install_doctor_and_history(self):
        for runtime in ("codex", "antigravity", "claude"):
            studio.install(self.root, runtime)
        self.rows["import:a"] = {"threadId": "import:a", "projectId": "project",
                                 "providerInstanceId": "codex", "status": "idle"}
        report = t.doctor(self.root)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["profiles"], dict.fromkeys(t.PROVIDERS, 15))
        self.assertEqual(report["threads"], [])
        self.assertEqual(report["idle_imports"], {"codex": 1})
        pointer = self.root / ".claude/skills/studio-t3/SKILL.md"
        pointer.write_text("mine")
        self.assertFalse(t.doctor(self.root)["ok"])
        with self.assertRaisesRegex(ValueError, "Unmanaged"):
            studio.install(self.root, "claude")
        self.assertEqual(pointer.read_text(), "mine")
        self.assertFalse(self.calls)

    def test_launch_and_collect_never_accept(self):
        record = t.launch(self.root, self.args)
        args, message = self.calls[0]
        self.assertIn("codex", args)
        self.assertIn("CANONICAL WORKER RULES", message)
        self.assertIn("PROJECT SETTINGS AND HARD LIMITS", message)
        self.assertIn("LEDGER: #1", message)
        self.assertEqual(t.status(self.root)["assignments"], [record])
        result = t.collect(self.root, 1)
        self.assertEqual(result["results"][0]["handoff"], self.handoff)
        self.assertEqual(self.con.execute("SELECT agent,owner,status FROM tasks WHERE id=1").fetchone(),
                         ("codex", "feature-dev", "running"))
        self.assertEqual(ledger.checks_left(self.con, 1), (1, ["1"]))
        with self.assertRaisesRegex(ValueError, "queued"):
            t.launch(self.root, self.args)
        self.assertEqual(len(self.calls), 1)

    def test_interrupted_cli_recovers_only_original_run(self):
        def lose_reply(project, *args, **kw):
            result = self.server(project, *args, **kw)
            if args[1] == "start":
                raise subprocess.TimeoutExpired("t3", 30)
            return result
        self.cli.side_effect = lose_reply
        with self.assertRaisesRegex(ValueError, "Task reserved"):
            t.launch(self.root, self.args)
        self.assertNotIn("threadId", t.running(self.root)[0])
        with self.assertRaises(ValueError):
            t.launch(self.root, self.args)
        self.assertEqual(t.collect(self.root, 1)["results"][0]["handoff"], self.handoff)
        self.assertEqual(t.running(self.root)[0]["threadId"], "thread:1")
        self.assertEqual(len(self.calls), 1)

    def test_failed_or_foreign_threads_and_malformed_evidence(self):
        record = t.launch(self.root, self.args)
        row = self.rows[record["threadId"]]
        for change in ({"worktreePath": "../other"}, {"model": "other"}, {"latestRunId": "other"},
                       {"runCount": 2}, {"providerInstanceId": "claudeAgent"}):
            with self.subTest(change=change), patch.dict(row, change):
                self.assertFalse(t.collect(self.root, 1)["ok"])
        for change in ({"task": True}, {"role": "qa"}, {"result": "passed"}, {"evidence": []},
                       {"evidence": ["../outside"]}, {"evidence": ["absent.txt"]}):
            with self.subTest(change=change), patch.dict(self.handoff, change):
                self.assertFalse(t.collect(self.root, 1)["ok"])
        for state in ("running", "failed", "waiting_for_input"):
            with self.subTest(state=state), patch.dict(row, status=state):
                self.assertNotIn("handoff", t.collect(self.root, 1)["results"][0])
        self.assertEqual(ledger.checks_left(self.con, 1)[1], ["1"])

    def test_personal_pause_works_offline_and_never_clears_other_holds(self):
        other = self.d / (ledger.HOLD + ".claude")
        other.touch()
        self.assertTrue(t.hold(self.root, False)["on_hold"])
        with self.assertRaisesRegex(ValueError, "hold"):
            t.launch(self.root, self.args)
        global_hold = self.d / ledger.HOLD
        global_hold.touch()
        with self.assertRaisesRegex(ValueError, "Global"):
            t.hold(self.root, True)
        self.assertTrue(global_hold.is_file())
        global_hold.unlink()
        self.assertFalse(t.hold(self.root, True)["on_hold"])
        self.assertTrue(other.exists())
        self.cli.assert_not_called()
        t.launch(self.root, self.args)
        t.hold(self.root, False)
        with self.assertRaisesRegex(ValueError, "outstanding"):
            t.hold(self.root, True)
        self.assertTrue(ledger.on_hold(self.d))

    def test_final_slot_is_reserved_once(self):
        self.con.execute("UPDATE tasks SET status='running', agent='codex' WHERE id=3")
        args = [self.brief(1), self.brief(2)]
        def reserve(a):
            try:
                t.claim(self.root, a, {"agent": "codex", "title": "slot test"})
            except ValueError as exc:
                return str(exc)
            return "reserved"
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(reserve, args))
        self.assertEqual(results.count("reserved"), 1)
        self.assertIn("Worker cap", " ".join(results))
        self.assertEqual(ledger.running_count(self.con), 2)

    def test_no_database_rebuild_or_false_harness(self):
        with patch.object(ledger, "_me", [("", False)]):
            with self.assertRaisesRegex(ValueError, "director"):
                t.launch(self.root, self.args)
        self.con.close()
        (self.d / "ledger.db").unlink()
        (self.d / "ledger.sql").write_text("invalid dump")
        with self.assertRaisesRegex(ValueError, "live"):
            t.status(self.root)
        self.assertFalse((self.d / "ledger.db").exists())
        self.cli.assert_not_called()

    def test_enclosing_t3_workspace_cannot_receive_a_brief(self):
        self.rows["parent"] = {"threadId": "parent", "projectId": "enclosing"}
        self.cli.side_effect = lambda project, *args, **kw: self.server(self.root, *args, **kw)
        with self.assertRaisesRegex(ValueError, "game itself"):
            t.launch(self.root, self.args)
        self.assertFalse(self.calls)
        self.assertEqual(ledger.running_count(self.con), 0)

    def test_native_cross_provider_and_recovery(self):
        self.config.write_text(self.config.read_text() + "- `t3_provider_feature-dev` `claude`\n")
        self.rows["parent"] = dict(threadId="parent", projectId="project", providerInstanceId="codex", status="running")
        self.args.parent_thread = "parent"
        payload = t.launch(self.root, self.args)
        self.assertEqual(self.calls, [])
        self.assertEqual(payload["target"], {"providerInstanceId": "claudeAgent", "model": "test-model"})
        self.assertIn("whoami reports claude", payload["task"])
        self.assertEqual(payload["isolation"], "shared")
        self.assertEqual(t.running(self.root)[0]["agent"], "codex")
        self.assertFalse(t.collect(self.root, 1)["ok"])
        args = SimpleNamespace(task=1, title=payload["title"], delegate_id="native")
        t.bind(self.root, args)
        args.delegate_id = "different"
        with self.assertRaises(ValueError):
            t.bind(self.root, args)
        row = self.rows["child"] = dict(threadId="child", projectId="project", parentThreadId="parent",
            title=payload["title"], providerInstanceId="claudeAgent", model="test-model", runCount=1,
            latestRunId="run", status="completed", worktreePath=None)
        result = dict(taskId="native", childThreadId="child", childRunId="run", latestTerminalRunId="run",
                      workState="result_available", status="completed", latestTerminalStatus="completed",
                      hasPendingChildRuns=False,
                      summary=json.dumps(self.handoff), **payload["target"])
        for change in (dict(taskId="wrong"), dict(status="cancelled"), dict(hasPendingChildRuns=True),
                       dict(executedModel="other"), dict(summary="{}"), dict(latestTerminalRunId="later")):
            with self.assertRaises(ValueError):
                t.finish(self.root, 1, dict(result, **change))
        for change in (dict(parentThreadId="wrong"), dict(projectId="other")):
            with patch.dict(row, change), self.assertRaises(ValueError):
                t.finish(self.root, 1, result)
        with patch.dict(row, latestRunId="later", runCount=2), self.assertRaises(ValueError):
            t.finish(self.root, 1, result)
        row.update(latestRunId="run:2", runCount=2)  # the child waited for its own background work
        result.update(childRunId="run:2", latestTerminalRunId="run:2")
        self.assertEqual(t.finish(self.root, 1, result)["handoff"], self.handoff)
        self.assertEqual(t.collect(self.root, 1)["results"][0]["handoff"], self.handoff)
        self.assertEqual(len(t.running(self.root)), 1)

    def catalog(self, **disabled):
        def provider(name, option, levels, *models):
            return dict(providerInstanceId=name, canRunChildTask=True, canRunCrossProviderChildTask=True,
                        models=[{"id": m, "options": [{"id": option, "values": levels}]} for m in models])
        levels = ["low", "medium", "high", "xhigh"]
        return {"providers": [
            provider("codex", "reasoningEffort", levels, "gpt-6-sol", *studio.MODELS.values()),
            provider("claudeAgent", "effort", levels, "claude-opus-5-5", "claude-opus-5-6", "claude-sonnet-5-6",
                     "claude-fable-5-2", "claude-haiku-5-5", "claude-haiku-4-5-20251001"),
            {**provider("antigravity", "thought_level", levels, "gemini-pro-orchestrator-neon", "gemini-4-neon",
                        "gemini-4-carbon", "gemini-helium", "gemini-4-hydrogen", "claude-opus-5-5"), **disabled}]}

    def test_shared_tiers_resolve_against_live_catalog(self):
        catalog = self.catalog()
        pick = lambda worker, tier, role="qa", **kw: t.select_model(worker, role, tier, catalog, **kw)
        expected = {
            "codex": [(m, {"reasoningEffort": "high"} if tier in ("complex", "hardest") else {})
                      for tier, m in studio.MODELS.items()],
            "claude": [("claude-haiku-5-5", {}), ("claude-sonnet-5-6", {}), ("claude-opus-5-6", {}),
                       ("claude-fable-5-2", {})],
            "antigravity": [("gemini-4-hydrogen", {"thought_level": "high"}),
                            ("gemini-helium", {"thought_level": "xhigh"}),
                            ("gemini-4-neon", {"thought_level": "high"}),
                            ("gemini-4-carbon", {"thought_level": "high"})]}
        for worker, models in expected.items():
            self.assertEqual([pick(worker, tier) for tier in studio.MODELS], models)
        self.assertEqual(pick("claude", "medium", "feature-dev")[0], "claude-opus-5-6")
        self.assertEqual(pick("claude", "light", "surveyor"), ("claude-haiku-5-5", {"effort": "low"}))
        self.assertEqual(pick("codex", None, model="gpt-6-sol", effort="xhigh"),
                         ("gpt-6-sol", {"reasoningEffort": "xhigh"}))
        for call in (lambda: pick("codex", None, model="absent"), lambda: pick("codex", "huge"),
                     lambda: pick("codex", "light", effort="ultra"),
                     lambda: t.select_model("codex", "qa", "light", None),
                     lambda: t.select_model("codex", "qa", "light", {"providers": []}),
                     lambda: t.select_model("antigravity", "qa", "light", self.catalog(canRunChildTask=False)),
                     lambda: t.select_model("antigravity", "qa", "light", cross=True,
                                            catalog=self.catalog(canRunCrossProviderChildTask=False))):
            with self.assertRaises(ValueError):
                call()
        catalog["providers"][0]["models"].pop()
        with self.assertRaisesRegex(ValueError, "never substitute"):
            pick("codex", "hardest")

    def test_auto_brief_names_the_resolved_model(self):
        path = self.root / "capabilities.json"
        path.write_text(json.dumps(self.catalog()))
        self.args.provider, self.args.model, self.args.capabilities = "antigravity", None, path
        with self.assertRaisesRegex(ValueError, "auto"):
            t.launch(self.root, self.args)
        self.assertFalse(t.running(self.root))
        brief = self.args.task_file
        brief.write_text(brief.read_text().replace("test-model", "auto"))
        record = t.launch(self.root, self.args)
        args, message = self.calls[0]
        self.assertEqual((record["model"], args[args.index("--option") + 1]), ("gemini-helium", "thought_level=xhigh"))
        self.assertIn("CHUNK MODEL: gemini-helium; complexity: medium; reason: logic", message)
        self.assertNotIn("CHUNK MODEL: auto", message)
        self.assertTrue(t.collect(self.root, 1)["ok"])
        self.rows["parent"] = dict(threadId="parent", projectId="project", providerInstanceId="codex", status="running")
        native = self.brief(2)
        native.task_file.write_text(native.task_file.read_text().replace("test-model", "auto"))
        native.provider, native.model, native.capabilities, native.parent_thread = "antigravity", None, path, "parent"
        self.assertEqual(t.launch(self.root, native)["target"], {"providerInstanceId": "antigravity",
                         "model": "gemini-helium", "options": {"thought_level": "xhigh"}})

    def test_route_override_and_worker_hold(self):
        self.args.provider = "antigravity"
        hold = self.d / (ledger.HOLD + ".antigravity")
        hold.touch()
        with self.assertRaisesRegex(ValueError, "hold"):
            t.launch(self.root, self.args)
        self.assertFalse(t.running(self.root))
        hold.unlink()
        self.args.parent_thread = "unknown"
        with self.assertRaisesRegex(ValueError, "parent"):
            t.launch(self.root, self.args)
        self.args.parent_thread = None
        self.assertEqual(t.launch(self.root, self.args)["provider"], "antigravity")
        self.assertTrue(t.collect(self.root, 1)["ok"])

    def test_provider_selection_and_wait_output(self):
        self.args.wait = True
        with patch.object(ledger, "_me", [("claude", True)]):
            response = t.launch(self.root, self.args)
            self.assertIn("claudeAgent", self.calls[0][0])
            self.assertEqual(response["handoff"], self.handoff)
            with patch.dict(self.handoff, role="other"):
                self.assertEqual(t.collect(self.root, 1)["results"][0]["handoff"]["role"], "feature-dev")
        self.assertEqual(t.collect(self.root, None)["results"], [])
        with self.assertRaisesRegex(ValueError, "No matching"):
            t.collect(self.root, 1)
        with patch.object(ledger, "_me", [("antigravity", True)]):
            self.config.write_text(self.config.read_text() + "`external_review` `claude -p {prompt}`")
            self.args.role = "qa"
            with self.assertRaisesRegex(ValueError, "external review"):
                t.launch(self.root, self.args)
            self.assertEqual(t.launch(self.root, self.brief(2))["provider"], "antigravity")

    def test_ownership_checks_dependencies_caps_and_worktree(self):
        for sql in ("UPDATE tasks SET agent='claude' WHERE id=1",
                    "UPDATE tasks SET status='blocked' WHERE id=1",
                    "UPDATE tasks SET status='running' WHERE id IN (2,3)",
                    "INSERT INTO deps VALUES (1,2)",
                    "DELETE FROM checks WHERE task=1"):
            with self.subTest(sql=sql):
                self.con.execute(sql)
                with self.assertRaises(ValueError):
                    t.launch(self.root, self.args)
                self.con.execute("UPDATE tasks SET agent='',status='queued'")
                self.con.execute("DELETE FROM deps")
        (self.root / ".git").write_text("gitdir: other/.git/worktrees/foo")
        with self.assertRaisesRegex(ValueError, "worktree"):
            t.status(self.root)
        self.assertFalse(self.calls)

    def test_lease_brief_disk_and_hold(self):
        self.args.resource = ["blender:slot_a"]
        with self.assertRaisesRegex(ValueError, "claim"):
            t.launch(self.root, self.args)
        studio.update_lease(SimpleNamespace(action="claim", resource="blender-slot-A", owner="task_1", task=1),
                            self.root)
        self.args.min_free_gib = 10**10
        with self.assertRaisesRegex(ValueError, "disk"):
            t.launch(self.root, self.args)
        self.args.min_free_gib = 0
        self.args.task = 2
        with self.assertRaisesRegex(ValueError, "LEDGER"):
            t.launch(self.root, self.args)
        self.args.task = 1
        self.args.model = "mismatch"
        with self.assertRaisesRegex(ValueError, "CHUNK MODEL"):
            t.launch(self.root, self.args)
        self.args.model = "test-model"
        (self.d / ledger.HOLD).touch()
        with self.assertRaisesRegex(ValueError, "hold"):
            t.launch(self.root, self.args)
        (self.d / ledger.HOLD).unlink()
        t.launch(self.root, self.args)
        self.assertEqual(len(self.calls), 1)
