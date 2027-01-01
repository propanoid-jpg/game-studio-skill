#!/usr/bin/env python3
"""Light Claude Code hooks for Hybrid mode (hook JSON on stdin).

`codex_adapter.py install --runtime claude` registers this file in the project's .claude/settings.json. It
- refuses a worker launch while launches are on hold;
- refuses an engine run while the project's engine cap is reached;
- logs worker launches, worker stops and engine runs for the dashboard and the estimates.
It never asks for delegation, judges a brief or keeps a turn open. While the full plugin is enabled in the
project it stays silent, because the plugin's own hooks do this work.
"""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def plugin_enabled(root):
    on = False
    for name in ("settings.json", "settings.local.json"):
        try:
            plugins = json.loads((root / ".claude" / name).read_text(encoding="utf-8")).get("enabledPlugins") or {}
        except (OSError, ValueError, AttributeError):
            continue
        on = next((bool(v) for k, v in plugins.items() if k.split("@")[0] == "game-studio"), on)
    return on


def worker(data):
    """The role of a studio worker launch, '' for any other subagent. A general agent counts when its brief
    names a ledger task."""
    tool_input = data.get("tool_input") or {}
    role = str(tool_input.get("subagent_type") or "general-purpose")
    if role.startswith("game-studio-"):
        return role.removeprefix("game-studio-")
    return role if re.search(r"^\s*LEDGER:.*\btask\s+#?\d+", str(tool_input.get("prompt", "")), re.M) else ""


def shell(event, data, root):
    import run_guard
    if reason := run_guard.from_hook(data, root):
        import gate
        gate.say(event, reason, True)
    command = str((data.get("tool_input") or {}).get("command", ""))
    import codex_adapter
    if re.fullmatch(r"(?is)\s*(?:echo (?:idle|wait|waiting|w)|(?:sleep|Start-Sleep(?: -Seconds)?) +\d+"
                    r"(?:\s*(?:;|&&)\s*(?:tail|Get-Content|cat) [^;&|\n]+)?)\s*", command):
        import gate
        gate.say(event, "Use the job's completion notification or one blocking job wait. For a shared slot "
                 "use codex_adapter.py wait --project . --resource NAME or --engine. Recheck before claiming.", False)
    log = re.fullmatch(r"(?i)\s*(?:cat|Get-Content)\s+[\"']?([^;&|\n]+\.(?:log|jsonl))[\"']?\s*", command)
    if log:
        import evidence
        try:
            path = evidence.local(root.resolve(), log[1])
            if path.is_file() and path.stat().st_size > 16384:
                import gate
                gate.say(event, "Keep the full output on disk. Use evidence.py summary PATH or a focused slice first. "
                         "Verify the exit status and original evidence before accepting.", False)
        except (OSError, ValueError, RuntimeError):
            pass
    limits = codex_adapter.engine_caps(codex_adapter.project_text(root))
    names = [x for x in (limits["engine_process"], limits["engine_launchers"]) if x]
    if not names or not re.search("|".join(names), command, re.I):
        return
    os.environ["CLAUDE_PLUGIN_OPTION_ENGINE_PROCESS"] = limits["engine_process"]
    os.environ["CLAUDE_PLUGIN_OPTION_ENGINE_LAUNCHERS"] = limits["engine_launchers"]
    import gate
    if not gate.engine_run(command):
        return
    cap = limits["max_engine_runs"]
    if cap and limits["engine_process"]:
        count = codex_adapter.engine_runs(limits["engine_process"])
        if count >= cap:
            gate.say(event, f"game-studio: {count} engine runs are live (cap {cap} across all workers). Wait for a free "
                     "slot in one blocking command that returns on that condition, then repeat this call. Never kill "
                     "processes you did not start.", True)
    gate.engine_started(data, root, command)


def main():
    data = json.loads(sys.stdin.read() or "{}")
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd())
    if not (root / ".claude/game-studio").is_dir() or plugin_enabled(root):
        return
    event, tool = data.get("hook_event_name") or "PreToolUse", data.get("tool_name", "")
    if event == "PreToolUse" and tool in ("Bash", "PowerShell"):
        shell(event, data, root)
    elif tool in ("Agent", "Task") and not data.get("agent_id") and worker(data):
        import gate
        import ledger
        if event == "PostToolUse":
            gate.worker_started(data, worker(data), str(data["tool_input"].get("prompt", "")), root)
        elif ledger.on_hold(root / ".claude/game-studio"):
            gate.say(event, "game-studio: launch refused. Launches are on hold: the user paused the work or said to "
                     "stop. Finish or requeue what runs and report. Only the user's word to resume lifts it "
                     "(ledger.py hold --off).", True)
        elif event == "PreToolUse":
            import codex_adapter
            prompt = str(data["tool_input"].get("prompt", ""))
            warning = codex_adapter.capture_warning(prompt)
            if not warning:
                import estimate
                tid = estimate.brief_features(prompt)["task"]
                import workspace
                if tid or workspace.enabled(root) or data["tool_input"].get("model") or worker(data) == "designer":
                    con = gate.open_ledger(root)
                    if con is not None:
                        try:
                            warning = codex_adapter.claude_warning(
                                root, con, tid, worker(data), data["tool_input"].get("model"), prompt)
                            if not warning:
                                warning = workspace.native_warning(con, root, tid, prompt) or codex_adapter.batch_warning(
                                    root, con, tid, prompt, reserved=workspace.enabled(root))
                        finally:
                            con.close()
            if warning:
                gate.say(event, warning, True)
    elif event == "SubagentStop" and data.get("agent_id"):
        import gate
        start = gate.start_event(root / ".claude/game-studio", str(data["agent_id"]))
        if start:
            gate.worker_stopped(data, root, start["role"], start)


if __name__ == "__main__":
    if sys.argv[1:] in (["--help"], ["-h"]):
        print(__doc__)
        sys.exit(0)
    try:
        main()
    except SystemExit:
        raise
    except Exception:  # a broken hook must never stop the work
        sys.exit(0)
