#!/usr/bin/env python3
"""Run T3 from the director checkout. Keep one queue across shared and isolated workers."""
import argparse
from collections import Counter
from contextlib import closing
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tomllib

import cli
import codex_adapter as studio
import dispatch
import estimate
import ledger
import workspace


PROVIDERS = {"codex": "codex", "claude": "claudeAgent", "antigravity": "antigravity"}
SCHEMA = Path(__file__).with_name("t3_handoff.json")
EFFORT = ("reasoningEffort", "effort", "thought_level")  # option IDs of the three providers
TERMINAL = {"completed", "failed", "stopped", "cancelled"}


def t3(project, *args, message=None, wait=False):
    exe = shutil.which("t3")
    if not exe:
        raise ValueError("t3 is missing from PATH. Install the local T3 Code CLI.")
    # The Windows installer puts a .cmd shim on PATH. Use its native target directly.
    if Path(exe).suffix.lower() in (".bat", ".cmd"):
        target = re.search(r'(?im)^"([^"\n]+\\t3\.exe)" %\*\s*$', studio.read(exe))
        if not target or not Path(target[1]).is_file():
            raise ValueError("Use the T3 Code native executable or its standard Windows launcher.")
        exe = target[1]
    result = subprocess.run([exe, *args], cwd=project, input=message, text=True, encoding="utf-8",
                            capture_output=True, timeout=None if wait else 600 if "--worktree" in args else 30)
    if result.returncode and not (wait and result.stdout.strip()):
        raise ValueError("t3 " + " ".join(args[:2]) + " failed: " + result.stderr.strip()[-500:])
    if "--json" not in args:
        return result.stdout.strip()
    try:
        return json.loads(result.stdout)
    except ValueError as exc:
        raise ValueError("Invalid T3 JSON. Inspect thread status before retrying.") from exc


def folder(project):
    d = project / ".claude/game-studio"
    if (project / ".git").is_file():
        raise ValueError("Use the shared checkout, not a linked worktree.")
    db = d / "ledger.db"
    if not studio.project_config(project) or not db.is_file() or not db.stat().st_size:
        raise ValueError("Expected project.md and a live .claude/game-studio/ledger.db at the project root.")
    if ledger.studio_dir(project).resolve() != d or db.resolve() != db:
        raise ValueError("The ledger points outside this project's studio folder.")
    root = re.search(r"Workspace root: `([^`]+)`", studio.project_text(project), re.I)
    if root and Path(root[1]).is_absolute() and Path(root[1]).resolve() != project:
        raise ValueError("Use the workspace root configured in project.md.")
    return d


def database(project, mode="ro"):
    path = folder(project) / "ledger.db"
    con = sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True, isolation_level=None, timeout=10)
    if mode == "rw":
        con.execute("PRAGMA foreign_keys=ON")
        con.executescript(ledger.SCHEMA)
    else:
        ledger.prepare_reader(con)
    return con


def coordinator():
    who = ledger.me()
    if who not in PROVIDERS:
        raise ValueError("Run from a supported director session. Check ledger.py whoami.")
    return who


def threads(project):
    rows = t3(project, "thread", "list", "--project", ".", "--json")
    if not isinstance(rows, list) or any(not isinstance(r, dict) or not r.get("threadId")
                                         or not r.get("projectId") for r in rows):
        raise ValueError("Unexpected T3 thread list.")
    if len({r["projectId"] for r in rows}) > 1 or len({r["threadId"] for r in rows}) != len(rows):
        raise ValueError("Ambiguous T3 project or duplicate thread ID.")
    return {r["threadId"]: r for r in rows}


def check_registration(project, rows):
    # The T3 CLI accepts any descendant of a registered folder. Never send a brief
    # to an enclosing workspace if the game itself was not added.
    if project.parent == project:
        return
    try:
        parent = threads(project.parent)
    except ValueError as exc:
        if "No T3 Code project matches" in str(exc):
            return
        raise
    if not rows or not parent or set(rows).intersection(parent):
        raise ValueError("Verify that T3 has the game itself as a project root before dispatch.")


def receipt(d, tid):
    return d / f"ledger.db.t3-{tid}.json"


def read_receipt(path, tid):
    record = json.loads(studio.read(path))
    if (not isinstance(record, dict) or record.get("task") != tid
            or not all(isinstance(record.get(key), str) and record[key]
                       for key in ("title", "agent", "role", "provider", "model"))
            or record["agent"] not in PROVIDERS
            or PROVIDERS.get(record.get("worker", record["agent"])) != record["provider"]):
        raise ValueError(f"Inspect the damaged T3 assignment for task {tid}.")
    return record


def running(project):
    d = folder(project)
    with closing(database(project)) as con:
        tasks = con.execute("SELECT t.id,t.agent,t.owner,t.note,r.token FROM tasks t LEFT JOIN worker_runs r ON r.task=t.id "
                            "WHERE t.status='running' AND (r.kind IS NULL OR r.kind='t3') ORDER BY t.id")
        result = []
        for tid, agent, owner, note, token in tasks:
            path = receipt(d, tid)
            if path.exists():
                record = read_receipt(path, tid)
                if (token in (None, record["title"]) and record["title"] in note
                        and (agent, owner) == (record["agent"], record["role"])):
                    result.append(record)
        return result


def status(project, *, verify_root=False):
    d = folder(project)
    rows = threads(project)
    if verify_root:
        check_registration(project, rows)
    history = Counter()
    current = []
    for tid, row in rows.items():
        if tid.startswith("import:") and row.get("status") == "idle" and not row.get("waitingForInput"):
            history[row.get("providerInstanceId", "unknown")] += 1
        else:
            current.append(row)
    with closing(database(project)) as con:
        own, total = ledger.running_count(con), ledger.running_count(con, "")
        reviews = ledger.awaiting_review(con)
        trees = workspace.inventory(con)
    limits = studio.caps(project)
    holds = [p.name.removeprefix(ledger.HOLD).lstrip(".") or "all" for p in sorted(d.glob(ledger.HOLD + "*"))]
    return {"project": str(project), "coordinator": ledger.me() or None, "holds": holds,
            "worker_workspace": "worktree" if workspace.enabled(project) else "shared",
            "worktrees": trees,
            "running": own, "running_global": total, "worker_cap": limits["max_workers"], "awaiting_review": reviews,
            "global_cap": limits.get("studio_workers", limits["max_workers"]),
            "free_slots": 0 if ledger.on_hold(d) else studio.worker_slots(limits, own, total),
            "leases": studio.inspect_leases(project, True),
            "idle_imports": history,
            "threads": [{k: r.get(k) for k in ("threadId", "providerInstanceId", "model", "status",
                                               "parentThreadId", "waitingForInput")} for r in current],
            "assignments": [{k: v for k, v in r.items() if k != "output"} for r in running(project)]}


def doctor(project):
    report = status(project, verify_root=True)
    version = t3(project, "--version")
    flags = t3(project, "thread", "start", "--help")
    issues = [f"Missing T3 option {opt}" for opt in ("--provider", "--model", "--option", "--output-schema", "--wait", "--json")
              if opt not in flags]
    if workspace.enabled(project):
        issues.extend(f"Missing T3 option {opt}" for opt in ("--worktree", "--branch") if opt not in flags)
        try:
            report["integration_head"] = workspace.director(project)
            workspace.check_disk(project)
            if workspace.lfs_filter.skip_prefixes(project) and not workspace.lfs_filter.is_configured(project):
                issues.append("Configure worktree_lfs_skip filter with codex_adapter.py install")
        except (OSError, ValueError) as exc:
            issues.append(str(exc))
    mode = studio.project_mode(studio.read(project / "AGENTS.md"))
    config = project / ".codex/config.toml"
    codex = tomllib.loads(studio.read(config)).get("agents", {}) if config.exists() else {}
    native = {k: codex[k] for k in ("enabled", "max_concurrent_threads_per_session") if k in codex}
    if native.get("enabled") is False:
        issues.append("Project configuration disables Codex agents")
    profiles = {}
    for agent, base, ext, hook, render in (
            ("codex", ".codex", "toml", "hooks.json", studio.toml_role),
            ("antigravity", ".agents", "md", "hooks.json", studio.markdown_role),
            ("claude", ".claude", "md", "settings.json", studio.claude_role)):
        if agent == "claude" and mode != "hybrid":
            continue  # The full Claude plugin lives in the marketplace cache.
        root = project / base
        roles = {role: root / "agents" / f"game-studio-{role}.{ext}" for role in studio.roles()}
        profiles[agent] = sum(p.is_file() and studio.read(p) == render(role, project) for role, p in roles.items())
        if profiles[agent] != len(roles):
            issues.append(f"Check {agent} roles")
        script = {"claude": "hybrid_hook.py", "codex": "coordinator_reload.py", "antigravity": "codex_adapter.py"}[agent]
        if not (root / hook).is_file() or script not in json.dumps(json.loads(studio.read(root / hook))):
            issues.append(f"Check {base}/{hook}")
        elif agent == "codex":
            hooks = json.loads(studio.read(root / hook))["hooks"]
            for event, matcher in studio.CODEX_HOOKS:
                if not any(script in h.get("command", "") for group in hooks.get(event, [])
                           if group.get("matcher") == matcher for h in group.get("hooks", [])):
                    issues.append(f"Check Codex {event} {matcher or ''}".strip())
    pointers = [(project / ".agents/skills" / f.name / "SKILL.md", f) for f in studio.skill_folders()]
    if mode == "hybrid":
        pointers.append((project / ".claude/skills/studio-t3/SKILL.md", studio.ROOT / "skills/studio-t3"))
    for pointer, source in pointers:
        if not pointer.is_file() or studio.read(pointer) != studio.skill_pointer(source, mode):
            issues.append("Refresh " + str(pointer.relative_to(project)))
    for row in report["threads"]:
        if not row["parentThreadId"]:
            detail = t3(project, "thread", "show", row["threadId"], "--messages", "0", "--json")
            if detail["thread"]["worktreePath"] and not workspace.enabled(project):
                issues.append("Separate worktree in " + row["threadId"])
    return dict(report, ok=not issues, version=version, mode=mode, profiles=profiles, issues=issues,
                codex_project_agents=native,
                pointers_checked=len(pointers), providers=PROVIDERS, skill_version=json.loads(
                    studio.read(studio.ROOT / ".claude-plugin/plugin.json"))["version"])


def check_resources(project, args):
    if args.min_free_gib < 0:
        raise ValueError("Minimum disk must be nonnegative.")
    if shutil.disk_usage(project).free < max(args.min_free_gib, studio.disk_minimum(project)) * 1024**3:
        raise ValueError("Free disk below minimum.")
    limits = studio.caps(project)
    if not limits["max_workers"]:
        raise ValueError("Set <max_workers> in project.md before dispatch.")
    if limits["engine_process"] and limits["max_engine_runs"]:
        if studio.engine_runs(limits["engine_process"]) >= limits["max_engine_runs"]:
            raise ValueError("Engine run cap reached.")
    leases = studio.inspect_leases(project, True)["leases"]
    if any("error" in item or item.get("task") is None for item in leases):
        raise ValueError("Unidentified lease. Audit ownership before dispatch.")
    for resource in args.resource:
        name = studio.blender_lease_names(resource)[0]
        owners = [item["task"] for item in leases if studio.blender_lease_names(item["resource"])[0] == name]
        if owners != [args.task]:
            raise ValueError(f"Declare and claim {resource} for task {args.task} first.")


def catalog_models(catalog, worker, cross):
    """Models of one provider in saved orchestrator_capabilities output."""
    entries = catalog.get("providers") if isinstance(catalog, dict) else None
    found = [p for p in entries or [] if isinstance(p, dict) and p.get("providerInstanceId") == PROVIDERS[worker]]
    if len(found) != 1:
        raise ValueError(f"Save the orchestrator_capabilities result with its {PROVIDERS[worker]} entry.")
    if not found[0].get("canRunChildTask") or cross and not found[0].get("canRunCrossProviderChildTask"):
        raise ValueError(f"{worker} cannot run this child: " + " ".join(found[0].get("constraints") or ["unavailable"]))
    return {m["id"]: {o["id"]: o.get("values", []) for o in m.get("options") or []} for m in found[0]["models"]}


def select_model(worker, role, tier, catalog, *, model=None, effort=None, cross=False):
    """Apply the Studio tier policy to the live catalog. Never fall back to another tier or provider."""
    if catalog is None:
        if not model or effort:
            raise ValueError("Pass --capabilities with the saved orchestrator_capabilities result.")
        return model, {}
    models = catalog_models(catalog, worker, cross)
    if not model:
        if tier not in studio.MODELS:
            raise ValueError("Set complexity to light, medium, complex or hardest.")
        if worker == "codex":
            model = studio.MODELS[tier]
            effort = effort or studio.CODEX_EFFORT.get(tier)
        else:
            if worker == "claude":
                if role in ("feature-dev", "ui-dev") and tier in ("light", "medium"):
                    tier = "complex"  # Opus is the floor for coding. Hardest stays on Fable.
                family, pattern = studio.CLAUDE_MODELS[tier], r"claude-{}-[\d-]+"
                effort = effort or studio.role(role)[0].get("effort")
            else:
                (family, level), pattern = studio.GEMINI_MODELS[tier], r"gemini-(?:[\d.]+-)?{}"
                effort = effort or level
            matches = [m for m in models if re.fullmatch(pattern.format(family), m)]
            if not matches:
                raise ValueError(f"No {family} model in the {worker} catalog. Search orchestrator_capabilities for it.")
            model = max(matches, key=lambda m: [int(n) for n in re.findall(r"\d+", m)])
    if model not in models:
        raise ValueError(f"{model} is not in the saved {worker} catalog. The default list is short: search "
                         "orchestrator_capabilities for it. Report an unavailable model, never substitute it.")
    if not effort:
        return model, {}
    option = next((key for key in EFFORT if effort in models[model].get(key, [])), None)
    if not option:
        raise ValueError(f"{model} does not support reasoning level {effort}.")
    return model, {option: effort}


def read_catalog(path):
    return json.loads(studio.read(path)) if path else None


def resolve_brief(args, who, worker):
    """Return args with the exact model, its options and the brief text naming that model."""
    task = studio.read(args.task_file)
    model = getattr(args, "model", None)
    tier = None
    if not model:
        lines = re.findall(r"(?mi)^[ \t]*CHUNK MODEL:[ \t]*auto[ \t]*;[ \t]*complexity:[ \t]*(\w+)[ \t]*;", task)
        if len(lines) != 1:
            raise ValueError("Without --model use one line: CHUNK MODEL: auto; complexity: TIER; reason: WHY")
        tier = lines[0].lower()
    model, options = select_model(worker, args.role, tier, read_catalog(getattr(args, "capabilities", None)),
                                  model=model, effort=getattr(args, "effort", None), cross=worker != who)
    if tier:
        task = re.sub(r"(?mi)^([ \t]*CHUNK MODEL:[ \t]*)auto(?=[ \t]*;)", lambda m: m[1] + model, task)
    return argparse.Namespace(**dict(vars(args), model=model, options=options, task_text=task))


def worker_message(project, args, who, record):
    task = args.task_text
    missing = studio.missing_brief_fields(args.role, task)
    if missing:
        raise ValueError("Incomplete brief: " + ", ".join(missing))
    lines = re.findall(r"^[ \t]*LEDGER:.*$", task, re.M)
    if len(lines) != 1 or estimate.brief_features(lines[0])["task"] != args.task:
        raise ValueError("LEDGER must identify exactly the requested task.")
    if not re.fullmatch(r"[A-Za-z0-9][\w.:/-]*", args.model) or not re.search(
            r"^[ \t]*CHUNK MODEL:[ \t]*" + re.escape(args.model) + r"[ \t]*;", task, re.M):
        raise ValueError("Use the exact provider model slug from CHUNK MODEL.")
    spec = argparse.Namespace(project=project, task_file=args.task_file, task_name=f"task_{args.task}",
                              role=args.role, model=args.model, runtime=who)
    spec.workspace_instructions = (workspace.writer_message(args.task, record["title"], record["workspace"])
                                   if "workspace" in record else "")
    brief = studio.brief(spec, task=task)["message"]
    location = "the assigned linked worktree" if "workspace" in record else str(project)
    handoff = ("Submit the structured output requested by T3." if args.wait else
               "Reply in your final message with just one JSON object matching this schema:\n" + studio.read(SCHEMA))
    return (f"Assigned T3 worker for task #{args.task}, role {args.role}. Before any work verify the root is "
            f'{location} and python "{studio.ROOT / "scripts/ledger.py"}" whoami reports {who}. '
            "Stop on mismatch. Do not manage the queue, change ledger state or release leases. "
            "This task authorizes only the advice-only T3 Carbon child described in the worker rules. "
            "Do not delegate implementation or verification.\n\n" + brief +
            "\n\nKeep the usual handoff and evidence requirements. "
            "Use project-relative paths of existing files in evidence, never folders. Include the handoff path if written. "
            "Use ready for review, partial for interrupted work or blocked for unresolved prerequisites. "
            "With VERIFY: batch ID, ready means implementation is ready for verification. "
            "Cite the changed files or handoff, leave shared checks open and name the verifier in next. "
            "The director verifies the evidence. " + handoff)


def claim(project, args, record):
    """Check the final slot and claim a queued task under one lock. Never hold it over a T3 call."""
    d = folder(project)
    with closing(database(project, "rw")) as con, con:
        con.execute("BEGIN IMMEDIATE")
        ledger.prepare_reader(con)
        check_holds(d, record.get("worker", record["agent"]))
        if not con.execute(f"SELECT 1 FROM tasks t WHERE id=? AND status='queued' AND agent IN ('',?) "
                           f"AND {ledger.WAITS} IS NULL", (args.task, record["agent"])).fetchone():
            raise ValueError("Task must be queued, unblocked and available to this coordinator.")
        if not ledger.has_open_work(con, args.task):
            raise ValueError("Task has no open acceptance check.")
        dispatch.check_claim(con, d, args.task)
        ledger.set_status(con, args.task, "running", note=record["title"], owner=args.role, execution="delegated",
                          t3_title=record["title"])
        workspace.reserve(con, project, args.task, record["title"], record.get("workspace"),
                          minimum=getattr(args, "min_free_gib", 0))
        ledger.write_atomic(receipt(d, args.task), json.dumps(record))


def save_run(project, record, handoff=None):
    """Join the same reservation again after the T3 call. A late reply cannot release a newer worker."""
    d, task, title = folder(project), record["task"], record["title"]
    path = receipt(d, task)
    with closing(database(project, "rw")) as con, con:
        con.execute("BEGIN IMMEDIATE")
        saved = read_receipt(path, task)
        row = con.execute("SELECT t.agent,t.owner,t.note,r.kind,r.token FROM tasks t LEFT JOIN worker_runs r ON r.task=t.id "
                          "WHERE t.id=? AND t.status='running'", (task,)).fetchone()
        if (not row or row[:2] != (record["agent"], record["role"]) or title not in row[2]
                or any(record.get(k) != v for k, v in saved.items() if k != "output")
                or row[3:] not in (("t3", title), (None, None))):
            raise ValueError("Stale T3 reservation. Inspect the current assignment.")
        if row[3] is None:
            # A pre-upgrade assignment has no token. Require the matching launch event before adopting it.
            last = None
            with (d / ledger.EVENTS).open("rb") as events:
                for line in events:
                    if b'"status"' in line:
                        event = json.loads(line)
                        if event.get("kind") == "status" and event.get("id") == task:
                            last = event
            if (not last or last.get("to") != "running" or last.get("note") != title
                    or last.get("by") != record["agent"] or last.get("owner") != record["role"]):
                raise ValueError("Could not verify the legacy T3 reservation.")
            con.execute("INSERT INTO worker_runs(task,kind,token) VALUES(?, 't3', ?)", (task, title))
        if handoff is not None:
            if "output" in saved and saved["output"] != handoff:
                raise ValueError("T3 handoff changed. Review the original result.")
            record["output"] = handoff
            tree = workspace.returned(con, project, task, title, handoff["summary"],
                                      ready=handoff["result"] == "ready", evidence=handoff["evidence"])
            if "workspace" in record and not tree:
                raise ValueError("Missing worktree for this T3 reservation.")
            if tree and tree.get("blocked"):
                handoff.update(result="blocked", next=tree["blocked"] + " " + tree["next"])
            con.execute("UPDATE worker_runs SET returned=1 WHERE task=? AND kind='t3' AND token=?", (task, title))
        elif "output" in saved:
            raise ValueError("T3 handoff already saved.")
        ledger.write_atomic(path, json.dumps(record))
        return tree if handoff is not None else None


def route(project, args, who):
    explicit = getattr(args, "provider", None)
    routes = re.findall(r"(?m)^\s*-\s+`t3_provider_" + re.escape(args.role) +
                        r"`[ \t]+`([^\x60\n]+)`", studio.project_text(project))
    if not explicit and (len(routes) > 1 or routes and routes[0] not in PROVIDERS):
        raise ValueError("Invalid or duplicate T3 provider rule for " + args.role)
    return explicit or (routes[0] if routes else who)


def check_holds(d, worker):
    if ledger.on_hold(d) or (d / f"{ledger.HOLD}.{worker}").exists():
        raise ValueError("Director or worker launches on hold.")


def launch(project, args):
    d = folder(project)
    who = coordinator()
    worker = route(project, args, who)
    parent = getattr(args, "parent_thread", None)
    check_holds(d, worker)
    if who == worker == "antigravity" and args.role in ("qa", "visual-review") and studio.caps(project)["external_review"]:
        raise ValueError("Use codex_adapter.py review for this project's external review.")
    args = resolve_brief(args, who, worker)
    if worker == "claude":
        with closing(database(project)) as con:
            warning = studio.claude_warning(project, con, args.task, args.role, args.model, args.task_text)
        if warning:
            raise ValueError(warning)
    title = f"Studio #{args.task} {args.role} {os.urandom(6).hex()}"
    record = {"task": args.task, "title": title, "role": args.role, "agent": who,
              "worker": worker, "provider": PROVIDERS[worker], "model": args.model, "options": args.options}
    plan = workspace.assignment(project, args)
    if plan:
        record["workspace"] = plan
        if not parent:
            plan["branch"] = f"studio/{args.task}-{title.split()[-1]}"
    message = worker_message(project, args, worker, record)
    rows = threads(project)
    check_registration(project, rows)
    if parent is not None and (not parent or rows.get(parent, {}).get("providerInstanceId") != PROVIDERS[who]
                               or rows[parent].get("parentThreadId") or args.wait
                               or rows[parent].get("status") != "running"):
        raise ValueError("Expected the current director's T3 parent thread and asynchronous dispatch.")
    path = receipt(d, args.task)
    if path.exists():
        old = read_receipt(path, args.task)
        previous = rows.get(old.get("threadId"))
        if ((previous and previous["status"] not in TERMINAL)
                or (not previous and (any(row.get("title") == old["title"] for row in rows.values())
                                      or not args.previous_exited))):
            raise ValueError("Check the previous T3 assignment and verify worker exit before relaunch.")
    check_resources(project, args)
    if parent:
        record["parentThreadId"] = parent
        if workspace.enabled(project) and t3(project, "thread", "show", parent, "--messages", "0", "--json")["thread"]["worktreePath"]:
            raise ValueError("Open the T3 director in the original checkout before delegating.")
    command = ["thread", "start", ".", "-", "--title", title, "--provider", record["provider"],
               "--model", args.model, "--json"]
    if plan and not parent:
        workspace.lfs_filter.ensure_configured(project)
        command.extend(["--worktree", plan["base"], "--branch", plan["branch"]])
    for key, value in args.options.items():
        command.extend(["--option", f"{key}={value}"])
    if args.wait:
        # T3 sends schema results through t3_submit_output, not thread show's text messages.
        command.extend(["--wait", "--output-schema", str(SCHEMA)])
    claim(project, args, record)
    try:
        check_holds(d, worker)
        if parent:
            return {"clientRequestId": title.split()[-1], "title": title, "task": message,
                    "mode": "async", "isolation": "worktree" if plan else "shared",
                    "target": {"providerInstanceId": record["provider"], "model": args.model,
                               **({"options": args.options} if args.options else {})}}
        result = t3(project, *command, message=message, wait=args.wait)
        if not isinstance(result, dict) or not result.get("threadId") or not result.get("runId"):
            raise ValueError("Missing T3 thread or run identifier.")
        record.update(threadId=result["threadId"], runId=result["runId"])
        save_run(project, record)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"{exc} Task reserved. Inspect {title} via status and collect before any requeue.") from exc
    if args.wait:
        if result.get("status") != "completed":
            raise ValueError(f"Thread {result['threadId']} ended or needs input: {result.get('status')}. Inspect it.")
        return collect_one(project, record, threads(project), result.get("output"))
    return record


def show_model(project, args):
    who = coordinator()
    worker = route(project, args, who)
    model, options = select_model(worker, args.role, args.tier, read_catalog(args.capabilities),
                                  effort=args.effort, cross=worker != who)
    return {"providerInstanceId": PROVIDERS[worker], "model": model, "options": options}


MISSING_THREAD = re.compile(r"is no longer available|not found|does not exist|no such thread|unknown thread", re.I)


def delegate_thread_id(delegate_id):
    return "thread:" + delegate_id[5:] if delegate_id.startswith("node:") else delegate_id


def lookup_thread(project, delegate_id):
    tid = delegate_thread_id(delegate_id)
    try:
        reply = t3(project, "thread", "show", tid, "--messages", "0", "--json")
    except ValueError as exc:
        return ("missing", None) if MISSING_THREAD.search(str(exc)) else ("unavailable", str(exc))
    except (OSError, subprocess.SubprocessError) as exc:
        return ("unavailable", str(exc))
    thread = reply.get("thread") if isinstance(reply, dict) else None
    if not isinstance(thread, dict) or thread.get("threadId") != tid:
        return ("unavailable", "Unexpected T3 thread lookup reply.")
    return ("found", thread)


def thread_tree(project, record, thread, *, starting=False):
    path, plan = thread.get("worktreePath"), record.get("workspace")
    if not plan:
        if path:
            raise ValueError("Unexpected worktree for the shared workspace.")
        return project
    if starting and not path and thread.get("status") not in TERMINAL:
        return None  # No checkout yet. enter and finish still require the actual tree.
    if not path:
        raise ValueError("Missing T3 worker workspace.")
    with closing(database(project)) as con:
        info = workspace.get(con, record["task"])
    if (info["token"] != record["title"] or info["base"] != plan["base"]
            or not starting and not info["path"]):
        raise ValueError("Unbound or stale worktree. Verify enter and the original assignment.")
    if (not starting and info.get("released") and info.get("ready") and info.get("tip")
            and not Path(path).exists()):
        if (Path(path).resolve() != Path(info["path"]).resolve()
                or (thread.get("branch") and thread["branch"] != info["branch"])):
            raise ValueError("T3 worktree branch changed.")
        return None
    tree = workspace.verify_tree(project, info, path, plan.get("branch"))
    if thread.get("branch") and thread["branch"] != workspace.branch(tree):
        raise ValueError("T3 worktree branch changed.")
    return tree


def verify_bound_thread(project, record, thread, *, required_project):
    if (thread.get("parentThreadId") != record["parentThreadId"]
            or thread.get("title") != record["title"]
            or thread.get("providerInstanceId") != record["provider"]
            or thread.get("model") != record["model"]):
        raise ValueError("T3 thread does not match this parent, title, provider, model or workspace.")
    thread_tree(project, record, thread, starting=True)
    try:
        rows = threads(project)
    except (ValueError, OSError, subprocess.SubprocessError):
        if required_project:
            raise ValueError("Cannot verify T3 project for rebind.")
        return
    parent_row = rows.get(record["parentThreadId"])
    if not parent_row or thread.get("projectId") != parent_row.get("projectId"):
        raise ValueError("T3 thread does not belong to this project's parent thread.")


def native_reservation(project, task, title, who):
    record = next((r for r in running(project) if r["task"] == task and r["agent"] == who), None)
    if not record or not record.get("parentThreadId") or record["title"] != title:
        raise ValueError("No matching native reservation or conflicting delegate ID.")
    return record


def bind(project, args):
    """Persist the native tool's identifiers without starting another worker."""
    d = folder(project)
    who = coordinator()
    if not args.delegate_id or not args.delegate_id.strip() or args.delegate_id != args.delegate_id.strip():
        raise ValueError("No matching native reservation or conflicting delegate ID.")
    record = native_reservation(project, args.task, args.title, who)
    old = record.get("delegateId")
    if old == args.delegate_id:
        return record
    replacing = old is not None
    if replacing:
        if record.get("threadId") or record.get("runId") or record.get("output"):
            raise ValueError("No matching native reservation or conflicting delegate ID.")
        old_state, _ = lookup_thread(project, old)
        if old_state != "missing":
            raise ValueError("No matching native reservation or conflicting delegate ID.")
        new_state, new_thread = lookup_thread(project, args.delegate_id)
        if new_state != "found":
            raise ValueError("New delegate ID thread could not be verified in T3.")
        verify_bound_thread(project, record, new_thread, required_project=True)
    else:
        new_state, new_thread = lookup_thread(project, args.delegate_id)
        if new_state == "missing":
            raise ValueError("Delegate ID thread does not exist in T3.")
        if new_state == "found":
            verify_bound_thread(project, record, new_thread, required_project=False)
    with closing(database(project, "rw")) as con, con:
        con.execute("BEGIN IMMEDIATE")
        current = native_reservation(project, args.task, args.title, who)
        if (current.get("delegateId") != old
                or (replacing and (current.get("threadId") or current.get("runId") or current.get("output")))):
            raise ValueError("No matching native reservation or conflicting delegate ID.")
        current["delegateId"] = args.delegate_id
        ledger.write_atomic(receipt(d, args.task), json.dumps(current))
    return current


def executed_model_ok(record, result):
    model = record["model"]
    if not result.get("model") and not result.get("executedModel"):
        return False
    if result.get("model", model) != model:
        return False
    executed = result.get("executedModel")
    if not executed or executed == model:
        return True
    if record.get("provider") == "antigravity":
        level = (record.get("options") or {}).get("thought_level")
        allowed = re.escape(level) if level else r"(?:low|medium|high|xhigh)"
        return bool(re.fullmatch(rf"{re.escape(model)}-(?:tiered-)?{allowed}", executed))
    return False


def terminal_run_ok(child_run, latest_run):
    if not child_run or not latest_run:
        return False
    if latest_run == child_run:
        return True
    first = re.fullmatch(r"(.+:ordinal:)(\d+)", str(child_run))
    last = re.fullmatch(r"(.+:ordinal:)(\d+)", str(latest_run))
    return bool(first and last and first.group(1) == last.group(1) and int(last.group(2)) >= int(first.group(2)))


def finish(project, task, result):
    """Match the completion delivered to the parent with the saved native assignment."""
    record = next((r for r in running(project) if r["task"] == task and r["agent"] == coordinator()), None)
    if (not record or not record.get("delegateId") or not isinstance(result, dict)
            or result.get("taskId") != record["delegateId"] or result.get("remoteChild")
            or result.get("providerInstanceId") != record["provider"]
            or not executed_model_ok(record, result)
            or result.get("workState") != "result_available" or result.get("status") != "completed"
            or result.get("hasPendingChildRuns") is not False or result.get("hasPendingQuestion")
            or result.get("pendingApproval") or result.get("pendingBackgroundTasks")
            or result.get("waitingForInput") or result.get("activeRunId") or result.get("pendingRequestCount")
            or not result.get("childThreadId") or not result.get("childRunId")
            or not terminal_run_ok(result.get("childRunId"), result.get("latestTerminalRunId"))
            or result.get("latestTerminalStatus") != "completed"
            or record.get("threadId", result["childThreadId"]) != result["childThreadId"]
            or record.get("runId", result["latestTerminalRunId"]) != result["latestTerminalRunId"]):
        raise ValueError("Pending, failed or mismatched native completion. Inspect the original task.")
    record.update(threadId=result["childThreadId"], runId=result["latestTerminalRunId"])
    return collect_one(project, record, threads(project), result.get("summary"))


def validate_handoff(project, record, data):
    if isinstance(data, str):
        # Antigravity wraps the whole reply in one Markdown code block.
        fenced = re.fullmatch(r"\s*```(?:json)?\s*\n(.*)\n\s*```\s*", data, re.S)
        data = json.loads(fenced[1] if fenced else data)
    schema = json.loads(studio.read(SCHEMA))
    if (not isinstance(data, dict) or set(data) != set(schema["required"]) or
            type(data["task"]) is not int or data["task"] != record["task"] or data["role"] != record["role"] or
            data["result"] not in schema["properties"]["result"]["enum"] or
            not all(isinstance(data[k], str) and data[k].strip() for k in ("summary", "next")) or
            not isinstance(data["evidence"], list)):
        raise ValueError("Malformed or mismatched T3 handoff.")
    if data["result"] == "ready" and not data["evidence"]:
        raise ValueError("Ready handoff has no evidence.")
    for item in data["evidence"]:
        if not isinstance(item, str) or not item.strip() or Path(item).anchor:
            raise ValueError("Expected project-relative evidence.")
        if project is None:
            continue
        path = (project / item).resolve()
        if not path.is_relative_to(project) or not path.is_file():
            raise ValueError("Missing or out-of-project evidence: " + item)
    return data


def collect_one(project, record, rows, output=None):
    """Only accept the original run's final message. Never pass a check on a worker's say-so."""
    tid = record.get("threadId")
    parent = record.get("parentThreadId")
    if parent and not tid:
        raise ValueError("Bind the native task ID and use finish with its completed task_status result.")
    if not tid:  # CLI interrupted after reservation. Recover only an unambiguous, single-run thread.
        matches = [k for k, row in rows.items() if row.get("title") == record["title"]]
        if len(matches) != 1:
            raise ValueError("Inspect the reserved launch in T3: " + record["title"])
        tid = matches[0]
    # "thread list" leaves native children out. Take the project from the parent, check the child below.
    listed = rows.get(tid) or (rows.get(parent) if parent else None)
    if not listed:
        raise ValueError("Thread missing from this project. Verify worker exit before requeue.")
    reply = t3(project, "thread", "show", tid, "--messages", "1", "--json")
    thread = reply["thread"]
    if (thread["threadId"] != tid or thread["projectId"] != listed["projectId"]
            or thread["providerInstanceId"] != record["provider"] or thread["model"] != record["model"]
            or thread.get("parentThreadId") != parent
            # A child that waited for its own background work ends in a later run. finish has matched that run.
            or not thread.get("runCount") or (thread["runCount"] != 1 and not parent)
            or thread.get("title") != record["title"] or thread.get("pendingBackgroundTasks")
            or not thread.get("latestRunId") or thread["latestRunId"] != record.get("runId", thread["latestRunId"])):
        raise ValueError("T3 thread, project, workspace, provider, model or run changed. Review manually.")
    tree = thread_tree(project, record, thread, starting=thread["status"] not in TERMINAL)
    if not record.get("threadId"):
        record.update(threadId=tid, runId=thread["latestRunId"])
        save_run(project, record)
    result = {"task": record["task"], "threadId": tid, "status": thread["status"]}
    if (thread["status"] != "completed" or thread.get("activeRunId") or thread.get("pendingRequestCount")
            or thread.get("waitingForInput") or thread.get("hasPendingChildRuns") or thread.get("pendingApproval")):
        if thread["status"] in TERMINAL:
            result["error"] = "No clean completion. Inspect worker exit and review the checkpoint."
        return result
    if output is None:
        output = record.get("output")
    if output is None:
        messages = reply["messages"]
        if (not messages or messages[-1].get("role") != "assistant"
                or messages[-1].get("runId") != record["runId"]):
            raise ValueError("No final assistant reply from this run.")
        output = messages[-1]["text"]
    result["handoff"] = validate_handoff(tree, record, output)
    workspace_result = save_run(project, record, result["handoff"])
    if workspace_result:
        result["workspace"] = workspace_result
    result["action"] = ("Worker slot released. Review the saved evidence. Credit valid results against each check. "
                        "Run only missing cases or those invalidated by a specific change. "
                        "A return or merge alone does not require a rerun. Checks and leases are unchanged.")
    if workspace_result:
        result["action"] += (" Inspect and integrate this exact commit before staging."
                             if result["handoff"]["result"] == "ready" else " Keep the checkpoint for --resume.")
    with closing(database(project)) as con:
        result.update(dispatch.after_return(con, folder(project)))
    return result


def collect(project, task):
    who = coordinator()
    records = [r for r in running(project) if r["agent"] == who and (task is None or r["task"] == task)]
    if task is not None and not records:
        raise ValueError("No matching running T3 assignment for this coordinator.")
    rows = threads(project)
    results = []
    for record in records:
        try:
            results.append(collect_one(project, record, rows))
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            results.append({"task": record["task"], "error": str(exc)})
    return {"ok": all("error" not in result for result in results), "results": results}


def refill(project, args):
    """Plan against the shared ledger without polling children or opening a T3 thread."""
    coordinator()
    with closing(database(project)) as con:
        return dispatch.refill(con, folder(project), args)


def hold(project, resume):
    d = folder(project)
    who = coordinator()
    args = [sys.executable, str(studio.ROOT / "scripts/ledger.py"), "hold", "--mine"]
    if resume:
        if (d / ledger.HOLD).exists():
            raise ValueError("Global hold in force. No holds changed.")
        if studio.inspect_leases(project, True)["review"]:
            raise ValueError("Review uncertain leases before resuming.")
        if any(r["agent"] == who for r in running(project)):
            raise ValueError("Collect and review outstanding T3 assignments before resuming.")
        args.append("--off")
    subprocess.run(args, cwd=project, check=True, capture_output=True)
    return {"coordinator": who, "on_hold": ledger.on_hold(d),
            "action": "Review checkpoints before fresh launches." if resume else
                      "Collect returns, review evidence and requeue interrupted tasks with checkpoints."}


def main(argv=None):
    parser = cli.Parser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command, help_text in (
            ("doctor", "Check T3, studio profiles, hooks, skills and shared workspace"),
            ("status", "List project threads, assignments, resource leases and holds"),
            ("refill", "Plan eligible work across native and T3 workers without starting threads"),
            ("model", "Show the model and reasoning level for a role and tier. Starts nothing"),
            ("launch", "Reserve one eligible ledger task and start a fresh T3 worker"),
            ("prepare", "Reserve one task and emit native delegate_task arguments for the director"),
            ("bind", "Record the native delegate_task ID for cancellation and recovery"),
            ("finish", "Validate a completed native task_status JSON object from standard input"),
            ("collect", "Inspect this director's running assignments without accepting work"),
            ("pause", "Hold this coordinator first, without interrupting active threads"),
            ("resume", "Inspect readiness. --clear-mine lifts only an authorised personal hold")):
        p = sub.add_parser(command, help=help_text, description=help_text)
        p.add_argument("--project", type=Path, default=Path.cwd(), help="Shared game checkout (default: cwd)")
        if command == "refill":
            dispatch.arguments(p)
        if command in ("launch", "prepare", "bind", "finish", "collect"):
            p.add_argument("--task", type=int, required=command != "collect")
        if command == "bind":
            p.add_argument("--title", required=True)
            p.add_argument("--delegate-id", required=True)
        if command in ("launch", "prepare", "model"):
            p.add_argument("--provider", choices=PROVIDERS, help="Worker runtime, overriding project role routing")
            p.add_argument("--role", choices=studio.roles(), required=True)
            p.add_argument("--capabilities", type=Path, required=command == "model",
                           help="JSON file with the orchestrator_capabilities result")
            p.add_argument("--effort", help="Reasoning level, overriding the policy")
        if command == "model":
            p.add_argument("--tier", choices=studio.MODELS, required=True)
        if command in ("launch", "prepare"):
            workspace.arguments(p)
            p.add_argument("--model", help="Exact T3 model slug. Leave out to resolve the brief's complexity")
            p.add_argument("--task-file", type=Path, required=True, help="Filled studio worker brief")
            p.add_argument("--resource", action="append", default=[], help="Required lease, repeat for each slot")
            p.add_argument("--min-free-gib", type=int, default=0)
            if command == "prepare":
                p.add_argument("--parent-thread", required=True)
                p.set_defaults(wait=False)
            else:
                p.add_argument("--wait", action="store_true", help="Wait for the structured handoff")
            p.add_argument("--previous-exited", action="store_true",
                           help="Only after verifying exit if an old requeued assignment is absent from T3")
        if command == "resume":
            p.add_argument("--clear-mine", action="store_true", help="Only after the user authorises resume")
    a = parser.parse_args(argv)
    project = a.project.resolve()
    result = {"doctor": lambda: doctor(project), "status": lambda: status(project),
              "refill": lambda: refill(project, a),
              "model": lambda: show_model(project, a), "prepare": lambda: launch(project, a), "bind": lambda: bind(project, a),
              "finish": lambda: finish(project, a.task, json.load(sys.stdin)),
              "launch": lambda: launch(project, a), "collect": lambda: collect(project, a.task),
              "pause": lambda: hold(project, False),
              "resume": lambda: hold(project, True) if a.clear_mine else status(project)}[a.command]()
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(cli.run(main))
