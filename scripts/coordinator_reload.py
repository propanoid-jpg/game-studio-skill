"""Restore coordinator instructions after compaction. The cache is disposable, per transcript."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile

import codex_adapter as adapter
import dispatch
import ledger
import migrations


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
        if progress := migrations.context(con):
            status += "\n" + progress
        running = list(con.execute("SELECT id,owner FROM tasks WHERE status='running'"))
    finally:
        con.close()
    audit = adapter.inspect_leases(project, True)
    review = [(x.get("resource", x.get("path")), x.get("owner")) for x in audit["leases"] if x.get("review")]
    return (f"{status}\nLaunch hold: {ledger.on_hold(d)}. Running tasks: {running}. "
            f"Lease audit: {len(audit['leases'])} leases. Review before reuse: {review}. "
            "Reconcile with actual workers before launching. Never auto-release locks.")


def codex_context(project):
    progress = ""
    db = project / ".claude/game-studio/ledger.db"
    if db.is_file():
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
            if active := migrations.context(con):
                progress = "\n" + active
    agents = project / "AGENTS.md"
    mode = adapter.project_mode(adapter.read(agents)) if agents.exists() else "studio"
    if mode == "hybrid":
        return ("Re-read AGENTS.md. Preserve explicit Studio requests and worker assignments. "
                "Resume autonomous goals in hybrid mode. Reconcile native and T3 workers, run refill for the "
                "current goal and explicitly delegate independent work into every free slot before waiting. "
                "Handle individual requests directly." + progress)
    if mode == "direct":
        return ("Re-read AGENTS.md. Preserve any explicit Studio request or worker assignment. "
                "Otherwise continue in direct mode. Check the existing ledger task before resuming." + progress)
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
    return bool(re.fullmatch(r"""\s*(&\s*)?(?:python3?|py)\s+(?:"[^"]*[/\\]ledger\.py"|'[^']*[/\\]ledger\.py'|[\w./:\\-]*ledger\.py)\s+hold(?:\s+--(?:mine|all))?\s*""", command))


def native_launch(con, d, data):
    """A reservation is consumed once, even if a second launch races it."""
    params = data.get("tool_input") or {}
    name = params.get("task_name") or ""
    match = re.match(r"task_(\d+)(?:_|$)", name)
    brief = (params.get("message") or params.get("prompt") or "").rsplit("\nTASK BRIEF\n", 1)[-1]
    task = adapter.studio()[1].brief_features(brief)["task"]
    if match and task and int(match[1]) != task:
        return "Worker name and LEDGER task disagree."
    tid = int(match[1]) if match else task
    scope = dispatch.current(d, data.get("session_id", ""))
    if ledger.on_hold(d):
        return "Worker launches on hold."
    import workspace
    warning = workspace.native_warning(con, d.parents[1], tid, params.get("message") or params.get("prompt") or "")
    if warning:
        return warning
    if not tid:
        return "Reserve in-scope work with ledger.py start ID --execution delegated first." if scope else None
    with con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT t.status,t.agent,r.kind,r.token,r.returned,r.launched FROM tasks t "
                          "LEFT JOIN worker_runs r ON r.task=t.id WHERE t.id=?", (tid,)).fetchone()
        if scope and tid not in dispatch.scope_ids(con, scope):
            return "Outside the active goal. Review the selected scope."
        if row and row[1] not in ("", "codex"):
            return "Task belongs to another coordinator."
        if row and row[0] == "running" and row[2] == "delegated" and row[3] == name and not any(row[4:]):
            con.execute("UPDATE worker_runs SET launched=1 WHERE task=?", (tid,))
        elif scope or re.fullmatch(r"task_\d+_[a-f0-9]{16}", name) or row and row[0] != "queued":
            return "Missing, stale or already used reservation. Inspect the worker and use the exact task_name once."


def dispatch_hook(project, data):
    """No hooks start workers, clear holds or turn stop notifications into proof of exit."""
    d = project / ".claude/game-studio"
    event, session = data.get("hook_event_name"), data.get("session_id", "")
    path = dispatch.session_file(d, session)
    if event in ("UserPromptSubmit", "Interrupt"):
        dispatch.clear(path)
        return
    if event == "PreToolUse" and data.get("tool_name") != "wait_agent":
        params = data.get("tool_input") or {}
        warning = adapter.review_warning(project, params.get("message") or params.get("prompt") or "",
                                         params.get("task_name") or "", params.get("agent_type") or "")
        if not warning:
            with closing(ledger.connect(d, create_ignore=False)) as con:
                warning = native_launch(con, d, data)
        if warning:
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                           "permissionDecisionReason": warning}}
        return
    if event == "SubagentStop":
        # Codex v2 returns task_name at spawn, but may supply an unrelated opaque agent_id here.
        # Signal the parent once, without inferring which worker exited from timing or role.
        if path and path.is_file() and data.get("agent_id") and not data.get("stop_hook_active"):
            path.with_suffix(".wake").touch()
        return {}
    if not path or not path.is_file() or data.get("stop_hook_active") or data.get("permission_mode") == "plan":
        return
    scope = dispatch.current(d, session)
    if not scope or ledger.on_hold(d):
        return
    with closing(sqlite3.connect((d / "ledger.db").as_uri() + "?mode=ro", uri=True, timeout=2)) as con:
        plan = dispatch.plan(con, d, scope)
    wake = path.with_suffix(".wake")
    if wake.is_file():
        wake.unlink(missing_ok=True)
        if event == "PreToolUse" and any(r["kind"] == "delegated" for r in plan["assignments"]):
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                    "permissionDecisionReason": "Check delivered native finals before waiting again. Run ledger.py "
                    "returned NAME for confirmed exits and refill. A stop signal alone does not prove exit."}}
    if not plan["fill"]:
        return
    # A T3 tool's next instruction controls when a pending parent must yield.
    if event == "Stop" and any(r["kind"] == "t3" for r in plan["assignments"]):
        return
    ids = ", ".join(str(r["id"]) for r in plan["fill"])
    reason = (f"Studio goal has {plan['free_slots']} free worker slots. Inspect in-scope tasks {ids}. "
              "Run refill for the same authorised scope. Delegate independent work now, respecting runtime limits, leases and holds. "
              "If none can run, give the concrete blocker and wait. Never add filler checks.")
    if event == "Stop":
        dispatch.clear(path)
        return {"decision": "block", "reason": reason}
    if event == "PreToolUse":
        # One reminder for this candidate set. A genuine conflict may still require waiting.
        if scope.get("waited") == ids:
            return
        ledger.write_atomic(path, json.dumps(dict(scope, waited=ids)))
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                       "permissionDecisionReason": reason}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", choices=["claude", "codex"], help="Read the host hook JSON from stdin")
    args = parser.parse_args()
    data = json.load(sys.stdin)
    root = os.environ.get("CLAUDE_PROJECT_DIR") if args.runtime == "claude" else None
    project = Path(root or data.get("cwd") or ".").resolve()
    if data.get("hook_event_name") == "SessionStart" and data.get("source") == "compact" and (project / ".git").is_file():
        import workspace
        try:
            db = workspace.primary(project) / ".claude/game-studio/ledger.db"
            with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=2)) as con:
                for task, tree in con.execute("SELECT task,path FROM worker_trees WHERE active=1 AND path!=''"):
                    if Path(tree).resolve() == project and (context := migrations.worker_context(con, task)):
                        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}}))
                        break
        except (ValueError, OSError, sqlite3.Error):
            pass  # An unrelated linked tree may have no Studio ledger.
        return
    child_stop = args.runtime == "codex" and data.get("hook_event_name") == "SubagentStop"
    if (data.get("agent_id") and not child_stop) or not adapter.project_config(project):
        return
    if not (project / ".claude/game-studio/ledger.db").is_file():
        return
    if args.runtime == "codex":
        if data.get("hook_event_name") != "SessionStart":
            result = dispatch_hook(project, data)
            if result is not None or data.get("hook_event_name") in ("Stop", "SubagentStop"):
                print(json.dumps(result or {}))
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
