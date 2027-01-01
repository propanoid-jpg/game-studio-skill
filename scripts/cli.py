"""Shared command discovery for studio CLIs. Hook stdout stays reserved for the host."""
import argparse
import difflib
import sqlite3
import subprocess
import sys

LEDGER = {
    "migration": "migration status 42",
    "refill": "refill --goal 42  |  refill --row MAP --row UI  |  refill --clear",
    "reserve": "reserve 42=feature-dev 43=ui-dev  (native Codex workers only)",
    "returned": "returned task_42_0123456789abcdef  (after confirmed native worker exit)",
    "focus": "focus 42 43  |  focus --row MAP --limit 4  |  focus 42 --changed tower.glb --affected 2",
    "init": "init", "status": "status", "show": "show 42", "whoami": "whoami",
    "hold": "hold (inspect)  |  hold --mine  |  hold --all  |  hold --mine --off  |  hold --all --off",
    "dump": "dump", "audit": "audit evidence", "snapshot": 'snapshot -m "Reviewed milestone"',
    "row": 'row add MAP "Town map"  |  row import rows.tsv  |  row list --open  |  row milestone Alpha MAP',
    "milestone": 'milestone list  |  milestone close "Act I"  |  milestone reopen "Act I"',
    "add": 'add "Fix map" --row MAP --check "Town map opens from every gate"',
    "finding": 'finding "Gate hides map" --from 42 --sev S1 --evidence evidence/gate.png --check "Map visible under gate menu"',
    "check": 'check list 42  |  check add 42 "Map opens from every gate"  |  check pass 42 1 --evidence evidence/map.png  |  check fail 42 1 --note "Gate hides map"  |  check invalidate 42 2 --note "Camera moved"  |  check replace 42 1 "Map opens at both new gates" --why "Map changed"',
    "stage": 'stage 42 43 --for 44 --note "Menu changes ready for combined checks"  (44 planned with --after 42,43)',
    "start": "start 42 --owner feature-dev", "done": "done 42 --evidence evidence/map.png",
    "requeue": 'requeue 42 --note "Fix gate clipping"', "block": 'block 42 --for access --note "Requires user account access"',
    "defer": 'defer 42 --user "DATE and exact user instruction"', "assign": "assign 42 --to codex  |  assign 42 --off",
    "pri": "pri 42 0", "reword": 'reword 42 --title "Fix gate map" --why "Missing gate name"',
    "dep": 'dep 42 --after 31,32 --why "Needs gate layout"  |  dep 42 --drop 31',
    "rewire": "rewire 31 32", "nice": "nice 42", "confirm": "confirm 42 --by 43",
    "dup": "dup 42 --of 41", "move": "move 42 --row MAP", "list": "list --row MAP --all", "next": "next 3",
}

ADAPTER = {
    "install": ("Generate runtime roles and rules", "install --project . --runtime antigravity"),
    "brief": ("Compose one filled worker brief", "brief --project . --role feature-dev --tier medium --task-name task_42 --task-file brief.md"),
    "preflight": ("Check disk, worker and engine capacity", "preflight --project ."),
    "hook": ("Runtime hook for the configured project", "hook --project ."),
    "review": ("Run the configured external reviewer", "review --project . --role qa --task-file brief.md --out verdict.md"),
    "runs": ("Import finished Antigravity workers", "runs --project . --brain BRAIN_DIR --root CONVERSATION_ID"),
    "lease": ("Inspect locks before claiming resources", "lease list --project .  |  lease audit --project .  |  lease claim --project . --resource slot --owner task_42 --task 42  |  lease release --project . --resource slot --owner task_42"),
    "wait": ("Wait once for a lease or engine slot without claiming it", "wait --project . --resource blender:slot_a --task 42 --timeout 240  |  wait --project . --engine"),
}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        if "invalid choice:" in message and " (choose from" in message:
            value = message.split("invalid choice: ")[1].split(" (choose from")[0].strip("'")
            choices = message.split(" (choose from ")[-1].rstrip(")").replace("'", "").split(", ")
            near = difflib.get_close_matches(value, choices, n=1)
            if near:
                message += f". Did you mean {near[0]}?"
        super().error(f"{message}\nRun {self.prog} --help for syntax and examples.")


def run(main):
    try:
        return main()
    except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError, SystemExit) as exc:
        if isinstance(exc, SystemExit) and not isinstance(exc.code, str):
            raise
        from pathlib import Path
        tool = Path(sys.argv[0]).name
        cmd = sys.argv[1] if len(sys.argv) > 1 else ""
        commands = LEDGER if tool == "ledger.py" else ADAPTER if tool == "codex_adapter.py" else {}
        usage = tool + (" " + cmd if cmd in commands else "")
        print(str(exc), file=sys.stderr)
        if isinstance(exc, sqlite3.Error):
            print("Check ledger.py status and wait for active writers. Preserve ledger.db and ledger.sql.", file=sys.stderr)
        elif isinstance(exc, OSError):
            print("Verify the project root, file path and permissions before retrying.", file=sys.stderr)
        print(f"Run {usage} --help for usage. Check for partial changes before retrying.", file=sys.stderr)
        return 1
