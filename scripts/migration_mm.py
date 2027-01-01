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


class BatchFailure(ValueError):
    def __init__(self, message, result):
        super().__init__(message)
        self.result = result


def mm(project, reason, *args, payload=None):
    executable = shutil.which("mm", path=os.environ.get("PATH", ""))
    if not executable or Path(executable).resolve().is_relative_to(project):
        raise ValueError("Install mm outside the project before verification.")
    run = subprocess.run([executable, "--reason", reason, *args, "--json"], cwd=project, capture_output=True,
                         input=json.dumps(payload).encode() if payload is not None else b"")
    if run.returncode:
        message = (run.stderr or run.stdout).decode(errors="replace")[:1200]
        if args[0] == "batch":
            try:
                reply = json.loads(run.stdout)
            except ValueError:
                reply = {}
            if isinstance(reply, dict) and isinstance(reply.get("result"), dict):
                raise BatchFailure(reply.get("error") or message, reply["result"])
        raise ValueError(message)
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


def retain(plan):
    """Move results to pending review. Candidates can never satisfy acceptance."""
    plan.pop("verification", None)
    plan.setdefault("candidates", {}).update(plan["proof"])
    plan["proof"] = {}
    plan.pop("verified_at", None)
    plan.pop("parse", None)


def record(plan, test, row):
    if not isinstance(row, dict) or not row.get("dir") or not row.get("cache", {}).get("key") or not row.get("summary"):
        raise ValueError("Missing test evidence for " + test)
    plan["proof"][test] = {k: row[k] for k in ("dir", "cache", "shards", "summary") if k in row}


def verify(project, plan):
    retain(plan)
    mm(project, "reject retired references and project policy violations", "project", "static", "--all")
    gate = mm(project, "check project scripts and shaders before focused execution", "project", "check")
    if not gate.get("shaders") or gate.get("foreign_in_flight"):
        raise ValueError("A clean project check is required.")
    plan["parse"] = mm(project, "bind verification to current project inputs", "cache", "explain", "parse")["key"]
    previous = {t: plan["candidates"][t] for t in plan["tests"] if t in plan["candidates"]}
    if previous:
        selected = mm(project, "identify prior cases with matching inputs and intact logs",
                      "migration", "reusable", payload=previous)
        if not isinstance(selected.get("retained"), list) or not set(selected["retained"]).issubset(previous):
            raise ValueError("Invalid reviewed case list.")
        plan["proof"].update({t: previous[t] for t in selected["retained"]})
    plan.pop("candidates")
    missing = [t for t in plan["tests"] if t not in plan["proof"]]
    plan["verification"] = {"retained": list(plan["proof"]), "requested": missing}
    if missing:
        steps = [["test", *test.split()] for test in missing]
        try:
            rows = mm(project, "exercise only outstanding behavior paths together", "batch", "-", payload=steps)
        except BatchFailure as exc:
            states, results = exc.result.get("steps"), exc.result.get("results")
            if (isinstance(states, list) and isinstance(results, list) and len(states) == len(missing)
                    and all(isinstance(s, dict) and s.get("step") == i for i, s in enumerate(states, 1))):
                completed = [t for t, s in zip(missing, states) if s.get("status") == "completed"]
                if len(completed) == len(results):
                    for test, row in zip(completed, results):
                        record(plan, test, row)
            raise
        if not isinstance(rows, list) or len(rows) != len(steps):
            raise ValueError("Incomplete focused batch.")
        for test, row in zip(missing, rows):
            record(plan, test, row)
    audit(project, plan)
