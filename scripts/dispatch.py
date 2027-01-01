"""Shared Codex and T3 planning. Only the director can decide ownership and launch a worker."""
import json
import os
import re
import shutil

import codex_adapter as studio
import ledger


def arguments(parser):
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--goal", type=int, help="one open acceptance task and its outstanding prerequisites")
    scope.add_argument("--row", action="append", help="authorised scope row, repeat for several rows")
    scope.add_argument("--clear", action="store_true", help="forget this director's refill scope, leave tasks intact")
    parser.add_argument("--peek", action="store_true", help="inspect without setting the Codex session scope")


def session_file(d, session=None):
    session = session if session is not None else os.environ.get("CODEX_THREAD_ID") or os.environ.get("CODEX_SESSION_ID")
    if session and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", session):
        return d / f"ledger.db.refill-{session}.json"


def clear(path):
    if path:
        path.unlink(missing_ok=True)
        path.with_suffix(".wake").unlink(missing_ok=True)


def current(d, session=None):
    """This is an opt-in reminder for this parent only. No inferred project-wide goals."""
    path = session_file(d, session)
    if path and path.is_file():
        data = json.loads(studio.read(path))
        if isinstance(data, dict) and (type(data.get("goal")) is int or
                isinstance(data.get("rows"), list) and data["rows"] and all(isinstance(r, str) for r in data["rows"])):
            return data


def scope_ids(con, scope):
    if "goal" in scope:
        goal = scope["goal"]
        ledger.need_task(con, goal)
        # Only traverse open prerequisites and follow-ups that actually hold acceptance.
        sql = f"""WITH RECURSIVE work(id) AS (
            SELECT id FROM tasks WHERE id=? AND status NOT IN {ledger.CLOSED}
            UNION SELECT d.needs FROM work w JOIN deps d ON d.task=w.id
                JOIN tasks n ON n.id=d.needs WHERE n.status NOT IN {ledger.CLOSED}
            UNION SELECT c.id FROM work w JOIN tasks c ON c.parent=w.id
                WHERE c.sev<>'S3' AND c.nice=0 AND c.status NOT IN {ledger.CLOSED}
                AND NOT EXISTS (SELECT 1 FROM deps d WHERE d.task=c.id AND d.needs=c.parent)
        ) SELECT id FROM work"""
        return {i for i, in con.execute(sql, (goal,))}
    ids = set()
    for row in scope["rows"]:
        ledger.need_row(con, row)
        ids.update(i for i, in con.execute(f"SELECT id FROM tasks WHERE row=? AND nice=0 AND status NOT IN {ledger.CLOSED}", (row,)))
    return ids


def budget(con, d):
    """Read resource limits without queue ranking or a call to the provider."""
    project = d.resolve().parents[1]
    limits = studio.caps(project)
    cap = limits["max_workers"]
    own, total = ledger.running_count(con), ledger.running_count(con, "")
    holds = ledger.on_hold(d)
    leases = studio.inspect_leases(project, True)["leases"]
    reasons = []
    if holds:
        reasons.append("launch hold")
    if not cap:
        reasons.append("configure max_workers")
    if shutil.disk_usage(project).free < studio.disk_minimum(project) * 1024**3:
        reasons.append("free disk below minimum")
    if any("error" in item or item.get("task") is None for item in leases):
        reasons.append("unidentified lease")
    return dict(coordinator=ledger.me(), running=own, cap=cap, running_global=total,
                global_cap=limits.get("studio_workers", cap), hold=holds, blockers=reasons,
                free_slots=0 if reasons else studio.worker_slots(limits, own, total),
                leases=[{k: l[k] for k in ("resource", "task", "review") if k in l} for l in leases])


def plan(con, d, scope):
    state = budget(con, d)
    free, cap = state["free_slots"], state["cap"]
    ids = scope_ids(con, scope)
    reviews = [n for n in ledger.awaiting_review(con) if n in ids]
    candidates, missing = [], []
    for row in ledger.launchable(con, None):
        if row[0] in ids:
            if ledger.has_open_work(con, row[0]):
                candidates.append(row)
            else:
                missing.append(row[0])
    runs = [{"task": i, "kind": kind or "legacy", **({"task_name": token} if kind == "delegated" else {})}
            for i, kind, token in con.execute(
                "SELECT t.id,r.kind,r.token FROM tasks t LEFT JOIN worker_runs r ON r.task=t.id "
                "WHERE t.status='running' AND coalesce(r.returned,0)=0 AND (?1='' OR t.agent IN ('',?1)) "
                "ORDER BY t.id", (ledger.me(),)) if i in ids]
    def brief(row):
        return {"id": row[0], "row": row[1], "rank": row[2], "title": row[4]}
    return dict(state, scope={k: v for k, v in scope.items() if k in ("goal", "rows")}, ready=len(candidates),
                assignments=runs, awaiting_review=reviews, needs_checks=missing,
                fill=[brief(r) for r in candidates[:free]],
                reserve=[brief(r) for r in candidates[free:free + cap]],
                action="Inspect ownership, dependencies, engine demand and leases. Claim existing independent work. "
                       "Fix on the same ID. Never split tasks to fill slots. Leave spare slots idle. "
                       "Review returns separately. No launches or check changes.")


def refill(con, d, args):
    path = session_file(d) if ledger.me() == "codex" else None
    if args.clear:
        if args.peek:
            raise ValueError("Choose --clear or --peek.")
        clear(path)
        return {"armed": False}
    scope = {"goal": args.goal} if args.goal is not None else {"rows": list(dict.fromkeys(args.row))}
    result = plan(con, d, scope)
    if path and not args.peek:
        previous = current(d)
        if not previous or any(previous.get(key) != value for key, value in scope.items()):
            clear(path)
            ledger.write_atomic(path, json.dumps(scope))
        result["check_native_returns"] = path.with_suffix(".wake").exists()
    result["armed"] = bool(path and not args.peek)
    return result


def after_return(con, d):
    scope = current(d) if ledger.me() == "codex" else None
    return {"refill": plan(con, d, scope)} if scope else {}


def check_claim(con, d, tid):
    """Called under BEGIN IMMEDIATE, for both native reservations and T3."""
    if ledger.on_hold(d):
        raise ValueError("Worker launches on hold.")
    warning = studio.launch_capacity_warning(d.resolve().parents[1], con, ledger.me())
    if warning:
        raise ValueError(warning)
    scope = current(d) if ledger.me() == "codex" else None
    if scope and (reasons := budget(con, d)["blockers"]):
        raise ValueError("Launch blocked by " + ", ".join(reasons))
    if scope and tid not in scope_ids(con, scope):
        raise ValueError("Task outside the current refill scope. Check the authorised goal.")
    if ledger.me() == "codex" and not con.execute(
            f"SELECT 1 FROM tasks t WHERE id=? AND status='queued' AND {ledger.OPEN_WORK}", (tid,)).fetchone():
        raise ValueError("Expected a queued task with an open acceptance check.")


def reserve(con, d, assignments):
    """Reserve a whole native wave under one lock before sending any briefs."""
    if ledger.me() != "codex":
        raise ValueError("Use reserve for native Codex workers only.")
    jobs = {}
    for spec in assignments:
        tid, _, role = spec.partition("=")
        if not tid.isdecimal() or role not in studio.roles() or int(tid) in jobs:
            raise ValueError("Use distinct task IDs and studio roles, e.g. 42=feature-dev 43=ui-dev.")
        jobs[int(tid)] = role
    with con:
        con.execute("BEGIN IMMEDIATE")
        scope = current(d)
        if not scope:
            raise ValueError("Select a Codex goal or row with refill first. If armed=false, the host has no "
                             "session ID. Use start ID --execution delegated --owner ROLE and refill manually.")
        available = budget(con, d)
        if len(jobs) > available["free_slots"]:
            raise ValueError("Not enough free slots. Check caps, holds, disk and leases.")
        ids = scope_ids(con, scope)
        for tid in jobs:
            if tid not in ids or not con.execute(
                    f"SELECT 1 FROM tasks t WHERE id=? AND status='queued' AND agent IN ('','codex') "
                    f"AND {ledger.WAITS} IS NULL AND {ledger.OPEN_WORK}", (tid,)).fetchone():
                raise ValueError(f"Task {tid} is outside the eligible scope. No workers reserved.")
        if ledger.on_hold(d):
            raise ValueError("Worker launches on hold.")
        return [{"task": i, "role": role, "task_name": ledger.set_status(
            con, i, "running", owner=role, execution="delegated")} for i, role in jobs.items()]


def returned(con, d, runs):
    """Only a confirmed final reply releases a native slot. A stop hook is advisory."""
    import workspace
    ledger.need_known()
    ids, trees = [], []
    with con:
        con.execute("BEGIN IMMEDIATE")
        for name in dict.fromkeys(runs):
            match = re.fullmatch(r"task_(\d+)_[a-f0-9]{16}", name)
            if not match:
                raise ValueError("Use the exact task_name from the native reservation.")
            tid = int(match[1])
            ledger.need_mine(con, tid, "returned")
            tree = workspace.returned(con, d.resolve().parents[1], tid, name)
            if tree:
                trees.append(tree)
            if not con.execute("UPDATE worker_runs SET returned=1 WHERE task=? AND token=? AND kind='delegated' "
                               "AND EXISTS (SELECT 1 FROM tasks WHERE id=? AND status='running')",
                               (tid, name, tid)).rowcount:
                raise ValueError("Stale or non-native worker. Use T3 finish for a T3 assignment.")
            ids.append(tid)
    path = session_file(d)
    if path:
        path.with_suffix(".wake").unlink(missing_ok=True)
    blocked = [tree["blocked"] for tree in trees if tree.get("blocked")]
    return {"returned": ids, "action": "Review or stage these tasks. Checks and leases are unchanged.",
            **({"workspaces": trees, "action": "Review and integrate ready commits. Reuse valid evidence."} if trees else {}),
            **({"blocked": blocked, "action": "Keep blocked trees. Resume those IDs with the missing inputs."} if blocked else {}),
            **after_return(con, d)}
