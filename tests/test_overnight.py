"""Exercise the report on small local histories. No Claude calls and no access to the user's sessions."""
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import estimate
import ledger
import overnight


class OvernightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.d = self.root / ".claude/game-studio"
        self.d.mkdir(parents=True)
        self.sessions = self.root / "history"
        self.sessions.mkdir()
        self.day, self.start, self.end = overnight.window("2025-12-24")
        self.main = self.sessions / "s.jsonl"
        self.agent = self.sessions / "s/subagents/agent-a1.jsonl"
        self.agent.parent.mkdir(parents=True)

    def append(self, file, obj):
        with file.open("a", encoding="utf-8") as stream:
            print(json.dumps(obj), file=stream)

    def event(self, offset, kind, **fields):
        self.append(self.d / ledger.EVENTS, {"kind": kind, "ts": self.start + offset, **fields})

    def message(self, path, seconds, mid, n, blocks=None):
        self.append(path, dict(timestamp=datetime.fromtimestamp(self.start + seconds).isoformat(), type="assistant",
                               message=dict(id=mid, model="claude-opus", usage=dict(input_tokens=1, output_tokens=n,
                                            cache_read_input_tokens=500, cache_creation_input_tokens=10),
                                            content=blocks or [])))

    def test_window_is_local_and_half_open(self):
        self.assertEqual(overnight.window(now=self.end)[0], self.day)
        self.assertEqual(overnight.window(now=self.end - 1)[0], "2025-12-23")
        self.message(self.main, -1, "before", 2000)
        self.message(self.main, 0, "start", 1)
        self.message(self.main, self.end - self.start, "end", 1000)
        self.event(5, "status", to="running", id=1, by="claude")
        result = overnight.report(self.d, self.day, self.sessions, now=self.start + 20)
        self.assertFalse(result["complete_window"])
        self.assertEqual(result["usage"]["total"]["tokens"], 12)
        self.assertEqual(result["delivery"]["eligible_4h"], 0)

    def test_usage_final_message_once_no_prompt_or_cache_read_leakage(self):
        self.event(1, "worker_start", agent="a1", role="art-owner", model="opus", task=1, goal="sensitive")
        self.message(self.main, 2, "m1", 10)
        self.message(self.agent, 6, "m2", 5, [{"type": "tool_use", "name": "Poll", "id": "t1"}])
        self.message(self.agent, 7, "m2", 15, [{"type": "tool_use", "name": "Poll", "id": "t1"},
                                                {"type": "text", "text": "sensitive"}])
        self.message(self.agent, 8, "m3", 2, [dict(type="tool_use", name="Read", id=i,
                                                    input=dict(file_path="sensitive.png")) for i in ("t2", "t3")] +
                     [dict(type="tool_use", name="Bash", id=i,
                           input=dict(command=f'mm --reason "{i}" test test_bar > {i}.log')) for i in ("t4", "t5")])
        stamp = datetime.fromtimestamp(self.start + 10).isoformat()
        for _ in range(2):
            self.append(self.agent, dict(timestamp=stamp, type="system", subtype="compact_boundary", uuid="same"))
            self.append(self.agent, dict(timestamp=stamp, type="user", message=dict(content=[
                dict(type="tool_result", is_error=True, tool_use_id="t1", content="Comparison output already exists")])))
        result = overnight.report(self.d, self.day, self.sessions)
        self.assertNotIn("sensitive", json.dumps(result))
        self.assertTrue(result["coverage_ok"])
        total = result["usage"]["total"]
        self.assertEqual((total["messages"], total["tokens"], total["cached"]), (3, 60, 1500))
        self.assertEqual((total["compactions"], total["tools"], total["errors"]), (1, 5, 1))
        self.assertEqual((total["repeat_tests"], result["usage"]["compactions_per_worker"]), (1, 1))
        self.assertEqual((total["poll_calls"], total["repeat_image_reads"]), (1, 1))
        self.assertEqual(result["usage"]["error_signatures"], {"existing_output": 1})
        self.assertEqual(result["usage"]["by_role"]["art-owner"]["tokens"], 39)

    def test_missing_worker_suppresses_efficiency_and_ignores_untrusted_ledger_path(self):
        self.message(self.main, 2, "director", 10)
        outside = self.root / "outside.jsonl"
        self.message(outside, 3, "a1", 50000)
        self.event(2, "worker_start", agent="a1", role="prep", transcript=str(outside))
        data = overnight.report(self.d, self.day, self.sessions)
        self.assertFalse(data["coverage_ok"])
        self.assertEqual(data["usage"]["total"]["tokens"], 21)
        self.assertEqual(data["usage"]["missing_workers"], 1)
        self.assertIsNone(data["delivery"]["accepted_per_million"])
        self.assertIsNone(data["delivery"]["wait_seconds"])
        self.assertIsNone(data["delivery"]["first_review_pass_percent"])

    def test_cohorts_rechecks_and_acceptance_are_distinct(self):
        self.event(-240, "accepted", id=12, by="claude")
        self.event(1, "status", id=1, to="running", by="claude")
        self.event(2, "status", id=1, to="running", by="claude")
        self.event(3, "status", id=2, to="running", by="claude")
        self.event(4, "status", id=3, to="running", by="codex")
        self.event(5, "check", id=12, action="fail", reviewer="a7")
        self.event(6, "check", id=12, action="pass", reviewer="a8")
        self.event(7, "check", id=1, action="pass", reviewer="a9")
        self.event(8, "check", id=1, action="replace")
        self.event(9, "opened", id=4, item="finding", sev="S1", parent=12)
        self.event(10, "resource_wait", resource="blender:slot_a", seconds=35.3, outcome="available")
        self.event(11, "accepted", id=1, by="claude")
        self.event(12, "accepted", id=1, by="claude")
        self.event(13, "accepted", id=3, by="codex")
        self.event(14, "accepted", id=4, by="claude")
        self.event(17000, "status", id=6, to="running", by="claude")
        self.event(28800, "accepted", id=2, by="claude")
        tasks = {1: (1, "task"), 4: (4, "finding")}
        with patch.object(estimate, "ledger_view", return_value=(tasks, {})):
            d = overnight.report(self.d, self.day, self.sessions, ledger_only=True)["delivery"]
        self.assertEqual((d["accepted"], d["primary"], d["findings"], d["with_replacements"]), (2, 1, 1, 1))
        self.assertEqual((d["started"], d["started_primary"], d["backlog_closures"]), (3, 1, 1))
        self.assertEqual((d["eligible_4h"], d["completed_4h"], d["percent_4h"]), (2, 1, 50))
        self.assertEqual(d["post_acceptance_failures"], [12])
        self.assertEqual(d["major_after_acceptance"], 1)
        self.assertEqual(d["first_review_pass_percent"], 50)
        self.assertEqual(d["wait_seconds"], 35.3)

    def test_forecast_and_trial_use_latest_completed_worker_and_exclude_unfinished(self):
        self.event(1, "worker_start", agent="a1", task=42, role="prep", model="sonnet", assigned="haiku",
                   trial="mechanical-v1", est=dict(minutes=[2, 8]))
        self.event(5, "worker_start", agent="a2", task=43, role="prep", model="sonnet", est=dict(minutes=[9, 22]))
        self.event(600, "accepted", id=42, by="claude")
        for agent, n, end in (("a1", 1, 45), ("a1", 5, 310), ("a2", 520, 36000)):
            self.append(self.d / estimate.RUNS, dict(agent=agent, start=self.start, end=self.start + end, minutes=n))
        r = overnight.report(self.d, self.day, ledger_only=True)
        self.assertEqual(r["forecasts"]["prep"], dict(n=1, median_p50=2, median_p85=8,
                                                      median_actual=5, at_p50=0, at_p85=100))
        trial, = r["trials"]
        self.assertEqual((trial["mismatches"], trial["accepted"], trial["measured"]), (1, 1, 0))

    def test_automatic_report_is_single_flight_and_cached(self):
        self.event(1, "accepted", id=1, by="claude")
        with patch.object(overnight, "project_sessions", return_value=self.sessions), \
                patch.object(ledger, "detach") as start, patch.dict(os.environ, {"GAME_STUDIO_OVERNIGHT": "on"}):
            self.assertIsNone(overnight.request(self.d))
            self.assertIsNone(overnight.request(self.d))
            start.assert_called_once()
            overnight.build(self.d)
            self.assertFalse((self.d / overnight.PENDING).exists())
            self.assertTrue(overnight.request(self.d)["complete_window"])
            start.assert_called_once()
            with patch.dict(os.environ, {"GAME_STUDIO_OVERNIGHT": "off"}):
                self.assertIsNone(overnight.request(self.d))
