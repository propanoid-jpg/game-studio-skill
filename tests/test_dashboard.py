import json
import sqlite3
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import dashboard  # noqa: E402
import ledger  # noqa: E402

os.environ["GAME_STUDIO_ESTIMATES"] = "off"  # no estimate lines and no background fits in these tests


class DashboardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name).resolve()
        self.dir = self.project / ".claude" / "game-studio"
        self.dir.mkdir(parents=True)
        self.env = {**os.environ, "GAME_STUDIO_DIR": str(self.dir), "CLAUDE_PROJECT_DIR": str(self.project),
                    "CLAUDE_PLUGIN_OPTION_ENGINE_PROCESS": "godot", "CLAUDE_PLUGIN_OPTION_ENGINE_LAUNCHERS": "run_tests"}
        self.ledger("row", "add", "1", "Menu")
        self.ledger("add", "Main menu", "--row", "1", "--check", "run_tests.sh menu passes with 0 failures")

    def ledger(self, *args):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "ledger.py"), *args], capture_output=True, text=True, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def gate(self, **payload):
        subprocess.run([sys.executable, str(ROOT / "scripts" / "gate.py")], input=json.dumps(payload), capture_output=True,
                       text=True, env=self.env)

    def events(self, kind=None):
        lines = [json.loads(x) for x in (self.dir / ledger.EVENTS).read_text(encoding="utf-8").splitlines()]
        return [e for e in lines if kind in (None, e["kind"])]

    def state(self):
        os.environ.update(GAME_STUDIO_DIR=str(self.dir))
        self.addCleanup(os.environ.pop, "GAME_STUDIO_DIR", None)
        return dashboard.state(self.dir)

    def launch(self, agent="a1", status="async_launched"):
        brief = ("SKILLS: game-studio:godot-ui\nBUDGET: about 40 tool calls\nLEDGER: python ledger.py; your task 1 on scope row 1\n"
                 "\nGOAL\nThe menu shows four buttons.\n\n- Evidence folder: evidence/ui/1/ (logs)\n")
        self.gate(hook_event_name="PostToolUse", tool_name="Agent", session_id="s", transcript_path=str(self.project / "s.jsonl"),
                  tool_input={"subagent_type": "game-studio:ui-dev", "prompt": brief},
                  tool_response={"status": status, "agentId": agent, "resolvedModel": "claude-sonnet-5-5"})

    def test_ledger_commands_are_logged_and_logging_never_fails_a_command(self):
        self.ledger("start", "1", "--owner", "ui-dev")
        self.ledger("check", "pass", "1", "1", "--evidence", "log.txt")
        self.ledger("done", "1")
        self.assertEqual([(e["id"], e["title"]) for e in self.events("opened")], [(1, "Main menu")])
        self.assertEqual([(e["was"], e["to"]) for e in self.events("status")], [("queued", "running"), ("running", "done")])
        self.assertEqual([e["action"] for e in self.events("check")], ["pass"])
        ledger.emit(self.dir / "no" / "such" / "folder", "opened", id=9)  # nowhere to write: silently skipped

    def test_rows_get_a_milestone_after_the_fact(self):
        self.ledger("row", "add", "2", "Boss", "--milestone", "beta")
        self.assertIn("1 rows now belong to milestone alpha 0.6", self.ledger("row", "milestone", "alpha 0.6"))
        self.assertEqual([(m["name"], m["rows"]) for m in self.state()["ledger"]["milestones"]], [("alpha 0.6", 1), ("beta", 1)])
        self.ledger("row", "milestone", "alpha 0.6", "2")
        self.assertEqual([(m["name"], m["rows"]) for m in self.state()["ledger"]["milestones"]], [("alpha 0.6", 2)])

    def test_history_walks_todays_counts_back_through_the_events(self):
        self.ledger("start", "1", "--owner", "ui-dev")
        self.ledger("check", "pass", "1", "1", "--evidence", "log.txt")
        self.ledger("done", "1")
        first, *_, now = self.state()["history"]
        self.assertEqual([first[k] for k in ("queued", "running", "closed")], [0, 0, 0])  # before the task was opened
        self.assertEqual([now[k] for k in ("queued", "running", "closed")], [0, 0, 1])

    def test_a_task_opens_with_its_checks_and_history_and_repeated_calls_are_one_entry(self):
        self.ledger("finding", "Button overlaps", "--from", "1", "--sev", "S2", "--check", "the capture shows no overlap")
        t = dashboard.task_detail(self.dir, 1)
        self.assertEqual(([c["text"] for c in t["checks"]], [c["id"] for c in t["children"]], t["events"][-1]["kind"]),
                         (["run_tests.sh menu passes with 0 failures"], [2], "opened"))
        self.assertIsNone(dashboard.task_detail(self.dir, 99))
        path = self.project / "t.jsonl"
        use = lambda i, cmd: json.dumps({"message": {"content": [  # noqa: E731
            {"type": "tool_use", "id": f"t{i}", "name": "Bash", "input": {"command": cmd}}]}})
        path.write_text(chr(10).join([use(1, "ls"), use(2, "godot"), use(3, "godot"), use(4, "godot")]) + chr(10), encoding="utf-8")
        seen = dashboard.Transcript().read(path)
        self.assertEqual(([(c["detail"], c["n"]) for c in seen.calls], seen.tools), ([("ls", 1), ("godot", 3)], 4))

    def test_forecast_replays_past_days_and_says_when_the_pile_does_not_shrink(self):
        self.assertEqual(dashboard.forecast(10, [5, 5, 5]), [2, 2])
        self.assertEqual(dashboard.forecast(10, [-1, 0, -2]), [None, None])  # more opened than closed
        half, most = dashboard.forecast(20, [0, 10, 2])
        self.assertTrue(2 <= half <= most)
        con = sqlite3.connect(self.dir / "ledger.db")
        con.execute("UPDATE tasks SET created='2026-01-01 10:00'")  # the import day, which is no day's work
        for day in ("02", "03", "04"):
            con.execute("INSERT INTO tasks (row, title, status, created, updated) SELECT row, 'x', 'done', ?, ? FROM tasks"
                        " WHERE id=1", (f"2026-01-{day} 10:00", f"2026-01-{day} 11:00"))
        con.execute("UPDATE tasks SET status='done', updated='2026-01-02 12:00' WHERE id=1")
        con.execute("INSERT INTO tasks (row, title, created, updated) SELECT row, 'left', '2026-01-01 10:00',"
                    " '2026-01-01 10:00' FROM tasks WHERE id=1")
        con.commit(), con.close()
        ms = next(f for f in self.state()["ledger"]["forecast"] if f["key"].startswith("ms:"))
        self.assertEqual((ms["left"], ms["days"], ms["closed"], ms["opened"]), (1, 3, 1, 1))  # 4 closed, 3 opened in 3 days

    def test_launch_stop_and_engine_runs_are_logged(self):
        self.launch()
        start = self.events("worker_start")[0]
        self.assertEqual((start["role"], start["task"], start["budget"], start["goal"], start["evidence"]),
                         ("ui-dev", 1, 40, "The menu shows four buttons.", "evidence/ui/1/"))
        self.assertTrue(start["transcript"].endswith("agent-a1.jsonl"))
        shell = lambda command: self.gate(hook_event_name="PreToolUse", tool_name="Bash", agent_id="a1",
                                          agent_type="game-studio:ui-dev", tool_use_id="t1", tool_input={"command": command})
        for command in ("git add godot/ && git status", "cat docs/godot-notes.txt", "echo run_tests is slow",
                        "Get-Content godot.log", "Remove-Item .@godot -Recurse"):
            shell(command.replace("@", chr(92)))
        self.assertEqual(self.events("engine_start"), [])  # naming the engine is not running it
        runs = [c.replace("@", chr(92)) for c in (  # @ stands for a backslash
            "timeout 120 godot --headless -s t.gd", "cd game && ./run_tests.sh menu", '"C:/Godot/Godot_v4.exe" --quit',
            '& "C:@Godot@godot.exe" --headless', "powershell -File .@run_tests.ps1", "cmd /c godot --quit",
            'Start-Process -FilePath "C:@Godot@Godot_v4.exe" -Wait')]
        for command in runs:
            shell(command)
        self.assertEqual([e["command"] for e in self.events("engine_start")], runs)
        self.assertEqual(self.state()["engine"]["runs"][0]["task"], 1)

    def test_a_worker_is_running_idle_returned_or_untracked(self):
        self.assertEqual(self.state()["workers"], [])
        self.launch()
        worker = lambda: self.state()["workers"][0]["state"]
        self.assertEqual(worker(), "running")
        stop = dict(hook_event_name="SubagentStop", agent_id="a1", agent_type="game-studio:ui-dev")
        self.gate(**stop, background_tasks=[{"id": "b1", "type": "shell"}, {"id": "other", "type": "subagent"}])
        self.assertEqual(worker(), "idle")  # a background run is still going: it will wake
        transcript = self.project / "s" / "subagents" / "agent-a1.jsonl"
        transcript.parent.mkdir(parents=True)
        use = {"type": "tool_use", "id": "t1", "name": "Skill", "input": {"skill": "game-studio:godot-ui"}}
        line = {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() + 30)),
                "message": {"id": "m1", "usage": {"input_tokens": 100, "output_tokens": 50}, "content": [use]}}
        transcript.write_text(json.dumps(line) + "\n" + json.dumps(line) + "\n", encoding="utf-8")  # one message, two lines
        os.utime(transcript, (time.time() + 30, time.time() + 30))
        w = self.state()["workers"][0]
        self.assertEqual((w["state"], w["tokens"], w["skills"]), ("running", 150, [{"name": "game-studio:godot-ui", "loaded": True}]))
        self.gate(**stop, background_tasks=[{"id": "a1", "type": "subagent"}, {"id": "other", "type": "subagent"}])  # workers only
        time.sleep(0.2)
        os.utime(transcript, (time.time() - 60, time.time() - 60))
        self.assertEqual(worker(), "returned")
        (self.dir / ledger.EVENTS).unlink()  # a task running from before the event log existed
        self.assertEqual([(w["state"], w["task"], w["role"]) for w in self.state()["workers"]], [("untracked", 1, "ui-dev")])

    def test_the_page_is_pushed_a_new_picture_when_the_ledger_changes(self):
        server = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "dashboard.py"), "serve", str(self.dir)], env=self.env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(server.wait, 10)
        for _ in range(100):
            port = dashboard.running(self.dir)
            if port:
                break
            time.sleep(0.1)
        self.assertTrue(port)
        self.addCleanup(dashboard.call, port, "/quit", True)
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/events", timeout=15) as stream:
            def picture():
                while True:
                    line = stream.readline().decode()
                    if line.startswith("data:"):
                        return json.loads(line[5:])
            self.assertEqual(picture()["ledger"]["tally"]["queued"], 1)
            self.ledger("add", "Pause menu", "--row", "1", "--check", "run_tests.sh pause passes with 0 failures")
            self.assertEqual(picture()["ledger"]["tally"]["queued"], 2)
        with self.assertRaises(urllib.error.HTTPError):  # a page on another site cannot read the studio through DNS rebinding
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/state", headers={"Host": "evil.example"}), timeout=5)
        self.assertIn(b"EventSource", urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read())


if __name__ == "__main__":
    unittest.main()
