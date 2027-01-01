"""Persistent migration scope. Only the director updates the shared ledger."""
from collections import defaultdict
from fnmatch import fnmatchcase
import json
from pathlib import Path
import re
import subprocess
import sys


def arguments(parser):
    parser.add_argument("action", choices=("begin", "extend", "status", "scan", "resolve", "verify"))
    parser.add_argument("id", type=int)
    parser.add_argument("--base", help="original Git commit for a migration already in progress")
    parser.add_argument("--old", action="append", default=[], help="unique retired identifier or literal")
    parser.add_argument("--new", action="append", default=[], help="new production entry point")
    parser.add_argument("--case", action="append", default=[], help="consumer glob=test_name [key=value ...]")
    parser.add_argument("--decision", help="architecture or ownership decision")
    parser.add_argument("--state", choices=("unaffected", "migrated", "pending"))
    parser.add_argument("--why")
    parser.add_argument("--path", action="append", default=[], help="exact consumer path")
    parser.add_argument("--indirect", help="review unchanged indirect consumers matching this path glob together")
    parser.add_argument("--all", action="store_true")


def root(con):
    return Path(con.execute("PRAGMA database_list").fetchone()[2]).resolve().parents[2]


def enabled(con):
    path = con.execute("PRAGMA database_list").fetchone()[2]
    config = Path(path).with_name("project.md") if path else None
    return config and config.is_file() and re.search(
        r"(?m)^- `migration_guard` `mm`\s*$",
        config.read_text(encoding="utf-8"))


def enrol(con, tid, title):
    if re.search(r"(?i)\[migration\]|^(?:migration|миграция)\b|\b(?:migrate[sd]?|migrating|porting|перенести|мигрировать)\b"
                 r"|\b(?:migration|миграция|перенос)\s+(?:of|to|from|в|на|из)\b", title) and enabled(con):
        con.execute("INSERT OR IGNORE INTO migrations VALUES(?, '{}')", (tid,))


def load(con, tid):
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='migrations'").fetchone():
        return None
    row = con.execute("SELECT plan FROM migrations WHERE task=?", (tid,)).fetchone()
    return None if not row else json.loads(row[0])


def summary(con, tid):
    plan = load(con, tid)
    if plan is None:
        return ""
    if not plan:
        return f"Migration #{tid}: register retired names, replacement and cases before launch (mm migration begin {tid})."
    pending = [p for p, state in plan["states"].items() if state == "pending"]
    direct = set(plan["direct"])
    pending.sort(key=lambda p: p not in direct)
    return (f"Migration #{tid} {plan['old']} -> {plan['new']}. Decisions: {plan['decisions']}. "
            f"Pending {len(pending)}/{len(plan['states'])} ({len(direct.intersection(pending))} direct): {pending[:6]}. "
            f"Verified: {list(plan['proof'])}. Pending evidence review: {list(plan.get('candidates', {}))}. "
            f"Remaining: {sorted(set(plan['tests']) - plan['proof'].keys() - plan.get('candidates', {}).keys())}. "
            f"Blockers: {plan['blockers'][:4]}. Refresh with mm migration scan {tid}.")


def context(con):
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='migrations'").fetchone():
        return ""
    lines = []
    for tid, title in con.execute("SELECT id,title FROM tasks JOIN migrations ON task=id "
                                  "WHERE status IN ('running','queued') ORDER BY status DESC,id"):
        failures = list(con.execute("SELECT n,note FROM checks WHERE task=? AND state='open' AND note!=''", (tid,)))
        lines.append(f"{title}. {summary(con, tid)} Open defects: {failures[:3]}")
    return "\n".join(lines)[:8000]


def worker_context(con, tid):
    """Return only this worker's obligations, including after a carry or compaction."""
    plan = load(con, tid)
    if not plan:
        return ""
    title = con.execute("SELECT title FROM tasks WHERE id=?", (tid,)).fetchone()[0]
    pending = [path for path, state in plan["states"].items() if state == "pending"]
    direct = set(plan["direct"])
    pending.sort(key=lambda p: p not in direct)
    defects = list(con.execute("SELECT n,note FROM checks WHERE task=? AND state='open' AND note!=''", (tid,)))
    return (f"{title}. Contract: {plan['old']} -> {plan['new']}. Decisions: {plan['decisions']}. "
            f"Behavior cases: {plan['cases']}. Verified: {list(plan['proof'])}. Defects: {defects}. "
            "Stay within assigned ownership. Tell the director about uncovered paths. "
            f"Pending consumers ({len(pending)}): {pending}")[:12000]


def git(project, *args):
    proc = subprocess.run(["git", *args], cwd=project, capture_output=True)
    if proc.returncode and not (args[0] == "grep" and proc.returncode == 1):
        sys.exit("Migration inventory failed: " + proc.stderr.decode(errors="replace"))
    return proc.stdout.decode("utf-8").rstrip("\0\n")


def inspect(project, plan):
    """Find literal and dynamic references, then traverse resource and class edges backwards."""
    from migration_mm import sources, rules
    files = sources(project, git)
    patterns = {key: re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, plan[key])) + r")(?!\w)")
                for key in ("old", "new")}
    direct, retired, replacements = set(), set(), set()
    names = {"old": set(), "new": set()}
    classes, refs = {}, defaultdict(set)
    for path in files:
        source = (project / path).read_text(encoding="utf-8-sig")
        if hits := patterns["old"].findall(source):
            retired.add(path)
            names["old"].update(hits)
        if hits := patterns["new"].findall(source):
            replacements.add(path)
            names["new"].update(hits)
        if path.endswith(".gd"):
            for name in re.findall(r"(?m)^\s*class_name\s+(\w+)", source):
                classes[name] = path
        for target in re.findall(r"""(?:res://|["'])([\w./-]+\.(?:gd|tscn|tres|json|gdshader|scn|res))\b""", source):
            refs["mm/" + target.removeprefix("mm/")].add(path)
        if path.endswith((".gd", ".tscn", ".tres")):
            for name in set(re.findall(r"\b[A-Z][a-zA-Z0-9_]+\b", source)):
                refs[name].add(path)
    for name, path in classes.items():
        refs[path].update(refs[name])
    direct.update(retired | replacements | set(plan["direct"]))
    found = direct | set(plan["paths"])
    queue = list(found)
    while queue:
        extra = refs[queue.pop()] - found
        found.update(extra)
        queue.extend(extra)
    return sorted(found), sorted(direct), retired, replacements, rules(project), names


def scan(project, plan):
    from migration_mm import production
    paths, direct, old, new, bans, names = inspect(project, plan)
    plan["live_old"] = sorted(names["old"])
    plan.update(paths=paths, direct=direct)
    changed = set(changed_since(project, plan, plan["base"]))
    plan["indirect_unchanged"] = sorted(set(paths) - set(direct) - changed)
    errors, states, tests = [], {}, set()
    if old:
        errors.append("Retired references: " + ", ".join(sorted(old)[:8]))
    if missing := set(plan["old"]) - bans:
        errors.append("Add permanent bans to tools/mm/retired.txt: " + ", ".join(sorted(missing)))
    if missing := set(plan["new"]) - names["new"]:
        errors.append("Missing replacement names: " + ", ".join(sorted(missing)))
    if not any(production(p) for p in new):
        errors.append("No production replacement found")
    for path in paths:
        review = plan["review"].get(path)
        state = "pending"
        if path in old or review and review[0] == "pending":
            pass
        elif not (project / path).exists():
            state = "removed"
        elif review and path not in changed and review[0] == "unaffected":
            state = "unaffected"
        elif path in changed and (path in new or review and review[0] == "migrated"):
            state = "migrated"
        states[path] = state
        if state in ("unaffected", "removed") or (state == "pending" and path not in direct):
            continue
        selected = {test for glob, test in plan["cases"] if fnmatchcase(path, glob)}
        if not selected and path.startswith("mm/tests/test_") and path.endswith(".gd"):
            selected.add(Path(path).stem)
        if not selected and state == "migrated":
            errors.append(f"No representative case for {path}")
        tests.update(selected)
    if "pending" in states.values():
        errors.append(f"{list(states.values()).count('pending')} pending consumers")
    if not tests:
        errors.append("No affected behavior cases")
    if states != plan["states"] or sorted(tests) != plan["tests"] or errors:
        from migration_mm import retain
        retain(plan)
    plan.update(states=states, tests=sorted(tests), blockers=errors)
    return errors


def changed_since(project, plan, revision):
    paths = set(plan["paths"]) | {"tools/mm/retired.txt"}
    changes = git(project, "diff", "--no-renames", "--name-only", "-z", revision, "--")
    untracked = git(project, "ls-files", "--others", "--exclude-standard", "-z")
    return sorted(paths.intersection(changes.split("\0") + untracked.split("\0")))


def guard(con, tid, status):
    plan = load(con, tid)
    if plan is None:
        return
    if not plan:
        sys.exit(f"Migration scope missing. Run mm migration begin {tid} before launch.")
    if status == "done":
        from migration_mm import validate
        project = root(con)
        for n, evidence in con.execute("SELECT n,evidence FROM checks WHERE task=? AND state='passed'", (tid,)):
            require_evidence(project, evidence, n)
        if errors := scan(project, plan):
            sys.exit("Migration incomplete: " + " / ".join(errors[:6]))
        if plan.get("verified_at") and changed_since(project, plan, plan["verified_at"]):
            sys.exit("Migration consumers changed after verification. Verify again.")
        validate(project, plan)


def require_evidence(project, name, number):
    from evidence import location, local
    kind = location(project, name)
    if kind == "file" or kind == "folder" and any(local(project, name).iterdir()):
        return
    sys.exit(f"Migration check {number} requires existing non-empty project evidence.")


def extend(project, plan, args):
    from migration_mm import case
    for key in ("old", "new"):
        for word in getattr(args, key):
            if not re.fullmatch(r"[\w][\w./:-]*", word) or word in plan["new" if key == "old" else "old"]:
                sys.exit("Use distinct literal identifiers or paths.")
            if word not in plan[key]:
                plan[key].append(word)
    if not plan["old"] or not plan["new"]:
        sys.exit("Supply --old and --new. Repeat for aliases.")
    for text in args.case:
        pair = case(text)
        if pair not in plan["cases"]:
            plan["cases"].append(pair)
    if args.decision:
        plan["decisions"].append(args.decision)
    for path in args.path:
        if not (project / path).is_file() or not (project / path).resolve().is_relative_to(project) or (
                (project / path).resolve().relative_to(project).as_posix() != path):
            sys.exit("Use an existing project-relative consumer path.")
        if path not in plan["paths"]:
            plan["paths"].append(path)
    if not plan["decisions"]:
        sys.exit("Record the new ownership contract with --decision.")
    from migration_mm import retain
    retain(plan)


def command(con, args):
    import migration_mm
    project, tid = root(con), args.id
    row = con.execute("SELECT plan FROM migrations WHERE task=?", (tid,)).fetchone()
    plan = json.loads(row[0]) if row else {}
    if args.action == "status":
        if not args.all:
            print(summary(con, tid) or "No migration registered.")
        else:
            print(json.dumps(plan, ensure_ascii=False, indent=2))
        return
    if not enabled(con) or con.execute("SELECT status FROM tasks WHERE id=?", (tid,)).fetchone()[0] not in ("queued", "running"):
        sys.exit("Requires a live task and the project migration guard.")
    if args.action == "begin":
        if plan:
            sys.exit("Scope already registered. Use extend to add obligations.")
        base = git(project, "rev-parse", "--verify", "--end-of-options", (args.base or "HEAD") + "^{commit}")
        plan = dict(base=base, old=[], new=[], cases=[], paths=[], direct=[],
                    decisions=[], review={}, proof={}, states={}, tests=[], blockers=[])
    if not plan:
        sys.exit("Run migration begin first.")
    if args.action in ("begin", "extend"):
        extend(project, plan, args)
        if args.base:
            if args.action != "begin":
                sys.exit("The original base cannot change.")
            for word in plan["old"]:
                matches = git(project, "grep", "-IlzwF", "-e", word, plan["base"], "--", "mm", "tools", "rust", "audio/registry")
                if not matches:
                    sys.exit(f"No original references to {word}. Check --base.")
                plan["direct"].extend(p.split(":", 1)[1] for p in matches.split("\0"))
    if args.action == "resolve":
        if args.indirect:
            if args.state != "unaffected" or args.path or not args.indirect.startswith(("mm/", "tools/", "rust/", "audio/")):
                sys.exit("Use --indirect ROOT/GLOB with --state unaffected for a reviewed group.")
            args.path = [p for p in plan["indirect_unchanged"]
                         if plan["states"][p] == "pending" and fnmatchcase(p, args.indirect)]
            if not args.path:
                sys.exit("No pending unchanged indirect consumers in this group.")
        if not args.state or not args.path or (args.state != "pending" and len((args.why or "").strip()) < 12):
            sys.exit("Use --path, --state and a concrete --why for the disposition.")
        for path in args.path:
            if path not in plan["paths"]:
                sys.exit(f"Unknown consumer: {path}. Scan first.")
            plan["review"][path] = [args.state, args.why]
    errors = scan(project, plan)
    if args.action == "begin" and not args.base and set(plan["old"]) != set(plan["live_old"]):
        sys.exit("No old references. Register scope before editing or supply the original identifiers.")
    if args.action == "verify" and not errors:
        try:
            head = git(project, "rev-parse", "HEAD")
            if dirty := changed_since(project, plan, head):
                raise ValueError(f"Save the integrated migration changes before verification: {dirty[:6]}")
            migration_mm.verify(project, plan)
            if changed_since(project, plan, head):
                raise ValueError("Migration inputs changed during verification.")
            plan["verified_at"] = head
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            migration_mm.retain(plan)
            errors.append(str(exc))
    payload = json.dumps(plan, ensure_ascii=False)
    with con:
        con.execute("BEGIN IMMEDIATE")
        if not con.execute("SELECT 1 FROM tasks WHERE id=? AND status IN ('running','queued')", (tid,)).fetchone():
            sys.exit("Task was closed during review.")
        if row:
            saved = con.execute("UPDATE migrations SET plan=? WHERE task=? AND plan=?", (payload, tid, row[0]))
        else:
            saved = con.execute("INSERT OR IGNORE INTO migrations VALUES(?,?)", (tid, payload))
        if not saved.rowcount:
            sys.exit("Migration changed concurrently. Refresh the scope.")
    print(summary(con, tid))
    if args.all:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
    if args.action == "verify" and errors:
        sys.exit("Migration blocked: " + " / ".join(errors[:6]))
