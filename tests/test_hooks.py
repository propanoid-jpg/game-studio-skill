import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

os.environ["GAME_STUDIO_TEST_HARNESS"] = "none"  # a person at a terminal, whatever runs the tests

ROOT = Path(__file__).resolve().parents[1]
BASH = shutil.which("bash")

os.environ["GAME_STUDIO_ESTIMATES"] = "off"  # no estimate lines and no background fits in these tests


def run(script, stdin, **env):
    return subprocess.run(
        [BASH, str(ROOT / "scripts" / script)], input=stdin, capture_output=True, text=True,
        env={**os.environ, "GAME_STUDIO_DASHBOARD": "off", **env},  # no test leaves a server behind
    ).stdout


@unittest.skipUnless(BASH, "bash not available")
class HookTests(unittest.TestCase):
    def setUp(self):
        self.project = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.project, ".claude", "game-studio"))
        open(os.path.join(self.project, ".claude", "game-studio", "project.md"), "w").close()
        self.addCleanup(shutil.rmtree, self.project, ignore_errors=True)

    def test_worker_return_fires_only_for_worker_reports_in_studio_projects(self):
        note = '{"prompt":"<task-notification><status>completed</status></task-notification>"}'
        self.assertIn("only the user defers", run("worker-return.sh", note, CLAUDE_PROJECT_DIR=self.project))
        self.assertEqual(run("worker-return.sh", '{"prompt":"status?"}', CLAUDE_PROJECT_DIR=self.project), "")
        self.assertEqual(run("worker-return.sh", '{"agent_id":"a","prompt":"task-notification"}', CLAUDE_PROJECT_DIR=self.project), "")
        self.assertEqual(run("worker-return.sh", note, CLAUDE_PROJECT_DIR=tempfile.gettempdir()), "")

    def test_worker_return_flags_a_named_skill_the_worker_never_loaded(self):
        import json
        subs = Path(self.project, "session", "subagents")
        subs.mkdir(parents=True)
        brief = {"message": {"content": "You are a worker\nSKILLS: game-studio:rpg (kits), game-studio:godot-ui\nGOAL x"}}
        call = {"message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "game-studio:rpg"}}]}}
        (subs / "agent-abc123.jsonl").write_text(json.dumps(brief) + "\n" + json.dumps(call) + "\n", encoding="utf-8")
        (subs / "agent-def456.jsonl").write_text(json.dumps({"message": {"content": "SKILLS: none (data)"}}) + "\n", encoding="utf-8")
        note = lambda agent: json.dumps({"transcript_path": str(Path(self.project, "session.jsonl")),
                                         "prompt": "<task-notification><task-id>%s</task-id></task-notification>" % agent})
        out = json.loads(run("worker-return.sh", note("abc123"), CLAUDE_PROJECT_DIR=self.project))
        text = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("never loaded game-studio:godot-ui,", text)
        self.assertNotIn("game-studio:rpg", text)
        for agent in ("def456", "nosuch"):
            self.assertNotIn("never loaded", run("worker-return.sh", note(agent), CLAUDE_PROJECT_DIR=self.project))

    def test_session_start_suggests_fresh_session_only_after_compaction(self):
        self.assertIn("fresh session", run("session-start.sh", '{"source":"compact"}', CLAUDE_PROJECT_DIR=self.project))
        started = run("session-start.sh", '{"source":"startup"}', CLAUDE_PROJECT_DIR=self.project)
        self.assertIn("project.md", started)
        self.assertNotIn("fresh session", started)

    def test_engine_cap_warns_on_wasteful_waits_only(self):
        quiet = {"CLAUDE_PLUGIN_OPTION_ENGINE_PROCESS": ""}
        for cmd in ("sleep 600", "Start-Sleep -Seconds 900", "echo idle"):
            self.assertIn("wasteful wait", run("engine-cap.sh", '{"tool_input":{"command":"%s"}}' % cmd, **quiet))
        for cmd in ("sleep 5", "sleep 300", "timeout 590 bash -c 'until grep -q DONE log; do sleep 10; done'", "ls"):
            self.assertEqual(run("engine-cap.sh", '{"tool_input":{"command":"%s"}}' % cmd, **quiet), "")

    def test_session_start_flags_a_large_instruction_file(self):
        with open(os.path.join(self.project, "AGENTS.md"), "w") as f:
            f.write("x" * 20000)
        self.assertIn("AGENTS.md is 19 KB", run("session-start.sh", '{"source":"startup"}', CLAUDE_PROJECT_DIR=self.project))

    def test_engine_cap_warns_on_recursive_delete(self):
        quiet = {"CLAUDE_PLUGIN_OPTION_ENGINE_PROCESS": ""}
        for cmd in ("rm -rf mm/addons", "Remove-Item C:/e/x -Recurse -Force"):
            self.assertIn("recursive delete", run("engine-cap.sh", '{"tool_input":{"command":"%s"}}' % cmd, **quiet))
        for cmd in ("rm evidence/x/a.png", "rm -rf C:/game/evidence/s/t/raw", "git rm -r old"):
            self.assertEqual(run("engine-cap.sh", '{"tool_input":{"command":"%s"}}' % cmd, **quiet), "")

    def test_session_start_flags_a_large_queue_doc(self):
        os.makedirs(os.path.join(self.project, "docs"))
        with open(os.path.join(self.project, "docs", "TODO.md"), "w") as f:
            f.write("x" * 40000)
        start = lambda **env: run("session-start.sh", '{"source":"startup"}', CLAUDE_PROJECT_DIR=self.project, **env)
        self.assertIn("TODO.md is 39 KB", start(CLAUDE_PLUGIN_OPTION_QUEUE_DOC="docs/TODO.md"))
        self.assertNotIn("TODO.md", start(CLAUDE_PLUGIN_OPTION_QUEUE_DOC=""))

    def test_launch_above_role_default_needs_a_reason(self):
        def launch(role, model, prompt):
            return run("worker-review.sh", '{"tool_input":{"subagent_type":"game-studio:%s","model":"%s","prompt":"%s"}}' % (role, model, prompt))
        self.assertIn("no CHUNK MODEL reason", launch("feature-dev", "fable", "fix it"))
        self.assertIn("no CHUNK MODEL reason", launch("knowledge-keeper", "sonnet", "sync"))
        self.assertIn("no CHUNK MODEL reason", launch("prep", "fable", "plan"))
        self.assertIn("no CHUNK MODEL reason", launch("visual-review", "fable", "review"))
        general = run("worker-review.sh", '{"tool_input":{"subagent_type":"general-purpose","model":"opus","prompt":"x"}}')
        self.assertNotIn("no CHUNK MODEL reason", general)
        for role, model, prompt in (("feature-dev", "fable", "CHUNK MODEL: fable; reason: opus failed on the cause"), ("ui-dev", "opus", "menu"),
                                    ("feature-dev", "opus", "fix it"), ("art-owner", "opus", "build"), ("visual-review", "opus", "review"),
                                    ("designer", "fable", "design the endgame")):
            out = launch(role, model, prompt)
            self.assertIn("launched", out)
            self.assertNotIn("no CHUNK MODEL reason", out)

    def test_session_start_prints_the_ledger_command_and_status(self):
        out = run("session-start.sh", '{"source":"startup"}', CLAUDE_PROJECT_DIR=self.project)
        self.assertIn("LEDGER command = py", out)
        self.assertIn("ledger: EMPTY", out)

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_commit_reminder_only_when_work_is_uncommitted_and_old(self):
        note = '{"prompt":"<task-notification><status>completed</status></task-notification>"}'
        self.assertIn("not a git repository", subprocess.run([BASH, str(ROOT / "scripts" / "git-due.sh"), self.project], capture_output=True, text=True).stdout)
        git = lambda *a, **env: subprocess.run(["git", "-C", self.project, *a], check=True, capture_output=True,
                                               env={**os.environ, **env})
        git("init", "-q")
        git("config", "user.email", "t@example.invalid")
        git("config", "user.name", "t")
        old = {"GIT_AUTHOR_DATE": "2020-01-01T00:00:00", "GIT_COMMITTER_DATE": "2020-01-01T00:00:00"}
        git("add", "-A")
        git("commit", "-q", "-m", "old", **old)
        self.assertNotIn("uncommitted", run("worker-return.sh", note, CLAUDE_PROJECT_DIR=self.project))
        open(os.path.join(self.project, "new.txt"), "w").close()
        out = run("worker-return.sh", note, CLAUDE_PROJECT_DIR=self.project)
        self.assertIn("uncommitted work and the last local commit is", out)
        import json
        json.loads(out)
        git("add", "-A")
        git("commit", "-q", "-m", "fresh")
        open(os.path.join(self.project, "newer.txt"), "w").close()
        self.assertNotIn("uncommitted", run("worker-return.sh", note, CLAUDE_PROJECT_DIR=self.project))

    def test_engine_cap_counts_only_for_commands_that_start_the_engine(self):
        # "sh" matches a running process (this hook's own shell), so the cap of 1 is reached.
        at_cap = {"CLAUDE_PLUGIN_OPTION_ENGINE_PROCESS": "sh", "CLAUDE_PLUGIN_OPTION_MAX_ENGINE_RUNS": "1"}
        call = lambda cmd, **env: run("engine-cap.sh", '{"tool_name":"Bash","tool_input":{"command":"%s"}}' % cmd, **at_cap, **env)
        self.assertEqual(call("grep -n foo notes.txt"), "")
        self.assertIn("processes are running", call("./run.sh --headless"))
        launchers = {"CLAUDE_PLUGIN_OPTION_ENGINE_LAUNCHERS": "capture|run_tests"}
        self.assertIn("processes are running", call('echo \\"x\\"; tools/run_tests -j 1', **launchers))

    def test_engine_cap_skips_console_launchers(self):
        self.assertIn('grep -vci -- "_console"', (ROOT / "scripts" / "engine-cap.sh").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
