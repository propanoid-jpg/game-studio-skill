import argparse
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ledger
import migrations
import migration_mm


class MigrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name).resolve()
        self.d = self.project / ".claude/game-studio"
        self.d.mkdir(parents=True)
        self.write(".claude/game-studio/project.md", "- `migration_guard` `mm`")
        self.write("mm/scripts/foo.gd", "class_name Actor\nfunc old_step(): pass")
        self.write("mm/tests/test_move.gd", 'actor.call("old_step")')
        self.write("mm/tests/capture.gd", "var actor: Actor")
        self.write("tools/make.py", 'action = "old_step"')
        self.write("mm/scene.tscn", 'path="res://tests/capture.gd"')
        self.write("mm/tests/test_other.gd", "old_step_extra")
        self.git("init", "-q")
        self.git("add", ".")
        self.git("-c", "user.name=tests", "-c", "user.email=tests@example.org", "commit", "-qm", "base")
        self.con = ledger.connect(self.d)
        self.addCleanup(self.con.close)
        self.con.execute("INSERT INTO tasks(id,title,status,created,updated) VALUES(1,'Migrate pose','queued','','')")
        self.parser = argparse.ArgumentParser()
        migrations.arguments(self.parser)

    def write(self, path, data):
        target = self.project / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(data, encoding="utf-8")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.project, check=True, capture_output=True)

    def run_action(self, action, *args):
        migrations.command(self.con, self.parser.parse_args([action, "1", *args]))
        return migrations.load(self.con, 1)

    def begin(self):
        return self.run_action("begin", "--old", "old_step", "--new", "new_step",
                               "--case", "mm/scripts/*=test_move", "--decision", "Actor owns movement")

    def migrate(self):
        self.begin()
        self.write("tools/mm/retired.txt", "old_step\n")
        self.write("mm/scripts/foo.gd", "class_name Actor\nfunc new_step(): pass")
        self.write("mm/tests/test_move.gd", 'actor.call("new_step")')
        (self.project / "tools/make.py").unlink()
        self.git("add", "mm", "tools")
        self.git("-c", "user.name=tests", "-c", "user.email=tests@example.org", "commit", "-qm", "migration")
        return self.run_action("resolve", "--path", "mm/tests/capture.gd", "--path", "mm/scene.tscn",
                               "--state", "unaffected", "--why", "Only references the unchanged type")

    def test_required_at_start_and_done_even_without_manual_registration(self):
        for status in ("running", "done"):
            with self.assertRaisesRegex(SystemExit, "scope missing"):
                ledger.set_status(self.con, 1, status)
        self.assertEqual(self.con.execute("SELECT status FROM tasks").fetchone()[0], "queued")

    def test_scope_and_resume(self):
        plan = self.begin()
        self.assertEqual(len(plan["paths"]), 5)
        self.assertNotIn("mm/tests/test_other.gd", plan["paths"])
        self.assertIn("tools/make.py", plan["paths"])
        self.assertIn("mm/scene.tscn", plan["paths"])
        reader = sqlite3.connect(self.d / "ledger.db")
        self.addCleanup(reader.close)
        self.assertIn("Actor owns movement", migrations.context(reader))
        self.assertIn("tools/make.py", migrations.context(reader))
        self.assertIn("mm/tests/capture.gd", migrations.worker_context(reader, 1))
        self.assertEqual(migrations.worker_context(reader, 2), "")
        with self.assertRaisesRegex(SystemExit, "already registered"):
            self.begin()
        self.run_action("resolve", "--state", "unaffected", "--path", "tools/make.py",
                        "--why", "Try to hide a stale caller")
        with self.assertRaisesRegex(SystemExit, "Retired references"):
            migrations.guard(self.con, 1, "done")

    def test_no_manual_evidence_and_only_one_case(self):
        with self.assertRaisesRegex(SystemExit, "non-empty"):
            migrations.require_evidence(self.project, "missing.log", 1)
        plan = self.migrate()
        self.assertEqual(plan["tests"], ["test_move"])
        self.assertEqual(plan["states"]["tools/make.py"], "removed")
        with self.assertRaisesRegex(SystemExit, "missing"):
            migrations.guard(self.con, 1, "done")
        with patch.object(migration_mm, "mm", side_effect=[
                {}, {"shaders": True}, {"key": "parse"}, [], {"valid": True}]):
            with self.assertRaisesRegex(SystemExit, "Incomplete"):
                self.run_action("verify")
        self.assertFalse(migrations.load(self.con, 1)["proof"])

    def test_group_review_never_excludes_direct_or_changed_sources(self):
        self.begin()
        plan = self.run_action("resolve", "--indirect", "mm/*", "--state", "unaffected",
                               "--why", "All these callers depend only on the type name")
        self.assertEqual(plan["states"]["mm/tests/test_move.gd"], "pending")
        self.assertEqual(plan["states"]["mm/tests/capture.gd"], "unaffected")
        self.write("mm/tests/capture.gd", "var actor: Actor\nactor.play()")
        self.assertEqual(self.run_action("scan")["states"]["mm/tests/capture.gd"], "pending")

    def test_verify_recheck_and_close(self):
        self.migrate()
        with patch.object(migration_mm, "mm", side_effect=[
                {}, {"shaders": True}, {"key": "parse"},
                [{"dir": "result", "cache": {"key": "inputs"}, "summary": ["ok"]}], {"valid": True}]) as run:
            plan = self.run_action("verify")
            self.assertEqual(run.call_args_list[3].kwargs["payload"], [["test", "test_move"]])
            self.assertFalse(plan["blockers"])
        with patch.object(migration_mm, "mm", return_value={"valid": False}):
            with self.assertRaisesRegex(SystemExit, "rejected"):
                ledger.set_status(self.con, 1, "done")
        self.write("tools/new.py", 'event = "old_step"')
        with self.assertRaisesRegex(SystemExit, "Retired references"):
            ledger.set_status(self.con, 1, "done")
        (self.project / "tools/new.py").unlink()
        self.write("mm/scripts/foo.gd", "class_name Actor\nfunc new_step(): do_something_else()")
        with self.assertRaisesRegex(SystemExit, "changed after verification"):
            ledger.set_status(self.con, 1, "done")
        self.write("mm/scripts/foo.gd", "class_name Actor\nfunc new_step(): pass")
        with patch.object(migration_mm, "mm", return_value={"valid": True}):
            ledger.set_status(self.con, 1, "done")
        self.assertEqual(self.con.execute("SELECT status FROM tasks").fetchone()[0], "done")

    def test_retry_keeps_completed_steps_and_rechecks_only_missing_cases(self):
        self.migrate()
        self.run_action("extend", "--case", "mm/scripts/*=test_other")
        first = {"dir": "one", "cache": {"key": "one", "proof": "a"}, "summary": ["ok"]}
        second = {"dir": "two", "cache": {"key": "two", "proof": "b"}, "summary": ["ok"]}
        gate = [{}, {"shaders": True}, {"key": "parse"}]
        partial = migration_mm.BatchFailure("interrupted", {
            "steps": [{"step": 1, "status": "failed"}, {"step": 2, "status": "completed"}],
            "results": [second]})
        with patch.object(migration_mm, "mm", side_effect=[*gate, partial]):
            with self.assertRaisesRegex(SystemExit, "interrupted"):
                self.run_action("verify")
        saved = migrations.load(self.con, 1)
        self.assertFalse(saved["proof"])
        self.assertEqual(saved["candidates"], {"test_other": second})
        with self.assertRaisesRegex(SystemExit, "missing"):
            migrations.guard(self.con, 1, "done")
        with patch.object(migration_mm, "mm", side_effect=[
                *gate, {"retained": ["test_other"]}, [first], {"valid": True}]) as calls:
            saved = self.run_action("verify")
            self.assertEqual(calls.call_args_list[4].kwargs["payload"], [["test", "test_move"]])
            self.assertEqual(saved["proof"], {"test_move": first, "test_other": second})
        self.run_action("extend", "--decision", "Keep the existing contract")
        with patch.object(migration_mm, "mm", side_effect=[
                *gate, {"retained": ["test_move", "test_other"]}, {"valid": True}]) as calls:
            saved = self.run_action("verify")
            self.assertFalse(saved["verification"]["requested"])
            self.assertFalse(any(call.args[2] == "batch" for call in calls.call_args_list))
        with patch.object(migration_mm, "mm", side_effect=[
                *gate, {"retained": ["test_move"]}, [second], {"valid": True}]) as calls:
            self.run_action("verify")
            self.assertEqual(calls.call_args_list[4].kwargs["payload"], [["test", "test_other"]])

    def test_rejected_inputs_and_missing_ban(self):
        for value in ("*=test_parse_all", "*=test_x --dry-run", "*=test_a & echo", "*=test_a --qa-task 42"):
            with self.assertRaises(SystemExit):
                migration_mm.case(value)
        self.migrate()
        self.write("tools/mm/retired.txt", "")
        with self.assertRaisesRegex(SystemExit, "permanent bans"):
            migrations.guard(self.con, 1, "done")

    def test_restore_from_original_commit_and_keep_consumers(self):
        self.write("mm/scripts/foo.gd", "class_name Actor\nfunc new_step(): pass")
        (self.project / "tools/make.py").unlink()
        self.write("mm/tests/test_move.gd", 'actor.call("new_step")')
        plan = self.run_action("begin", "--base", "HEAD", "--old", "old_step", "--new", "new_step",
                               "--decision", "Actor owns movement")
        self.assertEqual(plan["states"]["tools/make.py"], "removed")
        self.assertIn("mm/tests/capture.gd", plan["paths"])
