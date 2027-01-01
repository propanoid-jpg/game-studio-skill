import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


class HybridHookTests(unittest.TestCase):
    def setUp(self):
        self.project = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.project, ignore_errors=True)
        self.d = self.project / ".claude/game-studio"
        self.d.mkdir(parents=True)
        self.caps("no_such_engine_zz")
        self.ledger("row", "add", "UI", "Interface")
        self.ledger("add", "Fix the menu", "--row", "UI", "--check", "the menu capture shows four buttons")

    def caps(self, engine, cap=1):
        (self.d / "project.md").write_text(f"`engine_process` {engine}, `max_engine_runs` {cap}\n"
                                           "`engine_launchers` `run_tests`\n", encoding="utf-8")

    def env(self, who="claude"):
        return {**os.environ, "CLAUDE_PROJECT_DIR": str(self.project), "GAME_STUDIO_TEST_HARNESS": who,
                "GAME_STUDIO_DIR": str(self.d), "GAME_STUDIO_ESTIMATES": "off"}

    def ledger(self, *args, who="claude", ok=True):
        r = subprocess.run([sys.executable, str(SCRIPTS / "ledger.py"), *args], cwd=self.project,
                           capture_output=True, text=True, env=self.env(who))
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def hook(self, who="claude", **data):
        r = subprocess.run([sys.executable, str(SCRIPTS / "hybrid_hook.py")], input=json.dumps({"cwd": str(self.project), **data}),
                           cwd=self.project, capture_output=True, text=True, env=self.env(who))
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return json.loads(r.stdout)["hookSpecificOutput"] if r.stdout else {}

    def launch(self, event="PreToolUse", role="game-studio-ui-dev", prompt="GOAL\nFour buttons.", **kw):
        return self.hook(hook_event_name=event, tool_name="Agent", tool_input={"subagent_type": role, "prompt": prompt}, **kw)

    def shell(self, command):
        return self.hook(hook_event_name="PreToolUse", tool_name="Bash", tool_input={"command": command})

    def test_hybrid_first_pass_fable_coding_requires_hardest_with_reason(self):
        (self.project / "AGENTS.md").write_text("<!-- game-studio:hybrid -->\n")
        for role in ("feature-dev", "ui-dev"):
            for tier, reason, denied in (("hardest", "atomic state transitions across three systems", False),
                                         ("hardest", "", True), ("complex", "ordinary debugging", True)):
                prompt = f"LEDGER: #1\nCHUNK MODEL: fable; complexity: {tier}; reason: {reason}"
                result = self.hook(hook_event_name="PreToolUse", tool_name="Agent",
                                   tool_input={"model": "fable", "subagent_type": "game-studio-" + role,
                                               "prompt": prompt})
                self.assertEqual(result.get("permissionDecision") == "deny", denied, result)

    def test_hybrid_fable_needs_more_than_high_severity(self):
        (self.project / "AGENTS.md").write_text("<!-- game-studio:hybrid -->\n")
        prompt = "LEDGER: #1\nCHUNK MODEL: fable; complexity: hardest; reason: S0 crash"
        result = self.hook(hook_event_name="PreToolUse", tool_name="Agent",
                           tool_input={"model": "fable", "subagent_type": "game-studio-feature-dev", "prompt": prompt})
        self.assertEqual(result["permissionDecision"], "deny")
        self.assertIn("Opus", result["permissionDecisionReason"])

    def events(self, kind):
        path = self.d / "ledger.db.events"
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        return [e for e in map(json.loads, filter(None, lines)) if e["kind"] == kind]

    def test_batch_animation_in_acceptance_briefs(self):
        for text in ("Acceptance: restart Godot on every frame", "Use one engine process per frame",
                     "Launch a new Godot process for each frame"):
            refusal = self.launch(prompt=text)
            self.assertEqual(refusal["permissionDecision"], "deny")
            self.assertIn("frame range", refusal["permissionDecisionReason"])
        for text in ("Never restart Godot per frame", "Record one image per frame", "One launch per clip"):
            self.assertEqual(self.launch(prompt=text), {})

    def test_staged_member_is_not_relaunched(self):
        self.ledger("add", "Check the menu", "--row", "UI", "--after", "1", "--check", "Inventory opens in the game")
        prompt = "LEDGER: #1\nVERIFY: batch 2\nLONG RUNS: none"
        self.assertEqual(self.launch(prompt=prompt), {})
        self.ledger("start", "1")
        self.ledger("stage", "1", "--for", "2")
        self.assertIn("staged", self.launch(prompt=prompt)["permissionDecisionReason"])
        self.assertEqual(self.launch(prompt="LEDGER: #2\nVERIFY: inventory"), {})

    def test_a_hold_stops_launches_of_its_own_coordinator(self):
        self.assertEqual(self.launch(), {})
        self.ledger("hold", "--mine")
        self.assertEqual(self.launch()["permissionDecision"], "deny")
        named = "LEDGER: python ledger.py; your task 1"
        self.assertEqual(self.launch(role="general-purpose", prompt=named)["permissionDecision"], "deny")
        self.assertEqual(self.launch(role="Explore", prompt="Find the menu"), {})  # not studio work
        self.assertEqual(self.launch(who="codex"), {})  # another coordinator goes on
        self.assertIn("ON HOLD", self.ledger("status"))
        self.assertNotIn("ON HOLD", self.ledger("status", who="codex"))
        self.ledger("hold", "--off")
        self.assertEqual(self.launch(), {})
        self.assertFalse(json.loads(self.ledger("hold", who="codex"))["on_hold"])
        self.ledger("hold", "--all", who="codex")
        self.assertEqual(self.launch()["permissionDecision"], "deny")
        self.ledger("hold", "--off")
        self.assertTrue(json.loads(self.ledger("hold"))["global"])
        self.ledger("hold", "--all", "--off", who="codex")
        self.assertFalse(json.loads(self.ledger("hold"))["on_hold"])
        self.ledger("hold", "--mine", who="none", ok=False)

    def test_launches_stops_and_engine_runs_are_logged(self):
        self.launch("PostToolUse", prompt="LEDGER: python ledger.py; your task 1\nGOAL\nFour buttons.",
                    tool_response={"agentId": "a1", "resolvedModel": "claude-opus-5-6"}, session_id="s1")
        start = self.events("worker_start")[0]
        self.assertEqual((start["role"], start["task"], start["model"], start["goal"]),
                         ("ui-dev", 1, "claude-opus-5-6", "Four buttons."))
        self.hook(hook_event_name="SubagentStop", agent_id="a1", agent_type="game-studio-ui-dev")
        self.hook(hook_event_name="SubagentStop", agent_id="zz", agent_type="Explore")
        self.assertEqual([(e["agent"], e["role"]) for e in self.events("worker_stop")], [("a1", "ui-dev")])
        for command in ("ls -la", "cat run_tests.log", "bash tools/window_lock.sh run -- no_such_engine_zz --quit", "tools/run_tests.sh menu"):
            self.assertEqual(self.shell(command), {})
        self.assertEqual(len(self.events("engine_start")), 2)

    def test_the_engine_cap_refuses_only_engine_runs(self):
        self.caps("python")  # this test's own interpreter is the running engine
        self.assertEqual(self.shell("tools/run_tests.sh menu")["permissionDecision"], "deny")
        self.assertEqual(self.shell("git status"), {})
        self.assertEqual(self.events("engine_start"), [])
        self.caps("python", 100000)
        self.assertEqual(self.shell("tools/run_tests.sh menu"), {})

    def test_economy_hints_leave_bounded_reads_and_job_waits_alone(self):
        (self.project / "run.log").write_text("x" * 18000)
        self.assertIn("summary", self.shell("cat run.log")["additionalContext"])
        self.assertIn("notification", self.shell("sleep 10 && tail run.log")["additionalContext"])
        for command in ("tail -n 4 run.log", "mm job wait 42", "cat run.log | grep error", "echo working"):
            self.assertEqual(self.shell(command), {})

    def test_silent_while_the_full_plugin_is_enabled(self):
        self.ledger("hold", "--all")
        (self.project / ".claude/settings.json").write_text('{"enabledPlugins": {"game-studio@game-studio": true}}', encoding="utf-8")
        self.assertEqual(self.launch(), {})
        (self.project / ".claude/settings.json").write_text('{"enabledPlugins": {"game-studio@game-studio": false}}', encoding="utf-8")
        self.assertEqual(self.launch()["permissionDecision"], "deny")


if __name__ == "__main__":
    unittest.main()
