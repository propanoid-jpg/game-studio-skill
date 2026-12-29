#!/usr/bin/env python3
"""Local Git workspaces. Run director commands in the original checkout and enter/save in the assigned tree."""
from contextlib import closing
import filecmp
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile

import cli
import codex_adapter as studio
import ledger


def setting(project, key, default):
    lines = re.findall(r"(?m)^-[ \t]+\x60" + key + r"\x60([^\n]*)", studio.project_text(project))
    if not lines:
        return default
    match = re.match(r"[ \t]+\x60([^\x60]+)\x60(?:\s|$)", lines[0])
    if len(lines) != 1 or not match:
        raise ValueError("Invalid or duplicate project setting: " + key)
    return match[1]


def enabled(project):
    mode = setting(project, "worker_workspace", "shared")
    if mode not in ("shared", "worktree"):
        raise ValueError("Set worker_workspace to shared or worktree.")
    return mode == "worktree"


def git(root, *args, data=None):
    if any(k in os.environ for k in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE", "GIT_COMMON_DIR")):
        raise ValueError("Run without Git directory, tree or index overrides.")
    flags = [] if args[0] == "check-ignore" else ["--literal-pathspecs"]
    proc = subprocess.run(["git", "--no-optional-locks", *flags, "-C", str(root), *args],
                          input=data, capture_output=True)
    if proc.returncode:
        raise ValueError("git " + args[0] + " failed: " +
                         (proc.stderr or proc.stdout).decode(errors="replace").strip()[-600:])
    return proc.stdout.decode("utf-8").rstrip("\n")


def head(root):
    return git(root, "rev-parse", "--verify", "HEAD")


def branch(root):
    return git(root, "symbolic-ref", "--short", "HEAD")


def top(root):
    return Path(git(root, "rev-parse", "--show-toplevel")).resolve()


def director(project):
    if not (project / ".git").is_dir() or top(project) != project:
        raise ValueError("Use the original Git project root for director commands.")
    if branch(project) != setting(project, "integration_branch", "main"):
        raise ValueError("The director must be on the configured integration branch.")
    return head(project)


def primary(tree):
    if not (tree / ".git").is_file() or top(tree) != tree:
        raise ValueError("Run inside the assigned linked worktree root, never in the director checkout.")
    directory = Path(git(tree, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    project = directory.parent
    if directory != project / ".git" or not (project / ".git").is_dir():
        raise ValueError("Expected a Git worktree of the original checkout.")
    return project


def paths(text):
    return sorted(set(filter(None, text.split("\0"))))


def changes(root):
    return paths(git(root, "diff", "--no-renames", "--name-only", "-z", "HEAD") + "\0" +
                 git(root, "ls-files", "--others", "--exclude-standard", "-z"))


def literal(name, *, folder=False):
    name = name.replace("\\", "/")
    value = name.removesuffix("/") if folder else name
    if (not value or PureWindowsPath(value).anchor or any(c in name for c in ":*?[]\r\n\0")
            or any(p in ("", ".", "..", ".git") or p.endswith((" ", ".")) for p in value.lower().split("/"))):
        raise ValueError("Use literal relative file names or owned directories ending in /: " + name)
    return name


def owns(scope, name):
    return any(name == p or p.endswith("/") and name.startswith(p) for p in scope)


def overlap(left, right):
    left, right = ([p.casefold() for p in group] for group in (left, right))
    return any(owns(right, p) for p in left) or any(owns(left, p) for p in right)


def check_scope(scope, names):
    extra = [p for p in names if not owns(scope, p)]
    if extra:
        raise ValueError("Outside assigned files: " + ", ".join(extra[:6]))


def assignment(project, args):
    """No implicit permission to write to the shared checkout in worktree mode."""
    owned = sorted(set(literal(p, folder=True) for p in getattr(args, "own", ())))
    read_only = getattr(args, "read_only", False) or args.role == "surveyor"
    if not enabled(project):
        if owned or getattr(args, "resume", False):
            raise ValueError("Enable worker_workspace worktree before requesting an isolated writer.")
        return None
    if read_only and not owned and not getattr(args, "resume", False):
        return None
    if not owned or read_only:
        raise ValueError("Choose --own PATH for each writer path or --read-only for a non-writing assignment.")
    if overlap(owned, [".claude/game-studio/ledger.sql", ".claude/game-studio/ledger.db",
                       ".codex/game-studio/locks/"]) or any("ledger.db." in p for p in owned):
        raise ValueError("The director owns the ledger and locks.")
    return {"base": director(project), "owned": owned, "resume": getattr(args, "resume", False)}


def arguments(parser):
    parser.add_argument("--own", action="append", default=[], help="Literal owned file or directory/ (repeatable)")
    parser.add_argument("--read-only", action="store_true", help="No versioned changes, use shared checkout")
    parser.add_argument("--resume", action="store_true", help="Continue an interrupted writer after verified exit")


def get(con, task, *, optional=False, commit=None):
    cur = (con.execute("SELECT * FROM worker_trees WHERE task=? AND tip=? AND released=0", (task, commit))
           if commit else con.execute("SELECT * FROM worker_trees WHERE task=? AND active=1", (task,)))
    row = cur.fetchone()
    if not row:
        if optional:
            return None
        raise ValueError(f"No worktree reserved for task {task}.")
    info = dict(zip([column[0] for column in cur.description], row))
    info["owned"] = json.loads(info["owned"])
    return info


def inventory(con):
    """Include interrupted assignments and previous checkpoints that are still protected."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='worker_trees'").fetchone():
        return []
    cur = con.execute("SELECT w.task,t.status,t.agent,w.branch,w.path,w.base,w.tip,w.ready,w.integrated,w.active "
                      "FROM worker_trees w JOIN tasks t ON t.id=w.task WHERE w.released=0 ORDER BY w.task,w.rowid")
    return [dict(zip([column[0] for column in cur.description], row)) for row in cur]


def check_disk(project, pending=0, minimum=0):
    gib = int(setting(project, "worktree_space_gib", "1"))
    if gib < 1:
        raise ValueError("Set worktree_space_gib to a positive integer.")
    if shutil.disk_usage(project).free < (max(studio.disk_minimum(project), minimum) + (1 + pending) * gib) * 2**30:
        raise ValueError("Free disk below the minimum plus pending worktree space.")


def reserve(con, project, task, token, plan, *, native=False, minimum=0):
    """The same IMMEDIATE transaction claims the worker and its file ownership."""
    old = get(con, task, optional=True)
    if old and old["integrated"]:
        old = None
    if not plan:
        if old:
            raise ValueError("Unintegrated worktree. Resume the writer before another assignment.")
        return
    if bool(old) != plan["resume"]:
        raise ValueError("Use --resume only for an existing, unintegrated assignment.")
    if director(project) != plan["base"]:
        raise ValueError("Director HEAD changed. Refresh the assignment.")
    if overlap(plan["owned"], changes(project)):
        raise ValueError("Save or review the pending changes to owned files in the director checkout first.")
    pending = 0
    for other, scope, path in con.execute("SELECT task,owned,path FROM worker_trees WHERE active=1 AND integrated='' AND task<>?",
                                          (task,)):
        if overlap(plan["owned"], json.loads(scope)):
            raise ValueError(f"Overlapping worktree ownership with task {other}.")
        pending += not path
    carry = ""
    if old:
        if old["owned"] != plan["owned"]:
            raise ValueError("Resume with the exact original owned paths.")
        carry = old["carry"]
        if old["path"]:
            tree = verify_tree(project, old)
            if native:
                con.execute("UPDATE worker_trees SET token=?,ready=0 WHERE task=? AND active=1", (token, task))
                return get(con, task)
            # T3 creates a fresh tree. Only replay a clean, scoped checkpoint, never a dirty directory.
            tip, files = audit(tree, old)
            if files:
                if moved(project, old["base"], plan["base"], files):
                    raise ValueError("Checkpoint conflicts with the new base. Resume the original tree natively.")
                carry = tip
    check_disk(project, pending, minimum)
    con.execute("UPDATE worker_trees SET active=0 WHERE task=?", (task,))
    con.execute("INSERT INTO worker_trees(task,token,base,owned,carry,branch) VALUES(?,?,?,?,?,?)",
                (task, token, plan["base"], json.dumps(plan["owned"]), carry, plan.get("branch", "")))
    return get(con, task)


def verify_tree(project, info, path=None, expected=None):
    if not path and not info["path"]:
        raise ValueError("Unbound worktree. Verify the worker path before proceeding.")
    tree = Path(path or info["path"])
    if not tree.is_absolute() or (info["path"] and tree.resolve() != Path(info["path"])):
        raise ValueError("Worktree path changed.")
    tree = tree.resolve()
    if primary(tree) != project or tree == project or tree.is_relative_to(project):
        raise ValueError("Wrong worktree repository or nested checkout.")
    name = branch(tree)
    if name == setting(project, "integration_branch", "main") or any(
            b and name != b for b in (info["branch"], expected)):
        raise ValueError("Worktree branch changed or belongs to the director.")
    entries = git(project, "worktree", "list", "--porcelain", "-z").split("\0\0")
    if not any(Path(e[9:].split("\0")[0]).resolve() == tree and
               "branch refs/heads/" + name in e.split("\0") for e in entries if e.startswith("worktree ")):
        raise ValueError("Worktree is not registered on this branch.")
    if git(tree, "merge-base", info["base"], "HEAD") != info["base"]:
        raise ValueError("Wrong worktree base.")
    return tree


def lock_reason(task):
    return f"Studio task {task} pending integration and evidence review"


def lock(project, tree, task, *, release=False):
    admin = Path(git(tree, "rev-parse", "--path-format=absolute", "--git-dir")).resolve()
    if admin.parent != project / ".git/worktrees":
        raise ValueError("Unexpected worktree administration directory.")
    marker = admin / "locked"
    if marker.exists():
        if marker.read_text(encoding="utf-8").strip() != lock_reason(task):
            raise ValueError("Another owner locked this worktree. Leave their lock intact.")
        if release:
            git(project, "worktree", "unlock", str(tree))
    elif not release:
        git(project, "worktree", "lock", "--reason", lock_reason(task), str(tree))


def bind(con, project, task, token, path, expected=None):
    info = get(con, task)
    if info["token"] != token or info["integrated"]:
        raise ValueError("Stale worktree reservation.")
    tree = verify_tree(project, info, path, expected)
    if not info["path"]:
        if head(tree) != info["base"] or changes(tree):
            raise ValueError("Expected a clean worktree at the reserved base before starting work.")
        if con.execute("SELECT 1 FROM worker_trees WHERE path=? AND task<>?", (str(tree), task)).fetchone():
            raise ValueError("Worktree already assigned.")
        con.execute("UPDATE worker_trees SET path=?,branch=? WHERE token=?", (str(tree), branch(tree), token))
    lock(project, tree, task)
    return get(con, task)


def moved(project, base, tip, files):
    return overlap(files, paths(git(project, "diff", "--no-renames", "--name-only", "-z", base, tip)))


def audit(tree, info):
    """Review every commit, including an out-of-scope change later reverted."""
    tip = head(tree)
    if changes(tree) or git(tree, "diff", "--cached", "--name-only", "-z"):
        raise ValueError("Unsaved changes in worktree. Keep it and save a scoped checkpoint.")
    commits = info["base"] + ".." + tip
    if git(tree, "rev-list", "--merges", commits):
        raise ValueError("Worker merges require manual review.")
    check_scope(info["owned"], paths(git(tree, "log", "--format=", "--no-renames", "--name-only", "-z", commits)))
    files = paths(git(tree, "diff", "--no-renames", "--name-only", "-z", info["base"], tip))
    check_scope(info["owned"], files)
    return tip, files


def commit(root, names, message):
    """Commit these exact files only. Preserve any unrelated staged entries."""
    if not message.strip() or not names:
        raise ValueError("Provide a commit message and the reviewed file names.")
    names = sorted(set(literal(p) for p in names))
    for name in names:
        path = root / name
        if path.is_dir() or path.resolve() != path:
            raise ValueError("Select individual files, without links: " + name)
    staged = paths(git(root, "diff", "--cached", "--no-renames", "--name-only", "-z"))
    unstaged = paths(git(root, "diff", "--no-renames", "--name-only", "-z"))
    if set(names).intersection(staged, unstaged):
        raise ValueError("Review partially staged files before committing them.")
    actual = set(changes(root))
    chosen = [p for p in names if p in actual]
    if not chosen:
        return ""
    data = b"\0".join(p.encode("utf-8") for p in chosen) + b"\0"
    spec = ["--pathspec-from-file=-", "--pathspec-file-nul"]
    git(root, "add", *spec, data=data)
    git(root, "commit", "--only", "-qm", message, *spec, data=data)
    return head(root)


def db(project):
    file = project / ".claude/game-studio/ledger.db"
    if (not (project / ".git").is_dir() or not enabled(project) or not file.is_file()
            or file.resolve() != file or not file.stat().st_size):
        raise ValueError("Expected an enabled worktree project and its live, original ledger.")
    return sqlite3.connect(file.as_uri() + "?mode=rw", uri=True, timeout=30, isolation_level=None)


def live(con, task, token, *, director_only=False, returned=False):
    row = con.execute("SELECT t.agent,r.returned FROM tasks t JOIN worker_runs r ON t.id=r.task "
                      "WHERE t.id=? AND t.status='running' AND r.token=? AND r.kind!='direct'", (task, token)).fetchone()
    if not row or bool(row[1]) != returned or director_only and (not row[0] or row[0] != ledger.me()):
        raise ValueError("Wrong director, inactive or stale worktree reservation.")


def enter(tree, task, key):
    project = primary(tree)
    with closing(db(project)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        info = get(con, task)
        token = info["token"]
        if token.split()[-1] != key:
            raise ValueError("Wrong worktree assignment key.")
        live(con, task, token)
        info = bind(con, project, task, token, tree)
        if info["carry"]:
            # Keep the predecessor intact. T3 cannot attach a new child to an old checkout.
            if changes(tree) or head(tree) != info["base"]:
                raise ValueError("Review the unfinished checkpoint replay before editing.")
            git(tree, "merge", "--squash", "--no-overwrite-ignore", info["carry"])
            check_scope(info["owned"], changes(tree))
            git(tree, "commit", "-qm", f"Resume task {task} from {info['carry']}")
            con.execute("UPDATE worker_trees SET carry='',tip=? WHERE token=?", (head(tree), token))
    return {"task": task, "path": str(tree), "branch": branch(tree), "base": info["base"],
            "head": head(tree), "owned": info["owned"], "director": str(project)}


def save(root, task, message, names, key=None):
    names = [literal(p) for p in names]
    worker = (root / ".git").is_file()
    project = primary(root) if worker else root
    with closing(db(project)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        if worker:
            info = get(con, task)
            if key != info["token"].split()[-1]:
                raise ValueError("Wrong worktree assignment key.")
            live(con, task, info["token"])
            verify_tree(project, info, root)
            if info["carry"]:
                raise ValueError("Run enter to restore the checkpoint first.")
            changed = changes(root)
            check_scope(info["owned"], changed)
            check_scope(info["owned"], names)
            names = names or changed
        else:
            if task is not None or key:
                raise ValueError("Worker saves require the assigned linked worktree.")
            director(project)
            ledger.need_known()
            for tid, owned in con.execute("SELECT task,owned FROM worker_trees WHERE active=1 AND integrated=''"):
                if overlap(names, json.loads(owned)):
                    raise ValueError(f"Path reserved by worktree task {tid}.")
        sha = commit(root, names, message)
        if not sha:
            raise ValueError("No changes in the selected files.")
        if worker:
            con.execute("UPDATE worker_trees SET tip=? WHERE token=?", (sha, info["token"]))
        return {"branch": branch(root), "commit": sha, "files": names}


def writer_message(task, token, plan, tree=None):
    script = str(Path(__file__).resolve())
    key = token.split()[-1]
    destination = str(tree) if tree else "the new T3 linked worktree (current directory)"
    return (f"WORKTREE: {destination}\n"
            f"Before edits run python \"{script}\" enter --task {task} --key {key} in that tree. "
            "Stop on error. Use only the verified path as cwd for every edit, command, test and proof. "
            f"Base {plan['base']}. Owned paths: {json.dumps(plan['owned'], ensure_ascii=False)}. "
            "Use the project's worktree setup in Worker hard limits if configured. "
            "This brief authorises local commits in that tree only. Review git status, both diffs and new files. "
            f"Run python \"{script}\" save --task {task} --key {key} -m \"message\" at each coherent checkpoint, before "
            "pause (WIP if needed) and before handoff. Save includes all changed, nonignored files within ownership. "
            "No direct Git writes, push, merge, reset, checkout, stash or edits in the original checkout. "
            "Never open or change the ledger. Report findings and checks to the director. "
            "Begin summary with the full final commit ID followed by a space, then branch and changed paths. "
            "List evidence relative to the worktree root. "
            "A ready return must be clean with a nonempty commit range. If blocked preserve the tree and report why.")


def native_warning(con, project, task, prompt):
    """Check the assignment in provider hooks, even when a brief was composed by hand."""
    if not enabled(project):
        return
    if not task:
        return "Use a reserved ledger task and a WORKTREE or SHARED READ ONLY brief."
    run = con.execute("SELECT r.token FROM worker_runs r JOIN tasks t ON t.id=r.task WHERE r.task=? "
                      "AND r.kind='delegated' AND r.returned=0 AND t.agent=? AND t.status='running'",
                      (task, ledger.me())).fetchone()
    if not run:
        return "Reserve this task first with ledger.py start ID --execution delegated --owner ROLE."
    tree = get(con, task, optional=True)
    if tree and not tree["integrated"]:
        if (tree["token"] != run[0] or not tree["path"] or "WORKTREE: " + tree["path"] + "\n" not in prompt
                or f"enter --task {task} --key {run[0]} " not in prompt):
            return "Use the exact worktree instructions from workspace.py open or codex_adapter.py brief."
    elif "WORKSPACE: SHARED READ ONLY " + str(project) + "\n" not in prompt:
        return "Use codex_adapter.py brief --own FILE for writers or --read-only for shared readers."


def open_native(project, task, token, args):
    with closing(db(project)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        live(con, task, token, director_only=True)
        if ledger.on_hold(project / ".claude/game-studio"):
            raise ValueError("Worker launches on hold.")
        role = con.execute("SELECT owner FROM tasks WHERE id=?", (task,)).fetchone()[0]
        if (not re.fullmatch(f"task_{task}_[0-9a-f]{{16}}", token) or role not in studio.roles()
                or getattr(args, "role", role) != role):
            raise ValueError("Use a reserved native task_name and a Studio role.")
        args.role = role
        plan = assignment(project, args)
        if not plan:
            raise ValueError("Only writers require a native worktree.")
        info = get(con, task, optional=True)
        if not info or info["token"] != token:
            info = reserve(con, project, task, token, plan, native=True)
        elif info["owned"] != plan["owned"]:
            raise ValueError("Reserved paths changed.")
    if info["path"]:
        tree = verify_tree(project, info)
    else:
        name = f"studio/{task}-{token[-16:]}"
        tree = project.parent / (project.name + "-worktrees") / name.split("/")[-1]
        if tree.resolve() != tree:
            raise ValueError("Use a local worktrees folder without links.")
        if not tree.exists():
            tree.parent.mkdir(exist_ok=True)
            git(project, "worktree", "add", "-q", "-b", name, str(tree), info["base"])
        with closing(db(project)) as con, con:
            con.execute("BEGIN IMMEDIATE")
            live(con, task, token, director_only=True)
            info = bind(con, project, task, token, tree, name)
    return dict(info, instructions=writer_message(task, token, info, tree))


def preserve(project, info, evidence):
    """Publish only regular files under the ignored evidence directory. Never replace previous proof."""
    tree = Path(info["path"])
    prefix = ".validation/"
    names = [literal(p) for p in evidence if p.replace("\\", "/").startswith(prefix)]
    if not names:
        return []
    target = f"{prefix}worktrees/{info['task']}/{info['tip'] or info['base']}/"
    git(project, "check-ignore", "--", target)
    result = []
    for name in names:
        source = tree / name
        dest = project / target / name.removeprefix(prefix)
        if source.resolve() != source or dest.resolve() != dest or not source.is_file():
            raise ValueError("Unsafe or missing evidence path: " + name)
        if not dest.exists():
            if shutil.disk_usage(project).free - source.stat().st_size < studio.disk_minimum(project) * 2**30:
                raise ValueError("Insufficient disk for evidence. Keep the locked worktree.")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
                tmp = Path(temp) / "proof"
                shutil.copy2(source, tmp)
                if not dest.exists():
                    tmp.rename(dest)
        if not filecmp.cmp(source, dest, shallow=False):
            raise ValueError("Evidence differs from the preserved copy. Review both before cleanup: " + name)
        result.append(dest.relative_to(project).as_posix())
    return result


def returned(con, project, task, token, summary=None, *, ready=True, evidence=()):
    info = get(con, task, optional=True)
    if not info or (info["integrated"] and info["token"] != token):
        return None
    if info["token"] != token:
        raise ValueError("Stale worktree handoff.")
    tree = verify_tree(project, info)
    if ready:
        tip, files = audit(tree, info)
        if info["carry"] or not files or tip != info["tip"] or summary is not None and summary.split()[:1] != [tip]:
            raise ValueError("Ready requires a scoped workspace save and its exact full commit in summary.")
        con.execute("UPDATE worker_trees SET ready=1 WHERE token=?", (token,))
        return {"path": str(tree), "branch": info["branch"], "base": info["base"], "commit": tip, "files": files,
                "preserved": preserve(project, info, evidence)}
    return {"path": str(tree), "checkpoint": head(tree), "pending": changes(tree)}


def review(project, task, sha=None, evidence=()):
    with closing(db(project)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        info = get(con, task)
        if info["integrated"]:
            if sha and sha != info["tip"]:
                raise ValueError("Different worktree commit already integrated.")
            return info
        tree = verify_tree(project, info)
        main = director(project)
        if not sha:
            return dict(info, head=head(tree), pending=changes(tree),
                        diff=git(tree, "diff", "--stat", info["base"], "HEAD"))
        live(con, task, info["token"], director_only=True, returned=True)
        tip, files = audit(tree, info)
        if not info["ready"] or not files or info["carry"] or sha != info["tip"] or sha != tip:
            raise ValueError("Review the exact saved worktree commit before integration.")
        preserved = preserve(project, info, evidence)
        if git(project, "diff", "--name-only", "-z") or git(project, "diff", "--cached", "--name-only", "-z"):
            raise ValueError("Director checkout has tracked changes. Review and save them first.")
        if git(project, "merge-base", tip, main) != tip:
            if moved(project, info["base"], main, files):
                raise ValueError("Owned files changed on the director branch. Manual conflict review required.")
            git(project, "merge-tree", "--write-tree", main, tip)
            if head(project) != main:
                raise ValueError("Director branch changed during review.")
            git(project, "merge", "--no-ff", "--no-overwrite-ignore", "-qm", f"Integrate Studio task {task}", tip)
        integrated = head(project)
        if git(project, "merge-base", tip, integrated) != tip:
            raise ValueError("Could not verify integration. Preserve both trees.")
        con.execute("UPDATE worker_trees SET integrated=? WHERE token=?", (integrated, info["token"]))
        return {"task": task, "commit": tip, "integrated": integrated, "files": files, "preserved": preserved,
                "next": "Verify the combined result. Keep evidence and the worktree until acceptance."}


def release(project, task, sha, *, remove=False):
    """Unlock a completed assignment for T3 cleanup, or retire an explicitly selected native tree."""
    with closing(db(project)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        info = get(con, task, commit=sha)
        ledger.need_mine(con, task, "released")
        if (not info["integrated"] or not info["ready"] or sha != info["tip"]
                or not con.execute("SELECT 1 FROM tasks WHERE id=? AND status='done'", (task,)).fetchone()
                or git(project, "merge-base", sha, director(project)) != sha):
            raise ValueError("Only an accepted worktree merged into the director branch can be released.")
        tree = verify_tree(project, info)
        if remove and (not info["token"].startswith("task_") or
                       tree.parent != project.parent / (project.name + "-worktrees")):
            raise ValueError("Only native trees can be removed here. Leave T3 cleanup to T3.")
        lock(project, tree, task)
        if audit(tree, info)[0] != sha:
            raise ValueError("New commits after handoff. Keep the worktree.")
        # Godot validation folders may contain Windows junctions back into the source tree.
        for parent, dirs, _ in os.walk(tree, onerror=raise_error):
            for item in dirs:
                directory = Path(parent, item)
                if directory.is_symlink() or getattr(directory.lstat(), "st_file_attributes", 0) & 0x400:
                    raise ValueError(f"Directory link present. Review it before cleanup: {directory}")
        ignored = paths(git(tree, "ls-files", "--others", "--ignored", "--exclude-standard", "-z"))
        disposable = [literal(p, folder=True) for p in setting(project, "worktree_disposable", "").split()]
        check_scope(disposable + [".validation/"], ignored)
        saved = preserve(project, info, ignored)
        if changes(tree) or head(tree) != sha:
            raise ValueError("Worktree changed while preserving evidence.")
        lock(project, tree, task, release=True)
        if remove:
            try:
                git(project, "worktree", "remove", str(tree))
            except (OSError, ValueError):
                if tree.is_dir():
                    lock(project, tree, task)
                raise
        con.execute("UPDATE worker_trees SET released=1 WHERE token=?", (info["token"],))
        return {"task": task, "released": str(tree), "removed": remove, "preserved": saved}


def raise_error(error):
    raise error


def after_acceptance(con, project, task):
    """A T3 tree is eligible for server cleanup only after the director closes the integrated task."""
    rows = con.execute("SELECT path,tip FROM worker_trees WHERE task=? AND integrated<>'' AND released=0",
                       (task,)).fetchall()
    for path, sha in rows:
        if Path(path).parent == project.parent / (project.name + "-worktrees"):
            print(f"Native tree retained. After review run workspace.py release --task {task} --commit {sha} --remove.")
            continue
        try:
            result = release(project, task, sha)
            print(f"Preserved {len(result['preserved'])} files. Released {result['released']} for T3 cleanup.")
        except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
            print(f"Task closed. Check the retained tree: {exc} Retry workspace.py release --task {task} --commit {sha}.",
                  file=sys.stderr)


def main(argv=None):
    parser = cli.Parser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="List unreleased assignments, including interrupted or superseded work")
    for name, help_text in (("open", "Allocate a reserved native writer's Git tree"),
                            ("enter", "Verify and bind this worker's tree before editing"),
                            ("save", "Commit the worker's changes or named director files"),
                            ("inspect", "Show a worktree and its diff for review"),
                            ("integrate", "Merge an independently reviewed, returned commit locally"),
                            ("release", "Preserve proof and unlock the accepted tree for cleanup")):
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument("--task", type=int, required=name != "save")
        if name == "open":
            cmd.add_argument("--run", required=True, help="Exact native reservation task_name")
            arguments(cmd)
        if name in ("enter", "save"):
            cmd.add_argument("--key", required=name == "enter", help="Worker assignment key from the brief")
        if name == "save":
            cmd.add_argument("-m", "--message", required=True)
            cmd.add_argument("files", nargs="*")
        if name in ("integrate", "release"):
            cmd.add_argument("--commit", required=True)
        if name == "integrate":
            cmd.add_argument("--evidence", action="append", default=[], help="Preserve .validation/FILE (repeatable)")
        if name == "release":
            cmd.add_argument("--remove", action="store_true", help="Also remove this native tree, preserving its branch")
    args = parser.parse_args(argv)
    root = Path.cwd().resolve()
    if args.cmd == "list":
        with closing(db(root)) as con:
            result = inventory(con)
    elif args.cmd == "open":
        result = open_native(root, args.task, args.run, args)
    elif args.cmd == "enter":
        result = enter(root, args.task, args.key)
    elif args.cmd == "save":
        result = save(root, args.task, args.message, args.files, args.key)
    elif args.cmd == "release":
        result = release(root, args.task, args.commit, remove=args.remove)
    else:
        result = review(root, args.task, getattr(args, "commit", None), getattr(args, "evidence", ()))
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(cli.run(main))
