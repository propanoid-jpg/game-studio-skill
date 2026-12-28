"""Restore coordinator instructions after compaction. The cache is disposable, per transcript."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile

import codex_adapter as adapter


def required(project, runtime):
    skill = adapter.ROOT / "skills/game-studio"
    agents = project / "AGENTS.md"
    if runtime == "antigravity" and agents.exists() and adapter.project_mode(adapter.read(agents)) == "hybrid":
        return [agents, skill / "references/hybrid.md"]
    paths = [skill / "SKILL.md", skill / "templates/worker-brief.md"]
    if runtime != "claude":
        paths.append(skill / "references" / (runtime + ".md"))
    config = adapter.project_config(project)
    if config:
        paths.append(config)
    return paths


def reconcile(project):
    ledger, _ = adapter.studio()
    d = project / ".claude/game-studio"
    db = d / "ledger.db"
    if not db.exists():
        raise ValueError("No live ledger. Restore the project ledger before launching workers.")
    con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
    try:
        ledger.prepare_reader(con)
        status = ledger.status_line(con)
        running = list(con.execute("SELECT id,owner FROM tasks WHERE status='running'"))
    finally:
        con.close()
    audit = adapter.inspect_leases(project, True)
    review = [(x.get("resource", x.get("path")), x.get("owner")) for x in audit["leases"] if x.get("review")]
    return (f"{status}\nLaunch hold: {ledger.on_hold(d)}. Running tasks: {running}. "
            f"Lease audit: {len(audit['leases'])} leases. Review before reuse: {review}. "
            "Reconcile with actual workers before launching. Never auto-release locks.")


def codex_context(project):
    agents = project / "AGENTS.md"
    mode = adapter.project_mode(adapter.read(agents)) if agents.exists() else "studio"
    if mode == "hybrid":
        return ("Re-read AGENTS.md. Preserve explicit Studio requests and worker assignments. "
                "Resume autonomous goals in hybrid mode from the roadmap and live ledger. "
                "Handle individual requests directly.")
    if mode == "direct":
        return ("Re-read AGENTS.md. Preserve any explicit Studio request or worker assignment. "
                "Otherwise continue in direct mode. Check the existing ledger task before resuming.")
    sections = [f"## {p}\n{adapter.read(p)}" for p in required(project, "codex")]
    return "\n\n".join(["Game Studio coordinator reload after compression.", *sections, reconcile(project)])


def scan(transcript, cache, runtime, paths):
    # Use byte offsets, never consume an unfinished JSONL record. Rebuild on replacement or truncation.
    stat = transcript.stat()
    key = [stat.st_dev, stat.st_ino, runtime]
    try:
        state = json.loads(cache.read_text(encoding="utf-8"))
        if state["key"] != key or state["offset"] > stat.st_size:
            state = {}
    except (OSError, ValueError, KeyError, TypeError):
        state = {}
    with transcript.open("rb") as stream:
        stream.seek(state.get("offset", 0))
        while raw := stream.readline():
            if not raw.endswith(b"\n"):
                break
            state.update(key=key, offset=stream.tell())
            if not state.get("pending") and b"CHECKPOINT" not in raw and b"compact_boundary" not in raw:
                continue
            row = json.loads(raw)
            if ((runtime == "antigravity" and row.get("type") == "CHECKPOINT" and row.get("source", "SYSTEM") == "SYSTEM")
                    or (runtime == "claude" and row.get("type") == "system" and row.get("subtype") == "compact_boundary")):
                state.update(pending=True, ranges={}, calls={})
                continue
            if not state.get("pending"):
                continue
            if runtime == "claude":
                result = row.get("toolUseResult")
                if (not isinstance(result, dict) or result.get("type") != "text" or row.get("isSidechain")
                        or any(isinstance(c, dict) and c.get("is_error") for c in row.get("message", {}).get("content", []))):
                    continue
                f = result.get("file") or {}
                if not isinstance(f, dict) or not f.get("content"):
                    continue
                name = f.get("filePath")
                start = f.get("startLine", 1)
                end = start + f.get("numLines", 0) - 1
            else:
                step = row.get("step_index", 0)
                for n, call in enumerate(row.get("tool_calls") or [], 1):
                    if call.get("name") == "read_file":
                        state["calls"][str(step+n)] = adapter.agy_arg(call["args"].get("Path"))
                name = state["calls"].pop(str(step), None)
                if not name or row.get("status") != "DONE" or row.get("type") != "GENERIC":
                    continue
                span = re.search(r"^Showing lines (\d+)-(\d+) of \d+\r?\n.", row.get("content", ""), re.M | re.S)
                if not span:
                    continue  # Partial byte previews are not complete line reads.
                start, end = map(int, span.groups())
            if name and Path(name) in paths:
                state["ranges"].setdefault(str(Path(name)), []).append([start, end])
    return state


def guard(project, data, runtime, launch):
    transcript = Path(data.get("transcriptPath") or data.get("transcript_path") or "")
    if not transcript.is_file():
        return "Game Studio cannot verify coordinator reload. Restore access to the session transcript."
    paths = required(project, runtime)
    token = hashlib.sha256(str(transcript).encode()).hexdigest()[:24]
    directory = project / ".claude/game-studio"
    directory.mkdir(exist_ok=True, parents=True)
    cache = directory / ("ledger.db.reload-" + token)
    try:
        state = scan(transcript, cache, runtime, paths)
        reason = None
        if state.get("pending"):
            missing = []
            for path in paths:
                line = 1
                for lo, hi in sorted(state["ranges"].get(str(path), [])):
                    if lo > line:
                        break
                    line = max(line, hi + 1)
                total = len(adapter.read(path).splitlines())
                if line <= total:
                    missing.append(f"{path} (lines {line}-{total})")
            if missing:
                tool = "read_file" if runtime == "antigravity" else "Read"
                reason = (f"Game Studio context compressed. Use {tool} in chunks of up to 80 lines "
                          "to read all remaining lines before continuing. Partial byte previews do not count.\n"
                          + "\n".join(missing))
            elif launch:
                reason = "Reload verified. Review the fresh ledger and lease audit below, then retry.\n" + reconcile(project)
                state.update(pending=False, ranges={})
        with tempfile.NamedTemporaryFile(mode="w", dir=directory, prefix="ledger.db.reload-", delete=False) as tmp:
            json.dump(state, tmp)
        os.replace(tmp.name, cache)
        return reason
    except (OSError, ValueError, sqlite3.Error) as exc:
        return f"Cannot verify coordinator reload: {exc}"


def emergency(command):
    return bool(re.fullmatch(r"""\s*(&\s*)?(?:python3?|py)\s+(?:"[^"]*[/\\]ledger\.py"|'[^']*[/\\]ledger\.py'|[\w./:\\-]*ledger\.py)\s+hold(?:\s+--mine)?\s*""", command))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", choices=["claude", "codex"], help="Read the host hook JSON from stdin")
    args = parser.parse_args()
    data = json.load(sys.stdin)
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".").resolve()
    if data.get("agent_id") or not adapter.project_config(project):
        return
    if not (project / ".claude/game-studio/ledger.db").is_file():
        return
    if args.runtime == "codex":
        if data.get("hook_event_name") == "PreToolUse":
            params = data.get("tool_input", {})
            warning = adapter.review_warning(project, params.get("message") or params.get("prompt") or "",
                                             params.get("task_name") or "", params.get("agent_type") or "")
            if warning:
                print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                    "permissionDecision": "deny", "permissionDecisionReason": warning}}))
            return
        if data.get("source") != "compact":
            return
        try:
            context = codex_context(project)
            if len(context) > 200000:
                raise ValueError("Studio reload exceeds the configured hook context limit.")
        except (OSError, ValueError, sqlite3.Error) as exc:
            print(json.dumps({"continue": False, "stopReason": str(exc)}))
            return
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}}))
        return
    tool = data.get("tool_name")
    if tool in ("Bash", "PowerShell") and emergency(data.get("tool_input", {}).get("command", "")):
        return
    reason = guard(project, data, "claude", tool in ("Task", "Agent"))
    if reason:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                               "permissionDecisionReason": reason}}))


if __name__ == "__main__":
    main()
