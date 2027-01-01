import os
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["GAME_STUDIO_TEST_HARNESS"] = "none"  # a person at a terminal, whatever runs the tests

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
BASH = shutil.which("bash")

os.environ["GAME_STUDIO_ESTIMATES"] = "off"  # no estimate lines and no background fits in these tests


class GateTests(unittest.TestCase):
    def setUp(self):
        self.project = tempfile.mkdtemp()
        Path(self.project, ".claude", "game-studio").mkdir(parents=True)
        Path(self.project, "docs").mkdir()
        self.addCleanup(shutil.rmtree, self.project, ignore_errors=True)

    def ledger(self, *args, ok=True):
        r = subprocess.run([sys.executable, str(SCRIPTS / "ledger.py"), *args], cwd=self.project,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode == 0, ok, r.stderr)
        return r.stdout + r.stderr

    def gate(self, tool, tool_input, event="PreToolUse", **extra):
        data = {"hook_event_name": event, "tool_name": tool, "tool_input": tool_input, "cwd": self.project, **extra}
        env = {**os.environ, "CLAUDE_PROJECT_DIR": self.project}
        env.pop("CLAUDE_PLUGIN_OPTION_ENFORCE_LEDGER", None)
        env.update(extra.pop("env", {}))
        out = subprocess.run([sys.executable, str(SCRIPTS / "gate.py")], input=json.dumps(data),
                             capture_output=True, text=True, env=env).stdout
        return json.loads(out)["hookSpecificOutput"] if out else {}

    def launch(self, role, prompt, **kw):
        if "SKILLS:" not in prompt:
            prompt = "SKILLS: none (test)\n" + prompt
        return self.gate("Agent", {"subagent_type": "game-studio:" + role, "prompt": prompt}, **kw)

    def test_launch_needs_a_skills_line_naming_real_skills(self):
        raw = lambda role, prompt, **kw: self.gate("Agent", {"subagent_type": "game-studio:" + role, "prompt": prompt}, **kw)
        self.assertIn("no SKILLS line", raw("feature-dev", "GOAL x")["permissionDecisionReason"])
        self.assertIn("skill-catalogue.md", raw("designer", "GOAL x\nSKILLS:\nLEDGER: x")["permissionDecisionReason"])
        self.assertIn("game-studio:godot-uii", raw("ui-dev", "SKILLS: game-studio:godot-ui, game-studio:godot-uii")["permissionDecisionReason"])
        for line in ("SKILLS: game-studio:godot-ui, game-studio:hud-system", "SKILLS: none (pure data edit)", "  SKILLS: other-plugin:thing"):
            self.assertNotIn("SKILLS", json.dumps(raw("feature-dev", "GOAL x\n" + line)))
        self.assertNotIn("SKILLS", json.dumps(raw("surveyor", "LEDGER: none (queue audit)")))  # no Skill tool
        low = "\n".join("line %d" % i for i in range(9)) + "\nSKILLS: game-studio:godot-ui"
        self.assertIn("first lines", raw("feature-dev", low)["permissionDecisionReason"])
        self.assertEqual(raw("feature-dev", "GOAL x", agent_id="a1"), {})              # not the main session
        warn = raw("feature-dev", "GOAL x", env={"CLAUDE_PLUGIN_OPTION_ENFORCE_LEDGER": "warn"})
        self.assertIn("no SKILLS line", warn["additionalContext"])

    def test_launch_needs_an_open_ledger_task(self):
        brief = "GOAL x\nLEDGER: python ledger.py; your task %s on scope row 1\nEvidence folder: ev/a/b/ (logs)"
        self.assertNotIn("permissionDecision", self.launch("feature-dev", "no ledger line"))  # empty ledger: warn
        self.ledger("row", "add", "1", "Row")
        self.ledger("add", "build", "--row", "1")
        self.ledger("add", "review", "--row", "1", "--from", "1", "--after", "1", "--check", "the review handoff says PASS")
        self.assertIn("no acceptance check", self.launch("feature-dev", brief % 1)["permissionDecisionReason"])
        self.ledger("check", "add", "1", "run_tests.sh build passes")
        self.assertEqual(self.launch("feature-dev", "no ledger line")["permissionDecision"], "deny")
        self.assertIn("does not exist", self.launch("feature-dev", brief % 9)["permissionDecisionReason"])
        self.assertIn("waits for task(s) 1", self.launch("visual-review", brief % 2)["permissionDecisionReason"])
        self.assertEqual(self.launch("feature-dev", brief % 1), {})
        self.assertEqual(self.launch("feature-dev", "x", agent_id="a1"), {})          # not the main session
        self.assertEqual(self.gate("Agent", {"subagent_type": "Explore", "prompt": "x"}), {})
        self.assertEqual(self.launch("surveyor", "LEDGER: none (queue audit)"), {})   # studio upkeep
        self.assertEqual(self.launch("feature-dev", "LEDGER: none")["permissionDecision"], "deny")
        warn = self.launch("feature-dev", "x", env={"CLAUDE_PLUGIN_OPTION_ENFORCE_LEDGER": "warn"})
        self.assertIn("launch refused", warn["additionalContext"])
        # After the launch the task is marked running, with its role and evidence folder.
        self.launch("feature-dev", brief % 1, event="PostToolUse")
        self.assertIn("1 | 1 | running | P2 | task  | build |  | feature-dev | ev/a/b/", self.ledger("list"))
        self.ledger("check", "pass", "1", "1", "--evidence", "ev/a/b/tests.log")
        self.ledger("done", "1")
        self.assertIn("is done", self.launch("feature-dev", brief % 1)["permissionDecisionReason"])

    def test_stage_removes_finished_builder_from_launch_choices(self):
        self.ledger("row", "add", "1", "Row")
        self.ledger("add", "build", "--row", "1", "--check", "The gate opens from inside")
        self.ledger("add", "verify", "--row", "1", "--after", "1", "--check", "A player can enter the town")
        brief = "LEDGER: your task 1\nVERIFY: batch 2\nLONG RUNS: none"
        self.assertIn("verification task", self.launch("feature-dev", brief.replace("batch 2", "batch 9"))["permissionDecisionReason"])
        self.assertEqual(self.launch("feature-dev", brief), {})
        self.ledger("start", "1")
        self.ledger("stage", "1", "--for", "2")
        self.assertIn("staged", self.launch("feature-dev", brief)["permissionDecisionReason"])
        self.assertEqual(self.launch("integration", "LEDGER: your task 2"), {})
        self.ledger("start", "2", "--owner", "integration")
        self.assertIn("already running", self.launch("integration", "LEDGER: your task 2")["permissionDecisionReason"])

    def test_repeated_failed_check_requires_diagnosis(self):
        brief = "LEDGER: python ledger.py; your task 1 on scope row 1\nEvidence folder: ev/a/b/"
        self.ledger("row", "add", "1", "Row")
        self.ledger("add", "build", "--row", "1", "--check", "the strike capture shows the arm clear of the chest",
                    "--check", "the noon capture shows no UV seams on the arm")
        for n in ("1", "2"):
            self.ledger("check", "fail", "1", n, "--note", "review shows a seam")
        self.assertEqual(self.launch("art-owner", brief), {})
        self.ledger("check", "fail", "1", "1", "--note", "seam remains in strike")
        self.assertIn("check 1 failed 2 times", self.launch("art-owner", brief)["permissionDecisionReason"])
        self.assertEqual(self.launch("art-owner", brief + "\nROOT CAUSE: to be found by this worker"), {})
        self.ledger("check", "pass", "1", "1", "--evidence", "strike.png")
        self.assertEqual(self.launch("art-owner", brief), {})

    def test_queued_launch_obeys_personal_cap(self):
        studio = Path(self.project, ".claude", "game-studio")
        (studio / "project.md").write_text("Workers (<max_workers>): 3 with `max_workers_per_coordinator` 1")
        self.ledger("row", "add", "1", "Row")
        for name in ("first", "second"):
            self.ledger("add", name, "--row", "1", "--check", "the noon capture shows no UV seams on either arm")
        brief = "LEDGER: python ledger.py; your task 2 on scope row 1\nEvidence folder: ev/a/b/"
        self.ledger("start", "1", "--owner", "art-owner")
        self.assertIn("Worker cap reached", self.launch("art-owner", brief)["permissionDecisionReason"])
        import sqlite3
        with sqlite3.connect(studio / "ledger.db") as db:
            db.execute("UPDATE tasks SET agent='antigravity' WHERE id=1")
        self.assertEqual(self.launch("art-owner", brief), {})

    def test_retry_is_scoped_to_defect_and_requires_evidence(self):
        self.ledger("row", "add", "1", "Row")
        self.ledger("add", "build", "--row", "1", "--check", "the noon capture shows no UV seams on either arm")
        def fail(key):
            self.ledger("check", "fail", "1", "1", "--defect", key, "--note", "seam")
        brief = "LEDGER: python ledger.py; your task 1 on scope row 1\nEvidence folder: ev/a/b/\nDEFECT: 1 left"
        fail("left")
        fail("right")
        self.assertEqual(self.launch("art-owner", brief), {})
        fail("left")
        self.assertEqual(self.launch("art-owner", brief.replace("left", "right")), {})
        fix = brief + "\nROOT CAUSE: bad UV unwrap\nCHANGE: move the island\nEVIDENCE: view.png"
        self.assertIn("EVIDENCE", self.launch("art-owner", fix)["permissionDecisionReason"])
        Path(self.project, "view.png").write_bytes(b"frame")
        self.assertEqual(self.launch("art-owner", fix), {})
        fail("left")
        self.assertIn("designer ruling", self.launch("art-owner", fix)["permissionDecisionReason"])
        Path(self.project, "decision.md").write_text("use a continuous island")
        fix += "\nRULING: decision.md"
        self.assertEqual(self.launch("art-owner", fix), {})
        fail("left")
        self.assertIn("Stop retries", self.launch("art-owner", fix)["permissionDecisionReason"])
        fresh = Path(self.project, "new.png")
        fresh.write_bytes(b"corrected reference")
        os.utime(fresh, (fresh.stat().st_mtime + 1,) * 2)
        self.assertEqual(self.launch("art-owner", fix + "\nNEW EVIDENCE: new.png"), {})
        self.ledger("check", "pass", "1", "1", "--evidence", "view.png")
        self.assertIn("results already", self.launch("art-owner", brief)["permissionDecisionReason"])
        # A later regression needs a repair, but its retry count starts afresh after a pass.
        fail("left")
        self.assertEqual(self.launch("art-owner", brief), {})

    def test_a_pile_of_open_follow_ups_needs_a_root_cause_brief(self):
        brief = "GOAL x\nLEDGER: python ledger.py; your task 1 on scope row 1\nEvidence folder: ev/a/b/"
        self.ledger("row", "add", "1", "Row")
        self.ledger("add", "build", "--row", "1", "--check", "run_tests.sh build passes")
        for i in range(5):  # five follow-ups, none closed
            self.ledger("finding", f"build defect {i}", "--from", "1", "--check", "the 960 capture shows it fixed")
        self.assertIn("not closing it", self.launch("feature-dev", brief)["permissionDecisionReason"])
        self.assertEqual(self.launch("feature-dev", brief + "\nROOT CAUSE: to be found by this worker"), {})

    def test_checks_replaced_again_and_again_need_a_final_ruling_brief(self):
        brief = "GOAL x\nLEDGER: python ledger.py; your task 1 on scope row 1\nEvidence folder: ev/a/b/"
        self.ledger("row", "add", "1", "Row")
        self.ledger("add", "build", "--row", "1", "--check", "the 960 capture reads as a whip")
        for n in range(1, 6):
            self.ledger("check", "replace", "1", str(n), f"the capture reads as a whip, version {n}", "--why", "ruling")
        self.assertIn("the bar keeps moving", self.launch("feature-dev", brief)["permissionDecisionReason"])
        self.assertEqual(self.launch("designer", brief + "\nROOT CAUSE: to be ruled by this worker"), {})

    def test_queue_doc_cannot_grow_past_the_limit(self):
        todo = Path(self.project, "docs", "TODO.md")
        todo.write_text("x" * 12000, encoding="utf-8")
        on = {"CLAUDE_PLUGIN_OPTION_QUEUE_DOC": "docs/TODO.md"}
        edit = lambda old, new, env=on: self.gate("Edit", {"file_path": str(todo), "old_string": old, "new_string": new}, env=env)
        self.assertEqual(edit("x", "x" * 50, {"CLAUDE_PLUGIN_OPTION_QUEUE_DOC": ""}), {})             # no queue doc configured
        self.assertEqual(edit("x", "x" * 50)["permissionDecision"], "deny")
        self.assertEqual(edit("x" * 500, "x"), {})                                   # shrinking is allowed
        self.assertEqual(self.gate("Write", {"file_path": str(todo), "content": "y" * 20000}, env=on)["permissionDecision"], "deny")
        other = str(Path(self.project, "docs", "design.md"))
        self.assertEqual(self.gate("Write", {"file_path": other, "content": "y" * 20000}), {})
        todo.write_text("short", encoding="utf-8")
        self.assertEqual(edit("short", "short, plus a new user direction"), {})

    def test_shell_may_not_rewrite_an_existing_doc(self):
        Path(self.project, "docs", "PLAN.md").write_text("scope\n", encoding="utf-8")
        Path(self.project, "evidence", "s", "t").mkdir(parents=True)
        Path(self.project, "evidence", "s", "t", "notes.md").write_text("n\n", encoding="utf-8")
        bash = lambda cmd, tool="Bash": self.gate(tool, {"command": cmd})
        for cmd in ("sed -i 's/OPEN |/DONE |/' docs/PLAN.md",
                    "cd docs && grep -c x PLAN.md; echo done >> PLAN.md",
                    "python build.py > docs/PLAN.md",
                    "grep x a.txt | tee docs/PLAN.md",
                    "python -c \"open('docs/PLAN.md','w').write(t)\""):
            self.assertEqual(bash(cmd).get("permissionDecision"), "deny", cmd)
        self.assertEqual(bash("Set-Content -Path docs/PLAN.md -Value $t", "PowerShell").get("permissionDecision"), "deny")
        for cmd in ("grep -n 'a > b' docs/PLAN.md | head -3",       # reading
                    "sed -n 1,5p docs/PLAN.md",
                    "sed -i 's/a/b/' src/x.gd && grep -c a docs/PLAN.md",
                    "python tool.py > docs/NEW_REPORT.md",          # a new file
                    "echo note >> evidence/s/t/notes.md",           # the worker's own evidence folder
                    "ls docs"):
            self.assertEqual(bash(cmd), {}, cmd)

    @unittest.skipUnless(BASH, "bash not available")
    def test_wrapper_is_silent_outside_studio_projects(self):
        data = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                           "tool_input": {"command": "echo x > README.md"}})
        elsewhere = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, elsewhere, ignore_errors=True)
        Path(elsewhere, "README.md").write_text("r\n", encoding="utf-8")
        run = lambda root: subprocess.run([BASH, str(SCRIPTS / "gate.sh")], input=data, capture_output=True,
                                          text=True, cwd=root, env={**os.environ, "CLAUDE_PROJECT_DIR": root}).stdout
        self.assertEqual(run(elsewhere), "")
        Path(self.project, "README.md").write_text("r\n", encoding="utf-8")
        self.assertIn("command refused", run(self.project))


    def test_a_review_launches_only_on_a_task_made_to_wait_for_what_it_reviews(self):
        self.ledger("row", "add", "1", "Row")
        self.ledger("add", "build", "--row", "1", "--check", "run_tests.sh build passes")                              # 1
        self.ledger("add", "review the gate", "--row", "1", "--check", "every check of task 1 judged on the 960 capture")  # 2
        prompt = "SKILLS: none (review)\nLEDGER: your task 2 on scope row 1\n"
        self.assertIn("made to wait for the task it reviews", self.launch("visual-review", prompt)["permissionDecisionReason"])
        self.ledger("add", "review the gate again", "--row", "1", "--from", "1", "--after", "1",
                    "--check", "every check of task 1 judged on the 960 capture")                                      # 3
        out = self.launch("visual-review", prompt.replace("task 2", "task 3"))
        self.assertNotIn("made to wait for the task it reviews", str(out))

    def test_nice_to_have_work_waits_for_work_that_holds_a_row(self):
        self.ledger("row", "add", "1", "Row")
        self.ledger("add", "build", "--row", "1", "--check", "run_tests.sh build passes")                              # 1
        self.ledger("finding", "lamp a shade dark", "--from", "1")                                                    # 2, nice
        self.ledger("check", "add", "2", "the 960 capture shows the lamp lit")
        out = self.launch("feature-dev", "SKILLS: none (fix)\nLEDGER: your task 2 on scope row 1\n")
        self.assertIn("is nice to have and 1 task(s)", out["permissionDecisionReason"])


    def test_a_picture_too_large_to_be_seen_unshrunk_is_not_opened(self):
        def png(name, w, h):  # the gate reads only the header
            Path(self.project, name).write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + w.to_bytes(4, "big") + h.to_bytes(4, "big"))
            return self.gate("Read", {"file_path": name})
        self.assertIn("3840x2160", png("big.png", 3840, 2160)["permissionDecisionReason"])
        self.assertIn("overall read only", png("frame.png", 1920, 1080)["additionalContext"])
        self.assertEqual(png("crop.png", 1280, 720), {})
        app = b"\xff\xe1\x00\x12" + b"x" * 16  # a metadata segment before the frame header, as cameras and editors write
        Path(self.project, "big.jpg").write_bytes(b"\xff\xd8" + app + b"\xff\xc2\x00\x11\x08" + (2160).to_bytes(2, "big") + (3840).to_bytes(2, "big") + b"\0" * 12)
        self.assertIn("3840x2160", self.gate("Read", {"file_path": "big.jpg"})["permissionDecisionReason"])
        try:
            from PIL import Image
        except ImportError:
            return
        for name, more in (("a.png", {}), ("a.jpg", {}), ("a.gif", {}), ("lossy.webp", {}), ("lossless.webp", {"lossless": True}),
                           ("alpha.webp", {"exif": b"Exif\0\0MM\0*\0\0\0\x08\0\0"})):  # every way a real encoder writes the size
            Image.new("RGB", (3000, 1700), (9, 9, 9)).save(Path(self.project, name), **more)
            self.assertIn("3000x1700", self.gate("Read", {"file_path": name}).get("permissionDecisionReason", ""), name)
        self.assertEqual(self.gate("Read", {"file_path": "docs/none.md"}), {})

    def test_a_turn_cannot_end_with_free_slots_and_launchable_tasks(self):
        def stop(session="s1", **extra):
            data = {"hook_event_name": "Stop", "session_id": session, "cwd": self.project, **extra}
            out = subprocess.run([sys.executable, str(SCRIPTS / "gate.py")], input=json.dumps(data), capture_output=True,
                                 text=True, env={**os.environ, "CLAUDE_PROJECT_DIR": self.project}).stdout
            return json.loads(out).get("reason", "") if out else ""
        studio = Path(self.project, ".claude", "game-studio")
        (studio / "project.md").write_text("- Workers (`<max_workers>`, user 2026-11-20): at most 3 at once\n", encoding="utf-8")
        ask = lambda: subprocess.run(
            [sys.executable, str(SCRIPTS / "gate.py")], capture_output=True, text=True,
            input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion", "cwd": self.project}),
            env={**os.environ, "CLAUDE_PROJECT_DIR": self.project}).stdout
        self.assertEqual(ask(), "")  # nothing running, nothing to launch: a dialog holds nothing up
        self.ledger("row", "add", "1", "Row")
        for title in ("a", "b", "c"):
            self.ledger("add", title, "--row", "1")
        self.assertEqual(stop(), "")  # a session that launched no worker is not a coordinator at work
        self.launch("feature-dev", "LEDGER: task 1\nEvidence folder: ev/a", event="PostToolUse", session_id="s1",
                    tool_response={"agentId": "a1"})
        reason = stop()
        self.assertIn("2 of 3 worker slots are free", reason)
        self.assertIn("2 task(s) can launch now: 2, 3", reason)
        self.ledger("finding", "polish", "--from", "none", "--row", "1", "--sev", "S3")
        self.ledger("nice", "4", "--cleanup")
        self.assertIn("launch now: 2, 3 (", stop())  # nice-to-have is not offered beside real work
        self.assertIn("question dialog refused", ask())  # a dialog would freeze the running worker
        self.assertEqual(stop("other"), "")
        self.assertEqual(stop(stop_hook_active=True), "")  # refuses once, never loops
        self.ledger("hold", "--all")
        self.assertEqual(stop(), "")
        self.assertIn("LAUNCHES ON HOLD", self.ledger("status"))
        self.ledger("hold", "--all", "--off")
        self.assertIn("needs the reason", self.ledger("dep", "2", "--after", "1", ok=False))
        self.ledger("dep", "2", "--after", "1", "--why", "both edit bot.gd")
        self.ledger("dep", "3", "--after", "1", "--why", "both edit bot.gd")
        self.assertIn("launch now: 4 (", stop())  # with the real work ordered, nice-to-have fills the slots
        self.ledger("dep", "4", "--after", "1", "--why", "both edit bot.gd")
        import sqlite3
        con = sqlite3.connect(studio / "ledger.db")  # a wait written before 1.19.2 carries no reason
        con.execute("UPDATE tasks SET note='' WHERE id=4")
        con.commit()
        con.close()
        self.assertIn("behind 1: 4", stop())
        self.ledger("dep", "4", "--after", "1", "--why", "both edit bot.gd")
        self.assertEqual(stop(), "")  # what waits on a running worker is no reason to stay
        (studio / "project.md").write_text("- Max workers (`<max_workers>`): <e.g. 8; below the limit>\n", encoding="utf-8")
        self.ledger("add", "d", "--row", "1")
        self.assertEqual(stop(), "")  # no cap in project.md: silent

    def test_qa_planned_after_its_iteration_is_not_asked_to_start_early(self):
        studio = Path(self.project, ".claude", "game-studio")
        (studio / "project.md").write_text("- Workers (`<max_workers>`): at most 3 at once\n", encoding="utf-8")
        self.ledger("row", "add", "1", "Row")
        self.ledger("add", "refactor", "--row", "1")
        self.ledger("add", "corpus and bots", "--row", "1", "--after", "1")
        self.launch("feature-dev", "LEDGER: task 1\nEvidence folder: ev/a", event="PostToolUse", session_id="s1",
                    tool_response={"agentId": "a1"})
        out = subprocess.run([sys.executable, str(SCRIPTS / "gate.py")], capture_output=True, text=True,
                             input=json.dumps({"hook_event_name": "Stop", "session_id": "s1", "cwd": self.project}),
                             env={**os.environ, "CLAUDE_PROJECT_DIR": self.project}).stdout
        self.assertEqual(out, "")  # the wait was planned before task 1 started: it has its reason
        self.ledger("add", "late", "--row", "1", "--after", "1")  # made to wait for a task already running
        self.assertEqual(self.ledger("list").count("waits on 1"), 1)
        self.ledger("dep", "2", "--after", "3", "--why", "QA of the iteration")  # joined the iteration later
        self.assertIn("waits on 3: QA of the iteration", self.ledger("list"))


if __name__ == "__main__":
    unittest.main()
