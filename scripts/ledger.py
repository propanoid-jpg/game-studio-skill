#!/usr/bin/env python3
"""game-studio work ledger: scope rows, tasks and findings in a local SQLite database.

The database is <project>/.claude/game-studio/ledger.db (git-ignored); `dump` writes the
tracked text copy ledger.sql beside it, and a missing database is rebuilt from that copy.
A scope row is DONE only when it has tasks and every one is done or deferred by the user,
so the percentage is counted here and never typed by hand.
"""
import argparse
from contextlib import redirect_stdout
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS rows (
  key TEXT PRIMARY KEY, title TEXT NOT NULL, milestone TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS closed_milestones (
  key TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY, row TEXT REFERENCES rows(key), title TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'task' CHECK (kind IN ('task','finding')),
  sev TEXT NOT NULL DEFAULT '' CHECK (sev IN ('','S0','S1','S2','S3')),
  status TEXT NOT NULL DEFAULT 'queued'
    CHECK (status IN ('queued','running','done','blocked','deferred')),
  owner TEXT NOT NULL DEFAULT '', evidence TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
  created TEXT NOT NULL, updated TEXT NOT NULL,
  pri INTEGER NOT NULL DEFAULT 2 CHECK (pri BETWEEN 0 AND 3),
  parent INTEGER REFERENCES tasks(id), nice INTEGER NOT NULL DEFAULT 0, agent TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS migrations (
  task INTEGER PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE, plan TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS deps (
  task INTEGER NOT NULL REFERENCES tasks(id), needs INTEGER NOT NULL REFERENCES tasks(id),
  PRIMARY KEY (task, needs), CHECK (task <> needs));
CREATE TABLE IF NOT EXISTS staged (
  task INTEGER PRIMARY KEY, verifier INTEGER NOT NULL,
  FOREIGN KEY (verifier, task) REFERENCES deps(task, needs) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS staged_verifier_idx ON staged(verifier);
CREATE TABLE IF NOT EXISTS worker_runs (
  task INTEGER PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('direct','delegated','t3')), token TEXT NOT NULL,
  returned INTEGER NOT NULL DEFAULT 0, launched INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS worker_trees (
  task INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  token TEXT PRIMARY KEY, base TEXT NOT NULL, owned TEXT NOT NULL,
  branch TEXT NOT NULL DEFAULT '', path TEXT NOT NULL DEFAULT '', tip TEXT NOT NULL DEFAULT '',
  carry TEXT NOT NULL DEFAULT '', ready INTEGER NOT NULL DEFAULT 0, integrated TEXT NOT NULL DEFAULT '',
  active INTEGER NOT NULL DEFAULT 1, released INTEGER NOT NULL DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS active_tree ON worker_trees(task) WHERE active=1;
CREATE TRIGGER IF NOT EXISTS clear_worker_run AFTER UPDATE OF status ON tasks
WHEN NEW.status<>OLD.status
BEGIN
  DELETE FROM worker_runs WHERE task=NEW.id;
END;
CREATE TRIGGER IF NOT EXISTS clear_stage AFTER UPDATE OF status ON tasks
BEGIN
  DELETE FROM staged WHERE task=NEW.id;
  DELETE FROM staged WHERE verifier=NEW.id AND NEW.status IN ('done','deferred');
END;
CREATE TABLE IF NOT EXISTS checks (
  task INTEGER NOT NULL REFERENCES tasks(id), n INTEGER NOT NULL, text TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open','passed','replaced')),
  evidence TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', updated TEXT NOT NULL,
  PRIMARY KEY (task, n));
"""
# A staged implementation frees its worker. Only the designated verification task can
# use it before acceptance. Other consumers still wait for the original task to close.
WAITS = ("coalesce((SELECT cast(verifier AS TEXT) FROM staged WHERE task=t.id),"
         " (SELECT group_concat(d.needs) FROM deps d JOIN tasks n ON n.id=d.needs"
         " WHERE d.task=t.id AND n.status NOT IN ('done','deferred')"
         " AND NOT EXISTS (SELECT 1 FROM staged s WHERE s.task=d.needs AND s.verifier=t.id)))")
# An interrupted handoff may already have all its results. Route it to
# coordinator review instead of putting another run in a free worker slot.
OPEN_WORK = ("(EXISTS (SELECT 1 FROM checks WHERE task=t.id AND state='open') OR EXISTS"
             " (SELECT 1 FROM staged s JOIN checks c ON c.task=s.task WHERE s.verifier=t.id AND c.state='open'))")
REVIEW_ONLY = f"(EXISTS (SELECT 1 FROM checks WHERE task=t.id AND state='passed') AND NOT {OPEN_WORK})"
CLOSED = "('done','deferred')"
UPSTREAM = ("WITH RECURSIVE up(id) AS (SELECT needs FROM deps WHERE task=? UNION SELECT d.needs FROM deps d"
            " JOIN up ON d.task=up.id) SELECT id FROM up")  # every task the given one waits for, however far
DEPTH = 2  # a follow-up of a follow-up is the last new item in a chain; later ones go back to its first task
# Nice to have (nice=1): recorded and listed last, but it holds neither its row nor the task it came out of.
HOLDS = f"status NOT IN {CLOSED} AND nice=0"
CAP = 10    # follow-ups under one first task; S2/S3 findings past this are nice to have
STUCK = 5   # with this many follow-ups and half or more still open, fixes are not converging
ROUNDS = 3  # reviews of one first task and its pile; after these, more review adds findings, not fixes
RULINGS = 2  # different reasons one task's checks may be replaced for; after these the last ruling stands
REWRITES = 5  # an open task whose checks were replaced this often has a bar that keeps moving
USER_ONLY = ("licence", "reserved", "access")  # all a task may be blocked on the user for; a release is the user's to call, never a task
REVIEWERS = ("visual-review",)  # their S2/S3 findings are nice to have: a review fails checks, it does not add scope
FOLDED = "fixed and shown fixed: "
DOWN = ("WITH RECURSIVE down(id) AS (SELECT id FROM tasks WHERE parent=?1 UNION SELECT t.id FROM tasks t"
        " JOIN down ON t.parent=down.id) ")  # every item that came out of the given task, however far
EVENTS = "ledger.db.events"  # what happened and when, for the dashboard; the ledger itself keeps no history
WAITS_ON = "waits on {}:"  # in a task's note: why it waits for a running task (dep --why)
HOLD = "ledger.db.hold"  # present while launches are on hold (a pause): the free-slot check stays silent
# Launchable tasks; rank() orders them. frees: open work that waits, directly or through others, for this task.
NEXT = ("WITH RECURSIVE dn(root,id) AS (SELECT needs, task FROM deps UNION SELECT dn.root, d.task FROM deps d"
        f" JOIN dn ON d.needs=dn.id), frees(root,n) AS (SELECT dn.root, count(*) FROM dn JOIN tasks o ON o.id=dn.id"
        f" WHERE o.status NOT IN {CLOSED} GROUP BY dn.root)"
        " SELECT t.id, coalesce(t.row,'NO ROW'), 'P' || t.pri || coalesce(' frees ' || f.n, '')"
        " || CASE t.agent WHEN '' THEN '' ELSE ' @' || t.agent END,"
        " t.kind || ' ' || t.sev || CASE t.nice WHEN 1 THEN ' nice-to-have' ELSE '' END, t.title, t.note FROM tasks t"
        f" LEFT JOIN frees f ON f.root=t.id WHERE t.status='queued' AND {WAITS} IS NULL AND NOT {REVIEW_ONLY}"
        " ORDER BY t.id LIMIT ?")
BIG = 20 * 1024 * 1024  # untracked files above this are left out of a snapshot


def studio_dir(start=None):
    env = os.environ.get("GAME_STUDIO_DIR")
    if env:
        return Path(env)
    here = Path(start or os.getcwd()).resolve()
    for d in (here, *here.parents):
        if (d / ".claude" / "game-studio").is_dir():
            return d / ".claude" / "game-studio"
    sys.exit("ledger: no .claude/game-studio folder here or above; run from the project.")


HARNESSES = (("claude", "claude"), ("codex", "codex"), ("agy", "antigravity"), ("antigravity", "antigravity"))


def ancestors():
    """Names of the processes above this one, nearest first."""
    table = {}  # pid -> (parent pid, executable name)
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class Entry(ctypes.Structure):
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("pid", wintypes.DWORD),
                        ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                        ("ppid", wintypes.DWORD), ("pri", wintypes.LONG), ("flags", wintypes.DWORD),
                        ("exe", wintypes.WCHAR * 260)]
        k32 = ctypes.WinDLL("kernel32")
        k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        for f in (k32.Process32FirstW, k32.Process32NextW):
            f.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        snap, e = k32.CreateToolhelp32Snapshot(2, 0), Entry()
        e.dwSize = ctypes.sizeof(Entry)
        more = k32.Process32FirstW(snap, ctypes.byref(e))
        while more:
            table[e.pid] = (e.ppid, e.exe)
            more = k32.Process32NextW(snap, ctypes.byref(e))
        k32.CloseHandle(snap)
    else:
        out = subprocess.run(["ps", "-e", "-o", "pid=,ppid=,comm="], capture_output=True, text=True).stdout
        for line in out.splitlines():
            f = line.split(None, 2)
            if len(f) == 3 and f[0].isdigit() and f[1].isdigit():
                table[int(f[0])] = (int(f[1]), f[2])
    names, pid, seen = [], os.getpid(), set()
    while pid in table and pid not in seen:  # a reused pid can close a loop
        seen.add(pid)
        pid, name = table[pid]
        names.append(os.path.basename(name).lower())
    return names[1:]


def agent_name(raw):
    who = raw.strip().lower()
    if who and not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", who):
        sys.exit(f"ledger: agent name {who!r} is not a name: letters, digits, - and _ only (e.g. claude, codex).")
    return who


_me = []
_studio = []  # the studio folder of the ledger this process opened


def in_temp():
    """The ledger in use is a throwaway one under the system temp folder: only there do the tests name the harness."""
    import tempfile
    folder = _studio[0] if _studio else os.environ.get("GAME_STUDIO_DIR")  # an adapter call opens no ledger first
    return bool(folder) and Path(tempfile.gettempdir()).resolve() in Path(folder).resolve().parents


def me():
    """The coordinator running this command, named by the harness it runs in and never by its own word: the
    nearest process above this one that is Claude Code, Codex or Antigravity. '' for a person at a terminal.
    Only when none is found does GAME_STUDIO_HARNESS count (a harness under another process name, or `none`
    for a person), so an agent inside a known harness cannot take another's name."""
    if not _me and "GAME_STUDIO_TEST_HARNESS" in os.environ and in_temp():  # the tests' process tree is not the subject
        who = agent_name(os.environ["GAME_STUDIO_TEST_HARNESS"])
        _me.append((who, who != "unknown"))
    if not _me:
        # shortcut: matches the executable name only, so a harness run as plain `node` is not seen; read the
        # command line too if one ships that way.
        try:
            found = [h for n in ancestors() for key, h in HARNESSES if key in n]
        except Exception:
            found = []
        stated = os.environ.get("GAME_STUDIO_HARNESS")
        _me.append((found[0], True) if found else (agent_name(stated or ""), stated is not None))
    return "" if _me[0][0] in ("none", "unknown") else _me[0][0]


def need_known():
    """Whoever takes a task is known: a harness was found, or one was stated."""
    me()
    if not _me[0][1]:
        sys.exit("ledger: who is taking this task? No harness (claude, codex, agy) runs above this command. Set "
                 "GAME_STUDIO_HARNESS=<name> in the harness configuration, or =none for a person at a terminal.")


def foreign(con, tid):
    """The other coordinator a task belongs to, '' when it is this one's or anyone's. A person at a terminal is
    no coordinator and is never refused: the user can always free a task a dead coordinator held."""
    own = (con.execute("SELECT agent FROM tasks WHERE id=?", (tid,)).fetchone() or [""])[0]
    return own if me() and own != me() else ""


def need_mine(con, tid, what):
    """Refuse to touch a task that belongs to another coordinator, or to touch an owned one without a name."""
    own = foreign(con, tid)
    if own:
        sys.exit(f"ledger: task {tid} belongs to agent {own}" + f", and you are {me() or 'no agent'}" + f". Not {what}: take "
                 f"another task from next, or leave the handoff to the user.")


def write_atomic(path, text):
    """Write beside the target and rename: a failed write never leaves a truncated file."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def connect(d, *, create_ignore=True):
    if (Path(d).resolve().parents[1] / ".git").is_file():
        sys.exit("ledger: linked worktree. Use the director's original checkout. Never restore a worker ledger.")
    _studio[:] = [Path(d)]
    db, sql = d / "ledger.db", d / "ledger.sql"
    restore = sql.exists() and (not db.exists() or db.stat().st_size == 0)
    con = sqlite3.connect(db, timeout=60, isolation_level=None)
    if restore:  # before foreign keys are on: the copy lists deps before the tasks they point at
        try:
            con.executescript(sql.read_text(encoding="utf-8"))
        except BaseException:
            con.close()
            db.unlink()  # never leave an empty database that hides the text copy
            raise
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript(SCHEMA)
    have = [c[1] for c in con.execute("PRAGMA table_info(tasks)")]
    for col, ddl in (("pri", "INTEGER NOT NULL DEFAULT 2 CHECK (pri BETWEEN 0 AND 3)"),  # ledger made by 1.9.0
                     ("parent", "INTEGER REFERENCES tasks(id)"),                         # ledger made before 1.9.4
                     ("nice", "INTEGER NOT NULL DEFAULT 0"),                             # ledger made before 1.10.0
                     ("agent", "TEXT NOT NULL DEFAULT ''")):                             # ledger made before 1.24.0
        if col not in have:
            con.execute(f"ALTER TABLE tasks ADD COLUMN {col} {ddl}")
    # Install after migration: older ledgers do not yet have the parent column.
    con.execute("CREATE INDEX IF NOT EXISTS tasks_parent_idx ON tasks(parent)")
    con.execute("CREATE INDEX IF NOT EXISTS tasks_row_idx ON tasks(row)")
    con.execute("CREATE INDEX IF NOT EXISTS deps_needs_idx ON deps(needs)")
    if create_ignore:
        ignore_database(d)
    return con


def prepare_reader(con):
    """A read-only consumer can precede the first ledger upgrade in an existing game."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='staged'").fetchone():
        con.execute("CREATE TEMP TABLE IF NOT EXISTS staged(task INTEGER PRIMARY KEY, verifier INTEGER)")
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='worker_runs'").fetchone():
        con.execute("CREATE TEMP TABLE IF NOT EXISTS worker_runs(task INTEGER PRIMARY KEY, kind TEXT, token TEXT, "
                    "returned INTEGER, launched INTEGER)")


def ignore_database(d):
    ignore = d / ".gitignore"
    if not ignore.exists():
        ignore.write_text("ledger.db*\n*.tmp\n", encoding="utf-8")


def now():
    return time.strftime("%Y-%m-%d %H:%M")


def emit(where, kind, **fields):
    """Append one line to the dashboard's event file (ledger.db.events, ignored with ledger.db*).
    where is the studio folder or an open ledger. Logging never fails a command or a hook."""
    try:
        d = where if isinstance(where, Path) else Path(where.execute("PRAGMA database_list").fetchone()[2]).parent
        with open(d / EVENTS, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": round(time.time(), 1), "kind": kind, **fields}) + "\n")
    except (OSError, sqlite3.Error):
        pass


def with_estimates(d, rows):
    """The launch list with each task's estimate. Severity and priority still decide; only among tasks they
    rank equally does a trusted estimate choose: most waiting work freed per expected minute first, and a
    task likely to need another run or to file follow-ups earlier, so its tail lands before the end."""
    import estimate
    est, model = estimate.for_tasks(d, [r[0] for r in rows])
    trust = {k: bool(t["trusted"]) for k, t in model["targets"].items()}
    typical = sorted(e["minutes"][0] for e in est.values())[len(est) // 2] if est else 1

    cost = {}  # minutes to a freed slot, for rank(); empty until the estimates have proved themselves
    for r in rows if trust["minutes"] else ():
        e = est[r[0]]
        minutes = typical if e["explore"] else e["minutes"][0]  # one in ten is placed as the fixed rule would
        tail = 1 + (e["again"] if trust["again"] else 0) + (e["followups"] if trust["followups"] else 0)
        cost[r[0]] = max(minutes, 0.5) / tail
    out = []
    for r in rows:
        e = est[r[0]]
        text = f"~{e['minutes'][0]:.0f} min (p85 {e['minutes'][1]:.0f})"
        out.append((r[0], r[1], f"{r[2]} | {text}", *r[3:]))
    runs = model.get("runs", 0)
    return out, (None if trust["minutes"] else f"{estimate.NOTICE} ({runs} runs so far); the order above is the fixed one."), cost


def detach(args):
    """Start a process that outlives the hook that called it: no inherited pipe, and outside the project so
    the project folder stays free to move or delete."""
    import subprocess
    import tempfile
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
              cwd=tempfile.gettempdir(), close_fds=True)
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        try:  # leave the job the calling session may be closed with
            subprocess.Popen(args, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **kw)
        except OSError:
            subprocess.Popen(args, creationflags=flags, **kw)
    else:
        subprocess.Popen(args, start_new_session=True, **kw)


def write(con, sql, args=()):
    if con.in_transaction:  # The caller already holds the write lock, e.g. a capacity check and claim.
        return con.execute(sql, args)
    con.execute("BEGIN IMMEDIATE")
    try:
        cur = con.execute(sql, args)
        con.execute("COMMIT")
        return cur
    except BaseException:
        con.execute("ROLLBACK")
        raise


def need_row(con, key, *, destination=False):
    if key is None:  # A finding can be unplaced until the coordinator identifies its row.
        return
    result = con.execute("SELECT milestone FROM rows WHERE key=?", (key,)).fetchone()
    if not result:
        sys.exit(f"ledger: no scope row '{key}' (see: row list).")
    if destination:
        need_open_milestone(con, result[0])


def milestone_key(name):
    return " ".join(name.split()).casefold()


def need_open_milestone(con, name):
    if name:
        locked = con.execute("SELECT name FROM closed_milestones WHERE key=?", (milestone_key(name),)).fetchone()
        if locked:
            sys.exit(f'ledger: milestone "{locked[0]}" is closed. Choose an open milestone or explicitly reopen '
                     f'with ledger.py milestone reopen "{locked[0]}".')


def milestone_command(con, action, name):
    """A scope lock is explicit. Progress and work already assigned to a row are unchanged."""
    if (action == "list") != (name is None) or (name is not None and not name.strip()):
        sys.exit('ledger: milestone list | milestone close NAME | milestone reopen NAME')
    with con:
        con.execute("BEGIN" if action == "list" else "BEGIN IMMEDIATE")
        names = {milestone_key(m): m for m, in con.execute("SELECT DISTINCT milestone FROM rows WHERE milestone<>''")}
        closed = dict(con.execute("SELECT key, name FROM closed_milestones"))
        names.update(closed)  # Still addressable after the last row moves out.
        if action == "list":
            show((names[k], "CLOSED" if k in closed else "OPEN") for k in sorted(names))
            return
        key = milestone_key(name)
        if key not in names:
            sys.exit(f'ledger: unknown milestone "{name}". See ledger.py milestone list.')
        if action == "close":
            con.execute("INSERT OR IGNORE INTO closed_milestones VALUES(?,?)", (key, names[key]))
        else:
            con.execute("DELETE FROM closed_milestones WHERE key=?", (key,))
    print(f'{names[key]} | {"CLOSED" if action == "close" else "OPEN"}')


def need_task(con, tid):
    r = con.execute("SELECT id FROM tasks WHERE id=?", (tid,)).fetchone()
    if not r:
        sys.exit(f"ledger: no task {tid}.")


def vet_checks(texts):
    for text in texts:
        if len(text.strip()) < 20:
            sys.exit(f"ledger: the check '{text}' is too vague. A check names the command to run or the result "
                     "to see, e.g. \"run_tests.sh combat passes\" or \"the 1280x720 capture shows the bar above the map\".")


def add_checks(con, tid, texts):
    """Acceptance checks: what must be shown before the task can be done. Never edited or deleted."""
    vet_checks(texts)
    for text in texts:
        write(con, "INSERT INTO checks(task,n,text,updated) VALUES(?1,(SELECT coalesce(max(n),0)+1 FROM checks"
              " WHERE task=?1),?2,?3)", (tid, text.strip(), now()))


def checks_left(con, tid):
    """(live checks, those not passed yet) for a task."""
    rows = con.execute("SELECT n, state FROM checks WHERE task=? AND state<>'replaced' ORDER BY n", (tid,)).fetchall()
    return len(rows), [str(n) for n, state in rows if state == "open"]


def has_open_work(con, tid):
    return con.execute(f"SELECT {OPEN_WORK} FROM tasks t WHERE id=?", (tid,)).fetchone()[0]


def blocking_children(con, tid):
    return [r[0] for r in con.execute(  # follow-ups and S0-S2 findings that do not simply wait for this one
        f"SELECT id FROM tasks c WHERE parent=? AND sev<>'S3' AND {HOLDS} AND NOT EXISTS"
        " (SELECT 1 FROM deps d WHERE d.task=c.id AND d.needs=c.parent)", (tid,))]


def staged_for(con, tid):
    return [r[0] for r in con.execute("SELECT task FROM staged WHERE verifier=? ORDER BY task", (tid,))]


def verifier_for(con, tid):
    row = con.execute("SELECT verifier FROM staged WHERE task=?", (tid,)).fetchone()
    return row[0] if row else None


def awaiting_review(con, row=None):
    return [i for i, in con.execute(
        f"SELECT t.id FROM tasks t WHERE ((t.status='queued' AND {REVIEW_ONLY} AND {WAITS} IS NULL)"
        " OR (t.status='running' AND EXISTS (SELECT 1 FROM worker_runs r WHERE r.task=t.id AND r.returned=1)))"
        " AND (?1='' OR t.agent IN ('',?1)) AND (?2 IS NULL OR t.row=?2) ORDER BY t.id", (me(), row))]


def check_stage_order(con):
    """Staging reverses readiness for just one edge. Reject indirect waits back to the builder."""
    if not con.execute("SELECT 1 FROM staged LIMIT 1").fetchone():
        return
    loop = con.execute(
        "WITH RECURSIVE edges(task,needs) AS ("
        " SELECT d.task,d.needs FROM deps d JOIN tasks n ON n.id=d.needs"
        f" WHERE n.status NOT IN {CLOSED} AND NOT EXISTS"
        " (SELECT 1 FROM staged s WHERE s.task=d.needs AND s.verifier=d.task)"
        " UNION ALL SELECT task,verifier FROM staged),"
        " path(start,id) AS (SELECT task,verifier FROM staged UNION"
        " SELECT p.start,e.needs FROM path p JOIN edges e ON e.task=p.id)"
        " SELECT start FROM path WHERE start=id LIMIT 1").fetchone()
    if loop:
        sys.exit(f"ledger: task {loop[0]} would wait on its own verification. "
                 "Verify the prerequisite first or split the batch.")


def verification_target_error(con, verifier, tid):
    # On a repair pass the verifier's own result can still be valid. A staged
    # member's open check alone is enough work for another combined pass.
    if not con.execute("SELECT 1 FROM tasks WHERE id=? AND status='queued' AND kind='task' AND nice=0 AND parent IS NULL",
                       (verifier,)).fetchone() or verifier_for(con, verifier) or not checks_left(con, verifier)[0]:
        return "Use a separate queued verification task with acceptance criteria, without --from."
    owner = foreign(con, verifier)
    if owner:
        return f"Verification task {verifier} belongs to agent {owner}."
    if not con.execute("SELECT 1 FROM deps WHERE task=? AND needs=?", (verifier, tid)).fetchone():
        return f"Verification task {verifier} must be planned --after {tid}."


def stage(con, ids, verifier, note):
    """Release builders together without accepting work or removing any --after edge."""
    need_known()
    with con:
        con.execute("BEGIN IMMEDIATE")
        for tid in ids:
            need_task(con, tid)
            need_mine(con, tid, "staged")
            require_return(con, tid)
            require_integration(con, tid)
            error = verification_target_error(con, verifier, tid)
            if error:
                sys.exit("ledger: " + error)
            if not con.execute(f"SELECT 1 FROM tasks t WHERE id=? AND status='running' AND {WAITS} IS NULL",
                               (tid,)).fetchone():
                sys.exit(f"ledger: stage only a running task with no unmet prerequisites. Inspect task {tid}.")
            if not checks_left(con, tid)[1] or staged_for(con, tid):
                sys.exit(f"ledger: task {tid} needs open checks and cannot itself be verifying a batch.")
            con.execute("UPDATE tasks SET status='queued',updated=?,note=trim(note || ' | ' || ?, ' |') WHERE id=?",
                        (now(), note, tid))
            con.execute("INSERT INTO staged(task,verifier) VALUES(?,?)", (tid, verifier))
        check_stage_order(con)
        if me():
            con.execute("UPDATE tasks SET agent=? WHERE id=? AND agent=''", (me(), verifier))
    for tid in ids:
        emit(con, "status", id=tid, was="running", to="queued", by=me(), verifier=verifier, note=note)
    print(f"Staged {', '.join(map(str, ids))} for verification by task {verifier}. Checks stay open. "
          f"Use focus {verifier} before the combined run.")


def completion_problem(con, tid):
    members = staged_for(con, tid)
    if members:
        return (f"ledger: review staged task(s) {', '.join(map(str, members))} first. "
                "Accept verified items or requeue the ones needing fixes.")
    left = [str(i) for i in blocking_children(con, tid)]
    if left:
        return (f"ledger: task {tid} is not done: item(s) {', '.join(left)} came out of it (follow-up tasks, "
                 f"S0-S2 findings) and are still open. Finish them first, or requeue {tid} --note "
                 "\"<what remains>\" and fix them in this task.")
    total, open_ = checks_left(con, tid)
    if not total or open_:
        return (f"ledger: task {tid} is not done: " + (f"check(s) {', '.join(open_)} have not passed (check list "
                 f"{tid}; check pass {tid} N --evidence PATH)." if total else "it has no acceptance check. Add "
                 f"what must be shown (check add {tid} \"<command or result>\"), then pass it with evidence."))
    verifier = verifier_for(con, tid)
    waits = con.execute(f"SELECT {WAITS} FROM tasks t WHERE id=?", (verifier or tid,)).fetchone()[0]
    if waits:
        return f"ledger: task {tid} still needs input from task(s) {waits}. Finish those first."


def check_history(d, ids):
    """Read the check events for a batch once, even when the event log spans months."""
    by_id = {}
    try:
        with (d / EVENTS).open("rb") as log:
            for raw in log:
                if b'"check"' not in raw:
                    continue
                try:
                    e = json.loads(raw)
                    if isinstance(e, dict) and e.get("kind") == "check" and e.get("id") in ids:
                        by_id.setdefault(e["id"], []).append(e)
                except (ValueError, TypeError):
                    continue
    except FileNotFoundError:
        pass
    return by_id


def failed_proofs(events):
    """Show only current failures. Earlier rounds stay in the event log."""
    proofs = {}
    for event in events:
        n = event.get("n")
        if event.get("action") == "fail" and event.get("proof"):
            proofs[n] = event["proof"]
        else:
            proofs.pop(n, None)
    return proofs


def review_warning(con, tid, brief="", role="", history=None, *, advisory=False):
    """A repeated failure of one open check warrants triage. Separate checks often share a review."""
    if not tid:
        return
    active = {row[0] for row in con.execute("SELECT n FROM checks WHERE task=? AND state='open'", (tid,))}
    if not active:
        return
    db = Path(con.execute("PRAGMA database_list").fetchone()[2])
    failures = {}
    if history is None:
        history = check_history(db.parent, {tid})
    for event in history.get(tid, ()):
        n = event.get("n")
        if not isinstance(n, int) or n not in active:
            continue
        if event.get("action") == "fail":
            key = (n, event.get("defect") or "")
            failures.setdefault(key, []).append(event.get("ts", 0))
        else:
            failures = {key: times for key, times in failures.items() if key[0] != n}
    if not failures:
        return
    target = re.search(r"^DEFECT: *(\d+) +([\w.-]+) *$", brief, re.M)
    key = (int(target[1]), target[2]) if target else max(failures, key=lambda k: len(failures[k]))
    if key not in failures:
        return "DEFECT must match an open failure. Use DEFECT: check-number defect-id from check list."
    check, defect = key
    count = len(failures[key])
    if count < 2:
        if advisory:
            # Distinct defects can share a broad criterion. Flag repeated passes
            # through review without treating them as identical launch blockers.
            counts = {}
            for (number, _), times in failures.items():
                counts[number] = counts.get(number, 0) + len(times)
            number = max(counts, key=counts.get)
            if counts[number] >= STUCK:
                return (f"Check {number} has {counts[number]} failures across different defects. "
                        "Inspect the full criterion, group remaining repairs on this ID and verify together.")
        return
    prefix = f"Task {tid} check {check} failed {count} times" + (f" for {defect}" if defect else "") + ". "
    if defect and not target:
        return prefix + f"Scope this brief to one recorded failure, e.g. DEFECT: {check} {defect}"
    cause = re.search(r"^ROOT CAUSE:[ \t]*(.+)$", brief, re.M)
    cause = cause[1].strip() if cause else ""
    if count == 2 and cause == "to be found by this worker":
        return
    # Paths are relative to the game, including when a hook runs from the plugin directory.
    def evidence(label, since=0):
        line = re.search(rf"^{label}:[ \t]*(.+)$", brief, re.M)
        if not line:
            return False
        path = Path(line[1].strip().strip('"'))
        if str(path).startswith(("//", "\\\\")):
            return False
        root = db.parents[2]
        try:
            path = (root / path).resolve()
            return path.is_relative_to(root) and path.is_file() and path.stat().st_size > 0 and path.stat().st_mtime >= since
        except (OSError, ValueError):
            return False

    if count >= 4 and not evidence("NEW EVIDENCE", failures[key][-1]):
        return prefix + "Stop retries. Keep the safest version and report. Resume only with NEW EVIDENCE: path created or updated after the failure."
    if count >= 3 and cause == "to be ruled by this worker" and role == "designer":
        return
    if count >= 3 and not evidence("RULING"):
        return prefix + "Get a final designer ruling (designer only: ROOT CAUSE: to be ruled by this worker). Cite RULING: path on the fix."
    change = re.search(r"^CHANGE:[ \t]*(.+)$", brief, re.M)
    if (cause and not cause.startswith(("<", "to be ")) and change and change[1].strip() and not change[1].strip().startswith("<")
            and change[1].strip().casefold() != cause.casefold() and evidence("EVIDENCE")):
        return
    return prefix + ("Diagnosis only: ROOT CAUSE: to be found by this worker. " if count == 2 else "") + (
        "For a fix supply separate lines ROOT CAUSE: diagnosis, EVIDENCE: file path, CHANGE: different approach.")


def detail(con, tid, history):
    import migrations
    need_task(con, tid)
    title, row, st, pri, agent, owner, note, evidence, parent, waits = con.execute(
        f"SELECT title,row,status,pri,agent,owner,note,evidence,parent,{WAITS} FROM tasks t WHERE id=?", (tid,)).fetchone()
    print(f"#{tid} {st} P{pri} | {row or 'NO ROW'} | @{agent or 'unassigned'} | {owner or 'no owner'} | {title}")
    if summary := migrations.summary(con, tid):
        print(summary)
    if hint := worker_hint(con, tid):
        print(hint)
    for label, value in (("Parent", parent), ("Waits for", waits), ("Note", note), ("Evidence", evidence)):
        if value:
            print(f"{label}: {value}")
    show(con.execute("SELECT 'check',n,state,text,evidence,note FROM checks WHERE task=? ORDER BY n", (tid,)))
    for n, path in failed_proofs(history.get(tid, ())).items():
        print(f"Failed evidence for check {n}: {path}")
    show(con.execute(f"SELECT 'follow-up',id,status,sev,title FROM tasks WHERE parent=? AND {HOLDS}", (tid,)))
    verifier = verifier_for(con, tid)
    members = staged_for(con, tid)
    if verifier:
        print(f"Staged for verification by #{verifier}. Do not relaunch this builder. "
              "Requeue only for a repair. Accept after reviewing the combined evidence.")
        return
    if members:
        print("Verify together after all inputs settle:", *members)
    if st in ("done", "deferred"):
        print("Closed. Record new work with finding --from", tid)
        return
    problem = completion_problem(con, tid)
    warning = review_warning(con, tid, history=history, advisory=True)
    if warning:
        print(warning)
    print(problem or "Acceptance requirements met. Verify the evidence before accepting.")
    total, pending = checks_left(con, tid)
    if foreign(con, tid):
        print(f"Leave this with {agent}. Run ledger.py next for your own work.")
    elif waits:
        print("Resolve prerequisites first. Run ledger.py show", str(waits).split(",")[0])
    elif st == "blocked":
        print(f"After the user supplies the missing input, run ledger.py requeue {tid}.")
    elif not problem:
        print(f"After review run ledger.py done {tid} --evidence PATH.")
    elif not total:
        print(f'Run ledger.py check add {tid} "Observable acceptance criterion with a concrete test".')
    elif pending:
        print(f"Pending checks: {', '.join(pending)}. At the verification checkpoint record each observed result "
              f"with ledger.py check pass {tid} N --evidence PATH or check fail {tid} N --note DEFECT.")
    elif members:
        print(f"Inspect the remaining combined checks with ledger.py focus {tid}.")
    elif st == "queued":
        print("Check for automatic closure after the last follow-up with ledger.py show", tid)


def chain(con, tid):
    """tid, the task it came from, and so on back to the first task of the chain."""
    ids = [tid]
    while True:
        p = con.execute("SELECT parent FROM tasks WHERE id=?", (ids[-1],)).fetchone()[0]
        if not p or p in ids:
            return ids
        ids.append(p)


def pile(con, first):
    """(follow-ups that came out of a first task, those still open). Nice-to-have ones are not counted."""
    total, open_ = con.execute(DOWN + "SELECT count(*), coalesce(sum(status NOT IN ('done','deferred')),0) FROM tasks"
                               " WHERE nice=0 AND id IN (SELECT id FROM down)", (first,)).fetchone()
    # A folded follow-up is open only while its task is: one the user dropped owes nothing.
    folded, fopen = con.execute("SELECT count(*), coalesce(sum(state='open' AND EXISTS (SELECT 1 FROM tasks t WHERE"
                                f" t.id=task AND t.status NOT IN {CLOSED})),0) FROM checks WHERE task=? AND"
                                " state<>'replaced' AND text LIKE ?", (first, FOLDED + "%")).fetchone()
    return total + folded, open_ + fopen


def rounds(con, first):
    """Reviews launched on a first task and on everything that came out of it."""
    marks = ",".join(f"?{i + 2}" for i in range(len(REVIEWERS)))
    return con.execute(DOWN + f"SELECT count(*) FROM tasks WHERE kind='task' AND owner IN ({marks}) AND"
                       " (id=?1 OR id IN (SELECT id FROM down))", (first, *REVIEWERS)).fetchone()[0]


def stuck(con, tid=None):
    """First tasks whose fixes are not converging: (task, follow-ups, still open). For one item's chain, or all."""
    firsts = [chain(con, tid)[-1]] if tid else [r[0] for r in con.execute(
        "SELECT DISTINCT p.id FROM tasks p JOIN tasks c ON c.parent=p.id WHERE p.parent IS NULL ORDER BY p.id")]
    out = []
    for f in firsts:
        total, open_ = pile(con, f)
        # shortcut: no history is kept, so a pile that grows while it closes is caught by size alone
        if (total >= STUCK and open_ * 2 >= total or total >= 2 * CAP and open_ >= STUCK
                or open_ and rounds(con, f) >= ROUNDS):
            out.append((f, total, open_))
    return out


def rewritten(con, tid=None):
    """Open tasks whose checks were replaced REWRITES times or more: (task, times). For one item's chain, or all."""
    ids = chain(con, tid) if tid else None
    return [r for r in con.execute(
        f"SELECT c.task, count(*) FROM checks c JOIN tasks t ON t.id=c.task WHERE c.state='replaced' AND t.status"
        f" NOT IN {CLOSED} GROUP BY c.task HAVING count(*)>=? ORDER BY c.task", (REWRITES,)) if ids is None or r[0] in ids]


def plan_task(con, project, args):
    """Serialize the Hybrid scope check and insertion across directors."""
    import codex_adapter
    major = codex_adapter.major_review(project)
    with con:
        con.execute("BEGIN IMMEDIATE")
        note = args.note
        if major:
            needs = parse_ids(con, args.after)
            if args.parent.lower() != "none":
                if not args.parent.isdecimal():
                    sys.exit("ledger: --from takes a task ID or none.")
                parent = int(args.parent)
                need_task(con, parent)
                if parent not in needs:
                    sys.exit(f"ledger: no task created. Fix on task {parent}. Run show {parent}, use check fail "
                             "for a broken criterion (reopens done) or check add for missing criteria on open work. "
                             "Finish existing blockers first. Do not retry as a standalone task or review.")
            elif not needs and not args.independent.strip():
                active = con.execute(f"SELECT id FROM tasks WHERE row=? AND {HOLDS} ORDER BY id LIMIT 8",
                                     (args.row,)).fetchall()
                if active:
                    ids = " ".join(str(i) for i, in active)
                    sys.exit(f"ledger: no task created. Inspect existing work with focus {ids}. Fix on the matching "
                             "ID. Only for a separate requested outcome use --independent with the reason.")
        if args.independent.strip():
            note = " | ".join(filter(None, [note, "Independent outcome: " + args.independent.strip()]))
        return add_task(con, args.title, args.row, note=note, pri=args.pri, after=args.after,
                        parent=args.parent, checks=args.check)


def add_task(con, title, row, kind="task", sev="", evidence="", note="", status="queued", pri=2, after="",
             parent=None, checks=()):
    """Returns the line to print. A third generation of follow-ups is not a new item: it goes on
    the first task of its chain, which opens again, so a chain cannot run on forever. An S2/S3
    finding from a review, or past the cap on its first task, is nice to have: it holds nothing."""
    if not con.in_transaction:
        with con:
            con.execute("BEGIN IMMEDIATE")
            return add_task(con, title, row, kind, sev, evidence, note, status, pri, after, parent, checks)
    if str(parent or "none").lower() == "none":
        parent = None
    else:
        try:
            parent = int(parent)
        except ValueError:
            sys.exit("ledger: --from takes the ID of the task this came out of, or none.")
        need_task(con, parent)
        row = row or con.execute("SELECT row FROM tasks WHERE id=?", (parent,)).fetchone()[0]
    need_row(con, row, destination=True)
    vet_checks(checks)
    needs = parse_ids(con, after)
    t = now()
    nice = ""
    if parent:
        ids = chain(con, parent)
        first = ids[-1]
        if kind == "finding" and sev in ("S2", "S3"):  # S0/S1 are never nice to have
            # A review is a reviewer's task made to wait for the task it reviews (add --from X --after X).
            if con.execute("SELECT owner FROM tasks p WHERE id=? AND EXISTS (SELECT 1 FROM deps d WHERE d.task=p.id"
                           " AND d.needs=p.parent)", (parent,)).fetchone() in [(r,) for r in REVIEWERS]:
                nice = f"it is outside the checks of the review, task {parent}"
            elif pile(con, first)[0] >= CAP:
                nice = f"task {first} already has {CAP} follow-ups"
            elif rounds(con, first) >= ROUNDS:
                nice = f"task {first} and its follow-ups were already reviewed {ROUNDS} times"
        review = kind == "task" and parent in needs  # a review adds no work to the chain, so it is never folded
        if not nice and not review and len(ids) > DEPTH and (
                original := con.execute("SELECT status FROM tasks WHERE id=?", (first,)).fetchone()[0]) != "deferred":
            need_row(con, con.execute("SELECT row FROM tasks WHERE id=?", (first,)).fetchone()[0], destination=True)
            what = " ".join(x for x in (f"[{kind} {sev}".strip() + f" from task {parent}, {t}]", title, evidence) if x)
            write(con, "UPDATE tasks SET status=CASE status WHEN 'done' THEN 'queued' ELSE status END, updated=?,"
                  " note=trim(note || ' | ' || ?, ' |') WHERE id=?", (t, what, first))
            add_checks(con, first, [FOLDED + title, *checks])  # it cannot close again without this
            if original == "done":
                emit(con, "status", id=first, was="done", to="queued", by=me(), note="Reopened by a folded follow-up")
            emit(con, "folded", id=first, parent=parent, title=title, sev=sev)
            return (f"NOT a new item: task {parent} is already a follow-up of a follow-up (chain "
                    f"{' > '.join(map(str, reversed(ids)))}). Recorded on task {first}, which is open again: its "
                    "next worker finishes everything in its note in one go, starting from the root cause.")
    if kind == "finding" and parent and sev in ("S2", "S3") and not nice and not checks:
        nice = 'it names no check (--check "<what is seen when it is fixed>")'
    same = con.execute(  # the reporter sees what is already open here before a second copy is worked on
        "SELECT id, substr(title, 1, 70) FROM tasks WHERE kind='finding' AND row IS ?1 AND row IS NOT NULL AND"
        f" status NOT IN {CLOSED} ORDER BY parent IS ?2 DESC, id DESC LIMIT 6", (row, parent)).fetchall() \
        if kind == "finding" else []
    # A wait planned before the needed task started is the plan's order (QA after its iteration), not a way to
    # empty next: it carries its reason, so the Stop hook never asks to drop it once that task runs.
    note = " | ".join([note] * bool(note) + [WAITS_ON.format(n) + " planned order" for n in needs if con.execute(
        "SELECT status!='running' FROM tasks WHERE id=?", (n,)).fetchone()[0]])
    tid = write(con, "INSERT INTO tasks(row,title,kind,sev,status,evidence,note,created,updated,pri,parent,nice)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (row, title, kind, sev, status, evidence, note, t, t, 3 if nice else pri, parent, bool(nice))).lastrowid
    add_deps(con, tid, needs)
    add_checks(con, tid, checks)
    if status not in ("done", "deferred"):
        import migrations
        migrations.enrol(con, tid, title)
    if title != "imported as done":
        emit(con, "opened", id=tid, item=kind, sev=sev, row=row, title=title, parent=parent, nice=bool(nice), by=me())
    seen = "".join(f"\n  open on this row: {i} {t}" for i, t in same) + (
        f"\nIf one fix would close both this and one of those, it is the same defect: dup {tid} --of ID." if same else "")
    if nice:
        return (f"finding {tid} recorded as NICE TO HAVE ({nice}): it is listed last and holds neither its row "
                f"nor task {parent}. A defect that breaks a check is recorded on the check (check fail), and a "
                "crash, dead end, broken feature or anything that worked before this task and now fails is S0 or S1."
                + seen)
    if kind == "task":
        return f"task {tid} queued on row {row}"
    return f"finding {tid} recorded" + (f" on row {row}; the row is open until it is closed" if row
                                        else " WITHOUT a row: the coordinator attaches it (move) or asks the user") + seen


def parse_ids(con, text, exist=True):
    try:
        ids = [int(x) for x in text.replace(",", " ").split()]
    except ValueError:
        sys.exit("ledger: task IDs are numbers, e.g. --after 12,15")
    for i in ids if exist else ():
        need_task(con, i)
    return ids


def add_deps(con, tid, needs):
    """tid waits for every task in needs. A dependency that would close a loop is refused."""
    for n in needs:
        loop = n == tid or con.execute(UPSTREAM + " WHERE id=?", (n, tid)).fetchone()
        if loop:
            sys.exit(f"ledger: task {tid} cannot wait for {n}: {n} already waits for {tid}.")
        write(con, "INSERT OR IGNORE INTO deps(task,needs) VALUES(?,?)", (tid, n))


def rewire(con, old, new):
    """Every open task that waits for old waits for new instead. All of them or none."""
    need_task(con, new)
    con.execute("BEGIN IMMEDIATE")
    try:
        waiters = [r[0] for r in con.execute(
            f"SELECT d.task FROM deps d JOIN tasks t ON t.id=d.task WHERE d.needs=? AND t.status NOT IN {CLOSED}"
            " ORDER BY d.task", (old,))]
        above = {new} | {r[0] for r in con.execute(UPSTREAM, (new,))}
        loop = sorted(set(waiters) & above)
        if old == new or loop:
            sys.exit(f"ledger: nothing changed. Task {new} cannot replace {old}: it is, or already waits for, "
                     f"task(s) {', '.join(map(str, loop or [old]))}.")
        for w in waiters:
            con.execute("INSERT OR IGNORE INTO deps(task,needs) VALUES(?,?)", (w, new))
            con.execute("DELETE FROM deps WHERE task=? AND needs=?", (w, old))
        check_stage_order(con)
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return waiters


def dep_problems(con):
    """Dependencies that hold work back wrongly, or no longer hold it. Each line names its fix."""
    out = []
    why = {None: "does not exist (so it holds nothing back)",
           "blocked": "is blocked on the user: get the answer and requeue it, or the waiter never launches",
           "deferred": "was deferred by the user and never done (so it holds nothing back)"}
    for task, needs, st in con.execute(
            "SELECT d.task, d.needs, n.status FROM deps d JOIN tasks t ON t.id=d.task LEFT JOIN tasks n ON n.id=d.needs"
            f" WHERE t.status NOT IN {CLOSED} AND (n.id IS NULL OR n.status IN ('blocked','deferred'))"
            " ORDER BY d.needs, d.task"):
        out.append(f"task {task} waits for task {needs}, which {why[st]}. Fix: rewire {needs} NEW_ID (moves every "
                   f"waiter to the task that now does that work), or dep {task} --drop {needs}")
    loop = [str(r[0]) for r in con.execute(
        "WITH RECURSIVE up(start,id) AS (SELECT task,needs FROM deps UNION SELECT up.start,d.needs FROM deps d"
        " JOIN up ON d.task=up.id) SELECT DISTINCT start FROM up WHERE start=id ORDER BY start")]
    if loop:
        out.append(f"tasks {', '.join(loop)} wait for each other in a loop and can never launch. "
                   "Fix: dep ID --drop ID on the wrong link")
    queued, running = (con.execute("SELECT count(*) FROM tasks WHERE status=?", (s,)).fetchone()[0]
                       for s in ("queued", "running"))
    free = con.execute(f"SELECT count(*) FROM tasks t WHERE status='queued' AND {WAITS} IS NULL").fetchone()[0]
    if queued and not free and not running:
        out.append(f"{queued} queued task(s) and none can launch: every one waits for another. Fix: read the "
                   "'waits for' column of list, then dep or rewire")
    return out


def worker_hint(con, tid):
    run = con.execute("SELECT kind,token,returned FROM worker_runs WHERE task=? AND kind<>'direct'", (tid,)).fetchone()
    if run and run[2]:
        return "Worker returned. Review or stage the result without relaunching."
    if run:
        command = f"T3 finish or collect for #{tid}" if run[0] == "t3" else f"ledger.py returned {run[1]}"
        return f"Worker reservation {run[1]}. After confirmed final delivery use {command}."


def require_return(con, tid, exited=None):
    """A task transition must not hide a live worker, even when its checks already passed."""
    run = con.execute("SELECT kind,token FROM worker_runs WHERE task=? AND kind<>'direct' AND returned=0",
                      (tid,)).fetchone()
    if exited is not None:
        if not run or run[1] != exited:
            sys.exit("ledger: --exited must match the current native task_name or T3 reservation title.")
    elif run:
        sys.exit(f"ledger: task {tid} still has a worker reservation. {worker_hint(con, tid)} "
                 "Only for confirmed interrupted or failed launches use requeue ID --exited RUN --note REASON.")


def require_integration(con, tid):
    if con.execute("SELECT 1 FROM worker_trees WHERE task=? AND active=1 AND integrated=''", (tid,)).fetchone():
        sys.exit(f"ledger: task {tid} has an unintegrated worktree. Review and integrate its exact commit first.")


def set_status(con, tid, status, note="", owner=None, evidence=None, execution=None, *, t3_title=None, exited=None):
    if not con.in_transaction:
        with con:
            con.execute("BEGIN IMMEDIATE")
            return set_status(con, tid, status, note, owner, evidence, execution, t3_title=t3_title, exited=exited)
    need_task(con, tid)
    was = con.execute("SELECT status FROM tasks WHERE id=?", (tid,)).fetchone()[0]
    if status in ("running", "done"):
        import migrations
        migrations.enrol(con, tid, con.execute("SELECT title FROM tasks WHERE id=?", (tid,)).fetchone()[0])
        migrations.guard(con, tid, status)
    if status != "running":
        if exited is not None and (status != "queued" or not note.strip()):
            sys.exit("ledger: requeue --exited needs a checkpoint or launch failure in --note.")
        require_return(con, tid, exited)
        if status == "done":
            require_integration(con, tid)
    sets, args = ["status=?", "updated=?"], [status, now()]
    if status == "queued" and was != "done" and foreign(con, tid):
        sets.append("agent=''")
    for col, val in (("owner", owner), ("evidence", evidence)):
        if val:
            sets.append(f"{col}=?")
            args.append(val)
    if note:
        sets.append("note=trim(note || ' | ' || ?, ' |')")
        args.append(note)
    guard, params = "", [tid]
    if status == "running":
        # Claim and transition together. A losing start must never overwrite the winner's evidence.
        guard = f" AND status=? AND status!='running' AND {WAITS} IS NULL AND NOT {REVIEW_ONLY}"
        params.append(was)
        if me():
            sets.append("agent=?")
            args.append(me())
            guard += " AND agent IN ('', ?)"
            params.append(me())
    if not write(con, f"UPDATE tasks AS t SET {', '.join(sets)} WHERE id=?{guard}", (*args, *params)).rowcount:
        sys.exit(f"ledger: task {tid} is not ready to start. Refresh ownership, dependencies and results with focus {tid}.")
    token = None
    if status == "running" and execution and (execution == "direct" or t3_title or me() == "codex"
            or worktree_project(con)):
        token = t3_title or (f"task_{tid}_{os.urandom(8).hex()}" if execution == "delegated" else "")
        con.execute("INSERT INTO worker_runs(task,kind,token) VALUES(?,?,?)",
                    (tid, "t3" if t3_title else execution, token))
    emit(con, "status", id=tid, was=was, to=status, owner=owner or "", note=note, by=me(), **({"execution": execution} if execution else {}))
    return token


def worktree_project(con):
    import workspace
    db = con.execute("PRAGMA database_list").fetchone()[2]
    return bool(db and workspace.enabled(Path(db).resolve().parents[2]))


def tally(con):
    """The numbers of the status line (and of the dashboard)."""
    total = con.execute("SELECT count(*) FROM rows").fetchone()[0]
    # Group once instead of scanning all tasks twice for each scope row. Empty rows stay open.
    done = con.execute(
        "SELECT count(*) FROM (SELECT t.row FROM tasks t JOIN rows r ON t.row=r.key "
        f"GROUP BY t.row HAVING max({HOLDS})=0)"
    ).fetchone()[0]
    nice = con.execute(f"SELECT count(*) FROM tasks WHERE nice=1 AND status NOT IN {CLOSED}").fetchone()[0]
    n = dict(con.execute("SELECT status, count(*) FROM tasks GROUP BY status").fetchall())
    # A nice-to-have item never asks for the user: one blocked before it was demoted is not counted.
    n["blocked"] = con.execute("SELECT count(*) FROM tasks WHERE status='blocked' AND nice=0").fetchone()[0]
    waiting = con.execute(f"SELECT count(*) FROM tasks t WHERE status='queued' AND {WAITS} IS NOT NULL").fetchone()[0]
    findings, loose = con.execute(
        f"SELECT count(*), coalesce(sum(row IS NULL),0) FROM tasks WHERE kind='finding' AND {HOLDS}"
    ).fetchone()
    today = con.execute(  # more opened than closed, day after day: work is being passed on, not finished
        "SELECT (SELECT count(*) FROM tasks WHERE created LIKE ?1 AND title<>'imported as done'),"
        f" (SELECT count(*) FROM tasks WHERE updated LIKE ?1 AND status IN {CLOSED} AND title<>'imported as done')",
        (now()[:10] + "%",)).fetchone()
    held = con.execute(
        "SELECT (SELECT count(*) FROM tasks WHERE nice=0 AND created LIKE ?1 AND title<>'imported as done'),"
        f" (SELECT count(*) FROM tasks WHERE nice=0 AND updated LIKE ?1 AND status IN {CLOSED} AND"
        " title<>'imported as done')", (now()[:10] + "%",)).fetchone()
    staged = con.execute("SELECT count(*) FROM staged").fetchone()[0]
    return {"rows": total, "rows_done": done, "nice": nice, "waiting": waiting, "staged": staged, "findings": findings, "loose": loose,
            "opened": today[0], "closed": today[1], "held_opened": held[0], "held_closed": held[1],
            **{st: n.get(st, 0) for st in ("queued", "running", "blocked", "deferred", "done")}}


def status_line(con):
    n = tally(con)
    if not n["rows"]:
        return ("ledger: EMPTY, no scope rows yet. Migrate before any launch: import the scope rows "
                "(row import), then add every open item as a task or finding on its row.")
    pct = f"{100 * n['rows_done'] / n['rows']:.1f}%"
    staged = f", {n['staged']} staged for verification" if n["staged"] else ""
    return (f"ledger: {n['rows_done']}/{n['rows']} scope rows done ({pct}) | tasks: {n['queued']} queued "
            f"({n['waiting']} waiting on another task{staged}), "
            f"{n['running']} running, {n['blocked']} blocked on the user | open findings: "
            f"{n['findings']} ({n['loose']} without a row) | deferred by the user: {n['deferred']}"
            f" | today: {n['opened']} opened, {n['closed']} closed (holding work: {n['held_opened']} opened, "
            f"{n['held_closed']} closed) | nice to have: {n['nice']}")


def rank(con, rows, cost=None):
    """NEXT rows, best first. S0 leads, and nice-to-have work that frees nothing trails. Between them:
    1. blockers: the task that frees the most waiting work, nice-to-have or not;
    2. side by side: tasks of one scope row tend to touch the same files, so one task per row first,
       rows with no running worker before busy ones, then the seconds;
    3. the user's priority, then the finding's severity, then the shortest estimated run (a slot back
       sooner), then the row with the least open work left (a scope row closed), then the oldest."""
    busy = dict(con.execute("SELECT row, count(*) FROM tasks WHERE status='running' AND row IS NOT NULL GROUP BY row"))
    left = dict(con.execute(f"SELECT row, count(*) FROM tasks WHERE {HOLDS} AND row IS NOT NULL GROUP BY row"))
    cost, items = cost or {}, []
    for r in rows:
        frees = int((re.search(r"frees (\d+)", r[2]) or [0, 0])[1])
        sev = (re.search(r" (S\d)", r[3]) or [0, "S9"])[1]  # a plain task carries no severity
        items.append((("nice-to-have" in r[3] and not frees, -frees, r[2].split()[0], sev, cost.get(r[0], 0),
                       left.get(r[1], 0), r[0]), r))
    items.sort(key=lambda x: (" S0" not in x[1][3], x[0]))
    seen, out = {}, []
    for k, r in items:  # the turn of a task inside its row, counted in rank order
        turn = busy.get(r[1], 0) + seen.get(r[1], 0) if r[1] != "NO ROW" else 0
        seen[r[1]] = seen.get(r[1], 0) + 1
        tag = r[2] + (" row busy" if busy.get(r[1]) and "row busy" not in r[2] else "")
        out.append(((" S0" not in r[3], k[0], k[1], turn, k[2:]), (r[0], r[1], tag, *r[3:])))
    return [r for _, r in sorted(out, key=lambda x: x[0])]


def launchable(con, n, who=None):
    who = me() if who is None else who  # a named coordinator sees its own tasks and the unassigned ones, never another agent's
    rows = [r for r in con.execute(NEXT, (-1,)) if not who or (re.search(r" @(\S+)", r[2]) or [0, who])[1] == who]
    return rank(con, rows)[:n]


def on_hold(d):
    """Launches are on hold for every coordinator (`hold`) or for this one (`hold --mine`)."""
    return (d / HOLD).exists() or bool(me()) and (d / f"{HOLD}.{me()}").exists()


def running_count(con, who=None):
    """Count reserved and active workers. Unclassified legacy runs still occupy a slot."""
    who = me() if who is None else who
    prepare_reader(con)
    return con.execute("SELECT count(*) FROM tasks t WHERE status='running' AND (?='' OR agent IN ('',?)) "
                       "AND NOT EXISTS (SELECT 1 FROM worker_runs r WHERE r.task=t.id AND (r.kind='direct' OR r.returned=1))",
                       (who, who)).fetchone()[0]


def capacity(con, d, rows, *, batch=False, row=None):
    import codex_adapter
    project = d.parent.parent
    limits = codex_adapter.caps(project)
    cap = limits["max_workers"]
    n = tally(con)
    running = running_count(con)
    total = running_count(con, "")
    free = codex_adapter.worker_slots(limits, running, total) if cap else None
    hold = on_hold(d)
    emit(d, "capacity", by=me(), running=running, cap=cap, ready=len(rows), hold=hold)
    print(f"Workers {running}/{cap or '?'} ({me() or 'all agents'}, {total} running globally) | Ready {len(rows)} | "
          f"Waiting {n['waiting']} | Blocked {n['blocked']} | Free slots {free if cap else '?'}")
    reviews = scoped(con, d, awaiting_review(con, row))
    if reviews:
        print("Results awaiting acceptance. Inspect evidence without relaunching: ledger.py focus", *reviews[:8])
    if any((project / ".codex/game-studio/locks").glob("*/")):
        print(f'Check resource conflicts before launch: codex_adapter.py lease list --project "{project}"')
    if hold:
        print("Launches on hold. Inspect ledger.py hold. Resume only the authorised scope with --mine --off or --all --off.")
    elif batch:
        print("Inspect the batch before launch. For Codex goals fill eligible slots using refill.")
    elif free == 0:
        print("At worker cap. Review a return before launching.")
    elif not rows and reviews:
        print("Record the review or invalidate stale checks with check invalidate ID N --note REASON.")
    elif not rows:
        print("No eligible queue entries. Check ledger.py list for dependencies, assignments and blockers.")
    elif not cap:
        print("Set <max_workers> in project.md and verify runtime capacity before launching.")
    else:
        ids = [r[0] for r in rows[:free]]
        owners = dict(con.execute("SELECT id,owner FROM tasks WHERE owner<>''"))
        print("Suggested reviews before launch (last owner where known): " +
              ", ".join(f"#{i} {owners.get(i, '')}".strip() for i in ids))
        print(f"Run ledger.py show {ids[0]}. Fill available slots or report the runtime limit or resource conflict.")


def focus_task(con, project, tid, history, affected):
    import migrations
    from evidence import short, location
    need_task(con, tid)
    title, row, st, agent, owner, note, path, parent, waits = con.execute(
        f"SELECT title,row,status,agent,owner,note,evidence,parent,{WAITS} FROM tasks t WHERE id=?", (tid,)).fetchone()
    checks = []
    verifier, members = verifier_for(con, tid), staged_for(con, tid)
    failures = failed_proofs(history.get(tid, ()))
    for n, state, text, file, defect in con.execute(
            "SELECT n,state,text,evidence,note FROM checks WHERE task=? AND state!='replaced' ORDER BY n", (tid,)):
        where = location(project, file)
        action = ("verify" if state == "open" else "recheck" if affected is None or n in affected or where not in ("file", "folder")
                  else "inspect")
        checks.append(dict(n=n, state=state, action="await" if waits and action != "inspect" else action,
                           criterion=short(text, 300), evidence=file,
                           location=where, failure=short(defect) if state == "open" else "",
                           failed_proof=failures.get(n, "") if state == "open" else ""))
    if set(affected or []).difference(c["n"] for c in checks):
        sys.exit(f"ledger: use live check numbers from show {tid} for --affected.")
    blockers = blocking_children(con, tid)
    warnings = []
    if summary := migrations.summary(con, tid):
        warnings.append(summary)
    if foreign(con, tid):
        warnings.append(f"leave with {agent}")
    if st not in ("running", "queued"):
        warnings.append(st)
    if verifier:
        warnings.append(f"staged for #{verifier}, do not relaunch")
    elif waits:
        warnings.append("unmet dependencies")
    if members:
        warnings.append("review staged tasks before closing")
    if not checks:
        warnings.append("no checks")
    if blockers:
        warnings.append("blocking follow-ups")
    if not waits and any(c["action"] != "inspect" for c in checks):
        warnings.append("verification needed")
    triage = review_warning(con, tid, history=history, advisory=True)
    if triage:
        warnings.append(triage)
    return dict(id=tid, title=short(title, 160), row=row, status=st, agent=agent, owner=owner, parent=parent,
                needs=[int(i) for i in waits.split(",")] if waits else [], blockers=blockers, checks=checks,
                verifier=verifier, staged=members, worker=worker_hint(con, tid),
                evidence=path, note=short(note, 240, tail=True), warnings=warnings,
                acceptance="resolve first" if warnings else "review evidence")


def combined_checks(con, project, task, affected):
    """Exact full criteria are candidates for sharing a run. Never infer a verdict from a text match."""
    from evidence import location, short
    groups = {}
    for tid in [*task["staged"], task["id"]]:
        for n, text, state, proof in con.execute(
                "SELECT n,text,state,evidence FROM checks WHERE task=? AND state!='replaced' ORDER BY n", (tid,)):
            if (state == "passed" and affected is not None and (tid != task["id"] or n not in affected)
                    and location(project, proof) in ("file", "folder")):
                continue
            group = groups.setdefault(text, dict(criterion=short(text, 300), checks=[], stale=[]))
            group["checks"].append([tid, n])
            if state == "passed":
                group["stale"].append([tid, n])
    return list(groups.values())


def mechanical_arm(tid):
    """Stable task-level assignment. A retry must not switch arms just because a command was repeated."""
    import random
    return random.Random(f"mechanical-v1:{tid}").choice(("haiku", "sonnet"))


def scoped(con, d, rows, *, tasks=False):
    """Keep suggestions in the current goal. Explicit show and focus lookups still work."""
    import dispatch
    scope = dispatch.current(d) if me() == "codex" else None
    if not scope:
        return rows
    ids = dispatch.scope_ids(con, scope)
    if tasks:
        return [r for r in rows if r[0] in ids and has_open_work(con, r[0])]
    return [i for i in rows if i in ids]


def focus(con, d, a):
    import codex_adapter
    from evidence import short
    project = d.resolve().parents[1]
    ids = list(dict.fromkeys(a.ids))
    limits = codex_adapter.caps(project)
    size = max(8, min(limits["max_workers"], limits.get("studio_workers", limits["max_workers"])))
    if not 1 <= a.limit <= size or len(ids) > size:
        sys.exit(f"ledger: inspect one batch of 1 to {size} items at a time.")
    if (a.changed or a.affected or a.mechanical) and len(ids) != 1:
        sys.exit("ledger: specify one task ID for changed inputs or a mechanical trial.")
    if a.row:
        need_row(con, a.row)
    locks = codex_adapter.inspect_leases(project, True)
    cap = limits["max_workers"]
    hold = on_hold(d)
    running = running_count(con)
    total = running_count(con, "")
    free = codex_adapter.worker_slots(limits, running, total) if cap else None
    # Explicit lookups do not need the queue's transitive ranking. Use the gate's
    # direct blocker exception for optional work and apply the same ownership filter.
    ready = dict(con.execute(
        f"SELECT t.id,t.sev FROM tasks t WHERE t.status='queued' AND {WAITS} IS NULL AND NOT {REVIEW_ONLY} "
        "AND (?1='' OR t.agent IN ('',?1)) AND (?2 IS NULL OR t.row=?2) "
        "AND (t.nice=0 OR EXISTS (SELECT 1 FROM deps d JOIN tasks o ON o.id=d.task "
        f"WHERE d.needs=t.id AND o.status NOT IN {CLOSED}))", (me(), a.row)))
    if me() == "codex":
        import dispatch
        scope = dispatch.current(d)
        if scope:
            eligible = dispatch.scope_ids(con, scope)
            ready = {i: sev for i, sev in ready.items() if i in eligible and has_open_work(con, i)}
    reviews = scoped(con, d, awaiting_review(con, a.row))
    if not ids:
        active = [i for i, in con.execute("SELECT id FROM tasks WHERE status='running' AND agent=? "
                                          "AND (? IS NULL OR row=?) ORDER BY id", (me(), a.row, a.row))] if me() else []
        ids = list(dict.fromkeys(reviews + scoped(con, d, active)))[:a.limit]
        if len(ids) < a.limit and ready:
            ids += [r[0] for r in launchable(con, None) if r[0] in ready][:a.limit-len(ids)]
    history = check_history(d, set(ids))
    affected = None if a.changed and not a.affected else a.affected
    tasks = [focus_task(con, project, tid, history, affected) for tid in ids]
    for task in tasks:
        if task["staged"]:
            task["combined"] = combined_checks(con, project, task, affected)
    if a.row and any(t["row"] != a.row for t in tasks):
        sys.exit("ledger: task outside the requested row.")
    data = dict(coordinator=me(), hold=hold, running=running, cap=cap or None, total=total,
                global_cap=limits.get("studio_workers", cap) or None, free=0 if hold else free, ready=len(ready),
                awaiting_review=reviews,
                leases=[{k: l[k] for k in ("resource", "owner", "task", "review", "status", "error") if k in l}
                        for l in locks["leases"]], tasks=tasks, changed=a.changed,
                verification=codex_adapter.verification_mode(project), major_review=codex_adapter.major_review(project))
    if a.mechanical:
        if (me() != "claude" or tasks[0]["status"] != "queued" or not tasks[0]["checks"] or hold or free == 0
                or ids[0] not in ready or ready[ids[0]] in ("S0", "S1")):
            sys.exit("ledger: the trial requires an eligible queued task in Claude with launches enabled.")
        data["trial"] = f"TRIAL: mechanical-v1 {a.mechanical} {mechanical_arm(ids[0])}"
    emit(d, "capacity", by=me(), running=running, cap=cap, ready=len(ready), hold=hold, source="focus")
    if a.json:
        print(json.dumps(data))
        return
    print(f"@{me() or 'terminal'} | {'HOLD' if hold else 'open'} | running {running}/{cap or '?'} | "
          f"global {total}/{data['global_cap'] or '?'} | free {data['free'] if cap or hold else '?'} | "
          f"ready {len(ready)} | verify {data['verification']}" + (" | major review" if data["major_review"] else ""))
    for l in data["leases"]:
        print("lease", short(l.get("resource") or l.get("error")), short(l.get("owner")), l.get("task") or "",
              "inspect lock" if l.get("review") else "")
    if a.changed:
        print("Changed inputs:", ", ".join(a.changed))
    for t in tasks:
        print(f"#{t['id']} {t['status']} {t['row'] or '-'} @{t['agent'] or '-'} {t['owner'] or '-'} | {t['title']}")
        for key in ("parent", "needs", "blockers", "worker", "verifier", "staged", "note", "evidence"):
            if t[key]:
                print(" ", key, t[key])
        if t["staged"]:
            if t["needs"]:
                print("  Plan only. Wait for the remaining inputs before checking.")
            elif not t["combined"]:
                print("  Review saved results. No checks pending.")
            else:
                print("  Combined checks (task/check). Share a run only for matching inputs, setup and coverage.")
            for group in t["combined"]:
                print("   ", ", ".join(f"{i}/{n}" for i, n in group["checks"]), "|", group["criterion"])
                if group["stale"]:
                    print("    Inspect changed or missing proof. Invalidate stale passes:", group["stale"])
        for c in t["checks"]:
            proof = f" | {c['location']} {c['evidence']}" if c["evidence"] else ""
            issue = " | " + c["failure"] if c["failure"] else ""
            print(f"  {c['n']} {c['state']} {c['action']} | {c['criterion']}{proof}{issue}")
            if c["failed_proof"]:
                print("    failed evidence", c["failed_proof"])
        print(" ", t["acceptance"], ", ".join(t["warnings"]))
    if a.mechanical:
        print(data["trial"])
    print(codex_adapter.verification_guidance(project))
    print("Inspect prior proofs against current inputs. Use show ID for full text.")


def show(rows):
    for r in rows:
        print(" | ".join("" if v is None else str(v) for v in r))


def dump(con, d):
    standalone = not con.in_transaction
    if standalone:
        con.execute("BEGIN")  # one consistent read, even while workers write
    try:
        text = "\n".join(con.iterdump()) + "\n"
    finally:
        if standalone:
            con.execute("ROLLBACK")
    write_atomic(d / "ledger.sql", text)


def audit(con, d, evidence_dir):
    """Where the ledger and the evidence folders disagree. Prints nothing when they agree."""
    project = d.parent.parent
    problems = []
    known = set()
    for tid, title, status, ev in con.execute("SELECT id, title, status, evidence FROM tasks"):
        folder = (project / ev) if ev and not os.path.isabs(ev) else Path(ev) if ev else None
        if folder:
            known.add(os.path.normcase(os.path.normpath(folder)))
        if status != "running":
            continue
        handoff = folder / "handoff.txt" if folder else None
        if not folder:
            problems.append(f"task {tid} is running with no evidence folder recorded: {title}")
        elif handoff.is_file():
            head = handoff.read_text(encoding="utf-8", errors="replace")[:600]
            state = next((s for s in ("COMPLETE", "READY") if "Status: " + s in head), "PARTIAL or BLOCKED")
            action = "stage it for its verifier" if state == "READY" else "mark it done or requeue it"
            problems.append(f"task {tid} is still running but its handoff exists ({state}): review it and "
                            f"{action}: {handoff}")
    first = con.execute("SELECT min(created) FROM tasks").fetchone()[0]
    base = project / evidence_dir if evidence_dir else None
    if first and base and base.is_dir():
        since = time.mktime(time.strptime(first, "%Y-%m-%d %H:%M"))
        for handoff in [*base.glob("*/handoff.txt"), *base.glob("*/*/handoff.txt")]:
            if handoff.stat().st_mtime >= since and os.path.normcase(os.path.normpath(handoff.parent)) not in known:
                problems.append(f"handoff with no ledger task (work done outside the ledger): {handoff}")
    problems += ["broken dependency: " + p for p in dep_problems(con)]
    for p in problems:
        print("audit: " + p)
    print(f"audit: {len(problems)} problem(s). " + status_line(con))
    return problems


def git(root, *args, stdin=None, check=False):
    r = subprocess.run(["git", "--literal-pathspecs", "-C", str(root), *args], input=stdin, capture_output=True)
    for _ in range(5):  # another git process holds the index: wait and retry
        if r.returncode == 0 or b"index.lock" not in r.stderr:
            break
        time.sleep(2)
        r = subprocess.run(["git", "--literal-pathspecs", "-C", str(root), *args], input=stdin, capture_output=True)
    if check and r.returncode:
        sys.exit(f"ledger: git {args[0]} failed, nothing committed: " + r.stderr.decode(errors="replace").strip()[:400])
    return r


def check_snapshot_ownership(con, root):
    """Only a known coordinator can vouch for its own running tasks. Leases name workers, not coordinators."""
    def refuse(reason):
        sys.exit(f"ledger: whole-tree snapshot refused: {reason}. It could commit unreviewed work. "
                 f'Run codex_adapter.py lease audit --project "{root}" for lease conflicts. '
                 "Wait for handoff or use a path-scoped commit of reviewed files only.")

    for tid, agent in con.execute("SELECT id, agent FROM tasks WHERE status='running' ORDER BY id"):
        if not agent or agent != me():
            refuse(f"running task {tid} belongs to {agent or 'an unknown coordinator'} "
                   f"(snapshot caller: {me() or 'no identified coordinator'})")

    locks = root / ".codex/game-studio/locks"
    try:
        entries = list(locks.iterdir())
    except FileNotFoundError:
        return
    except OSError as exc:
        refuse(f"cannot inspect adapter leases: {exc}")
    for entry in entries:
        if not entry.is_dir():
            continue
        try:
            info = json.loads((entry / "owner.json").read_text(encoding="utf-8"))
            resource, owner = info["resource"], info["owner"]
            if not all(isinstance(s, str) and s.strip() for s in (resource, owner)):
                raise ValueError("missing resource or owner")
            # A bare name can represent a whole source group. The adapter records no resource type.
            if Path(os.path.abspath(root / resource)).is_relative_to(root):
                refuse(f"active adapter lease on {resource} held by {owner}")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            refuse(f"cannot verify adapter lease {entry.name}: {exc}")


def snapshot(con, d, message):
    """Local commit of the whole tree. Never pushes, never checks out, resets or stashes."""
    top = git(d, "rev-parse", "--show-toplevel")
    if top.returncode:
        print("ledger: not a git repository, nothing committed. Work here has no backup: "
              "have a worker run git init.")
        return
    root = Path(top.stdout.decode().strip())
    # Keep starts and claims behind the ownership check until Git finishes, even during the dump.
    with con:
        con.execute("BEGIN IMMEDIATE")
        check_snapshot_ownership(con, root)
        if worktree_project(con):
            import workspace
            workspace.director(root)
            if git(root, "diff", "--cached", "--quiet", "--", ".claude/game-studio/ledger.sql").returncode:
                sys.exit("ledger: review the staged ledger.sql before snapshotting.")
            dump(con, d)
            sha = workspace.commit(root, [".claude/game-studio/ledger.sql"], message or "Studio ledger: " + status_line(con))
            print("ledger: " + ("committed " + sha if sha else "ledger unchanged") +
                  ". Save other reviewed paths with workspace.py save.")
            return
        ignore_database(d)
        dump(con, d)
        commit_tree(con, root, message)


def commit_tree(con, root, message):
    git(root, "add", "-u", check=True)
    skipped, keep = [], []
    for name in git(root, "ls-files", "-o", "--exclude-standard", "-z").stdout.split(b"\0"):
        if not name:
            continue
        p = root / os.fsdecode(name)
        (skipped if p.is_file() and p.stat().st_size > BIG else keep).append(name)
    if keep:
        git(root, "add", "--pathspec-from-file=-", "--pathspec-file-nul", stdin=b"\0".join(keep), check=True)
    if git(root, "diff", "--cached", "--quiet").returncode == 0:
        print("ledger: nothing to commit.")
    else:
        git(root, "commit", "-q", "-m", message or "Studio snapshot: " + status_line(con), check=True)
        print("ledger: committed " + git(root, "log", "-1", "--format=%h %s").stdout.decode().strip()[:160])
    for name in skipped[:20]:
        print("  left out (over 20 MB, untracked): " + os.fsdecode(name))
    if skipped:
        print(f"  {len(skipped)} large untracked file(s) left out: add them to .gitignore or Git LFS.")


def main(argv=None):
    import dispatch
    import migrations
    from cli import LEDGER, Parser
    p = Parser(prog="ledger.py", description=__doc__.split("\n")[0],
               epilog="Run ledger.py COMMAND --help for examples. Start with status, next, show ID. "
                      "Only coordinators change tasks. Workers may file findings.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="create the database")
    migrations.arguments(sub.add_parser("migration", help="plan and verify a project migration"))
    sub.add_parser("status", help="progress, capacity and suggested work")
    dispatch.arguments(sub.add_parser("refill", help="plan free worker slots within an explicit goal or rows"))
    s = sub.add_parser("reserve", help="reserve native Codex tasks in one transaction before spawning workers")
    s.add_argument("assignments", nargs="+", help="ID=role pairs from the selected scope")
    s = sub.add_parser("returned", help="release native slots after confirmed final replies, keeping checks open")
    s.add_argument("runs", nargs="+", help="exact task_ID_TOKEN names from start --execution delegated")
    s = sub.add_parser("focus", help="compact batch of task checks, dependencies, acceptance blockers, slots and leases")
    s.add_argument("ids", nargs="*", type=int, help="up to eight IDs or one worker wave if larger")
    s.add_argument("--row", help="restrict to one scope row")
    s.add_argument("--limit", type=int, default=4, help="number to suggest without explicit IDs")
    s.add_argument("--changed", action="append", default=[], help="one changed input for a repeat review, repeatable")
    s.add_argument("--affected", type=int, action="append", default=[], help="check needing fresh proof, repeatable")
    s.add_argument("--mechanical", choices=("prep", "integration"), help="Claude only, fixed commands with no judgement")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("show", help="inspect task, checks, evidence, blockers and next action")
    s.add_argument("id", type=int)
    s.add_argument("more", nargs="*", type=int, help="additional IDs to inspect together")
    s = sub.add_parser("hold", help="inspect holds, set --mine or --all, or add --off to resume that scope")
    s.add_argument("--off", action="store_true", help="lift the hold")
    target = s.add_mutually_exclusive_group()
    target.add_argument("--mine", action="store_true", help="only this coordinator's launches")
    target.add_argument("--all", action="store_true", help="explicitly target the global hold")
    # Workers run `finding` only; every other command is the coordinator's.
    sub.add_parser("dump", help="write the tracked text copy ledger.sql")
    s = sub.add_parser("audit", help="list where the ledger and the evidence folders disagree")
    s.add_argument("evidence_dir", nargs="?", default="", help="project-relative evidence folder")
    s = sub.add_parser("snapshot", help="commit ledger.sql locally, including the whole tree in shared mode only")
    s.add_argument("-m", "--message", default="")

    s = sub.add_parser("milestone", help="list, close or reopen a named milestone for new scope")
    s.add_argument("action", choices=["list", "close", "reopen"])
    s.add_argument("name", nargs="?", help="existing milestone name for close or reopen")

    s = sub.add_parser("row", help="scope rows: add | import | list | milestone")
    s.add_argument("action", choices=["add", "import", "list", "milestone"])
    s.add_argument("args", nargs="*", help="add: KEY TITLE | import: FILE (key<TAB>title[<TAB>DONE]) | list | "
                   "milestone: NAME [KEY ...] (no KEY: every row that has no milestone yet)")
    s.add_argument("--milestone", default="", help="add, import: the milestone the rows belong to")
    s.add_argument("--open", action="store_true", help="list: open rows only")

    s = sub.add_parser("add", help="add a task to a scope row")
    s.add_argument("--independent", default="", metavar="REASON",
                   help="why this requested outcome is separate from open work on the row")
    s.add_argument("title")
    s.add_argument("--row", required=True)
    s.add_argument("--note", default="")
    s.add_argument("--pri", type=int, default=2, choices=[0, 1, 2, 3], help="0 first ... 3 last (default 2)")
    s.add_argument("--after", default="", help="task IDs this one waits for, e.g. 12,15")
    s.add_argument("--from", dest="parent", default="none", help="ID of the task this is a follow-up of")
    s.add_argument("--check", action="append", default=[], help="acceptance check: the command to run or the result "
                   "to see that proves the task is done; repeat for more. Needed before the task can launch")

    s = sub.add_parser("finding", help="record a gap or defect; it keeps its row open until closed")
    s.add_argument("--director", action="store_true", help="director confirms independent S0/S1 work in major-only Hybrid review")
    s.add_argument("title")
    s.add_argument("--row", help="scope row it belongs to; leave out only if you cannot tell")
    s.add_argument("--sev", default="S2", choices=["S0", "S1", "S2", "S3"])
    s.add_argument("--evidence", default="")
    s.add_argument("--pri", type=int, default=2, choices=[0, 1, 2, 3], help="0 first ... 3 last (default 2)")
    s.add_argument("--after", default="", help="task IDs this one waits for, e.g. 12,15")
    s.add_argument("--from", dest="parent", required=True,
                   help="ID of the task you were working on when you found it (its row is used if --row is left "
                        "out), or none")
    s.add_argument("--check", action="append", default=[], help="what is seen when it is fixed; repeat for more. "
                   "An S2/S3 finding without one is nice to have")

    s = sub.add_parser("stage", help="free finished builders for one combined verification, keeping checks open")
    s.add_argument("ids", nargs="+", type=int, help="running tasks whose implementation or repairs are ready")
    s.add_argument("--for", dest="verifier", required=True, type=int, help="queued verification task planned --after these IDs")
    s.add_argument("--note", default="", help="changed inputs, handoff or checks to run together")

    s = sub.add_parser("check", help="acceptance checks of a task: add | list | pass | fail | invalidate | replace")
    s.add_argument("action", choices=["add", "list", "pass", "fail", "invalidate", "replace"])
    s.add_argument("id", type=int, help="task ID")
    s.add_argument("args", nargs="*", help="add: TEXT...; pass, fail, invalidate: N; replace: N TEXT")
    s.add_argument("--evidence", default="", help="log, capture or handoff for a pass (required) or failure")
    s.add_argument("--note", default="", help="fail: observed defect, invalidate: changed inputs or missing proof")
    s.add_argument("--defect", help="fail: stable defect ID within this check")
    s.add_argument("--reviewer", help="pass/fail: ID of the independent worker whose verdict is being recorded")
    s.add_argument("--why", default="", help="replace: why the old check was wrong")

    for name, hlp in (("start", "mark running"), ("done", "accept: mark done"),
                      ("requeue", "back to queued"), ("block", "only the user can give what it needs; row stays open")):
        s = sub.add_parser(name, help=hlp)
        s.add_argument("id", type=int)
        if name == "block":
            s.add_argument("--for", dest="why", choices=USER_ONLY, help="what only the user can give: "
                           "a licence gate, an item project.md reserves by name, access the studio does not have")
        s.add_argument("--note", default="", required=(name == "block"))
        s.add_argument("--owner", default="")
        if name == "start":
            s.add_argument("--execution", choices=("direct", "delegated"), help="Hybrid execution method")
        if name == "requeue":
            s.add_argument("--exited", help="exact native task_name or T3 title, only after verifying failed launch or exit")
        s.add_argument("--evidence", default="")
        if name == "done":
            s.add_argument("--dropped", default="", metavar="WORDS", help="close without its checks: no longer "
                           "needed, ONLY on the user's own words, quoted, with the date")

    s = sub.add_parser("defer", help="out of this scope, ONLY on the user's own words")
    s.add_argument("id", type=int)
    s.add_argument("--user", required=True, help="the user's words, quoted, with the date")

    s = sub.add_parser("assign", help="give open tasks to one coordinator or release them (--off) for takeover")
    s.add_argument("ids", type=int, nargs="+")
    s.add_argument("--to", default="", help="agent name, e.g. codex")
    s.add_argument("--off", action="store_true", help="back to anyone")

    s = sub.add_parser("pri", help="set a task's priority: 0 first ... 3 last")
    s.add_argument("id", type=int)
    s.add_argument("value", type=int, choices=[0, 1, 2, 3])

    s = sub.add_parser("reword", help="rewrite what an OPEN task asks for (its title) or where its direction is "
                       "(its evidence path), when the text was wrong, stale or too vague to build from")
    s.add_argument("id", type=int)
    s.add_argument("--title", default="")
    s.add_argument("--evidence", default="", help="the direction file or folder the worker reads first")
    s.add_argument("--why", required=True, help="what was wrong with the old text")

    s = sub.add_parser("dep", help="make a task wait for others (--after), or stop waiting (--drop)")
    s.add_argument("id", type=int)
    s.add_argument("--after", default="")
    s.add_argument("--drop", default="")
    s.add_argument("--why", default="", help="needed to wait for a RUNNING task: the file both edit, or what "
                   "of its result this task uses")

    s = sub.add_parser("rewire", help="every open task that waits for OLD waits for NEW instead (all or none)")
    s.add_argument("old", type=int)
    s.add_argument("new", type=int)

    s = sub.add_parser("nice", help=f"make an open S2/S3 finding nice to have (only past {CAP} follow-ups on its first task)")
    s.add_argument("id", type=int)
    s.add_argument("--cleanup", action="store_true", help="an S3 that only removes what is unused: it runs with the release")
    s = sub.add_parser("confirm", help="a nice-to-have finding is real work: a second, different task reported it too")
    s.add_argument("id", type=int)
    s.add_argument("--by", type=int, required=True, help="ID of the second task that reported it")

    s = sub.add_parser("dup", help="close an open finding as the same defect as another open item")
    s.add_argument("id", type=int)
    s.add_argument("--of", dest="canon", type=int, required=True, help="the item that stays: one fix closes both")

    s = sub.add_parser("move", help="attach a task or finding to a scope row")
    s.add_argument("id", type=int)
    s.add_argument("--row", required=True)

    sub.add_parser("whoami", help="the agent this command runs as, as the harness shows it")

    s = sub.add_parser("list", help="tasks, open ones by default")
    s.add_argument("--row")
    s.add_argument("--status")
    s.add_argument("--all", action="store_true")

    s = sub.add_parser("next", help="launchable tasks (nothing they wait for is open), best first: S0, then "
                       "priority, then the one that frees most waiting work, then rows closest to done")
    s.add_argument("n", nargs="?", type=int, default=10, help="maximum task rows. Capacity guidance goes to stderr")

    s.add_argument("--batch", action="store_true", help="suggest up to eight required tasks from one scope row")
    s.add_argument("--row", help="limit candidates to this scope row")

    for name, command in sub.choices.items():
        command.epilog = "Example: ledger.py " + LEDGER[name]
    args = sys.argv[1:] if argv is None else argv
    try:
        a = p.parse_args(args)
    except SystemExit as exc:
        if exc.code and args[:1] == ["show"]:
            try:
                emit(studio_dir(), "show", ok=False)
            except SystemExit:
                pass
        raise
    if a.cmd == "whoami":
        me()
        print(me() or ("a person at a terminal" if _me[0][1] else "unknown: no harness found, none stated"))
        return
    d = studio_dir()
    if a.cmd == "hold" and not (a.mine or a.all or a.off):
        print(json.dumps({"global": (d / HOLD).is_file(), "mine": bool(me()) and (d / f"{HOLD}.{me()}").is_file(),
                          "on_hold": on_hold(d)}))
        return
    con = connect(d, create_ignore=a.cmd != "snapshot")
    if a.cmd in ("status", "next", "show"):
        import codex_adapter
        project = d.resolve().parent.parent
        if codex_adapter.major_review(project):
            print("Hybrid major review: reviewers report only. Director records checks and handles S0/S1 "
                  "on the original task. S2/S3 stay in the handoff. See project.md Worker hard limits.", file=sys.stderr)
        if codex_adapter.project_config(project):
            print(codex_adapter.verification_guidance(project), file=sys.stderr)

    if a.cmd == "migration":
        need_task(con, a.id)
        if a.action != "status":
            need_mine(con, a.id, "edit migration coverage")
        migrations.command(con, a)
    elif a.cmd == "init":
        print(f"ledger: ready at {d / 'ledger.db'}")
    elif a.cmd == "refill":
        print(json.dumps(dispatch.refill(con, d, a), indent=2))
    elif a.cmd == "reserve":
        print(json.dumps(dispatch.reserve(con, d, a.assignments), indent=2))
    elif a.cmd == "returned":
        print(json.dumps(dispatch.returned(con, d, a.runs), indent=2))
    elif a.cmd == "focus":
        focus(con, d, a)
    elif a.cmd == "stage":
        import codex_adapter
        if codex_adapter.verification_mode(d.resolve().parents[1]) != "milestone":
            sys.exit("ledger: stage requires verification_mode milestone. Follow the project's configured checkpoint.")
        stage(con, list(dict.fromkeys(a.ids)), a.verifier, a.note)
    elif a.cmd == "status":
        print(status_line(con) + (" | LAUNCHES ON HOLD (inspect with hold)" if on_hold(d) else ""))
        capacity(con, d, scoped(con, d, launchable(con, None), tasks=True))
    elif a.cmd == "show":
        try:
            ids = dict.fromkeys([a.id, *a.more])
            history = check_history(d, ids)
            for tid in ids:
                detail(con, tid, history)
        except SystemExit:
            emit(d, "show", ok=False)
            raise
        emit(d, "show", ok=True)
    elif a.cmd == "hold":
        if a.off:
            import codex_adapter
            leases = codex_adapter.inspect_leases(d.parent.parent, True)
            emit(d, "lease_audit", review=leases["review"], resume=True,
                 unknown=sum(x.get("status", "unknown") == "unknown" for x in leases["leases"]))
            if leases["leases"]:
                print("Resume lease audit:", json.dumps(leases), file=sys.stderr)
            if a.all:
                (d / HOLD).unlink(missing_ok=True)
            elif me():
                (d / f"{HOLD}.{me()}").unlink(missing_ok=True)
            else:
                sys.exit("Use hold --all --off for an authorised global resume.")
        else:
            if a.mine and not me():
                sys.exit("ledger: hold --mine needs a known coordinator (whoami). Use hold --all for a global pause.")
            (d / (f"{HOLD}.{me()}" if a.mine else HOLD)).write_text(now() + "\n", encoding="utf-8")
        print("ledger: launches " + ("on hold" if on_hold(d) else "open"))
    elif a.cmd == "dump":
        dump(con, d)
        print(f"ledger: wrote {d / 'ledger.sql'}")
    elif a.cmd == "audit":
        audit(con, d, a.evidence_dir)
    elif a.cmd == "snapshot":
        snapshot(con, d, a.message)
    elif a.cmd == "milestone":
        milestone_command(con, a.action, a.name)
    elif a.cmd == "row":
        if a.action == "add":
            if len(a.args) != 2:
                sys.exit("ledger: row add KEY TITLE")
            with con:
                con.execute("BEGIN IMMEDIATE")
                need_open_milestone(con, a.milestone)
                con.execute("INSERT INTO rows(key,title,milestone) VALUES(?,?,?)", (*a.args, a.milestone.strip()))
            print(f"row {a.args[0]} added")
        elif a.action == "import":
            if len(a.args) != 1:
                sys.exit("ledger: row import FILE")
            count = 0
            lines = Path(a.args[0]).read_text(encoding="utf-8").splitlines()
            with con:
                con.execute("BEGIN IMMEDIATE")
                need_open_milestone(con, a.milestone)
                for line in lines:
                    f = [x.strip() for x in line.split("\t")]
                    if len(f) < 2 or not f[0]:
                        continue
                    con.execute("INSERT OR IGNORE INTO rows(key,title,milestone) VALUES(?,?,?)",
                                (f[0], f[1], a.milestone.strip()))
                    if len(f) > 2 and f[2].upper() == "DONE" and not con.execute(
                            "SELECT 1 FROM tasks WHERE row=?", (f[0],)).fetchone():
                        add_task(con, "imported as done", f[0], status="done")
                    count += 1
            print(f"{count} rows imported; {status_line(con)}")
        elif a.action == "milestone":
            if not a.args or not a.args[0].strip():
                sys.exit("ledger: row milestone NAME [KEY ...]")
            name, keys = a.args[0].strip(), a.args[1:]
            with con:
                con.execute("BEGIN IMMEDIATE")
                need_open_milestone(con, name)
                for key in keys:
                    need_row(con, key)
                marks = ",".join("?" * len(keys))
                n = con.execute(f"UPDATE rows SET milestone=? WHERE key IN ({marks})" if keys else
                                "UPDATE rows SET milestone=? WHERE milestone=''", (name, *keys)).rowcount
            emit(con, "milestone", name=name, rows=n)
            print(f"{n} rows now belong to milestone {name}")
        else:
            q = ("SELECT r.key, CASE WHEN count(t.id)>0 AND sum(%s)=0 THEN 'DONE' ELSE 'OPEN' END,"
                 " coalesce(sum(%s),0) || ' open tasks', r.title FROM rows r"
                 " LEFT JOIN tasks t ON t.row=r.key GROUP BY r.key %s ORDER BY r.rowid") % (
                     HOLDS, HOLDS, f"HAVING count(t.id)=0 OR sum({HOLDS})>0" if a.open else "")
            show(con.execute(q).fetchall())
    elif a.cmd == "add":
        print(plan_task(con, d.resolve().parent.parent, a))
    elif a.cmd == "pri":
        need_task(con, a.id)
        write(con, "UPDATE tasks SET pri=?, updated=? WHERE id=?", (a.value, now(), a.id))
        print(f"task {a.id} priority {a.value}")
    elif a.cmd == "reword":
        need_task(con, a.id)
        was_title, was_evidence, closed = con.execute(
            f"SELECT title, evidence, status IN {CLOSED} FROM tasks WHERE id=?", (a.id,)).fetchone()
        if closed:
            sys.exit(f"ledger: task {a.id} is closed, its text is a record. New work on it is a finding "
                     f"(finding --from {a.id}).")
        title, evidence = a.title.strip() or was_title, a.evidence.strip() or was_evidence
        if (title, evidence) == (was_title, was_evidence):
            sys.exit("ledger: reword needs a new --title or --evidence.")
        if len(a.why.strip()) < 8:
            sys.exit("ledger: --why says what was wrong with the old text.")
        write(con, "UPDATE tasks SET title=?, evidence=?, updated=? WHERE id=?", (title, evidence, now(), a.id))
        # the ledger keeps no history: the old text survives only here
        emit(con, "reword", id=a.id, was=was_title, was_evidence=was_evidence, why=a.why.strip())
        print(f"task {a.id} reworded")
    elif a.cmd == "dep":
        con.execute("BEGIN IMMEDIATE")
        need_task(con, a.id)
        after = parse_ids(con, a.after)
        live = [n for n in after if con.execute("SELECT status='running' FROM tasks WHERE id=?", (n,)).fetchone()[0]]
        if live and len(a.why.strip()) < 8:
            sys.exit(f"ledger: task {live[0]} is running. Waiting for a running task keeps a worker slot empty, so it "
                     "needs the reason: --why \"<the file both edit, or what of its result this task uses>\". "
                     "Without one the task can run beside it: launch it.")
        add_deps(con, a.id, [n for n in after if n not in live or not con.execute(
            "SELECT 1 FROM deps WHERE task=? AND needs=?", (a.id, n)).fetchone()])  # a reason may be added later
        for n in after if a.why.strip() else []:  # the reason stays on record for when that task runs
            write(con, "UPDATE tasks SET note=trim(note || ' | ' || ?, ' |') WHERE id=?",
                  (WAITS_ON.format(n) + " " + a.why.strip(), a.id))
        for n in parse_ids(con, a.drop, exist=False):  # a dependency on a task that is gone can still be dropped
            write(con, "DELETE FROM deps WHERE task=? AND needs=?", (a.id, n))
        check_stage_order(con)
        waits = con.execute(f"SELECT {WAITS} FROM tasks t WHERE t.id=?", (a.id,)).fetchone()[0]
        con.execute("COMMIT")
        print(f"task {a.id} " + (f"waits for {waits}" if waits else "waits for nothing open"))
    elif a.cmd == "check":
        need_task(con, a.id)
        if a.reviewer is not None:
            from gate import start_event
            launch = start_event(d, a.reviewer) if a.reviewer else {}
            if (a.action not in ("pass", "fail") or launch.get("agent") != a.reviewer
                    or launch.get("role") not in ("visual-review", "qa") or not (
                        launch.get("task") == a.id or con.execute(
                            "SELECT 1 FROM tasks WHERE id=? AND parent=?", (launch.get("task"), a.id)).fetchone())):
                sys.exit("ledger: --reviewer needs a visual-review or qa launch for this task or its review child.")
        if a.defect is not None:
            if a.action != "fail" or not re.fullmatch(r"[a-z0-9][a-z0-9_.-]*", a.defect):
                sys.exit("ledger: --defect requires check fail and a lowercase ID (e.g. mage-hood).")
            a.note = f"[{a.defect}] {a.note}"
        if a.action == "list":
            show(con.execute("SELECT n, state, text, evidence, note FROM checks WHERE task=? ORDER BY n", (a.id,)).fetchall())
        elif a.action == "add":
            if not a.args:
                sys.exit("ledger: check add ID \"<command or result>\" ...")
            if con.execute(f"SELECT status IN {CLOSED} FROM tasks WHERE id=?", (a.id,)).fetchone()[0]:
                sys.exit(f"ledger: task {a.id} is closed. New work on it is a finding (finding --from {a.id}).")
            add_checks(con, a.id, a.args)
        else:
            if not a.args or not a.args[0].isdigit() or not con.execute(
                    "SELECT 1 FROM checks WHERE task=? AND n=? AND state<>'replaced'", (a.id, a.args[0])).fetchone():
                sys.exit(f"ledger: name a live check number of task {a.id} (check list {a.id}).")
            n = int(a.args[0])
            if a.action == "pass":
                if not a.evidence:
                    sys.exit("ledger: check pass needs --evidence PATH (the log, capture or handoff that shows it).")
                if migrations.load(con, a.id) is not None:
                    migrations.require_evidence(d.resolve().parents[1], a.evidence, n)
                verifier = verifier_for(con, a.id)
                if verifier and not con.execute("SELECT 1 FROM tasks WHERE id=? AND status='running'",
                                                (verifier,)).fetchone():
                    sys.exit(f"ledger: task {a.id} is staged. Start the combined verification task {verifier} first.")
                write(con, "UPDATE checks SET state='passed', evidence=?, note='', updated=? WHERE task=? AND n=?",
                      (a.evidence, now(), a.id, n))
            elif a.action == "fail":
                write(con, "UPDATE checks SET state='open', evidence='', note=?, updated=? WHERE task=? AND n=?",
                      (a.note, now(), a.id, n))
                if con.execute("SELECT status FROM tasks WHERE id=?", (a.id,)).fetchone()[0] == "done":
                    set_status(con, a.id, "queued", f"open again: check {n} failed: {a.note}")  # not a new item
                    print(f"task {a.id} is open again: the fix belongs to it, not to a new finding.")
            elif a.action == "invalidate":
                need_mine(con, a.id, "invalidated")
                if not a.note.strip() or not write(con,
                        "UPDATE checks SET state='open', evidence='', note='Stale proof ' || evidence || ': ' || ?,"
                        " updated=? WHERE task=? AND n=? "
                        "AND state='passed' AND EXISTS (SELECT 1 FROM tasks WHERE id=? AND status IN ('running','queued'))",
                        (a.note, now(), a.id, n, a.id)).rowcount:
                    sys.exit("ledger: invalidate needs a passed check on an active task and --note explaining the gap.")
            else:  # replace: the old text stays on record, a check is never edited or deleted
                if len(a.args) < 2 or not a.why:
                    sys.exit("ledger: check replace ID N \"<new text>\" --why \"<why the old check was wrong>\"")
                vet_checks(a.args[1:])
                why = {r[0] for r in con.execute("SELECT note FROM checks WHERE task=? AND state='replaced'", (a.id,))}
                if len(why) >= RULINGS and a.why not in why:
                    sys.exit(f"ledger: nothing changed. The checks of task {a.id} were already replaced for {len(why)} "
                             "different reasons, so the last ruling stands and the task is built and judged against "
                             "check list as it is. A check the build cannot meet fails (check fail); it is not "
                             "reworded again.")
                write(con, "UPDATE checks SET state='replaced', note=?, updated=? WHERE task=? AND n=?",
                      (a.why, now(), a.id, n))
                add_checks(con, a.id, a.args[1:])
            emit(con, "check", id=a.id, n=n, action=a.action, by=me(), note=a.note or a.why or "", defect=a.defect,
                 **({"proof": a.evidence} if a.action == "fail" and a.evidence else {}),
                 **({"reviewer": a.reviewer} if a.reviewer else {}))
        total, open_ = checks_left(con, a.id)
        if a.action != "list":
            print(f"task {a.id}: {total} check(s), " + (f"not passed: {', '.join(open_)}" if open_ else "all passed"))
    elif a.cmd == "rewire":
        moved = rewire(con, a.old, a.new)
        print(f"{len(moved)} task(s) now wait for {a.new} instead of {a.old}: "
              + (", ".join(map(str, moved)) or "no open task waited for it"))
    elif a.cmd == "finding":
        import codex_adapter
        if codex_adapter.major_review(d.resolve().parent.parent):
            if a.sev in ("S2", "S3"):
                sys.exit(f"ledger: Hybrid major review: {a.sev} belongs in the review report only. "
                         "No task created. Do not retry or raise severity.")
            if not a.director:
                sys.exit("ledger: Hybrid major review: report S0/S1 evidence to the director immediately. "
                         "Fix on the original task. Only the director may confirm independent work with --director.")
        print(add_task(con, a.title, a.row, kind="finding", sev=a.sev, evidence=a.evidence, pri=a.pri, after=a.after,
                       parent=a.parent, checks=a.check))
    elif a.cmd == "assign":
        if bool(a.to) == a.off:
            sys.exit("ledger: assign ID ... --to NAME, or assign ID ... --off.")
        to, who = dict(HARNESSES).get(a.to.strip().lower(), ""), me()
        if a.to and not to:
            sys.exit(f"ledger: no agent {a.to!r}. Agents are the harnesses: " + ", ".join(sorted({h for _, h in HARNESSES}))
                     + ". A task given to any other name would be hidden from every coordinator.")
        need_known()
        con.execute("BEGIN IMMEDIATE")
        try:
            for tid in a.ids:
                need_task(con, tid)
                st, own = con.execute("SELECT status, agent FROM tasks WHERE id=?", (tid,)).fetchone()
                if st in ("done", "deferred"):
                    sys.exit(f"ledger: task {tid} is closed; nothing assigned.")
                con.execute("UPDATE tasks SET agent=?, updated=? WHERE id=?", (to, now(), tid))
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        for tid in a.ids:
            emit(con, "assign", id=tid, to=to, by=who)
        print(f"task(s) {', '.join(map(str, a.ids))} " + (f"assigned to {to}" if to else "open to any agent"))
    elif a.cmd in ("start", "done", "requeue", "block"):
        st = {"start": "running", "done": "done", "requeue": "queued", "block": "blocked"}[a.cmd]
        need_task(con, a.id)
        if a.cmd == "start":
            need_known()
        if a.cmd != "requeue":
            need_mine(con, a.id, {"start": "started", "done": "accepted", "block": "blocked"}[a.cmd])
        if st == "running" and con.execute("SELECT status FROM tasks WHERE id=?", (a.id,)).fetchone()[0] == "running":
            sys.exit(f"ledger: task {a.id} is already running. Another coordinator may have launched it: take the "
                     "next one.")
        if st == "done":
            # A dropped task claims nothing: its checks stay as they are. Open work under it still holds it.
            reason = (None if a.dropped and not blocking_children(con, a.id) else completion_problem(con, a.id))
            if reason:
                emit(con, "acceptance_refused", id=a.id, by=me(), reason=reason)
                sys.exit(f"{reason} Inspect with ledger.py show {a.id}.")
        if st == "blocked" and (con.execute("SELECT nice FROM tasks WHERE id=?", (a.id,)).fetchone() or [0])[0]:
            sys.exit(f"ledger: task {a.id} is not blocked: it is nice to have, and nothing optional waits on the user.")
        if st == "blocked" and not a.why:
            sys.exit(f"ledger: task {a.id} is not blocked. A task is blocked on the user only for what the user alone "
                     f"can give (block {a.id} --for {'|'.join(USER_ONLY)} --note ...). A failed review, a visual "
                     "detail, a design or quality call never goes to the user: requeue it and brief a top-tier "
                     "designer for a final ruling on the requirement and next corrective approach.")
        note = f"blocked for {a.why}: {a.note}" if st == "blocked" else a.note
        if getattr(a, "dropped", ""):
            note = " | ".join(x for x in (note, "closed as not needed, checks not run, by the user: " + a.dropped) if x)
        if a.cmd == "start" and a.execution == "delegated":
            with con:
                con.execute("BEGIN IMMEDIATE")
                dispatch.check_claim(con, d, a.id)
                token = set_status(con, a.id, st, note, a.owner, a.evidence, execution=a.execution)
            if token:
                print(f"Reserved worker {token}. Use this task_name once. On confirmed final reply run ledger.py returned {token}.")
        else:
            set_status(con, a.id, st, note, a.owner, a.evidence, execution=getattr(a, "execution", None),
                       exited=getattr(a, "exited", None))
        if st == "done":
            emit(con, "dropped" if a.dropped else "accepted", id=a.id, by=me())
            import workspace
            workspace.after_acceptance(con, d.resolve().parents[1], a.id)
        up = a.id if st == "done" else None
        while up:  # a queued parent with every check passed and nothing left under it is finished too
            up = con.execute("SELECT p.id FROM tasks c JOIN tasks p ON p.id=c.parent WHERE c.id=? AND p.status='queued'"
                             " AND NOT EXISTS (SELECT 1 FROM staged WHERE task=p.id OR verifier=p.id)"
                             f" AND NOT EXISTS (SELECT 1 FROM tasks o WHERE o.parent=p.id AND o.{HOLDS})",
                             (up,)).fetchone()
            up = up and up[0]
            if up:
                total, open_ = checks_left(con, up)
                if not total or open_:
                    break
                set_status(con, up, "done", f"closed with its last follow-up, {a.id}")
                import workspace
                workspace.after_acceptance(con, d.resolve().parents[1], up)
                print(f"task {up} done too: its checks had passed and {a.id} was the last item under it.")
        print(f"task {a.id} {st}; {status_line(con)}")
    elif a.cmd == "dup":
        need_task(con, a.id)
        need_task(con, a.canon)
        require_return(con, a.id)
        kind, st = con.execute("SELECT kind, status FROM tasks WHERE id=?", (a.id,)).fetchone()
        if (a.id == a.canon or kind != "finding" or st in ("done", "deferred") or con.execute(
                f"SELECT status IN {CLOSED} FROM tasks WHERE id=?", (a.canon,)).fetchone()[0]):
            sys.exit("ledger: nothing changed. dup closes an OPEN finding as the same defect as another OPEN item "
                     "(one fix closes both). A different defect in the same place is not a duplicate.")
        moved = rewire(con, a.id, a.canon)
        write(con, "UPDATE tasks SET parent=? WHERE parent=? AND id<>?", (a.canon, a.id, a.canon))
        set_status(con, a.id, "done", f"duplicate of {a.canon}: one fix closes both")
        print(f"finding {a.id} closed as a duplicate of {a.canon}"
              + (f"; task(s) {', '.join(map(str, moved))} now wait for {a.canon}" if moved else "") + f"; {status_line(con)}")
    elif a.cmd == "defer":
        set_status(con, a.id, "deferred", "deferred by the user: " + a.user)
        print(f"task {a.id} deferred on the user's word; {status_line(con)}")
    elif a.cmd in ("nice", "confirm"):
        need_task(con, a.id)
        kind, sev, st, parent, nice = con.execute(
            "SELECT kind, sev, status, parent, nice FROM tasks WHERE id=?", (a.id,)).fetchone()
        if a.cmd == "nice":
            first = chain(con, a.id)[-1]
            cleanup = a.cleanup and sev == "S3"  # removing what is unused changes nothing the player sees
            if kind != "finding" or sev not in ("S2", "S3") or st in ("done", "deferred") or not (
                    cleanup or pile(con, first)[0] > CAP):
                sys.exit(f"ledger: nothing changed. Only an open S2 or S3 finding under a first task with more than "
                         f"{CAP} follow-ups, or an open S3 cleanup (nice ID --cleanup), can be made nice to have; "
                         "anything else leaves the scope only on the user's word (defer --user).")
            why = "cleanup: runs with the release" if cleanup else f"nice to have: task {first} has more than {CAP} follow-ups"
            # A cleanup that was blocked on the user goes back to the queue: it waits for the release, not for them.
            write(con, "UPDATE tasks SET nice=1, pri=3, status=CASE status WHEN 'blocked' THEN 'queued' ELSE status END,"
                       " updated=?, note=trim(note || ' | ' || ?, ' |') WHERE id=?", (now(), why, a.id))
            print(f"finding {a.id} is nice to have; {status_line(con)}")
        else:
            need_task(con, a.by)
            if not nice or a.by in (a.id, parent):
                sys.exit(f"ledger: nothing changed. confirm promotes a nice-to-have finding that a second, different "
                         f"task also reported; {a.id} is " + ("not nice to have." if not nice else
                                                              f"confirmed only by a task other than {parent}."))
            write(con, "UPDATE tasks SET nice=0, pri=2, updated=?, note=trim(note || ' | ' || ?, ' |') WHERE id=?",
                  (now(), f"also reported by task {a.by}: real work", a.id))
            print(f"finding {a.id} is real work again and holds its row; {status_line(con)}")
    elif a.cmd == "move":
        with con:
            con.execute("BEGIN IMMEDIATE")
            need_task(con, a.id)
            need_row(con, a.row, destination=True)
            con.execute("UPDATE tasks SET row=?, updated=? WHERE id=?", (a.row, now(), a.id))
        print(f"task {a.id} on row {a.row}")
    elif a.cmd == "list":
        where, args = [], []
        if a.row:
            where.append("row=?")
            args.append(a.row)
        if a.status:
            where.append("status=?")
            args.append(a.status)
        elif not a.all:
            where.append(f"status NOT IN {CLOSED}")
        q = ("SELECT id, coalesce(row,'NO ROW'), status, 'P' || pri || CASE agent WHEN '' THEN '' ELSE ' @' || agent END,"
             " kind || ' ' || sev || CASE nice WHEN 1 THEN ' nice-to-have' ELSE '' END, title,"
             f" trim(coalesce((SELECT 'staged for ' || verifier FROM staged WHERE task=t.id),"
             f" 'waits for ' || {WAITS}, '') || coalesce(' follow-up of ' || parent, '')),"
             " owner, evidence, note FROM tasks t")
        show(con.execute(q + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id", args).fetchall())
    elif a.cmd == "next":
        if a.n < 1:
            p.error("Request at least one task with ledger.py next 1")
        eligible = scoped(con, d, launchable(con, None), tasks=True)
        candidates = [r for r in eligible if a.row is None or r[1] == a.row]
        if a.batch:
            candidates = [r for r in candidates if "nice-to-have" not in r[3] or "frees " in r[2]]
            if candidates:
                scope = candidates[0][1]
                # Unscoped tasks have no common outcome. Review one on its own.
                candidates = ([r for r in candidates if r[1] == scope][:8]
                              if scope != "NO ROW" else candidates[:1])
        rows, notice, cost = candidates[:a.n], None, None
        try:
            if os.environ.get("GAME_STUDIO_ESTIMATES") == "off":
                raise LookupError  # estimates are an extra: the list is printed without them if anything about them fails
            rows, notice, cost = with_estimates(Path(con.execute("PRAGMA database_list").fetchone()[2]).parent, rows)
        except Exception:
            pass
        ranked = rank(con, rows, cost)
        show(ranked)  # again: the estimates break ties
        with redirect_stdout(sys.stderr):  # keep next stdout parseable as rows
            if a.batch or a.row is not None:
                capacity(con, d, ranked, batch=True, row=a.row)
            else:
                capacity(con, d, ranked + eligible[a.n:])
        if notice:
            print(notice)
        for p in dep_problems(con):  # fix these first: they hide work from this list or let it out early
            print("broken dependency: " + p)
        for first, total, open_ in stuck(con):
            print(f"not converging: task {first} has {total} follow-ups and {open_} are still open. More fixes are "
                  "not closing it: the next brief on it or any item under it is a root-cause diagnosis, and every "
                  "later one carries the cause (a ROOT CAUSE: line; a launch without one is refused).")
        for tid, times in rewritten(con):
            print(f"not converging: task {tid} is open and its checks were replaced {times} times: the bar keeps "
                  "moving. The next brief on it is a top-tier designer's final ruling that settles its checks and "
                  "keeps unmet requirements open. Every later brief carries it (a ROOT CAUSE: line).")
    con.close()


if __name__ == "__main__":
    sys.modules.setdefault("ledger", sys.modules[__name__])
    # A Windows pipe takes the legacy code page: one note in another alphabet would end show, list and next halfway.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    from cli import run
    sys.exit(run(main))
