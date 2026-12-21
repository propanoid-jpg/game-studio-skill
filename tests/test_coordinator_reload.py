import json
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import coordinator_reload as reload
import codex_adapter as adapter


class ReloadTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.log = self.root / "session.jsonl"
        self.data = {"transcript_path": str(self.log)}
        self.config = self.root / ".claude/game-studio/project.md"
        self.config.parent.mkdir(parents=True)
        self.config.write_text("caps\nmore\n")
        adapter.studio()[0].connect(self.config.parent).close()

    def append(self, **row):
        with self.log.open("a") as log:
            log.write(json.dumps(row) + "\n")

    def test_claude_compaction(self):
        self.append(type="system", subtype="compact_boundary")
        def check():
            return reload.guard(self.root, self.data, "claude", True)
        for path in reload.required(self.root, "claude"):
            self.append(toolUseResult={"type": "text", "file": {"filePath": str(path), "content": "x",
                        "startLine": 2, "numLines": len(adapter.read(path).splitlines())-1}})
        self.assertIn("lines 1-", check())
        for path in reload.required(self.root, "claude"):
            self.append(toolUseResult={"type": "text", "file": {"filePath": str(path), "content": "x",
                        "startLine": 1, "numLines": 1}})
        self.assertIn("Lease audit", check())
        self.assertIsNone(check())
        self.append(type="system", subtype="compact_boundary")
        self.assertIn("project.md", check())
        self.assertTrue(reload.emergency('python "C:/my project/scripts/ledger.py" hold'))
        self.assertFalse(reload.emergency('python ledger.py hold --off'))

    def test_antigravity_partial_and_repeated_checkpoint(self):
        def check(launch=True):
            return reload.guard(self.root, self.data, "antigravity", launch)
        self.append(type="CHECKPOINT")
        paths = reload.required(self.root, "antigravity")
        def reads(step, files):
            self.append(step_index=step, tool_calls=[{"name":"read_file","args":{"Path":json.dumps(str(p))}} for p in files])
        reads(1, paths)
        for i, path in enumerate(paths, 2):
            n = len(adapter.read(path).splitlines())
            self.append(step_index=i, type="GENERIC", status="DONE",
                        content="Partial read (lines 1-2 of 2)" if path == self.config else f"Showing lines 1-{n} of {n}\ntext")
        self.assertIn("project.md", check())
        reads(6, [self.config])
        self.append(step_index=7, type="GENERIC", status="ERROR", content="Showing lines 1-2 of 2\nx")
        self.assertIn("project.md", check())
        reads(8, [self.config])
        self.append(step_index=9, type="GENERIC", status="DONE", content="Showing lines 1-2 of 2\nx")
        self.assertIsNone(check(False))
        self.assertIn("Lease audit", check())
        self.assertIsNone(check())
        self.append(type="CHECKPOINT")
        self.assertIn("SKILL.md", check(False))

    def test_direct_mode_survives_install_and_compaction(self):
        agents = self.root / "AGENTS.md"
        adapter.install(self.root)
        agents.write_text(adapter.DIRECT + "\n" + adapter.read(agents), encoding="utf-8")
        for _ in range(2):
            adapter.install(self.root)
        rules = adapter.read(agents)
        self.assertEqual(rules.count(adapter.direct_block()), 1)
        self.assertNotIn("explicitly delegate", rules)
        context = reload.codex_context(self.root)
        self.assertIn("direct mode", context)
        self.assertIn("ledger", context)
        self.assertNotIn("Lease audit", context)
        adapter.install(self.root, "antigravity")
        self.assertIn("direct mode", adapter.read(self.root / ".agents/rules/game-studio.md"))
        self.assertIn("only for explicit Studio", adapter.read(self.root / ".agents/skills/game-studio/SKILL.md"))

    def test_hybrid_upgrade_reload_and_rollback(self):
        agents = self.root / "AGENTS.md"
        agents.write_text("Keep local rules")
        adapter.install(self.root, mode="direct")
        adapter.install(self.root, mode="hybrid")
        adapter.install(self.root, "antigravity")
        self.assertEqual(adapter.install(self.root)["mode"], "hybrid")
        rules = adapter.read(agents)
        self.assertIn("Keep local rules", rules)
        self.assertIn("individual requests", rules)
        self.assertIn("/goal", rules)
        self.assertEqual(rules.count("hybrid.md"), 1)
        self.assertNotIn(adapter.DIRECT, rules)
        self.assertIn("hybrid mode", reload.codex_context(self.root))
        rule = self.root / ".agents/rules/game-studio.md"
        self.assertIn("hybrid mode", adapter.read(rule))
        self.assertTrue((adapter.ROOT / "skills/game-studio/references/hybrid.md").is_file())
        adapter.install(self.root, mode="direct")
        self.assertIn("direct mode", adapter.read(rule))
        adapter.install(self.root, mode="studio")
        self.assertIn(adapter.coordinator_block().strip(), adapter.read(agents))
        self.assertNotIn("direct mode", adapter.read(rule))

    def test_codex_compact_context(self):
        hooks = self.root / ".codex/hooks.json"
        hooks.parent.mkdir()
        hooks.write_text('{"hooks":{"SessionStart":[{"matcher":"startup","hooks":[]}]}}')
        for _ in range(2):
            adapter.install(self.root)
        start, compact = json.loads(hooks.read_text())["hooks"]["SessionStart"]
        self.assertEqual((start["matcher"], compact["matcher"]), ("startup", "^compact$"))
        context = reload.codex_context(self.root)
        for path in reload.required(self.root, "codex"):
            self.assertIn(adapter.read(path), context)
        self.assertIn("Lease audit", context)

    def test_native_repeated_review_guard(self):
        ledger = adapter.studio()[0]
        con = ledger.connect(self.config.parent)
        with con:
            con.execute("INSERT INTO rows(key,title) VALUES('R','row')")
            con.execute("INSERT INTO tasks(id,row,title,kind,status,created,updated) VALUES(7,'R','t','task','queued','x','x')")
            con.execute("INSERT INTO checks(task,n,text,updated) VALUES(7,1,'check arm','x')")
        for _ in range(3):
            ledger.emit(con, "check", id=7, n=1, action="fail")
        con.close()
        prompt = ("SKILLS: none (local checks)\nCHUNK MODEL: pro; reason: review\nLEDGER: #7\n"
                  "LONG RUNS: none\nBUDGET: 55 tool calls")
        data = {"cwd": str(self.root), "hook_event_name":"PreToolUse", "tool_name":"spawn_agent",
                "tool_input":{"task_name":"task_7_repair", "message":"repair"}}
        result = subprocess.run([sys.executable, reload.__file__, "codex"], input=json.dumps(data),
                                text=True, capture_output=True, check=True)
        self.assertIn("designer ruling", json.loads(result.stdout)["hookSpecificOutput"]["permissionDecisionReason"])
        from types import SimpleNamespace
        args = SimpleNamespace(project=self.root)
        params = {"TypeName":"game-studio-art-owner", "Prompt":prompt}
        call = {"toolCall":{"name":"invoke_subagent", "args":params}}
        self.assertIn("designer ruling", adapter.hook(args, call)["reason"])
        params["Prompt"] += "\nROOT CAUSE: to be ruled by this worker"
        self.assertIn("designer ruling", adapter.hook(args, call)["reason"])
        params["TypeName"] = "game-studio-designer"
        self.assertEqual(adapter.hook(args, call), {})
