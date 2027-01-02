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
            if args[2] not in self.rows:
                raise ValueError(f"t3 thread show failed: Thread {args[2]} is no longer available.")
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
            studio.install(self.root, runtime, codex_workers=2 if runtime == "codex" else None)
        self.rows["import:a"] = {"threadId": "import:a", "projectId": "project",
                                 "providerInstanceId": "codex", "status": "idle"}
        report = t.doctor(self.root)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["profiles"], dict.fromkeys(t.PROVIDERS, 15))
        self.assertEqual(report["codex_project_agents"], {"enabled": True, "max_concurrent_threads_per_session": 2})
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
        self.assertEqual(t.status(self.root)["free_slots"], 2)
        self.assertEqual(t.status(self.root)["awaiting_review"], [1])
        self.assertEqual(self.con.execute("SELECT agent,owner,status FROM tasks WHERE id=1").fetchone(),
                         ("codex", "feature-dev", "running"))
        self.assertEqual(ledger.checks_left(self.con, 1), (1, ["1"]))
        with self.assertRaisesRegex(ValueError, "queued"):
            t.launch(self.root, self.args)
        self.assertEqual(len(self.calls), 1)

    def test_late_receipt_never_releases_a_replacement_or_a_pending_thread(self):
        old = t.launch(self.root, self.args)
        row = self.rows[old["threadId"]]
        for flag in ("pendingRequestCount", "pendingBackgroundTasks", "activeRunId", "waitingForInput",
                     "hasPendingChildRuns", "pendingApproval"):
            with self.subTest(flag=flag), patch.dict(row, {flag: True}):
                self.assertNotIn("handoff", t.collect(self.root, 1)["results"][0])
                self.assertEqual(ledger.running_count(self.con), 1)
        t.collect(self.root, 1)
        ledger.set_status(self.con, 1, "queued", "Needs repair")
        replacement = t.launch(self.root, self.args)
        with self.assertRaisesRegex(ValueError, "Stale"):
            t.save_run(self.root, old, self.handoff)
        self.assertEqual(t.running(self.root)[0], replacement)
        self.assertEqual(ledger.running_count(self.con), 1)

    def test_refill_no_poll_and_validated_finish_supplies_next_batch(self):
        with patch.dict(os.environ, CODEX_THREAD_ID="active-parent"):
            args = SimpleNamespace(goal=None, row=["ROW"], peek=False, clear=False)
            self.assertEqual(t.refill(self.root, args)["free_slots"], 2)
            self.cli.assert_not_called()
            self.args.wait = True
            result = t.launch(self.root, self.args)
            self.assertEqual(result["refill"]["awaiting_review"], [1])
            self.assertEqual([r["id"] for r in result["refill"]["fill"]], [2, 3])
            self.assertEqual(ledger.running_count(self.con), 0)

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

    def test_repair_can_verify_a_member_without_repeating_a_passed_integration_check(self):
        ledger.add_deps(self.con, 3, [1, 2])
        record = {"agent": "codex", "title": "Check installed gear"}
        verifier = self.brief(3)
        verifier.role = "integration"
        ledger.set_status(self.con, 1, "running")
        ledger.stage(self.con, [1], 3, "Slots ready")
        for task in [self.args, verifier]:
            with self.assertRaisesRegex(ValueError, "unblocked"):
                t.claim(self.root, task, record)
        ledger.set_status(self.con, 2, "running")
        self.con.execute("UPDATE checks SET state='passed', evidence='proof.txt' WHERE task=3")
        ledger.stage(self.con, [2], 3, "Repair ready")
        t.claim(self.root, verifier, record)
        self.assertEqual(ledger.running_count(self.con), 1)
        self.assertEqual(ledger.checks_left(self.con, 3), (1, []))
        self.assertEqual(ledger.staged_for(self.con, 3), [1, 2])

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
        message = payload["task"]
        self.assertIn("advice-only T3 Carbon child", message)
        self.assertIn("`mode: async`", message)
        self.assertIn("Continue independent checks without polling", message)
        self.assertNotIn("Do not manage the queue, launch agents", message)
        self.assertNotIn("never launch sub-agents", message)
        target = message.split("`target=", 1)[1].split("`", 1)[0]
        self.assertEqual(json.loads(target), {"providerInstanceId": "antigravity",
                                             "model": "gemini-4-carbon",
                                             "options": {"thought_level": "high"}})
        self.assertIn("No tools, edits, commands, delegation or user contact", message)
        self.assertIn("continue independently", message)
        self.assertIn("Do not delegate implementation or verification", message)
        self.assertEqual(payload["isolation"], "shared")
        self.assertEqual(t.running(self.root)[0]["agent"], "codex")
        self.assertFalse(t.collect(self.root, 1)["ok"])
        args = SimpleNamespace(task=1, title=payload["title"], delegate_id="node:native")
        with self.assertRaisesRegex(ValueError, "does not exist"):
            t.bind(self.root, args)
        row = self.rows["thread:native"] = dict(threadId="thread:native", projectId="project", parentThreadId="parent",
            title=payload["title"], providerInstanceId="claudeAgent", model="test-model", runCount=1,
            latestRunId="run", status="completed", worktreePath=None)
        t.bind(self.root, args)
        self.assertEqual(t.bind(self.root, args)["delegateId"], "node:native")
        args.delegate_id = "node:different"
        with self.assertRaises(ValueError):
            t.bind(self.root, args)
        result = dict(taskId="node:native", childThreadId="thread:native", childRunId="run", latestTerminalRunId="run",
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
        row.update(latestRunId="run:thread:child:ordinal:3", runCount=3)  # steered or multi-turn child keeps ordinal:1 childRunId
        result.update(childRunId="run:thread:child:ordinal:1", latestTerminalRunId="run:thread:child:ordinal:3")
        self.assertEqual(ledger.running_count(self.con), 1)
        self.assertEqual(t.finish(self.root, 1, result)["handoff"], self.handoff)
        self.assertEqual(ledger.running_count(self.con), 0)
        self.assertEqual(t.collect(self.root, 1)["results"][0]["handoff"], self.handoff)
        self.assertEqual(len(t.running(self.root)), 1)

    def test_bind_verifies_first_id_and_replaces_only_absent_old_id(self):
        self.rows["parent"] = dict(threadId="parent", projectId="project", providerInstanceId="codex", status="running")
        self.args.parent_thread = "parent"
        payload = t.launch(self.root, self.args)
        title = payload["title"]
        good = dict(threadId="thread:good", projectId="project", parentThreadId="parent", title=title,
                    providerInstanceId="codex", model="test-model", worktreePath=None)

        def bind(delegate_id):
            return t.bind(self.root, SimpleNamespace(task=1, title=title, delegate_id=delegate_id))

        # First bind refuses missing thread and mismatched threads, allows when T3 lookup is unavailable.
        with self.assertRaisesRegex(ValueError, "does not exist"):
            bind("node:missing")
        for change in (dict(parentThreadId="other"), dict(title=title + " "), dict(projectId="other"),
                       dict(providerInstanceId="claudeAgent"), dict(model="other"), dict(worktreePath="../wt")):
            with self.subTest(first_change=change):
                self.rows["thread:bad"] = dict(good, threadId="thread:bad", **change)
                with self.assertRaises(ValueError):
                    bind("node:bad")
        self.rows.pop("thread:bad", None)
        with patch.object(t, "t3", side_effect=ValueError("t3 is missing from PATH.")):
            self.assertEqual(bind("node:wrong")["delegateId"], "node:wrong")
        # Rebind refuses while old thread exists, when lookup fails, or when new thread is missing/mismatched.
        self.rows["thread:wrong"] = dict(good, threadId="thread:wrong")
        self.rows["thread:good"] = good
        with self.assertRaises(ValueError):
            bind("node:good")
        self.rows.pop("thread:wrong")
        with patch.object(t, "t3", side_effect=ValueError("t3 is missing from PATH.")):
            with self.assertRaises(ValueError):
                bind("node:good")
        with self.assertRaises(ValueError):
            bind("node:absent")
        for change in (dict(parentThreadId="other"), dict(title=title + "x"), dict(projectId="other"),
                       dict(providerInstanceId="claudeAgent"), dict(model="other"), dict(worktreePath="../wt")):
            with self.subTest(rebind_change=change):
                self.rows["thread:alt"] = dict(good, threadId="thread:alt", **change)
                with self.assertRaises(ValueError):
                    bind("node:alt")
        self.rows.pop("thread:alt", None)
        with patch.object(t, "threads", side_effect=ValueError("t3 thread list failed")):
            with self.assertRaises(ValueError):
                bind("node:good")
        # Valid rebind replaces absent old ID with verified new ID of this parent and exact title.
        self.assertEqual(bind("node:good")["delegateId"], "node:good")
        self.assertEqual(t.running(self.root)[0]["delegateId"], "node:good")
        # Finished assignment cannot be rebound even if the old thread disappears.
        rec = t.running(self.root)[0]
        rec.update(threadId="thread:good", runId="run", output=self.handoff)
        ledger.write_atomic(t.receipt(self.d, 1), json.dumps(rec))
        self.rows.pop("thread:good")
        self.rows["thread:later"] = dict(good, threadId="thread:later")
        with self.assertRaises(ValueError):
            bind("node:later")

    def test_a_reply_in_one_code_block_is_read_and_prose_is_refused(self):
        (self.root / "proof.txt").write_text("ok")
        reply = json.dumps(dict(task=1, role="feature-dev", result="ready", summary="Done", evidence=["proof.txt"], next="Review"), indent=2)
        record = dict(task=1, role="feature-dev")
        for text in (reply, f"\n\n```json\n{reply}\n```\n", f"```\n{reply}\n```"):
            self.assertEqual(t.validate_handoff(self.root, record, text)["evidence"], ["proof.txt"])
        with self.assertRaises(ValueError):
            t.validate_handoff(self.root, record, f"Here it is:\n```json\n{reply}\n```")

    def test_ledger_reviewer_accepts_only_finished_bound_t3_reviewers(self):
        self.rows["parent"] = dict(threadId="parent", projectId="project", providerInstanceId="codex", status="running")
        self.con.execute("UPDATE tasks SET parent=1 WHERE id=2")
        self.con.execute("INSERT INTO deps VALUES (2,1)")

        def run_check(action, task, reviewer):
            env = {**os.environ, "GAME_STUDIO_DIR": str(self.d), "GAME_STUDIO_ESTIMATES": "off"}
            args = [sys.executable, str(SCRIPTS / "ledger.py"), "check", action, str(task), "1", "--reviewer", reviewer]
            if action == "pass":
                args += ["--evidence", "proof.txt"]
            else:
                args += ["--note", "defect"]
            return subprocess.run(args, cwd=self.root, capture_output=True, text=True, env=env)

        def make_t3_child(task, role, delegate_id, *, bind_id=True, finish_it=True, standalone=False):
            brief = self.brief(task)
            brief.role = role
            if not standalone:
                brief.parent_thread = "parent"
            payload = t.launch(self.root, brief)
            if standalone:
                return payload
            tid = t.delegate_thread_id(delegate_id)
            row = self.rows[tid] = dict(threadId=tid, projectId="project", parentThreadId="parent",
                                        title=payload["title"], providerInstanceId="codex", model="test-model",
                                        runCount=1, latestRunId="run", status="completed", worktreePath=None)
            if bind_id:
                t.bind(self.root, SimpleNamespace(task=task, title=payload["title"], delegate_id=delegate_id))
            if finish_it:
                handoff = dict(self.handoff, task=task, role=role)
                result = dict(taskId=delegate_id, childThreadId=tid, childRunId="run", latestTerminalRunId="run",
                              workState="result_available", status="completed", latestTerminalStatus="completed",
                              hasPendingChildRuns=False, providerInstanceId="codex", model="test-model",
                              summary=json.dumps(handoff))
                t.finish(self.root, task, result)
            return payload

        for role in ("visual-review", "qa"):
            with self.subTest(role=role):
                # Reset task 1 (done so review child 2 is unblocked), task 2 and receipt between roles.
                self.con.execute("UPDATE tasks SET status='done' WHERE id=1")
                self.con.execute("UPDATE tasks SET status='queued', agent='', owner='', note='' WHERE id=2")
                self.con.execute("UPDATE checks SET state='open', evidence='', note='' WHERE task IN (1,2)")
                t.receipt(self.d, 2).unlink(missing_ok=True)
                delegate = f"node:rev-{role}"
                make_t3_child(2, role, delegate, finish_it=False)
                # Bound but unfinished: refused.
                self.assertNotEqual(run_check("pass", 1, delegate).returncode, 0)
                self.assertNotEqual(run_check("pass", 2, delegate).returncode, 0)
                # Finish it: accepted on both the review child and its parent, for pass and fail.
                tid = t.delegate_thread_id(delegate)
                handoff = dict(self.handoff, task=2, role=role)
                t.finish(self.root, 2, dict(taskId=delegate, childThreadId=tid, childRunId="run",
                                            latestTerminalRunId="run", workState="result_available",
                                            status="completed", latestTerminalStatus="completed",
                                            hasPendingChildRuns=False, providerInstanceId="codex",
                                            model="test-model", summary=json.dumps(handoff)))
                ok_parent = run_check("pass", 1, delegate)
                self.assertEqual(ok_parent.returncode, 0, ok_parent.stderr)
                self.assertEqual(json.loads((self.d / ledger.EVENTS).read_text().splitlines()[-1])["reviewer"], delegate)
                self.assertEqual(run_check("pass", 2, delegate).returncode, 0)
                self.assertEqual(run_check("fail", 1, delegate).returncode, 0)
                # Wrong task, threadId instead of delegateId, and unknown ID: refused.
                for bad_task, bad_id in ((3, delegate), (1, tid), (1, "node:unknown"), (1, "")):
                    self.assertNotEqual(run_check("pass", bad_task, bad_id).returncode, 0, (bad_task, bad_id))

        # Non-reviewer role (feature-dev) finished and bound: refused.
        make_t3_child(3, "feature-dev", "node:builder")
        self.assertNotEqual(run_check("pass", 3, "node:builder").returncode, 0)
        # Standalone T3 thread (no parentThreadId / delegateId): refused.
        self.con.execute("UPDATE tasks SET status='queued', agent='', owner='', note='' WHERE id=3")
        t.receipt(self.d, 3).unlink(missing_ok=True)
        standalone = make_t3_child(3, "qa", "node:unused", standalone=True)
        self.assertNotEqual(run_check("pass", 3, standalone["threadId"]).returncode, 0)
        # Unbound native receipt (no delegateId) and malformed/duplicate receipts: refused.
        self.con.execute("UPDATE tasks SET status='queued', agent='', owner='', note='' WHERE id=3")
        t.receipt(self.d, 3).unlink(missing_ok=True)
        make_t3_child(3, "visual-review", "node:unbound", bind_id=False, finish_it=False)
        self.assertNotEqual(run_check("pass", 3, "node:unbound").returncode, 0)
        dup = json.loads(t.receipt(self.d, 2).read_text())
        dup["task"] = 3
        dup["output"] = dict(dup["output"], task=3)
        ledger.write_atomic(t.receipt(self.d, 3), json.dumps(dup))
        self.assertNotEqual(run_check("pass", 1, "node:rev-qa").returncode, 0)

    def test_first_pass_fable_coding_with_auto_and_exact_model(self):
        catalog = self.root / "catalog.json"
        catalog.write_text(json.dumps(self.catalog()))
        for task, role, model in ((1, "feature-dev", None), (2, "ui-dev", "claude-fable-5-2")):
            args = self.brief(task)
            args.provider, args.capabilities, args.role, args.model = "claude", catalog, role, model
            args.task_file.write_text(args.task_file.read_text().replace(
                "test-model; complexity: medium; reason: logic",
                f"{model or 'auto'}; complexity: hardest; reason: implement atomic rollback across UI and save state"))
            with patch.object(studio, "opus_gap", side_effect=AssertionError("unnecessary Opus history lookup")):
                record = t.launch(self.root, args)
            self.assertEqual(record["model"], "claude-fable-5-2")
            self.assertIn("CHUNK MODEL: claude-fable-5-2", self.calls[-1][1])

    def test_hybrid_fable_cannot_be_forced_by_severity_or_cli(self):
        args = self.args
        args.provider = "claude"
        args.capabilities = self.root / "catalog.json"
        args.capabilities.write_text(json.dumps(self.catalog()))
        for model in (None, "claude-fable-5-2"):
            args.model = model
            args.task_file.write_text(f"CHUNK MODEL: {model or 'auto'}; complexity: hardest; reason: S0 D3D12 crash\n")
            with self.assertRaisesRegex(ValueError, "Fable refused"):
                t.launch(self.root, args)
        self.assertFalse(t.receipt(self.d, 1).exists())
        self.assertEqual(self.con.execute("SELECT status FROM tasks WHERE id=1").fetchone()[0], "queued")
        self.assertFalse(self.calls)

    def test_fable_exceptions_are_scoped_to_role_and_live_defect(self):
        line = "CHUNK MODEL: claude-fable-5-2; complexity: hardest; reason: unresolved actor timing\n"
        def check(role, detail="", task=1):
            return studio.claude_warning(self.root, self.con, task, role, "claude-fable-5-2", line + detail)
        self.assertIsNone(check("designer", "FOUNDATION: skills and item scaling"))
        self.assertTrue(check("balance", "FOUNDATION: timing"))
        self.assertTrue(check("visual-review"))
        self.con.execute("UPDATE tasks SET note='external claude-fable-5-2 visual-review' WHERE id=1")
        self.assertIsNone(check("visual-review"))
        self.assertTrue(check("balance"))
        self.assertTrue(check("visual-review", task=2))
        ledger.emit(self.d, "status", id=1, to="running", note="Studio task")
        receipt = dict(title="Studio task", agent="codex", worker="claude", role="balance",
                       provider="claudeAgent", task=1, model="claude-opus-5-6", output=self.handoff)
        t.receipt(self.d, 1).write_text(json.dumps(receipt))
        ledger.emit(self.d, "check", id=1, n=1, action="fail", defect="actor", proof="proof.txt")
        self.assertIsNone(check("balance", "DEFECT: 1 actor"))
        self.assertTrue(check("balance", "DEFECT: 1 other"))
        self.assertTrue(check("balance", "DEFECT: 1 actor", task=2))
        ledger.emit(self.d, "worker_start", task=1, agent="native", role="balance", model="opus")
        ledger.emit(self.d, "check", id=1, n=1, action="fail", defect="actor", proof="proof.txt")
        self.assertTrue(check("balance", "DEFECT: 1 actor"))
        ledger.emit(self.d, "worker_stop", agent="native", waiting=False)
        self.assertIsNone(check("balance", "DEFECT: 1 actor"))
        (self.root / "proof.txt").unlink()
        self.assertTrue(check("balance", "DEFECT: 1 actor"))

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
            cross = self.brief(3)
            cross.role, cross.provider = "visual-review", "codex"
            self.assertEqual(t.launch(self.root, cross)["provider"], "codex")
            self.assertEqual(t.launch(self.root, self.brief(2))["provider"], "antigravity")

    def test_antigravity_executed_model_suffix_matches_in_finish(self):
        self.rows["parent"] = dict(threadId="parent", projectId="project", providerInstanceId="antigravity", status="running")
        with patch.object(ledger, "_me", [("antigravity", True)]):
            args = self.brief(1)
            args.task_file.write_text(args.task_file.read_text().replace("test-model", "auto"))
            path = self.root / "capabilities.json"
            path.write_text(json.dumps(self.catalog()))
            args.provider, args.model, args.capabilities, args.parent_thread = "antigravity", None, path, "parent"
            payload = t.launch(self.root, args)
            self.rows["thread:ag"] = dict(threadId="thread:ag", projectId="project", parentThreadId="parent",
                title=payload["title"], providerInstanceId="antigravity", model="gemini-helium", runCount=1,
                latestRunId="run", status="completed", worktreePath=None)
            t.bind(self.root, SimpleNamespace(task=1, title=payload["title"], delegate_id="node:ag"))
            base = dict(taskId="node:ag", childThreadId="thread:ag", childRunId="run", latestTerminalRunId="run",
                        workState="result_available", status="completed", latestTerminalStatus="completed",
                        hasPendingChildRuns=False, providerInstanceId="antigravity", model="gemini-helium",
                        summary=json.dumps(self.handoff))
            with self.assertRaises(ValueError):
                t.finish(self.root, 1, dict(base, executedModel="gemini-helium-low"))
            self.assertEqual(t.finish(self.root, 1, dict(base, executedModel="gemini-helium-xhigh"))["handoff"], self.handoff)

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
