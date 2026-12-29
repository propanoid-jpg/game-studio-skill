import json
import sqlite3
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import dashboard  # noqa: E402
import ledger  # noqa: E402

os.environ["GAME_STUDIO_TEST_HARNESS"] = "none"  # a person at a terminal, whatever runs the tests

os.environ["GAME_STUDIO_ESTIMATES"] = "off"  # no estimate lines and no background fits in these tests


class DashboardTests(unittest.TestCase):
    def test_compact_page_keeps_details_on_demand_and_all_periods_end_at_the_live_count(self):
        cache = {}
        self.ledger("row", "milestone", "Interface", "1")
        self.ledger("add", "Navigation", "--row", "1", "--check", "Menu keys move the cursor")
        self.ledger("check", "pass", "1", "1", "--evidence", "log.txt")
        self.ledger("done", "1")
        snapshot = dashboard.page_state(self.dir, cache, 2)
        self.assertNotIn("weekly", snapshot)
        self.assertNotIn("learning", snapshot)
        self.assertNotIn("forecast", snapshot["ledger"])
        self.assertEqual(snapshot["ledger"]["milestones"], [{"name": "Interface", "rows": 1, "done": 0}])
        self.assertEqual(snapshot["ledger"]["opened"][0]["id"], 2)
        self.assertEqual(snapshot["ledger"]["closed"][0]["id"], 1)
        self.assertEqual(set(snapshot["history"]), {"1", "7", "30"})
        for series in snapshot["history"].values():
            self.assertEqual(series[-1][1], 1)
        self.assertEqual(dashboard.page_items(self.dir, "open", "")[0]["id"], 2)
        self.assertEqual(dashboard.page_items(self.dir, "milestone", "Interface")[0]["id"], 2)
        self.assertEqual(dashboard.page_items(self.dir, "search", "#1")[0]["id"], 1)
        self.assertEqual(dashboard.page_items(self.dir, "search", "' OR 1=1 --"), [])
        self.assertIsNone(dashboard.page_items(self.dir, "unknown", ""))
        self.ledger("requeue", "1", "--note", "Re-run the original check after the layout changed")
        self.assertEqual(dashboard.page_state(self.dir, cache)["history"]["7"][-1][1], 2)

    def test_burndown_includes_new_work_reopens_and_partial_log_lines(self):
        cache = {}
        log = self.dir / ledger.EVENTS
        log.write_bytes(b'{"kind":"opened","id":1,"ts":10}\ninvalid\n{"kind":"status","ts":15,')
        self.assertEqual(len(dashboard.page_events(self.dir, cache)), 1)
        with log.open("ab") as stream:
            stream.write(b'"id":1,"was":"queued","to":"done"}\n')
            stream.write(b'{"kind":"status","ts":19,"id":1,"was":"done","to":"queued"}\n')
        events = dashboard.page_events(self.dir, cache)
        self.assertEqual(len(events), 3)
        self.assertEqual(len(dashboard.page_events(self.dir, cache)), 3)
        tally = dict(queued=1, running=0, done=0, deferred=0, blocked=0)
        series = dashboard.read_history(events, tally, 20, points=11)
        self.assertEqual([series[i]["queued"] for i in (0, 2, 7, 11)], [0, 1, 0, 1])
        log.write_bytes(b"")
        self.assertEqual(dashboard.page_events(self.dir, cache), [])

    def test_delivery_keeps_first_launch_and_counts_originals_once(self):
        events = [
            dict(kind="opened", id=1, item="task", ts=1),
            dict(kind="status", id=1, was="queued", to="running", ts=2),
            dict(kind="check", id=1, action="fail", ts=3),
            dict(kind="status", id=1, was="running", to="queued", ts=50000),
            dict(kind="status", id=1, was="queued", to="running", ts=50001),
            dict(kind="opened", id=2, item="finding", parent=1, ts=50002),
            dict(kind="status", id=2, was="queued", to="done", ts=50003),
            dict(kind="status", id=1, was="running", to="done", ts=50004),
            dict(kind="status", id=1, was="done", to="done", ts=50005),
            dict(kind="opened", id=3, item="task", parent=1, ts=50006),
            dict(kind="status", id=3, was="queued", to="done", ts=50007)]
        result = dashboard.delivery(events, 50010)
        self.assertEqual((result["finished"], result["cycle"], result["failed"]), (1, 50002, 1))
        self.assertEqual((result["resolved"], result["requeues"], result["net"]), (1, 1, -1))
        events.append(dict(kind="status", id=4, was="running", to="queued", verifier=5, ts=50008))
        self.assertEqual(dashboard.delivery(events, 50010)["requeues"], 1)
        events.append(dict(kind="status", id=1, was="done", to="queued", ts=50008))
        self.assertEqual(dashboard.delivery(events, 50010)["finished"], 0)

    def test_pending_tool_clears_on_result(self):
        path = self.project / "calls.jsonl"
        def append(part):
            with path.open("a") as f:
                f.write(json.dumps({"timestamp": "2026-12-22T12:00:00Z", "message": {"content": [part]}}) + "\n")
        append(dict(type="tool_use", id="one", name="Read"))
        t = dashboard.Transcript().read(path)
        self.assertIn("one", t.pending)
        append(dict(type="tool_result", tool_use_id="one"))
        self.assertFalse(t.read(path).pending)
        t.intervals = [(1, 7), (3, 5), (6, 10), (12, 13)]
        self.assertEqual(t.tool_seconds(), 10)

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

    def test_only_a_run_of_its_own_keeps_a_worker_idle_and_a_dealt_with_loss_is_dropped(self):
        self.launch()
        t = self.project / "s" / "subagents" / "agent-a1.jsonl"
        t.parent.mkdir(parents=True)
        stop = dict(hook_event_name="SubagentStop", agent_id="a1", agent_type="game-studio:ui-dev", agent_transcript_path=str(t),
                    background_tasks=[{"id": "other", "type": "shell"}])
        worker = lambda: self.state()["workers"][0]["state"]
        t.write_text("{}\n", encoding="utf-8")
        self.gate(**stop)  # another worker's run is in the session's list, none of its own
        self.assertFalse(self.events("worker_stop")[-1]["waiting"])
        t.write_text('{"x": "Command running in background with ID: b1"}\n', encoding="utf-8")
        self.gate(**stop)
        self.assertTrue(self.events("worker_stop")[-1]["waiting"])
        log = self.dir / ledger.EVENTS
        log.write_text("".join(json.dumps({**e, "ts": e["ts"] - 7200}) + "\n" for e in self.events()), encoding="utf-8")  # two hours ago
        os.utime(t, (time.time() - 7200, time.time() - 7200))
        self.assertEqual(worker(), "idle")  # a run lasts hours
        self.launch("a2")  # a newer session: the idle worker's session is gone, and its task is not running
        log.write_text(log.read_text(encoding="utf-8").replace('"session": "s"', '"session": "old"', 1), encoding="utf-8")
        self.assertEqual([w["agent"] for w in self.state()["workers"]], ["a2"])
        t.write_text(t.read_text(encoding="utf-8") + '{"x": "<task-id>b1</task-id>"}\n', encoding="utf-8")
        self.gate(**stop)  # the run exited
        self.assertFalse(self.events("worker_stop")[-1]["waiting"])

    def test_ledger_commands_are_logged_and_logging_never_fails_a_command(self):
        self.ledger("start", "1", "--owner", "ui-dev")
        self.ledger("check", "pass", "1", "1", "--evidence", "log.txt")
        self.ledger("done", "1")
        self.assertEqual([(e["id"], e["title"]) for e in self.events("opened")], [(1, "Main menu")])
        self.assertEqual([(e["was"], e["to"]) for e in self.events("status")], [("queued", "running"), ("running", "done")])
        self.assertEqual([e["action"] for e in self.events("check")], ["pass"])
        ledger.emit(self.dir / "no" / "such" / "folder", "opened", id=9)  # nowhere to write: silently skipped

    def test_progress_distinguishes_handoff_check_and_final_closure(self):
        now = time.time()
        events = [
            dict(kind="status", was="running", to="queued", note="pass 2 awaiting review"),
            dict(kind="status", was="running", to="queued", note=""),
            dict(kind="check", action="fail", n=1),
            dict(kind="check", action="pass", n=1),
            dict(kind="status", was="queued", to="done"),
            dict(kind="accepted"),
            dict(kind="status", was="done", to="done"),
            dict(kind="status", was="queued", to="deferred")]
        log = [dict(event, ts=now, id=7) for event in events]
        log.append(dict(log[0], ts=now-90000))
        rows = dashboard.read_progress(log, now)
        self.assertEqual([r["kind"] for r in rows], ["done", "pass", "fail", "handoff"])
        self.assertEqual(rows[-1]["note"], "pass 2 awaiting review")
        self.assertEqual(rows[1]["n"], 1)

    def test_all_today_closures_and_no_stale_quiet_worker(self):
        self.launch()
        transcript = self.project / "s/subagents/agent-a1.jsonl"
        transcript.parent.mkdir(parents=True)
        transcript.write_text("{}\n")
        os.utime(transcript, (100, 100))
        con = ledger.connect(self.dir)
        with con:
            con.execute("UPDATE tasks SET status='done'")
            for i in range(15):
                con.execute("INSERT INTO tasks(row,title,kind,status,created,updated) "
                            "SELECT row,?,kind,status,created,updated FROM tasks WHERE id=1", (str(i),))
        con.close()
        state = self.state()
        self.assertEqual(len(state["ledger"]["closed"]), 16)
        self.assertEqual(state["ledger"]["closed"][0]["id"], 16)
        self.assertFalse(state["workers"])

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

    def test_likely_done_starts_as_hours_then_the_pace_then_moves_to_the_size_of_the_work(self):
        self.assertEqual([dashboard.blend(10, 30, w) for w in (0, 0.5, 1)], [10, 20, 30])  # no jump as the estimates earn trust
        self.assertEqual((dashboard.blend(None, 30, 0.2), dashboard.blend(10, None, 0.9)), (30, 10))
        effort = self.state()["effort"]  # a new project: no run and no history, yet the open work has a size
        self.assertEqual((effort["left"], effort["work"], effort["source"], effort["weight"]), (1, None, None, 0))
        self.assertGreater(effort["hours"][1], effort["hours"][0])
        day = lambda n: time.mktime(time.strptime(f"2026-01-0{n} 10:00", "%Y-%m-%d %H:%M"))
        (self.dir / "ledger.db.runs").write_text("".join(json.dumps(
            {"agent": f"a{n}", "role": "ui-dev", "tier": "?", "task": 1, "start": day(n), "minutes": 600, "tools": 40, "tokens": 9}) + "\n"
            for n in (1, 2, 3)), encoding="utf-8")
        effort = self.state()["effort"]  # three days of runs: hours become days, but unchecked estimates carry no weight
        self.assertEqual((effort["a_day"], effort["weight"], effort["source"], effort["work"][0]), (10.0, 0, "size", 1))

    def test_every_tenth_engine_run_reminds_a_worker_that_checks_are_short(self):
        self.launch()
        ledger.emit(self.dir, "worker_start", agent="a2", long_runs="final check of alpha")
        run = lambda agent: subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "gate.py")], capture_output=True, text=True, env=self.env,
            input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "agent_id": agent,
                              "agent_type": "game-studio:ui-dev", "tool_input": {"command": "godot --headless -s t.gd"}})).stdout
        said = [run("a1") for _ in range(10)]
        self.assertEqual([bool(x) for x in said], [False] * 9 + [True])
        self.assertIn("10 engine runs on this task", said[9])
        self.assertEqual([run("a2") for _ in range(10)], [""] * 10)  # its brief names the long runs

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

    def proof_files(self):
        """A task whose evidence folder holds a board, a handoff naming a sound kept with the assets, and files that are not proof."""
        folder = self.project / "evidence" / "ui" / "1"
        (folder / "cap").mkdir(parents=True)
        (self.project / "assets").mkdir()
        (folder / "cap" / "board.png").write_bytes(b"\x89PNG board")
        (folder / "page.svg").write_text("<svg onload='fetch(`/quit`,{method:`POST`})'/>", encoding="utf-8")
        (folder / "handoff.txt").write_text("Status: COMPLETE\nSound: assets/click_01.wav, missing: assets/none.wav\n", encoding="utf-8")
        (self.project / "assets" / "click_01.wav").write_bytes(b"RIFF0123456789")
        (self.project.parent / (self.project.name + "_outside.png")).write_bytes(b"x")
        self.addCleanup((self.project.parent / (self.project.name + "_outside.png")).unlink)
        self.ledger("start", "1", "--owner", "ui-dev", "--evidence", "evidence/ui/1")
        self.ledger("check", "pass", "1", "1", "--evidence", "evidence/ui/1/cap/board.png",
                    "--note", f"also ../{self.project.name}_outside.png")

    def test_a_task_lists_its_pictures_and_sounds_and_its_handoff_and_nothing_outside_the_project(self):
        self.proof_files()
        task = dashboard.task_detail(self.dir, 1)
        self.assertEqual(sorted((f["p"], f["kind"], f["from"]) for f in task["proof"]),
                         [("assets/click_01.wav", "audio", "handoff"), ("evidence/ui/1/cap/board.png", "image", "check 1")])
        self.assertEqual((task["handoff"]["p"], task["handoff"]["text"][:16]), ("evidence/ui/1/handoff.txt", "Status: COMPLETE"))
        self.ledger("add", "No proof yet", "--row", "1", "--check", "run_tests.sh x passes with 0 failures")
        bare = dashboard.task_detail(self.dir, 2)
        self.assertEqual((bare["proof"], bare["handoff"]), ([], None))

    def test_a_named_frame_is_never_hidden_by_newer_ones_and_a_named_script_brings_no_pictures(self):
        self.proof_files()
        for i in range(65):
            (self.project / "evidence" / "ui" / "1" / "cap" / f"later_{i}.png").write_bytes(b"x")
        old = time.time() - 9000
        os.utime(self.project / "evidence" / "ui" / "1" / "cap" / "board.png", (old, old))
        (self.project / "src").mkdir()
        (self.project / "src" / "menu.gd").write_text("extends Node", encoding="utf-8")
        (self.project / "src" / "icon.png").write_bytes(b"x")
        self.ledger("check", "add", "1", "run_tests.sh menu2 passes with 0 failures")
        self.ledger("check", "pass", "1", "2", "--evidence", "src/menu.gd")
        task = dashboard.task_detail(self.dir, 1)
        self.assertEqual((len(task["proof"]), task["proof_more"]), (60, 7))
        self.assertEqual({f["p"] for f in task["proof"][:2]}, {"evidence/ui/1/cap/board.png", "assets/click_01.wav"})
        self.assertNotIn("src/icon.png", [f["p"] for f in task["proof"]])
        outside = self.project / "elsewhere"  # a studio folder that is not <project>/.claude/game-studio shows no file
        outside.mkdir()
        self.assertEqual(dashboard.read_proof(outside, [("evidence", "evidence/ui/1")], ""), dashboard.NO_PROOF)

    def test_the_server_plays_proof_and_serves_no_other_file(self):
        self.proof_files()
        port = self.serve()
        get = lambda p, **headers: urllib.request.urlopen(urllib.request.Request(  # noqa: E731
            f"http://127.0.0.1:{port}/file?p={urllib.parse.quote(p, safe='')}&m=1", headers=headers), timeout=5)
        with get("evidence/ui/1/cap/board.png") as r:
            self.assertEqual((r.read(), r.headers["Content-Type"], r.headers["X-Content-Type-Options"]),
                             (b"\x89PNG board", "image/png", "nosniff"))
        with get("assets/click_01.wav", Range="bytes=4-7") as r:  # a sound can be scrubbed
            self.assertEqual((r.status, r.read(), r.headers["Content-Range"]), (206, b"0123", "bytes 4-7/14"))
        for refused in ("evidence/ui/1/page.svg", "evidence/ui/1/handoff.txt", ".claude/game-studio/ledger.db",
                        f"../{self.project.name}_outside.png", str(self.project.parent / (self.project.name + "_outside.png")),
                        "evidence/ui/1/cap", "assets/none.wav"):
            with self.assertRaises(urllib.error.HTTPError, msg=refused) as e:
                get(refused)
            self.assertEqual(e.exception.code, 404, refused)
        with self.assertRaises(urllib.error.HTTPError):
            get("evidence/ui/1/cap/board.png", Host="evil.example")

    def serve(self):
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
        return port

    def test_the_page_is_pushed_a_new_picture_when_the_ledger_changes(self):
        port = self.serve()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/events", timeout=15) as stream:
            def picture():
                event = "message"
                while True:
                    line = stream.readline().decode()
                    if not line:
                        self.fail("event stream closed before a picture arrived")
                    if line.startswith("event:"):
                        event = line[6:].strip()
                    if line.startswith("data:"):
                        data = json.loads(line[5:])
                        if event == "message":
                            return data
                    if line.strip() == "":
                        event = "message"
            self.assertEqual(picture()["ledger"]["tally"]["queued"], 1)
            self.ledger("add", "Pause menu", "--row", "1", "--check", "run_tests.sh pause passes with 0 failures")
            self.assertEqual(picture()["ledger"]["tally"]["queued"], 2)
        with self.assertRaises(urllib.error.HTTPError):  # a page on another site cannot read the studio through DNS rebinding
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/state", headers={"Host": "evil.example"}), timeout=5)
        self.assertIn(b"EventSource", urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read())


if __name__ == "__main__":
    unittest.main()
