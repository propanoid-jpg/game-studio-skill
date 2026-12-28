"""Local director exercises with a real ledger and synthetic host events."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import codex_adapter as studio
import coordinator_reload as hooks
import dispatch
import ledger
import t3_adapter as t3


class DispatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="studio scope ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.d = self.root / ".claude/game-studio"
        self.d.mkdir(parents=True)
        self.enterContext(patch.dict(os.environ, GAME_STUDIO_DIR=str(self.d), GAME_STUDIO_TEST_HARNESS="codex",
                                     CODEX_THREAD_ID="director", GAME_STUDIO_ESTIMATES="off"))
        self.enterContext(patch.object(ledger, "_me", []))
        self.enterContext(patch.object(ledger, "_studio", []))
        self.config = self.d / "project.md"
        self.config.write_text("Workers (<max_workers>): at most 20, `max_workers_codex` 12\n")
        self.con = ledger.connect(self.d)
        self.addCleanup(self.con.close)
        self.con.executemany("INSERT INTO rows(key,title) VALUES(?,?)", [(x, x) for x in ("A", "B", "C")])
        for i in range(1, 28):
            ledger.add_task(self.con, f"Implement distinct part {i}", ("A" if i % 2 else "B") if i <= 15 else "C",
                            checks=[f"Part {i} can be used after reload"])
        ledger.add_deps(self.con, 15, list(range(1, 15)))
        self.args = SimpleNamespace(goal=15, row=None, peek=False, clear=False)

    def plan(self):
        return dispatch.refill(self.con, self.d, self.args)

    def hook(self, event, **kwargs):
        return hooks.dispatch_hook(self.root, dict({"session_id": "director", "hook_event_name": event}, **kwargs))

    def cli(self, *args, script="ledger.py", data=None):
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS / script), *args], cwd=self.root,
                                capture_output=True, text=True, encoding="utf-8", input=data)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout else None

    def test_full_wave_reserve_return_refill_and_global_limit(self):
        ledger.set_status(self.con, 16, "running", owner="director", execution="direct")
        first = self.cli("refill", "--goal", "15")
        self.assertEqual((first["running"], first["free_slots"], len(first["reserve"])), (0, 12, 2))
        self.assertEqual({r["row"] for r in first["fill"]}, {"A", "B"})
        ids = [str(r["id"]) for r in first["fill"]]
        self.assertEqual(len(self.cli("focus", *ids, "--json")["tasks"]), 12)
        wave = self.cli("reserve", *(i + "=feature-dev" for i in ids))
        self.assertEqual(len(wave), 12)
        self.assertEqual(ledger.running_count(self.con), 12)
        with self.assertRaisesRegex(ValueError, "free slots"):
            dispatch.reserve(self.con, self.d, ["13=ui-dev"])
        self.assertEqual(self.plan()["fill"], [])
        self.con.execute("UPDATE tasks SET status='running',agent='claude' WHERE id BETWEEN 17 AND 24")
        self.assertEqual(ledger.running_count(self.con, ""), 20)
        review = self.cli("returned", wave[0]["task_name"], wave[1]["task_name"])["refill"]
        self.assertEqual((review["running"], review["running_global"], review["free_slots"]), (10, 18, 2))
        self.assertEqual(set(review["awaiting_review"]), {wave[0]["task"], wave[1]["task"]})
        self.assertEqual([r["id"] for r in review["fill"]], [r["id"] for r in first["reserve"]])
        self.assertTrue(all("row busy" in r["rank"] for r in review["fill"]))
        self.assertEqual(ledger.checks_left(self.con, wave[0]["task"]), (1, ["1"]))
        self.con.execute("UPDATE tasks SET status='running',agent='antigravity' WHERE id=25")
        self.assertEqual(self.plan()["free_slots"], 1)
        self.assertEqual(len(self.plan()["fill"]), 1)
        self.assertEqual(ledger.tally(self.con)["running"], 22)

    def test_goal_filters_and_rolls_back_entire_invalid_wave(self):
        self.con.execute("UPDATE tasks SET agent='claude' WHERE id=1")
        self.con.execute("UPDATE tasks SET status='blocked' WHERE id=2")
        self.con.execute("DELETE FROM checks WHERE task=3")
        self.con.execute("UPDATE checks SET state='passed' WHERE task=4")
        ledger.add_deps(self.con, 5, [1])
        self.con.execute("UPDATE tasks SET parent=6 WHERE id=16")
        self.con.execute("UPDATE tasks SET parent=6,nice=1 WHERE id=17")
        ledger.add_deps(self.con, 6, [18])
        result = self.plan()
        self.assertEqual({r["id"] for r in result["fill"]}, set(range(7, 15)) | {16, 18})
        self.assertEqual(result["needs_checks"], [3])
        self.assertEqual(result["awaiting_review"], [4])
        for task in (1, 2, 3, 4, 5, 6, 15, 17, 19):
            with self.subTest(task=task), self.assertRaises(ValueError):
                dispatch.reserve(self.con, self.d, ["7=ui-dev", f"{task}=prep"])
            self.assertEqual(ledger.running_count(self.con), 0)
        self.assertEqual({r["row"] for r in self.cli("refill", "--row", "A", "--row", "B", "--peek")["fill"]},
                         {"A", "B"})
        self.assertEqual(dispatch.current(self.d), {"goal": 15})
        self.con.execute("UPDATE tasks SET status='done' WHERE id=15")
        self.assertEqual(self.plan()["ready"], 0)

    def test_native_and_t3_race_for_same_final_slot(self):
        self.plan()
        self.con.execute("UPDATE tasks SET status='running',agent='codex' WHERE id BETWEEN 16 AND 26")
        def claim(i):
            try:
                if i == 1:
                    with closing(ledger.connect(self.d)) as con:
                        dispatch.reserve(con, self.d, ["1=ui-dev"])
                else:
                    t3.claim(self.root, SimpleNamespace(task=2, role="prep"), {"agent": "codex", "title": "worker-two"})
                return "reserved"
            except ValueError as exc:
                return str(exc)
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(claim, (1, 2)))
        self.assertEqual(outcomes.count("reserved"), 1, outcomes)
        self.assertEqual(ledger.running_count(self.con), 12)

    def test_native_worker_hooks_wait_once_and_reject_replay(self):
        self.plan()
        job, = dispatch.reserve(self.con, self.d, ["1=ui-dev"])
        name = job["task_name"]
        def spawn(task_name, task=1):
            return self.hook("PreToolUse", tool_name="spawn_agent",
                             tool_input={"task_name": task_name, "message": f"LEDGER: #{task}"})
        self.assertIn("deny", str(spawn(name, 2)))
        self.assertIn("deny", str(spawn("task_1")))
        self.assertIsNone(spawn(name))
        self.assertIn("deny", str(spawn(name)))
        self.assertEqual(self.hook("SubagentStop", agent_id="opaque-child"), {})
        self.assertEqual(ledger.running_count(self.con), 1)
        self.assertTrue(self.plan()["check_native_returns"])
        self.assertIn("confirmed exits", str(self.hook("PreToolUse", tool_name="wait_agent")))
        self.assertIn("free worker slots", str(self.hook("PreToolUse", tool_name="wait_agent")))
        self.plan()
        self.assertIsNone(self.hook("PreToolUse", tool_name="wait_agent"))
        self.assertEqual(dispatch.returned(self.con, self.d, [name])["refill"]["awaiting_review"], [1])
        self.assertEqual(ledger.running_count(self.con), 0)
        self.assertIn("deny", str(spawn(name)))
        ledger.set_status(self.con, 1, "queued")
        other, = dispatch.reserve(self.con, self.d, ["1=prep"])
        self.assertNotEqual(name, other["task_name"])
        self.assertIn("deny", str(spawn(name)))
        with self.assertRaisesRegex(ValueError, "Stale"):
            dispatch.returned(self.con, self.d, [name])
        self.assertEqual(ledger.running_count(self.con), 1)

    def test_stop_only_for_opted_in_turn_without_hold_or_resource_block(self):
        def stop(**data):
            event = dict(cwd=str(self.root), hook_event_name="Stop", session_id="director")
            return self.cli("codex", script="coordinator_reload.py", data=json.dumps(dict(event, **data)))
        self.assertEqual(stop(), {})
        self.plan()
        self.assertIsNone(stop(agent_id="child"))
        self.assertEqual(stop(session_id="different"), {})
        self.assertEqual(stop(stop_hook_active=True), {})
        self.assertEqual(stop(permission_mode="plan"), {})
        for suffix in ("", ".codex"):
            hold = self.d / (ledger.HOLD + suffix)
            hold.touch()
            self.assertEqual(self.plan()["free_slots"], 0)
            self.assertEqual(stop(), {})
            with self.assertRaises(ValueError):
                dispatch.reserve(self.con, self.d, ["1=prep"])
            hold.unlink()
        self.config.write_text(self.config.read_text() + "minimum free disk 1000000000 GB")
        self.assertEqual(stop(), {})
        self.config.write_text("Workers (<max_workers>): at most 12")
        self.assertEqual(stop()["decision"], "block")
        self.assertEqual(stop(), {})
        for event in ("Interrupt", "UserPromptSubmit"):
            self.plan()
            self.hook(event)
            self.assertEqual(stop(), {})
        self.plan()
        self.cli("refill", "--clear")
        self.assertEqual(stop(), {})

    def test_stage_verifier_has_one_reservation_and_one_launch(self):
        self.plan()
        self.con.execute("UPDATE tasks SET status='done' WHERE id BETWEEN 3 AND 14")
        jobs = dispatch.reserve(self.con, self.d, ["1=feature-dev", "2=ui-dev"])
        dispatch.returned(self.con, self.d, [j["task_name"] for j in jobs])
        ledger.stage(self.con, [1], 15, "Ready")
        self.assertEqual(self.plan()["fill"], [])
        ledger.stage(self.con, [2], 15, "Ready")
        self.assertEqual([r["id"] for r in self.plan()["fill"]], [15])
        job, = dispatch.reserve(self.con, self.d, ["15=integration"])
        event = dict(tool_name="spawn_agent", tool_input=dict(task_name=job["task_name"], message="LEDGER: #15"))
        self.assertIsNone(self.hook("PreToolUse", **event))
        self.assertIn("deny", str(self.hook("PreToolUse", **event)))
        self.assertEqual(ledger.staged_for(self.con, 15), [1, 2])

    def test_cannot_drop_active_native_or_t3_slots_before_verified_return(self):
        self.plan()
        job, = dispatch.reserve(self.con, self.d, ["1=ui-dev"])
        t3.claim(self.root, SimpleNamespace(task=2, role="prep"), {"agent": "codex", "title": "T3 original"})
        for tid, name in ((1, job["task_name"]), (2, "T3 original")):
            with self.assertRaisesRegex(SystemExit, "worker reservation"):
                ledger.stage(self.con, [tid], 15, "Too early")
            for status in ("queued", "done", "blocked", "deferred"):
                with self.assertRaisesRegex(SystemExit, "worker reservation"):
                    ledger.set_status(self.con, tid, status)
            with self.assertRaisesRegex(SystemExit, "must match"):
                ledger.set_status(self.con, tid, "queued", "Wrong ticket", exited="other")
            with self.assertRaisesRegex(SystemExit, "checkpoint"):
                ledger.set_status(self.con, tid, "queued", exited=name)
        self.assertEqual(ledger.running_count(self.con), 2)
        ledger.set_status(self.con, 2, "queued", "Verified that no child was created", exited="T3 original")
        self.assertEqual(ledger.running_count(self.con), 1)

    def test_scoped_status_next_and_focus_do_not_suggest_later_gate(self):
        self.con.execute("UPDATE tasks SET pri=0 WHERE row='C'")
        self.con.execute("UPDATE tasks SET status='done' WHERE id<15")
        self.plan()
        self.assertEqual(self.cli("focus", "--json")["ready"], 1)
        for command in ("status", "next"):
            result = subprocess.run([sys.executable, "-B", str(SCRIPTS / "ledger.py"), command],
                                    cwd=self.root, capture_output=True, text=True, check=True)
            self.assertIn("show 15", result.stdout + result.stderr)
            self.assertNotIn("show 16", result.stdout + result.stderr)
        self.con.execute("UPDATE tasks SET status='done' WHERE id=15")
        self.assertEqual(self.cli("focus", "--json")["ready"], 0)

    def test_legacy_reader_counts_unknown_runs_without_upgrading(self):
        self.con.execute("UPDATE tasks SET status='running' WHERE id=1")
        self.con.execute("DROP TRIGGER clear_worker_run")
        self.con.execute("DROP TABLE worker_runs")
        with closing(sqlite3.connect((self.d / "ledger.db").as_uri() + "?mode=ro", uri=True)) as con:
            self.assertEqual(ledger.running_count(con), 1)
            self.assertEqual(dispatch.plan(con, self.d, {"goal": 15})["free_slots"], 11)
            self.assertFalse(con.execute("SELECT 1 FROM sqlite_master WHERE name='worker_runs'").fetchone())

    def test_missing_session_uses_individual_reservations_and_manual_refill(self):
        with patch.dict(os.environ, CODEX_THREAD_ID="", CODEX_SESSION_ID=""):
            self.assertFalse(self.plan()["armed"])
            with self.assertRaisesRegex(ValueError, "start ID --execution delegated"):
                dispatch.reserve(self.con, self.d, ["1=prep"])
            result = subprocess.run([sys.executable, "-B", str(SCRIPTS / "ledger.py"), "start", "1",
                                     "--execution", "delegated", "--owner", "prep"], cwd=self.root,
                                    capture_output=True, text=True, check=True)
            name = self.con.execute("SELECT token FROM worker_runs WHERE task=1").fetchone()[0]
            self.assertIn(name, result.stdout)
            self.assertEqual(self.plan()["running"], 1)
            self.assertNotIn("refill", self.cli("returned", name))
            self.assertEqual(self.plan()["awaiting_review"], [1])

    def test_t3_reservation_cannot_be_claimed_as_native_or_prevent_a_required_yield(self):
        self.plan()
        t3.claim(self.root, SimpleNamespace(task=1, role="prep"), {"agent": "codex", "title": "T3 child"})
        self.assertIsNone(self.hook("Stop"))
        self.assertIn("deny", str(self.hook("PreToolUse", tool_name="spawn_agent",
                                           tool_input={"task_name": "task_1", "message": "LEDGER: #1"})))
        with self.assertRaisesRegex(ValueError, "non-native"):
            dispatch.returned(self.con, self.d, ["task_1_0000000000000000"])
        self.assertEqual(ledger.running_count(self.con), 1)

    def test_project_config_hook_merge_and_safe_reinstall(self):
        config = self.root / ".codex/config.toml"
        config.parent.mkdir()
        config.write_bytes(b'# local\r\nmodel = "gpt-6.3-astra"\r\n[agents] # preserved\r\nmax_depth = 1\r\n')
        hook_file = config.with_name("hooks.json")
        own = {"hooks": [{"type": "command", "command": "my own hook"}]}
        hook_file.write_text(json.dumps({"hooks": {"Stop": [own]}}))
        studio.install(self.root, mode="hybrid", codex_workers=12)
        first = config.read_bytes()
        self.assertIn(b"[agents] # preserved\r\n", first)
        for n in (None, 12):
            studio.install(self.root, codex_workers=n)
            self.assertEqual(config.read_bytes(), first)
        data = tomllib.loads(first.decode())
        self.assertEqual(data, {"agents": {"max_depth": 1, "enabled": True, "max_concurrent_threads_per_session": 12},
                                "model": "gpt-6.3-astra"})
        managed = json.loads(hook_file.read_text())["hooks"]
        self.assertEqual(managed["Stop"][0], own)
        self.assertEqual(len(managed["Stop"]), 2)
        self.assertEqual(len(managed["SubagentStop"]), 1)
        block = studio.read(self.root / "AGENTS.md")
        self.assertIn("explicitly delegate", block)
        self.assertIn("native and T3", block)
        for n in (0, 1, 13):
            with self.assertRaises(ValueError):
                studio.install(self.root, codex_workers=n)
            self.assertEqual(config.read_bytes(), first)


if __name__ == "__main__":
    unittest.main()
