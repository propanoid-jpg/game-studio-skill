"""The estimates: answered from the shipped prior on a new project, learned from the project's own runs, and
used for the launch order only once they have proved themselves on runs they had not seen."""
import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import estimate  # noqa: E402

os.environ["GAME_STUDIO_TEST_HARNESS"] = "none"  # a person at a terminal, whatever runs the tests


class EstimateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.dir = self.project / ".claude" / "game-studio"
        self.dir.mkdir(parents=True)
        self.env = {**os.environ, "GAME_STUDIO_ESTIMATES": "on", "GAME_STUDIO_DIR": str(self.dir)}

    def ledger(self, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / "ledger.py"), *args], cwd=self.project, env=self.env,
                              capture_output=True, text=True, check=True).stdout

    def runs(self, n):
        rnd = random.Random(1)
        with open(self.dir / estimate.RUNS, "w", encoding="utf-8") as f:
            for i in range(n):  # qa runs take about 5 minutes, art-owner runs about 50
                role = ("qa", "art-owner")[i % 2]
                minutes = (5, 50)[i % 2] * rnd.uniform(0.8, 1.25)
                f.write(json.dumps({"agent": f"a{i}", "role": role, "tier": "sonnet", "start": 1000.0 + i * 60, "minutes": minutes,
                                    "tools": int(minutes * 3), "tokens": int(minutes * 9000), "task": None, "brief_len": 2000,
                                    "rework": 0, "skills": 1, "steps": 3, "budget": 80}) + "\n")

    def test_a_new_project_is_answered_from_the_prior_and_says_so(self):
        model = estimate.load(self.dir)
        p = estimate.predict(model, {"role": "feature-dev", "tier": "sonnet"})
        self.assertTrue(1 < p["minutes"]["p50"] < p["minutes"]["p85"] < 240)
        self.assertFalse(any(t["trusted"] for t in model["targets"].values()))
        self.ledger("row", "add", "1", "Hub")
        self.ledger("add", "Build the hub", "--row", "1", "--check", "run_tests.sh hub passes with 0 failures")
        out = self.ledger("next")
        self.assertRegex(out, r"~\d+ min \(up to \d+\)")
        self.assertIn(estimate.NOTICE + " (0 runs so far); the order above is the fixed one.", out)

    def test_it_learns_the_projects_own_runs_and_is_trusted_only_after_checking(self):
        self.runs(30)
        estimate.fit(self.dir)
        few = estimate.load(self.dir)
        self.assertFalse(few["targets"]["minutes"]["trusted"])  # too few answers checked to act on
        self.runs(400)
        estimate.fit(self.dir)
        model = estimate.load(self.dir)
        p = estimate.predict(model, {"role": "art-owner", "tier": "sonnet", "brief_len": 2000, "steps": 3, "skills": 1, "budget": 80})
        q = estimate.predict(model, {"role": "qa", "tier": "sonnet", "brief_len": 2000, "steps": 3, "skills": 1, "budget": 80})
        self.assertTrue(40 < p["minutes"]["p50"] < 62 and 4 < q["minutes"]["p50"] < 6.5, (p["minutes"], q["minutes"]))
        self.assertTrue(model["targets"]["minutes"]["trusted"] and model["targets"]["minutes"]["ratio"] < 0.5)
        self.assertGreaterEqual(estimate.budget({"tools": [3, 12]}), 30)  # never a budget too small to work in
        s = estimate.summary(self.dir)
        self.assertEqual((s["runs"], s["notice"]), (400, None))

    def test_a_launch_stores_its_estimate_and_the_stop_stores_what_happened(self):
        self.ledger("row", "add", "1", "Menu")
        self.ledger("add", "Main menu", "--row", "1", "--check", "run_tests.sh menu passes with 0 failures")
        env = {**self.env, "CLAUDE_PROJECT_DIR": str(self.project), "GAME_STUDIO_ESTIMATES": "off"}  # off: no detached fit
        gate = lambda **p: subprocess.run([sys.executable, str(SCRIPTS / "gate.py")], input=json.dumps(p),  # noqa: E731
                                          capture_output=True, text=True, env=env)
        transcript = self.project / "s" / "subagents" / "agent-a1.jsonl"
        transcript.parent.mkdir(parents=True)
        brief = "BUDGET: about 40 tool calls\nLEDGER: python ledger.py; your task 1 on scope row 1\n\nGOAL\nFour buttons.\n"
        gate(hook_event_name="PostToolUse", tool_name="Agent", session_id="s", transcript_path=str(self.project / "s.jsonl"),
             tool_input={"subagent_type": "game-studio:ui-dev", "prompt": brief},
             tool_response={"status": "async_launched", "agentId": "a1", "resolvedModel": "claude-sonnet-5-5"})
        start = [json.loads(x) for x in (self.dir / "ledger.db.events").read_text(encoding="utf-8").splitlines()]
        start = next(e for e in start if e["kind"] == "worker_start")
        self.assertTrue(start["est"]["minutes"][0] > 0 and "raw" in start["est"])
        lines = [{"timestamp": f"2026-01-01T10:0{i}:00.000Z", "message": {"id": f"m{i}", "usage": {"output_tokens": 100}, "content": [
            {"type": "text", "text": brief} if i == 0 else {"type": "tool_use", "id": f"t{i}", "name": "Edit", "input": {}}]}} for i in range(6)]
        transcript.write_text("\n".join(map(json.dumps, lines)) + "\n", encoding="utf-8")
        gate(hook_event_name="SubagentStop", agent_id="a1", agent_type="game-studio:ui-dev", agent_transcript_path=str(transcript))
        run, = estimate.read_runs(self.dir)
        self.assertEqual((run["role"], run["tier"], run["task"], run["tools"], round(run["minutes"])), ("ui-dev", "sonnet", 1, 5, 5))
        self.assertEqual(run["pred"], start["est"]["raw"])  # the answer given at launch, kept beside the outcome

    def test_boosted_trees_find_a_rule_the_typical_value_per_role_cannot(self):
        rnd = random.Random(2)
        rows = [{"role": "qa", "tier": "sonnet", "checks": rnd.randint(0, 9)} for _ in range(400)]
        ys = [1.0 + (2.0 if r["checks"] > 4 else 0.0) + rnd.gauss(0, 0.1) for r in rows]
        m = estimate.trees_fit("log", rows[:300], ys[:300])
        err = sum(abs(y - estimate.gbt_predict(m["gbt"], estimate._x(m, r))) for r, y in zip(rows[300:], ys[300:])) / 100
        self.assertLess(err, 0.25)


if __name__ == "__main__":
    unittest.main()
