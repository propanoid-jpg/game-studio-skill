#!/usr/bin/env python3
"""Print one sentence when a returning worker never loaded a skill its brief named.

stdin: the UserPromptSubmit hook JSON of the main session. The worker's transcript is
<transcript_path without .jsonl>/subagents/agent-<task-id>.jsonl; its first entry is the brief.
Prints nothing when it cannot tell. The sentence has no quotes or backslashes (it goes into JSON).
"""
import json
import re
import sys
from pathlib import Path


def main():
    data = json.loads(sys.stdin.read() or "{}")
    ids = re.findall(r"<task-id>([A-Za-z0-9]+)</task-id>", str(data.get("prompt", "")))
    base = Path(str(data.get("transcript_path", ""))).with_suffix("") / "subagents"
    missed = []
    for agent in dict.fromkeys(ids):
        path = base / f"agent-{agent}.jsonl"
        if not path.is_file():
            continue
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        brief = json.loads(lines[0]).get("message", {}).get("content", "") if lines else ""
        if not isinstance(brief, str):
            brief = " ".join(part.get("text", "") for part in brief if isinstance(part, dict))
        line = re.search(r"^\s*SKILLS:(.*)$", brief, re.M)
        named = set(re.findall(r"[A-Za-z0-9_-]+:[A-Za-z0-9_-]+", line.group(1))) if line else set()
        loaded = set(re.findall(r'"name":\s*"Skill",\s*"input":\s*\{"skill":\s*"([^"]+)"', "\n".join(lines)))
        missed += sorted(named - loaded)
    if missed:
        names = re.sub(r"[^A-Za-z0-9_:,. -]", "", ", ".join(dict.fromkeys(missed)))
        print(f"This worker never loaded {names}, named on its brief's SKILLS line: review its work against "
              "that skill, and say so in the next brief for this task.")


if __name__ == "__main__":
    if sys.argv[1:] in (["--help"], ["-h"]):
        print(__doc__)
        sys.exit(0)
    try:
        main()
    except Exception:  # a hook must never break the session
        pass
