"""Optional mm CLI provider. No shell input, project scripts or user-supplied executable."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys


def sources(project, git):
    roots = ("mm", "tools", "rust", "audio/registry")
    extensions = {".gd", ".gdscript", ".gdshader", ".gdshaderinc", ".tscn", ".tres", ".godot",
                  ".gdextension", ".cfg", ".csv", ".json", ".toml", ".rs", ".py", ".sh",
                  ".ps1", ".js", ".ts", ".cs", ".c", ".cpp", ".h", ".hpp", ".ron"}
    for path in set(git(project, "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                        "--", *roots).split("\0")):
        local = project / path
        if local.suffix.lower() not in extensions or not local.exists():
            continue
        if not local.is_file() or local.is_symlink() or not local.resolve().is_relative_to(project):
            sys.exit(f"Unsafe migration input {path}")
        yield path


def rules(project):
    path = project / "tools/mm/retired.txt"
    return set(path.read_text(encoding="utf-8").splitlines()) if path.is_file() else set()


def production(path):
    return path.startswith(("mm/scripts/", "mm/scenes/", "mm/data/", "rust/crates/", "tools/")) and "/tests/" not in path


def case(text):
    glob, _, test = text.partition("=")
    if (not glob or not re.fullmatch(r"test_\w+(?: [a-zA-Z_]\w*=[\w.,:/+-]+)*", test)
            or test.split()[0] == "test_parse_all"):
        sys.exit("Use --case 'glob=test_name [key=value ...]' for one focused behavior.")
    return [glob, test]


def mm(project, reason, *args, payload=None):
    executable = shutil.which("mm", path=os.environ.get("PATH", ""))
    if not executable or Path(executable).resolve().is_relative_to(project):
        raise ValueError("Install mm outside the project before verification.")
    run = subprocess.run([executable, "--reason", reason, *args, "--json"], cwd=project, capture_output=True,
                         input=json.dumps(payload).encode() if payload is not None else b"")
    if run.returncode:
        raise ValueError((run.stderr or run.stdout).decode(errors="replace")[:1200])
    data = json.loads(run.stdout)
    if not data.get("ok") or "result" not in data:
        raise ValueError("No successful mm result.")
    return data["result"]


def audit(project, plan):
    if not plan.get("parse") or set(plan["proof"]) != set(plan["tests"]) or not plan["tests"]:
        raise ValueError("Focused tests or project check missing. Run mm migration verify.")
    result = mm(project, "confirm the current inputs and original evidence for each behavior",
                "migration", "audit", payload={"parse": plan["parse"], "proof": plan["proof"]})
    if result != {"valid": True}:
        raise ValueError("Migration evidence rejected.")


def validate(project, plan):
    try:
        audit(project, plan)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"Migration not verified: {exc}")


def verify(project, plan):
    plan["proof"] = {}
    plan.pop("parse", None)
    mm(project, "reject retired references and project policy violations", "project", "static", "--all")
    gate = mm(project, "check project scripts and shaders before focused execution", "project", "check")
    if not gate.get("shaders") or gate.get("foreign_in_flight"):
        raise ValueError("A clean project check is required.")
    plan["parse"] = mm(project, "bind verification to current project inputs", "cache", "explain", "parse")["key"]
    steps = [["test", *test.split()] for test in plan["tests"]]
    rows = mm(project, "exercise the distinct affected behavior paths together", "batch", "-", payload=steps)
    if not isinstance(rows, list) or len(rows) != len(steps):
        raise ValueError("Incomplete focused batch.")
    for test, row in zip(plan["tests"], rows):
        if not row.get("dir") or not row.get("cache", {}).get("key") or not row.get("summary"):
            raise ValueError("Missing test evidence for " + test)
        plan["proof"][test] = {k: row[k] for k in ("dir", "cache", "shards", "summary") if k in row}
    audit(project, plan)
