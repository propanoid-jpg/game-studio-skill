import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["GAME_STUDIO_TEST_HARNESS"] = "none"  # a person at a terminal, whatever runs the tests

LEDGER = str(Path(__file__).resolve().parents[1] / "scripts" / "ledger.py")
GIT = shutil.which("git")

os.environ["GAME_STUDIO_ESTIMATES"] = "off"  # no estimate lines and no background fits in these tests


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.project = tempfile.mkdtemp()
        self.studio = Path(self.project, ".claude", "game-studio")
        self.studio.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.project, ignore_errors=True)

    def run_ledger(self, *args, ok=True):
        if ok and args[0] == "done":  # accepted work: its checks exist and have passed
            subprocess.run([sys.executable, LEDGER, "check", "add", args[1], "the targeted test for this passes"],
                           cwd=self.project, capture_output=True)
            for line in self.run_ledger("check", "list", args[1]).splitlines():
                if " | open | " in line:
                    self.run_ledger("check", "pass", args[1], line.split(" | ")[0], "--evidence", "ev/log.txt")
        r = subprocess.run([sys.executable, LEDGER, *args], cwd=self.project, capture_output=True, text=True)
        if ok:
            self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout if ok and args[0] == "next" else r.stdout + r.stderr

    def pile_open(self, tid):
        code = (f"import sys; sys.path.insert(0, {str(Path(LEDGER).parent)!r}); import ledger, sqlite3;"
                f" print(ledger.pile(sqlite3.connect({str(self.studio / 'ledger.db')!r}), {tid})[1])")
        return int(subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout)

    def test_row_is_done_only_when_every_task_and_finding_is_closed(self):
        self.run_ledger("row", "add", "101", "Hub town")
        self.run_ledger("row", "add", "102", "Boss")
        self.assertIn("0/2 scope rows done (0.0%)", self.run_ledger("status"))  # no tasks proves nothing
        self.run_ledger("add", "build hub", "--row", "101")
        self.assertIn("1/2 scope rows done (50.0%)", self.run_ledger("done", "1"))
        # A gap found later reopens the row: the percentage drops instead of the gap being lost.
        out = self.run_ledger("finding", "well has no roof support", "--from", "none", "--row", "101", "--sev", "S2", "--check", "the 960 capture shows it fixed")
        self.assertIn("row is open", out)
        self.assertIn("0/2 scope rows done", self.run_ledger("status"))
        self.assertIn("101 | OPEN | 1 open tasks", self.run_ledger("row", "list", "--open"))
        self.assertIn("well has no roof support", self.run_ledger("next"))
        self.assertIn("1/2 scope rows done", self.run_ledger("done", "2"))

    def test_a_note_in_another_alphabet_prints_through_a_legacy_pipe(self):
        self.run_ledger("row", "add", "101", "Hub town")
        self.run_ledger("add", "build hub", "--row", "101", "--note", "вики ≤ 3")
        env = {**os.environ, "PYTHONUTF8": "0", "PYTHONIOENCODING": "cp1252"}
        for args in (["show", "1"], ["list"]):
            r = subprocess.run([sys.executable, LEDGER, *args], cwd=self.project, capture_output=True, env=env)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("вики ≤ 3", r.stdout.decode("utf-8"))

    def test_only_the_user_can_defer_and_blocked_keeps_the_row_open(self):
        self.run_ledger("row", "add", "101", "Hub town")
        self.run_ledger("add", "build hub", "--row", "101")
        self.assertIn("--user", self.run_ledger("defer", "1", ok=False))
        # A failed review is never the user's to settle: only what the user alone can give blocks a task.
        self.assertIn("never goes to the user", self.run_ledger("block", "1", "--note", "failed review three times", ok=False))
        self.assertIn("0/1 scope rows done", self.run_ledger("block", "1", "--for", "licence", "--note", "needs the OK"))
        self.assertIn("invalid choice", self.run_ledger("block", "1", "--for", "release", "--note", "x", ok=False))  # never a task
        self.assertIn("blocked for licence: needs the OK", self.run_ledger("list"))
        self.assertIn("1 blocked on the user", self.run_ledger("status"))
        out = self.run_ledger("defer", "1", "--user", "2026-11-29: cut the hub from alpha")
        self.assertIn("1/1 scope rows done", out)
        self.assertIn("deferred by the user: 1", out)

    def test_a_task_the_user_no_longer_needs_closes_without_passing_its_checks(self):
        self.run_ledger("row", "add", "1", "Hub town")
        self.run_ledger("add", "old map edge", "--row", "1", "--check", "the 960 capture shows a cliff")
        self.run_ledger("add", "edge polish", "--row", "1", "--from", "1", "--check", "the 960 capture shows no seam")
        def done(*args):  # straight to the ledger: run_ledger passes the checks first
            return subprocess.run([sys.executable, LEDGER, "done", *args], cwd=self.project, capture_output=True, text=True)
        self.assertNotEqual(done("2").returncode, 0)
        self.assertIn("still open", done("1", "--dropped", "2026-12-25: not needed").stderr)
        self.assertEqual(done("2", "--dropped", "2026-12-25: not needed").returncode, 0)
        self.assertEqual(done("1", "--dropped", "2026-12-25: not needed").returncode, 0)
        out = self.run_ledger("show", "1")
        self.assertIn("closed as not needed, checks not run, by the user: 2026-12-25: not needed", out)
        self.assertIn("| open | the 960 capture shows a cliff", out)
        self.assertIn("1/1 scope rows done", self.run_ledger("status"))

    def test_finding_without_a_row_is_counted_and_unknown_rows_are_refused(self):
        self.assertIn("EMPTY, no scope rows yet. Migrate", self.run_ledger("status"))
        self.run_ledger("row", "add", "1", "Other")
        self.assertIn("WITHOUT a row", self.run_ledger("finding", "odd crash", "--from", "none"))
        self.assertIn("open findings: 1 (1 without a row)", self.run_ledger("status"))
        self.assertIn("no scope row", self.run_ledger("move", "1", "--row", "nope", ok=False))
        self.run_ledger("row", "add", "7", "Stability")
        self.run_ledger("move", "1", "--row", "7")
        self.assertIn("(0 without a row)", self.run_ledger("status"))

    def test_closed_milestone_guards_every_scope_destination_until_reopened(self):
        self.run_ledger("row", "add", "A", "Town", "--milestone", "Act I")
        self.run_ledger("row", "add", "B", "Next town")
        self.run_ledger("add", "build town", "--row", "A")
        self.run_ledger("add", "finish road", "--row", "B")
        self.run_ledger("done", "1")
        self.assertIn("Act I | OPEN", self.run_ledger("milestone", "list"))
        self.assertIn("unknown milestone", self.run_ledger("milestone", "close", "Act V", ok=False))
        self.run_ledger("milestone", "close", "Act I")
        self.run_ledger("dump")
        (self.studio / "ledger.db").unlink()
        self.assertIn("Act I | CLOSED", self.run_ledger("milestone", "list"))
        tsv = Path(self.project, "rows.tsv")
        tsv.write_text("C\tThird town\tDONE\nD\tBridge\n", encoding="utf-8")
        for command in [
            ("row", "add", "C", "Gate", "--milestone", " act  i "),
            ("row", "import", str(tsv), "--milestone", "Act I"),
            ("row", "milestone", "Act I", "B"),
            ("row", "milestone", "Act I"),
            ("add", "extension", "--row", "A"),
            ("finding", "broken gate", "--from", "none", "--row", "A"),
            ("finding", "inherited", "--from", "1", "--sev", "S1"),
            ("move", "2", "--row", "A"),
        ]:
            with self.subTest(command=command):
                result = self.run_ledger(*command, ok=False)
                self.assertIn('milestone "Act I" is closed', result)
                self.assertIn('milestone reopen "Act I"', result)
        with sqlite3.connect(self.studio / "ledger.db") as con:
            self.assertEqual(con.execute("SELECT key,milestone FROM rows ORDER BY key").fetchall(),
                             [("A", "Act I"), ("B", "")])
            self.assertEqual(con.execute("SELECT row,status FROM tasks ORDER BY id").fetchall(),
                             [("A", "done"), ("B", "queued")])
        self.run_ledger("finding", "needs triage", "--from", "none")
        self.run_ledger("milestone", "reopen", "ACT I")
        self.run_ledger("row", "import", str(tsv), "--milestone", "Act I")
        self.run_ledger("row", "milestone", "Act I", "B")
        self.run_ledger("move", "2", "--row", "A")
        self.run_ledger("add", "extension", "--row", "A")
        self.run_ledger("finding", "inherited", "--from", "1", "--sev", "S1")
        self.assertIn("Act I | OPEN", self.run_ledger("milestone", "list"))

    def test_closed_milestone_checks_folded_followup_and_rolls_back_mixed_import(self):
        self.run_ledger("row", "add", "A", "Town", "--milestone", "Archived")
        self.run_ledger("row", "add", "E", "Empty", "--milestone", "Archived")
        self.run_ledger("row", "add", "B", "Next town", "--milestone", "Current")
        self.run_ledger("add", "original", "--row", "A")
        self.run_ledger("add", "follow up", "--row", "B", "--from", "1")
        self.run_ledger("add", "more", "--row", "B", "--from", "2")
        self.run_ledger("milestone", "close", "Archived")
        before = self.run_ledger("show", "1")
        self.assertIn('milestone "Archived" is closed',
                      self.run_ledger("finding", "fold", "--from", "3", "--sev", "S1", ok=False))
        self.assertEqual(before, self.run_ledger("show", "1"))
        tsv = Path(self.project, "rows.tsv")
        tsv.write_text("Z\tNew\tDONE\nE\tExisting\tDONE\n", encoding="utf-8")
        self.assertIn('milestone "Archived" is closed',
                      self.run_ledger("row", "import", str(tsv), "--milestone", "Current", ok=False))
        self.assertNotIn("Z |", self.run_ledger("row", "list"))
        self.assertNotIn("imported as done", self.run_ledger("list", "--all"))
        self.run_ledger("move", "1", "--row", "B")
        self.run_ledger("row", "milestone", "Current", "A", "E")
        self.assertIn("Archived | CLOSED", self.run_ledger("milestone", "list"))
        self.run_ledger("milestone", "reopen", "Archived")
        self.run_ledger("row", "add", "Z", "New", "--milestone", "Archived")

    def test_import_and_restore_from_the_text_copy(self):
        tsv = Path(self.project, "rows.tsv")
        tsv.write_text("1\tIntro\tDONE\n2\tAct I\tOPEN\n3\tAct II\n", encoding="utf-8")
        self.assertIn("1/3 scope rows done (33.3%)", self.run_ledger("row", "import", str(tsv)))
        self.run_ledger("add", "build", "--row", "2")
        self.run_ledger("add", "review", "--row", "2", "--after", "2")  # the copy lists deps before tasks
        self.run_ledger("dump")
        self.assertEqual((self.studio / ".gitignore").read_text().split()[0], "ledger.db*")
        os.remove(self.studio / "ledger.db")
        self.assertIn("1/3 scope rows done", self.run_ledger("status"))
        self.assertIn("review | waits for 2", self.run_ledger("list"))
        (self.studio / "ledger.db").write_bytes(b"")  # an empty database does not hide the copy
        self.assertIn("1/3 scope rows done", self.run_ledger("status"))

    def test_batch_groups_ready_tasks_without_claiming_them(self):
        for key in ("a", "b"):
            self.run_ledger("row", "add", key, "Row")
        self.run_ledger("add", "fix", "--row", "a")
        self.run_ledger("add", "waiting", "--row", "a", "--after", "1")
        self.run_ledger("add", "other", "--row", "b")
        self.run_ledger("add", "related", "--row", "a")
        self.run_ledger("finding", "polish", "--from", "none", "--row", "a", "--sev", "S3")
        self.run_ledger("nice", "5", "--cleanup")
        def batch(*args):
            output = self.run_ledger("next", "--batch", *args)
            return [line.split(" | ")[0] for line in output.splitlines()]
        self.assertEqual(batch(), ["1", "4"])
        self.assertEqual(batch("--row", "b"), ["3"])
        self.assertEqual(batch("1"), ["1"])
        self.assertEqual(batch("--row", "missing"), [])

    def test_next_spreads_over_scope_rows(self):
        for key in ("1", "2", "3"):
            self.run_ledger("row", "add", key, "Row " + key)
        self.run_ledger("add", "a", "--row", "1", "--pri", "1")  # 1
        self.run_ledger("add", "b", "--row", "1", "--pri", "1")  # 2: second of row 1
        self.run_ledger("add", "c", "--row", "2")                # 3
        self.run_ledger("add", "d", "--row", "3")                # 4: its row has a running worker
        self.run_ledger("add", "e", "--row", "3")                # 5
        self.run_ledger("start", "5", "--owner", "qa", "--evidence", "ev/e")
        lines = self.run_ledger("next").splitlines()
        self.assertEqual([line.split(" | ")[0] for line in lines], ["1", "3", "2", "4"])  # one per free row first
        self.assertIn("row busy", lines[3])
        self.assertEqual(self.run_ledger("next", "2").split()[0], "1")  # the cut comes after the spread
        self.assertIn("3 | 2 |", self.run_ledger("next", "2"))

    def test_next_puts_a_blocker_first_even_when_it_is_nice_to_have(self):
        self.run_ledger("row", "add", "1", "Row")
        self.run_ledger("row", "add", "2", "Row")
        self.run_ledger("add", "urgent", "--row", "1", "--pri", "0")                 # 1
        self.run_ledger("finding", "tidy the bot", "--from", "none", "--row", "2", "--sev", "S3")  # 2
        self.run_ledger("nice", "2", "--cleanup")
        self.run_ledger("finding", "polish", "--from", "none", "--row", "2", "--sev", "S3")  # 3
        self.run_ledger("nice", "3", "--cleanup")
        self.run_ledger("add", "read with the bot", "--row", "1", "--after", "2")  # 4 waits for the nice-to-have 2
        ids = [line.split(" | ")[0] for line in self.run_ledger("next").splitlines()]
        self.assertEqual(ids, ["2", "1", "3"])  # the blocker, then real work, then nice-to-have that frees nothing

    def test_reword_rewrites_an_open_task_and_keeps_the_old_text_in_the_events(self):
        self.run_ledger("row", "add", "1", "Row")
        self.run_ledger("add", "rebuild the guard: kettle hat", "--row", "1")
        self.assertIn("--why", self.run_ledger("reword", "1", "--title", "x", "--why", "no", ok=False))
        self.assertIn("needs a new", self.run_ledger("reword", "1", "--why", "the text was stale", ok=False))
        self.run_ledger("reword", "1", "--title", "trim the guard: lamellar, axe", "--evidence", "ev/brief.md",
                        "--why", "the helm is already right")
        line = self.run_ledger("list", "--row", "1")
        self.assertIn("trim the guard: lamellar, axe", line)
        self.assertIn("ev/brief.md", line)
        self.assertNotIn("kettle hat", line)
        events = (self.studio / "ledger.db.events").read_text(encoding="utf-8")
        self.assertIn('"kind": "reword"', events)
        self.assertIn("kettle hat", events)
        self.run_ledger("done", "1")
        self.assertIn("is closed", self.run_ledger("reword", "1", "--title", "again", "--why", "after the fact", ok=False))

    def test_next_follows_dependencies_then_priority(self):
        self.run_ledger("row", "add", "1", "Row")
        self.run_ledger("add", "wire it in", "--row", "1")                          # 1, P2
        self.run_ledger("add", "review it", "--row", "1", "--pri", "0", "--after", "1")  # 2 waits for 1
        self.run_ledger("add", "urgent other", "--row", "1", "--pri", "1")         # 3
        self.run_ledger("finding", "crash on load", "--from", "none", "--row", "1", "--sev", "S0", "--pri", "3")  # 4
        ids = [line.split(" | ")[0] for line in self.run_ledger("next").splitlines()]
        self.assertEqual(ids, ["4", "1", "3"])  # S0 first, then the task others wait for, then priority; 2 is hidden
        self.assertIn("(1 waiting on another task)", self.run_ledger("status"))
        self.assertIn("waits for 1", self.run_ledger("list", "--row", "1"))
        self.assertIn("already waits", self.run_ledger("dep", "1", "--after", "2", ok=False))
        self.assertIn("no task 99", self.run_ledger("dep", "1", "--after", "99", ok=False))
        self.run_ledger("done", "1")
        self.assertEqual(self.run_ledger("next").splitlines()[1].split(" | ")[0], "2")  # P0, now free
        self.run_ledger("pri", "3", "0")
        self.run_ledger("dep", "3", "--after", "2")
        self.assertIn("waits for nothing open", self.run_ledger("dep", "3", "--drop", "2"))

    def test_audit_finds_work_the_ledger_does_not_know(self):
        self.run_ledger("row", "add", "1", "Row")
        self.run_ledger("add", "build", "--row", "1")
        self.run_ledger("add", "wire", "--row", "1")
        done = Path(self.project, "ev", "s", "build")
        stray = Path(self.project, "ev", "s", "side_job")
        for folder in (done, stray):
            folder.mkdir(parents=True)
            (folder / "handoff.txt").write_text("X - HANDOFF\nStatus: COMPLETE\n", encoding="utf-8")
        self.run_ledger("start", "1", "--evidence", "ev/s/build")
        self.run_ledger("start", "2")
        out = self.run_ledger("audit", "ev")
        self.assertIn("task 1 is still running but its handoff exists (COMPLETE)", out)
        self.assertIn("task 2 is running with no evidence folder", out)
        self.assertIn("handoff with no ledger task", out)
        self.assertIn("side_job", out)
        self.assertIn("3 problem(s)", out)
        self.run_ledger("done", "1")
        self.run_ledger("requeue", "2")
        shutil.rmtree(stray)
        self.assertIn("0 problem(s)", self.run_ledger("audit", "ev"))

    def test_next_reports_broken_dependencies_and_rewire_fixes_them(self):
        self.run_ledger("row", "add", "1", "Row")
        for title in ("old build", "wire", "review", "new build", "ask"):
            self.run_ledger("add", title, "--row", "1")
        self.run_ledger("dep", "2", "--after", "1,5")
        self.run_ledger("dep", "3", "--after", "1,2")
        self.assertNotIn("broken dependency", self.run_ledger("next"))
        self.run_ledger("defer", "1", "--user", "cut, 2026-11-29")
        self.run_ledger("block", "5", "--for", "access", "--note", "needs the store login")
        con = sqlite3.connect(Path(self.project, ".claude", "game-studio", "ledger.db"))
        con.execute("INSERT INTO deps VALUES (4, 99)")  # a hand edit: task 99 does not exist
        con.commit()
        con.close()
        out = self.run_ledger("next")
        self.assertIn("task 2 waits for task 1, which was deferred", out)
        self.assertIn("task 3 waits for task 1, which was deferred", out)
        self.assertIn("task 2 waits for task 5, which is blocked on the user", out)
        self.assertIn("task 4 waits for task 99, which does not exist", out)
        self.assertIn("4 problem(s)", self.run_ledger("audit"))
        # Task 4 may not replace task 1 while it waits for task 3, one of the waiters: nothing moves.
        self.run_ledger("dep", "4", "--after", "3")
        self.assertIn("nothing changed", self.run_ledger("rewire", "1", "4", ok=False))
        self.assertIn("task 2 waits for task 1", self.run_ledger("next"))
        self.run_ledger("dep", "4", "--drop", "3,99")
        self.assertIn("2 task(s) now wait for 4 instead of 1: 2, 3", self.run_ledger("rewire", "1", "4"))
        self.run_ledger("requeue", "5")
        out = self.run_ledger("next")
        self.assertNotIn("broken dependency", out)
        self.assertIn("new build", out)
        self.assertIn("2 | 1 | queued | P2 | task  | wire | waits for 4,5", self.run_ledger("list"))

    def test_follow_ups_cannot_replace_finishing(self):
        self.run_ledger("row", "add", "1", "Row")
        self.run_ledger("add", "build the gate", "--row", "1")                                  # 1
        self.assertIn("--from", self.run_ledger("finding", "gap", "--row", "1", ok=False))      # must name its task
        # A follow-up task that is the rest of the same work keeps its parent open.
        self.run_ledger("add", "paste the result into the doc", "--row", "1", "--from", "1")    # 2
        self.assertIn("task 1 is not done", self.run_ledger("done", "1", ok=False))
        self.run_ledger("done", "2")
        # A review made to wait for the build does not: it is planned work, not a remainder.
        self.run_ledger("add", "review the gate", "--row", "1", "--from", "1", "--after", "1")  # 3
        self.run_ledger("done", "1")
        # A finding takes its parent's row and holds it open until fixed; an S3 one does not.
        self.assertIn("finding 4 recorded on row 1", self.run_ledger("finding", "hinge clips", "--from", "3", "--check", "the 960 capture shows it fixed"))
        self.assertIn("follow-up of 3", self.run_ledger("list"))
        self.assertIn("item(s) 4 came out of it", self.run_ledger("done", "3", ok=False))
        self.run_ledger("done", "4")
        self.run_ledger("done", "3")
        # Third generation: not a new item. It lands on the first task, which opens again.
        out = self.run_ledger("finding", "hinge still clips", "--from", "4", "--sev", "S3", "--evidence", "ev/x")
        self.assertIn("NOT a new item", out)
        self.assertIn("chain 1 > 3 > 4", out)
        listed = self.run_ledger("list")
        self.assertIn("1 | 1 | queued | P2 | task  | build the gate", listed)
        self.assertIn("[finding S3 from task 4,", listed)
        self.assertIn("hinge still clips ev/x", listed)
        self.assertNotIn("\n5 | ", listed)
        self.assertIn("open | fixed and shown fixed: hinge still clips", self.run_ledger("check", "list", "1"))
        self.assertRegex(self.run_ledger("status"), r"today: 4 opened, 3 closed")
        # A review of that deep item is still its own task: it adds no work to the chain.
        self.assertIn("task 5 queued", self.run_ledger("add", "review the hinge fix", "--row", "1", "--from", "4", "--after", "4"))

    def test_follow_ups_past_the_cap_are_nice_to_have_and_a_stuck_pile_is_reported(self):
        self.run_ledger("row", "add", "1", "Row")
        self.run_ledger("add", "build the gate", "--row", "1")                                   # 1
        for i in range(10):                                                                      # 2..11
            self.assertIn("row is open", self.run_ledger("finding", f"gate defect {i}", "--from", "1", "--check", "the 960 capture shows it fixed"))
        self.assertIn("finding 12 recorded as NICE TO HAVE", self.run_ledger("finding", "hinge a shade dark", "--from", "1"))
        self.assertIn("row is open", self.run_ledger("finding", "gate crashes", "--from", "1", "--sev", "S1"))  # 13
        out = self.run_ledger("next", "20")
        self.assertIn("not converging: task 1 has 11 follow-ups and 11 are still open", out)
        self.assertIn("finding S2 nice-to-have | hinge a shade dark", out.splitlines()[12])      # listed last
        self.assertIn("nice to have: 1", self.run_ledger("status"))
        # The coordinator may demote an old S2/S3 of an over-cap pile, never an S0/S1 or one under the cap.
        self.assertIn("nothing changed", self.run_ledger("nice", "13", ok=False))
        self.assertIn("finding 5 is nice to have", self.run_ledger("nice", "5"))
        self.assertIn("nice to have", self.run_ledger("block", "5", "--for", "access", "--note", "rm denied", ok=False))
        self.assertIn("nothing changed", self.run_ledger("nice", "6", ok=False))
        # Deep in the chain the cap still decides for S2, and an S1 still goes back onto the first task.
        self.assertIn("finding 14 recorded as NICE TO HAVE", self.run_ledger("finding", "crash fix left a seam", "--from", "13"))
        self.assertIn("NOT a new item", self.run_ledger("finding", "seam hides a hole", "--from", "14", "--sev", "S1"))
        # Once the user drops the whole chain, the check folded into its first task is not an open follow-up.
        for i in (*range(2, 12), 13):
            self.run_ledger("defer", str(i), "--user", "drop the gate")
        self.assertEqual(self.pile_open(1), 1)
        self.run_ledger("defer", "1", "--user", "drop the gate")
        self.assertEqual(self.pile_open(1), 0)

    def test_a_task_whose_checks_keep_being_replaced_is_not_converging(self):
        self.run_ledger("row", "add", "1", "Row")
        self.run_ledger("add", "whip reads as a whip", "--row", "1", "--check", "the 960 capture reads as a whip")
        for n in range(1, 6):
            self.assertNotIn("checks were replaced", self.run_ledger("next"))
            self.run_ledger("check", "replace", "1", str(n), f"the capture reads as a whip, version {n}", "--why", f"ruling {n % 2}")
        self.assertIn("not converging: task 1 is open and its checks were replaced 5 times", self.run_ledger("next"))
        # A third different ruling does not move the bar again: the last one stands.
        self.assertIn("the last ruling stands", self.run_ledger("check", "replace", "1", "6", "the capture reads as a rope", "--why", "ruling 9", ok=False))
        self.run_ledger("check", "pass", "1", "6", "--evidence", "ev/whip.png")
        self.run_ledger("done", "1")
        self.assertNotIn("checks were replaced", self.run_ledger("next"))

    def test_review_findings_outside_the_checks_are_nice_to_have(self):
        self.run_ledger("row", "add", "1", "Row")
        self.run_ledger("add", "build the hall", "--row", "1")                                   # 1
        self.run_ledger("add", "review the hall", "--row", "1", "--from", "1", "--after", "1")   # 2
        self.run_ledger("add", "polish the hall", "--row", "1")                                  # 3
        self.run_ledger("start", "3", "--owner", "visual-review")   # the reviewer role on a fix: real findings
        self.assertIn("row is open", self.run_ledger("finding", "polish left a seam", "--from", "3", "--check", "the 960 capture shows it fixed"))      # 4
        self.run_ledger("done", "4")
        self.run_ledger("done", "3")
        self.run_ledger("done", "1")
        self.run_ledger("start", "2", "--owner", "visual-review")
        self.assertIn("NICE TO HAVE", self.run_ledger("finding", "lamp is a shade dark", "--from", "2"))   # 5
        self.assertIn("row is open", self.run_ledger("finding", "door cannot open", "--from", "2", "--sev", "S1"))  # 6
        self.run_ledger("done", "6")
        self.run_ledger("done", "2")                              # the nice one holds neither the review ...
        self.assertIn("1 | DONE | 0 open tasks", self.run_ledger("row", "list"))                 # ... nor the row
        # The review's real verdict is a failed check on the built task, which opens it again: no new item.
        self.assertIn("task 1 is open again", self.run_ledger("check", "fail", "1", "1", "--note", "lamp unlit"))
        self.assertIn("1 | 1 | queued", self.run_ledger("list"))
        # A second, different task reporting the same thing makes it real work.
        self.assertIn("nothing changed", self.run_ledger("confirm", "5", "--by", "2", ok=False))
        self.assertIn("real work again", self.run_ledger("confirm", "5", "--by", "1"))
        self.assertIn("5 | 1 | queued | P2 | finding S2 |", self.run_ledger("list"))

    def test_s3_finding_does_not_hold_its_task(self):
        self.run_ledger("row", "add", "1", "Row")
        self.run_ledger("add", "build the gate", "--row", "1")
        self.run_ledger("finding", "hinge is a shade dark", "--from", "1", "--sev", "S3")
        self.run_ledger("done", "1")

    def test_done_needs_every_acceptance_check_passed(self):
        self.run_ledger("row", "add", "1", "Row")
        self.assertIn("too vague", self.run_ledger("add", "gate", "--row", "1", "--check", "works", ok=False))
        self.run_ledger("add", "gate", "--row", "1", "--check", "run_tests.sh gate passes",
                        "--check", "the 1280x720 capture shows the gate closed")
        self.run_ledger("add", "bare", "--row", "1")
        self.assertIn("no acceptance check", self.run_ledger("done", "2", ok=False))
        self.assertIn("check(s) 1, 2 have not passed", self.run_ledger("done", "1", ok=False))
        self.assertIn("--evidence", self.run_ledger("check", "pass", "1", "1", ok=False))
        self.run_ledger("check", "pass", "1", "1", "--evidence", "ev/gate/tests.log")
        self.assertIn("not passed: 2", self.run_ledger("check", "pass", "1", "1", "--evidence", "ev/gate/tests.log"))
        self.run_ledger("check", "pass", "1", "2", "--evidence", "ev/gate/shot.png")
        self.run_ledger("check", "fail", "1", "2", "--note", "gate is open in the capture")
        self.assertIn("check(s) 2 have not passed", self.run_ledger("done", "1", ok=False))
        # A wrong check is replaced with a reason; the old text stays on record.
        self.assertIn("--why", self.run_ledger("check", "replace", "1", "2", "the capture shows the gate half open", ok=False))
        self.run_ledger("check", "replace", "1", "2", "the capture shows the gate half open", "--why", "ruling FZ1")
        listed = self.run_ledger("check", "list", "1")
        self.assertIn("2 | replaced | the 1280x720 capture shows the gate closed |  | ruling FZ1", listed)
        self.assertIn("3 | open | the capture shows the gate half open", listed)
        self.run_ledger("check", "pass", "1", "3", "--evidence", "ev/gate/shot2.png")
        self.assertIn("task 1 done", subprocess.run([sys.executable, LEDGER, "done", "1"], cwd=self.project,
                                                    capture_output=True, text=True).stdout)
        self.assertIn("closed", self.run_ledger("check", "add", "1", "one more thing must be shown", ok=False))

    def test_parallel_writers_lose_nothing(self):
        self.run_ledger("row", "add", "1", "Row")
        procs = [subprocess.Popen([sys.executable, LEDGER, "finding", f"gap {i}", "--from", "none", "--row", "1", "--check", "the 960 capture shows it fixed"], cwd=self.project,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) for i in range(12)]
        for p in procs:
            self.assertEqual(p.wait(), 0, p.stderr.read())
            p.stderr.close()
        self.assertIn("open findings: 12", self.run_ledger("status"))

    @unittest.skipUnless(GIT, "git not available")
    def test_snapshot_commits_locally_and_leaves_out_large_untracked_files(self):
        self.assertIn("not a git repository", self.run_ledger("snapshot"))
        for cmd in (["init", "-q"], ["config", "user.email", "t@example.invalid"], ["config", "user.name", "t"]):
            subprocess.run([GIT, *cmd], cwd=self.project, check=True)
        self.run_ledger("row", "add", "1", "Row")
        Path(self.project, "plan.md").write_text("scope\n", encoding="utf-8")
        for odd in ("]", "-4+closed@-5", "a b[1].txt"):  # names git would read as globs or options
            Path(self.project, odd).write_text("x", encoding="utf-8")
        with open(Path(self.project, "big.bin"), "wb") as f:
            f.truncate(21 * 1024 * 1024)
        out = self.run_ledger("snapshot")
        self.assertIn("committed", out)
        self.assertIn("left out (over 20 MB, untracked): big.bin", out)
        tracked = subprocess.run([GIT, "ls-files"], cwd=self.project, capture_output=True, text=True).stdout.split()
        self.assertIn("plan.md", tracked)
        listing = subprocess.run([GIT, "ls-files", "-z"], cwd=self.project, capture_output=True, text=True).stdout.split("\0")
        for odd in ("]", "-4+closed@-5", "a b[1].txt"):
            self.assertIn(odd, listing)
        self.assertIn(".claude/game-studio/ledger.sql", tracked)
        self.assertNotIn("big.bin", tracked)
        self.assertNotIn(".claude/game-studio/ledger.db", tracked)
        self.assertIn("nothing to commit", self.run_ledger("snapshot"))

    @unittest.skipUnless(GIT, "git not available")
    def test_snapshot_guards_the_dump_index_and_tree_before_git_add(self):
        root = Path(self.project)
        studio = root / ".claude/game-studio"

        def git(*args):
            return subprocess.check_output([GIT, *args], cwd=root)

        def state():
            return (git("rev-parse", "HEAD"), (root / ".git/index").read_bytes(),
                    (studio / "ledger.sql").read_bytes(), (studio / ".gitignore").exists(),
                    *(p.read_bytes() for p in (tracked, new, staged)))

        git("init", "-q")
        git("config", "user.email", "t@example.invalid")
        git("config", "user.name", "t")
        tracked, new, staged = (root / name for name in ("worker.txt", "new.txt", "reviewed.txt"))
        tracked.write_text("original\n", encoding="utf-8")
        self.run_ledger("row", "add", "101", "Hub")
        self.run_ledger("add", "own work", "--row", "101")
        self.run_ledger("add", "other work", "--row", "101")
        self.assertIn("committed", self.as_agent("claude", "snapshot"))
        staged.write_text("already staged\n", encoding="utf-8")
        git("add", staged.name)
        staged.write_text("unstaged revision\n", encoding="utf-8")
        tracked.write_text("worker change\n", encoding="utf-8")
        new.write_text("worker draft\n", encoding="utf-8")
        self.assertIn("running", self.as_agent("claude", "start", "1"))
        self.assertIn("running", self.as_agent("codex", "start", "2", "--owner", "claude"))
        (studio / ".gitignore").unlink()  # connect() normally recreates this file
        before = state()
        for caller, task in (("claude", "2 belongs to codex"), ("codex", "1 belongs to claude"),
                             ("unknown", "1 belongs to claude"), ("none", "1 belongs to claude")):
            with self.subTest(caller=caller):
                out = self.as_agent(caller, "snapshot", ok=False)
                self.assertIn("snapshot refused", out)
                self.assertIn(task, out)
                self.assertIn("path-scoped commit", out)
                self.assertEqual(before, state())

        self.assertIn("queued", self.as_agent("codex", "requeue", "2"))
        self.assertIn("committed", self.as_agent("claude", "snapshot", ok=True))
        self.assertEqual(before[0], git("rev-parse", "HEAD^"))
        self.assertEqual(b"worker change", git("show", "HEAD:worker.txt").strip())
        self.assertEqual(b"worker draft", git("show", "HEAD:new.txt").strip())
        self.assertNotEqual(before[2], (studio / "ledger.sql").read_bytes())

    @unittest.skipUnless(GIT, "git not available")
    def test_snapshot_refuses_unassigned_running_work_and_active_adapter_sources(self):
        root = Path(self.project)
        subprocess.run([GIT, "init", "-q"], cwd=root, check=True)
        self.run_ledger("row", "add", "101", "Hub")
        self.run_ledger("add", "work", "--row", "101")
        self.run_ledger("start", "1")
        self.assertIn("unknown coordinator", self.as_agent("claude", "snapshot", ok=False))
        self.run_ledger("requeue", "1")
        adapter = Path(LEDGER).with_name("codex_adapter.py")
        subprocess.run([sys.executable, adapter, "lease", "claim", "--project", root,
                        "--resource", root / "draft.txt", "--owner", "artist"], check=True, capture_output=True)
        out = self.as_agent("codex", "snapshot", ok=False)
        self.assertIn("active adapter lease", out)
        self.assertIn("draft.txt held by artist", out)
        owner = next(root.glob(".codex/game-studio/locks/*/owner.json"))
        owner.unlink()
        self.assertIn("cannot verify adapter lease", self.as_agent("codex", "snapshot", ok=False))
        self.assertFalse((root / ".git/index").exists())
        self.assertFalse((root / ".claude/game-studio/ledger.sql").exists())

    @unittest.skipUnless(GIT, "git not available")
    def test_snapshot_treats_an_opaque_lease_as_a_possible_source_group(self):
        root = Path(self.project)
        subprocess.run([GIT, "init", "-q"], cwd=root, check=True)
        adapter = Path(LEDGER).with_name("codex_adapter.py")
        subprocess.run([sys.executable, adapter, "lease", "claim", "--project", root,
                        "--resource", "npc_blends", "--owner", "worker"], check=True, capture_output=True)
        out = self.as_agent("claude", "snapshot", ok=False)
        self.assertIn("active adapter lease on npc_blends held by worker", out)
        self.assertFalse((root / ".git/index").exists())
        self.assertFalse((root / ".claude/game-studio/ledger.sql").exists())

    def test_a_finding_names_its_check_and_a_duplicate_closes_into_the_item_that_stays(self):
        self.run_ledger("row", "add", "1", "Row")
        self.run_ledger("add", "build the gate", "--row", "1")                                              # 1
        self.assertIn("names no check", self.run_ledger("finding", "hinge clips the post", "--from", "1"))  # 2, nice
        self.assertIn("row is open", self.run_ledger("finding", "gate crashes", "--from", "1", "--sev", "S1"))  # 3
        out = self.run_ledger("finding", "gate hinge clips", "--from", "1", "--check", "the 960 capture shows no clip")  # 4
        self.assertIn("open on this row: 3 gate crashes", out)
        self.assertIn("dup 4 --of ID", out)
        self.assertIn("check(s) 1 have not passed", self.run_ledger("done", "4", ok=False))
        self.run_ledger("add", "paint the gate", "--row", "1", "--after", "4")                              # 5
        self.assertIn("nothing changed", self.run_ledger("dup", "4", "--of", "4", ok=False))
        self.assertIn("task(s) 5 now wait for 3", self.run_ledger("dup", "4", "--of", "3"))
        self.assertIn("duplicate of 3", self.run_ledger("list", "--all"))
        self.assertRegex(self.run_ledger("status"), r"holding work: 4 opened, 1 closed")

    def test_a_parent_closes_with_its_last_follow_up_and_reviews_have_a_budget(self):
        self.run_ledger("row", "add", "1", "Row")
        self.run_ledger("add", "build the gate", "--row", "1", "--check", "the 960 capture shows the gate")   # 1
        self.run_ledger("check", "pass", "1", "1", "--evidence", "ev/gate.png")
        self.run_ledger("add", "fix the hinge", "--row", "1", "--from", "1")                                  # 2
        self.assertIn("task 1 done too", self.run_ledger("done", "2"))
        for i in range(3):                                                                                   # 3, 4, 5
            self.run_ledger("add", f"review {i}", "--row", "1", "--from", "1", "--after", "1")
            self.run_ledger("start", str(3 + i), "--owner", "visual-review")
        out = self.run_ledger("finding", "lamp is dim", "--from", "1", "--check", "the 960 capture shows the lamp lit")
        self.assertIn("already reviewed 3 times", out)


    def test_next_puts_first_the_task_that_frees_most_waiting_work(self):
        self.run_ledger("row", "add", "1", "Row")
        self.run_ledger("add", "paint the gate", "--row", "1")                       # 1
        self.run_ledger("add", "build the gate", "--row", "1")                       # 2
        self.run_ledger("add", "hang the gate", "--row", "1", "--after", "2")        # 3
        self.run_ledger("add", "lock the gate", "--row", "1", "--after", "3")        # 4
        lines = self.run_ledger("next").splitlines()
        self.assertIn("2 | 1 | P2 frees 2 |", lines[0])
        self.assertTrue(lines[1].startswith("1 | 1 | P2 |"))

    def test_coordinator_assignment_allows_takeover_and_release(self):
        self.run_ledger("row", "add", "1", "Row")
        for title in ("open", "reserved"):
            self.run_ledger("add", title, "--row", "1")
        self.as_agent("codex", "assign", "2", "--to", "codex", ok=True)
        self.as_agent("unknown", "assign", "1", "--to", "claude", ok=False)
        self.assertIn("open", self.as_agent("codex", "next"))
        self.assertNotIn("reserved", self.as_agent("claude", "next"))
        self.as_agent("claude", "start", "1", "--execution", "delegated", "--owner", "qa", ok=True)
        events = [json.loads(line) for line in (self.studio / "ledger.db.events").read_text().splitlines()]
        self.assertEqual([e["id"] for e in events if e["kind"] == "assign"], [2])
        self.assertEqual(events[-1]["execution"], "delegated")
        self.assertIn("assigned to claude", self.as_agent("claude", "assign", "2", "--to", "claude", ok=True))
        self.assertIn("reserved", self.as_agent("claude", "next"))
        self.assertIn("open to any agent", self.as_agent("codex", "assign", "2", "--off", ok=True))
        self.assertIn("reserved", self.as_agent("codex", "next"))

    def as_agent(self, who, *args, ok=None):
        """One ledger command run from inside the harness `who`."""
        r = subprocess.run([sys.executable, LEDGER, *args], cwd=self.project, capture_output=True, text=True,
                           env={**os.environ, "GAME_STUDIO_TEST_HARNESS": who})
        if ok is not None:
            self.assertEqual(ok, r.returncode == 0, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def test_a_task_given_to_one_agent_is_hidden_from_and_closed_to_the_others(self):
        self.run_ledger("row", "add", "1", "Row")
        self.run_ledger("add", "fit the boss", "--row", "1")      # 1
        self.run_ledger("add", "place the model", "--row", "1")   # 2
        self.assertIn("assigned to codex", self.run_ledger("assign", "1", "--to", "Codex"))
        self.assertIn("1 | 1 | P2 @codex |", self.run_ledger("next"))  # a person sees everything, owner shown
        self.assertNotIn("fit the boss", self.as_agent("claude", "next"))
        self.assertIn("fit the boss", self.as_agent("codex", "next"))
        self.assertIn("belongs to agent codex, and you are claude", self.as_agent("claude", "start", "1"))
        self.assertIn("who is taking this task", self.as_agent("unknown", "start", "2"))  # no harness, none stated
        self.assertIn("task 1 running", self.as_agent("codex", "start", "1"))
        self.assertIn("already running", self.as_agent("codex", "start", "1"))
        # Starting an unassigned task claims it for the harness that started it.
        self.as_agent("claude", "start", "2")
        self.assertIn("2 | 1 | running | P2 @claude |", self.run_ledger("list"))
        self.assertIn("belongs to agent claude", self.as_agent("codex", "done", "2"))
        self.assertIn("no agent 'codx'", self.run_ledger("assign", "2", "--to", "codx", ok=False))  # a typo hides a task
        # The text copy keeps the agent; another coordinator can requeue or reassign a stuck task.
        self.run_ledger("dump")
        (self.studio / "ledger.db").unlink()
        self.assertIn("2 | 1 | running | P2 @claude |", self.run_ledger("list"))
        self.assertIn("queued", self.as_agent("codex", "requeue", "2", "--note", "its coordinator is gone", ok=True))
        self.assertIn("place the model", self.as_agent("codex", "next"))
        self.assertIn("assigned to codex", self.as_agent("codex", "assign", "2", "--to", "codex", ok=True))
        self.assertIn("open to any agent", self.as_agent("claude", "assign", "2", "--off", ok=True))
        self.assertIn("place the model", self.as_agent("codex", "next"))

    def test_the_harness_names_the_agent_and_its_own_word_does_not(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("ledger_under_test", LEDGER)
        led = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(led)
        self.assertIsInstance(led.ancestors(), list)  # the real process table reads without error
        keep = {k: os.environ.pop(k, None) for k in ("GAME_STUDIO_TEST_HARNESS", "GAME_STUDIO_HARNESS")}
        try:
            os.environ["GAME_STUDIO_HARNESS"] = "claude"
            led.ancestors = lambda: ["bash.exe", "codex.exe", "claude.exe"]  # nearest first
            self.assertEqual(led.me(), "codex")  # the harness above wins over the stated name
            led._me.clear()
            led.ancestors = lambda: ["bash", "zsh"]
            self.assertEqual(led.me(), "claude")  # no known harness above: the configured name counts
            del os.environ["GAME_STUDIO_HARNESS"]
            led._me.clear()
            self.assertEqual(led.me(), "")
            with self.assertRaises(SystemExit):
                led.need_known()
        finally:
            for k, v in keep.items():
                os.environ.pop(k, None)
                if v is not None:
                    os.environ[k] = v

if __name__ == "__main__":
    unittest.main()
