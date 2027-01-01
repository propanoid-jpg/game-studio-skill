"""PreToolUse admission for expensive checks in assigned Git worktrees.

Recognize normal shell commands, including common wrappers and command chains.
Shell hooks cover visible commands only. Arbitrary script internals remain outside their scope.
"""
from contextlib import closing
import json
from pathlib import Path
import re
import shlex
import sqlite3
import sys
import time


def statements(command):
    # Keep quoted reasons and search strings intact. Do not execute the shell.
    lexer = shlex.shlex(command.replace("\\", "/"), posix=True, punctuation_chars=";&|()\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    row = []
    try:
        for token in lexer:
            if token and not token.strip(";&|()\n"):
                if row:
                    yield row
                    row = []
            else:
                row.append(token)
    except ValueError:
        # A here-document or PowerShell here-string may contain unmatched quotes.
        pass
    if row:
        yield row


def invocation(row):
    while row:
        name = row[0].rsplit("/", 1)[-1].lower().removesuffix(".exe")
        if name in ("env", "command", "time", "exec", "call", "do", "then", "start-process", "-filepath"):
            row = row[1:]
        elif name == "timeout" and len(row) > 1:
            row = row[2:]
        elif re.match(r"^(?:\$[\w:]+|[a-zA-Z_]\w*)=", row[0]):
            row = row[1:]
        else:
            return name, row[1:]
    return "", []


def actions(command):
    """Return required rights, independently per operation. 'edit' is a local predicate."""
    for row in statements(command):
        name, args = invocation(row)
        if not name:
            continue
        if any(a.endswith("workspace.py") for a in args) and "authorize" in args:
            yield {"director"}
        if name in ("bash", "sh", "pwsh", "powershell", "cmd"):
            if len(args) >= 2 and args[0].lower() in ("-c", "-lc", "-command", "/c"):
                yield from actions(" ".join(args[1:]))
            elif args and re.search(r"(?i)(?:test|check|prove|verify|build|capture|sweep)", args[0]):
                yield {"edit", "suite"}
            continue
        if name in ("cd", "pushd", "set-location", "push-location"):
            continue
        if any(x in ("--help", "-h", "--dry-run", "--validate-only") for x in args):
            continue
        if (name in ("mm", "$mm", "$env:mm_cli_exe", "$mm_cli_exe")
                or name.startswith("$") and ("--reason" in args or
                    args[:1] in (["test"], ["project"], ["batch"], ["self"], ["rust"], ["capture"]))):
            if "--reason" in args:
                i = args.index("--reason")
                del args[i:i+2]
            args = [a for a in args if a != "--json"]
            if args[:2] == ["job", "start"]:
                args = args[2:]
                if args[:1] == ["--"]:
                    args = args[1:]
            if "--fresh" in args and args[:1] in (["test"], ["capture"], ["project"], ["batch"], ["asset"]):
                yield {"fresh"}
            if args[:2] == ["self", "update"]:
                yield {"private-cli"} if "--check" in args else {"install"}
            elif args[:2] == ["rust", "build"] and "--check" not in args:
                yield {"edit", "native"}
            elif args[:2] == ["rust", "test"]:
                filters = args[args.index("--")+1:] if "--" in args else []
                focused = any(x and not x.startswith("-") and not x.endswith("::") and not x.isdigit()
                              for x in filters)
                yield {"edit"} if focused else {"edit", "suite"}
            elif args[:2] == ["rust", "verify"] and args[2:3] != ["plan"]:
                yield {"edit", "suite"} if "nightly" in args else {"edit"}
            elif (args[:1] in (["play"], ["capture"], ["test"], ["batch"]) or
                  args[:2] in (["project", "check"], ["asset", "capture"], ["rust", "kani"],
                               ["world", "capture"], ["visual", "capture"])):
                yield {"edit"}
            elif args[:1] == ["exec"] and "--" in args:
                after = args[args.index("--")+1:]
                if after and after[0] in ("-c", "-lc"):
                    yield from actions(" ".join(after[1:]))
                elif after and re.search(r"(?i)(?:test|check|prove|verify|build|capture|sweep).*\.(py|sh|ps1)$", after[0]):
                    yield {"edit", "suite"}
        elif name == "cargo":
            args = [s for s in args if not s.startswith("+")]
            if args[:1] in (["test"], ["nextest"], ["bench"]):
                # --lib render_bridge:: still runs the entire module.
                specific = ("--test" in args or any("::" in t and not t.endswith("::") for t in args))
                broad = "--workspace" in args or "--all" in args or any(t.endswith("::") for t in args)
                yield {"edit"} if specific and not broad else {"edit", "suite"}
            elif args[:1] in (["build"], ["run"], ["kani"]):
                yield {"private-cli"} if re.search(r"tools/mm(?:/|$)|(?:-p|--package)\s+mm\b", " ".join(args)) else {"edit"}
        elif name.startswith("godot"):
            yield {"edit"}
        elif name in ("pytest", "python", "python3", "py"):
            if any(re.search(r"(?:^|/)\$\{?\w+\}?\.py$", a) for a in args):
                yield {"edit", "suite"}
            elif name == "pytest" or "pytest" in args or "unittest" in args:
                yield {"edit"} if any("test_" in a for a in args) else {"edit", "suite"}
            elif any(re.search(r"(?i)(?:^|/)(test_[^/]+|run_tests|verify|prove)\.py$", a) for a in args):
                yield {"edit", "suite"} if any("run_tests.py" in a for a in args) else {"edit"}


def linked_root(start):
    for tree in (start, *start.parents):
        if (tree / ".git").is_file():
            return tree
        if (tree / ".git").is_dir():
            break


def changed(tree, info, native=False):
    import workspace
    # Include saved checkpoints, staged changes, deletions and new owned files.
    def relevant(path):
        if not workspace.owns(info["owned"], path):
            return False
        p = path.lower()
        if native and not p.startswith("rust/"):
            return False
        return not (p.startswith(("docs/", "tests/", "mm/tests/", "rust/proofs/", "tools/rust_validation/"))
                    or "/tests/" in p or p.endswith((".md", ".uid", ".patch", ".diff", ".txt"))
                    or Path(p).name.startswith(("test_", "capture_")))
    names = workspace.git(tree, "diff", "--name-only", "--no-renames", "-z", info["base"], "--")
    if any(relevant(p) for p in workspace.paths(names)):
        return True
    names = workspace.git(tree, "ls-files", "-z", "--others", "--exclude-standard")
    return any(relevant(p) for p in workspace.paths(names))


def check_tree(tree, required):
    import workspace
    project = workspace.primary(tree)
    db = project / ".claude/game-studio/ledger.db"
    if not db.is_file() or not workspace.enabled(project):
        return
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=2)) as con:
        con.execute("BEGIN")
        rows = con.execute("SELECT task,path FROM worker_trees WHERE active=1 AND released=0 AND integrated=''")
        task = next((tid for tid, path in rows if path and Path(path).resolve() == tree), None)
        if task is None:
            return
        info = workspace.get(con, task)
        workspace.live(con, task, info["token"])
    grants = set(info.get("allow_run", ()))
    if "director" in required:
        return "Only the director may extend a live assignment."
    if "install" in required:
        return "Only the director can replace the shared CLI."
    for key, explanation in (
        ("integration", "Patch applicability ends at source review and git apply --check. Leave candidate runs to the integrator."),
        ("suite", "Select an affected test or proof. A whole module, suite or opaque verification wrapper needs an assignment."),
        ("private-cli", "Use installed mm. Report an actual compiler mismatch to the director before building a private CLI."),
        ("fresh", "Reuse valid results. For a required uncached run identify the invalid evidence."),
    ):
        if key in required and key not in grants:
            return explanation + " Missing assignment: --allow-run " + key + "."
    if "poll" in required:
        return "Use the job notification or one blocking job wait instead of sleeping and rereading output."
    if "edit" in required and not grants.intersection({"baseline", "integration"}) and not changed(tree, info, "native" in required):
        return ("No relevant owned implementation change since the assigned base. Inspect source, static checks and saved evidence first. "
                "A required pre-edit measurement needs --allow-run baseline from the director.")


def redundant(cwd, command, session):
    """Bounded per-session debounce. No command bodies or source text are saved."""
    if not session or len(command) > 1500:
        return
    command = re.sub(r"(?im)^\s*(?:\$env:PYTHON(?:UTF8|IOENCODING)|\[Console\]::OutputEncoding|\$OutputEncoding)\s*=[^;\r\n]*\r?\n", "", command)
    rows = list(statements(command))
    if len(rows) != 1:
        return
    name, args = invocation(rows[0])
    if name in ("get-content", "cat") and not any(x in command for x in ("*", "$", ">", "<")):
        paths = [p for p in args if p.lower() not in ("-raw", "-literalpath", "-path", "-encoding", "utf8")]
        if len(paths) != 1 or paths[0].startswith("-"):
            return
        path = (cwd / paths[0]).resolve()
        if not path.is_relative_to(cwd) or not path.is_file() or path.stat().st_size < 8192:
            return
        kind, key, stamp, ttl = "large file read", str(path), path.stat().st_mtime_ns, 20
    elif (name in ("python", "python3", "py") and len(args) == 4
          and args[0].endswith(("t3_adapter.py", "ledger.py")) and args[1] == "refill"
          and args[2] in ("--goal", "--row")):
        d = cwd / ".claude/game-studio"
        if not (d / "ledger.db").is_file():
            return
        stamp = max(f.stat().st_mtime_ns for f in [d / "ledger.db", d / "ledger.db-wal", *d.glob("ledger.db.refill-*.wake")] if f.exists())
        key_holds = sorted(f.name for f in d.glob("ledger.db.hold*"))
        kind, key, ttl = "refill", str(cwd) + str(args[2:]) + str(key_holds), 60
    else:
        return
    root = next((p for p in (cwd, *cwd.parents) if (p / ".claude/game-studio").is_dir()), None)
    if not root:
        return
    file = root / ".claude/game-studio/ledger.db.debounce"
    if file.is_symlink() or file.resolve() != file:
        return
    now = time.time()
    with closing(sqlite3.connect(file, timeout=0.2)) as con, con:
        con.execute("CREATE TABLE IF NOT EXISTS recent(session TEXT, name TEXT, stamp INTEGER, seen REAL, PRIMARY KEY(session,name))")
        con.execute("DELETE FROM recent WHERE seen<?", (now-60,))
        prior = con.execute("SELECT seen FROM recent WHERE session=? AND name=? AND stamp=?", (session, key, stamp)).fetchone()
        if prior and 0 <= now-prior[0] < ttl:
            return f"Repeated {kind} within {ttl}s. Reuse the prior response or request a focused slice. Wait for a state change before polling."
        con.execute("INSERT OR REPLACE INTO recent VALUES(?,?,?,?)", (session, key, stamp, now))


def refusal(root, command, workdir=None, *, session="", powershell=False):
    if not isinstance(command, str) or not command.strip():
        return
    try:
        base = Path(root).resolve()
        cwd = (base / (workdir or ".")).resolve()
        if powershell:
            plain = re.sub(r"""(?:'[^']*'|"[^"]*")""", "", command)
            if "&&" in plain or re.search(r"[/\\]\{[^{}\n]*,[^{}\n]*\}", plain):
                return ("game-studio: Windows PowerShell 5.1 needs separate literal paths. Use a newline and "
                        "if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE } between dependent native commands.")
        try:
            duplicate = redundant(cwd, command, session)
        except (OSError, sqlite3.Error):
            duplicate = None
        if duplicate:
            return "game-studio: " + duplicate
        required = set().union(*actions(command))
        if re.search(r"(?i)^\s*(?:sleep|start-sleep(?: -seconds)?)\s+\d+\s*(?:;|&&|\n)", command) or (
                re.search(r"(?i)\b(?:while|until|for)\b", command)
                and re.search(r"(?i)\b(?:sleep|start-sleep)\s+\d+", command)
                and re.search(r"(?i)\b(?:tail|tasklist|get-content|grep|test-path)\b", command)):
            required.add("poll")
        if not required:
            return
        tree = linked_root(base) or linked_root(cwd)
        if not tree:
            # Native workers may run from the shared shell with an explicit cd.
            for row in statements(command):
                if row[0].lower() in ("cd", "pushd", "set-location", "push-location") and len(row) > 1:
                    target = (cwd / row[-1]).resolve()
                    tree = linked_root(target)
                    if tree:
                        cwd = target
                        break
        if not tree:
            return
        normalized = command.replace("\\", "/")
        if (not cwd.is_relative_to(tree) or ".validation" in cwd.parts or
                re.search(r"(?i)(?:^|/)(?:main[_-]?candidate|candidate|integration|merged[_-]?tree)(?:/|\b)", normalized) or
                re.search(r"(?i)\b(?:cd|pushd|set-location|push-location|--manifest-path)\s+[^\n;&|]*\.validation/", normalized)):
            required.add("integration")
        reason = check_tree(tree, required)
    except (OSError, ValueError, sqlite3.Error, RuntimeError) as exc:
        reason = "Cannot verify the worker assignment. Check workspace enter. " + str(exc)[:200]
    if reason:
        return "game-studio: " + reason


def from_hook(data, root):
    params = data.get("tool_input") or {}
    ps = data.get("tool_name") in ("PowerShell", "exec_command", "shell_command", "shell") and sys.platform == "win32"
    shell = str(params.get("shell") or "").lower()
    return refusal(data.get("cwd") or root, params.get("command") or params.get("cmd"), params.get("workdir"),
                   session=str(data.get("session_id") or "") + str(data.get("agent_id") or ""),
                   powershell=ps and (not shell or "powershell" in shell))


def main():
    data = json.load(sys.stdin)
    reason = from_hook(data, Path.cwd())
    if reason:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                "permissionDecisionReason": reason}}))


if __name__ == "__main__":
    if sys.argv[1:] in (["--help"], ["-h"]):
        print(__doc__)
    else:
        main()
