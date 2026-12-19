#!/usr/bin/env python3
"""Smoke test: does a worker role load the skill its brief names, as its first action?

Runs each role headless from THIS checkout (claude --plugin-dir), in an empty temp folder, with a
tiny read-only brief. No studio session, ledger or project is needed. Costs a few cents per role.

Usage: python scripts/smoke_skills.py [role ...] [--model haiku]     (default roles: three of them)
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = "game-studio:godot-ui"
BRIEF = f"""You are a fresh worker on a smoke-test project (workspace root: the current folder, which is empty).
SKILLS: {SKILL} (HUD layout)  <- FIRST ACTION: load each with the Skill tool, before any other call
BUDGET: about 3 tool calls
GOAL: Name the container node you would use to stack three health bars vertically in a HUD.
OWNED FILES: none. Change no file and run no command. Reply with one sentence and stop."""


def run(role, model):
    cmd = [shutil.which("claude"), "--plugin-dir", str(ROOT), "--agent", "game-studio:" + role, "-p",
           "--output-format", "stream-json", "--verbose"] + (["--model", model] if model else [])
    with tempfile.TemporaryDirectory() as cwd:  # the brief goes on stdin: it has newlines
        out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", input=BRIEF).stdout
    calls = []
    for line in out.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        content = (event.get("message") or {}).get("content") if event.get("type") == "assistant" else None
        for part in content if isinstance(content, list) else []:
            if part.get("type") == "tool_use":
                calls.append(part["name"] + (":" + part["input"].get("skill", "") if part["name"] == "Skill" else ""))
    ok = bool(calls) and calls[0] == "Skill:" + SKILL
    print(("PASS" if ok else "FAIL"), role.ljust(16), "calls:", calls or "none")
    return ok


def main():
    from cli import Parser
    parser = Parser(description=__doc__)
    parser.add_argument("--model", help="override the installed model")
    parser.add_argument("roles", nargs="*", help="installed game-studio role names")
    args = parser.parse_args()
    roles = args.roles or ["feature-dev", "balance", "visual-review"]
    if not all([run(role, args.model) for role in roles]):
        sys.exit("Check Claude authentication, role installation and the first Skill call before retrying.")


if __name__ == "__main__":
    import cli
    sys.exit(cli.run(main))
