#!/usr/bin/env python3
"""game-studio ledger gate (PreToolUse and PostToolUse hook; hook JSON on stdin).

Blocks, in studio projects only:
- a game-studio worker launch whose brief names no open ledger task (LEDGER: ... task <id>);
- a launch of a role with the Skill tool whose brief has no SKILLS line, or names a game-studio
  skill that does not exist;
- an edit that grows a configured queue doc past 10 KB (tasks belong in the ledger);
- a shell command that edits, appends to or overwrites an existing .md doc (sed -i, >, >>, tee,
  Set-Content, open(..., 'w')): docs are edited with the Edit tool.
After an allowed launch it marks the task running. Plugin option enforce_ledger = warn turns
every block into a warning.

It also writes the dashboard's event file (ledger.emit): a worker launched, a worker stopped
(SubagentStop), a shell command that starts the engine.
"""
import json
import os
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ledger  # noqa: E402

QUEUE_LIMIT = 10240
UPKEEP = {"coordinator-helper", "knowledge-keeper", "surveyor"}  # may launch with "LEDGER: none"; no Skill tool
SEPARATORS = {";", "&&", "||", "|", "&", "\n"}
# What may stand before the program a command segment really runs.
WRAPPERS = {"timeout", "env", "nohup", "time", "start", "call", "exec", "cmd", "/c", "bash", "sh", "python",
            "python3", "py", "pwsh", "powershell", "xvfb-run", "start-process", "saps", "window_lock.sh", "run"}


def norm(p):
    return str(p).replace("\\", "/").lower()


def say(event, msg, block):
    out = {"hookEventName": event}
    if block and os.environ.get("CLAUDE_PLUGIN_OPTION_ENFORCE_LEDGER", "block").lower() != "warn":
        out.update(permissionDecision="deny", permissionDecisionReason=msg)
    else:
        out["additionalContext"] = msg
    print(json.dumps({"hookSpecificOutput": out}))
    sys.exit(0)


def open_ledger(root):
    if (root / ".git").is_file():
        return None
    d = root / ".claude" / "game-studio"
    if not (d / "ledger.db").exists() and not (d / "ledger.sql").exists():
        return None
    con = ledger.connect(d)
    return con if con.execute("SELECT count(*) FROM rows").fetchone()[0] else None


def bundled_skills():
    plugin = Path(__file__).resolve().parent.parent
    extra = json.loads((plugin / ".claude-plugin/plugin.json").read_text(encoding="utf-8")).get("skills", [])
    return {f.parent.name for base in ["skills"] + extra for f in (plugin / base).glob("*/SKILL.md")}


def skills_line(event, role, prompt):
    """A worker loads only the skills its brief names, so a brief without the line loads none."""
    catalogue = str(Path(__file__).resolve().parent.parent / "skills/game-studio/references/skill-catalogue.md")
    line = re.search(r"^\s*SKILLS:[ \t]*(\S.*)$", prompt, re.M)
    if not line:
        say(event, f"game-studio: launch refused. The brief for {role} has no SKILLS line. Add SKILLS: with the "
            "one or two domain skills that match this chunk, by exact name (game-studio:<name>), picked from "
            f"{catalogue}; or SKILLS: none (reason) when local guidance suffices.", True)
    head = [text for text in prompt.splitlines() if text.strip()][:8]
    if not any(re.match(r"\s*SKILLS:", text) for text in head):
        say(event, f"game-studio: launch refused. Move the SKILLS line of the brief for {role} into its first "
            "lines, above the goal: workers skip it lower down. It is the worker's first action.", True)
    unknown = sorted(set(re.findall(r"game-studio:([A-Za-z0-9_-]+)", line.group(1))) - bundled_skills())
    if unknown:
        say(event, "game-studio: launch refused. The SKILLS line names no such skill: "
            + ", ".join("game-studio:" + name for name in unknown) + f". Take exact names from {catalogue}.", True)


def brief_line(prompt, label):
    m = re.search(rf"^\s*{label}:?[ \t]*(\S.*)$", prompt, re.M)
    return m.group(1).strip()[:300] if m else ""


def worker_started(data, role, prompt, root):
    """The launch as the dashboard shows it. A background launch returns here at once; a foreground one
    returns when the worker has finished, so it is logged as started and stopped together."""
    tool_input, resp = data.get("tool_input") or {}, data.get("tool_response")
    resp = resp if isinstance(resp, dict) else {}
    agent = str(resp.get("agentId") or resp.get("agent_id") or "")
    goal = re.search(r"^\s*GOAL\s*\n\s*(\S.*)$", prompt, re.M)
    task = re.search(r"task\s+#?(\d+)", brief_line(prompt, "LEDGER"))
    budget = re.search(r"\d+", brief_line(prompt, "BUDGET"))
    session = str(data.get("transcript_path") or "")
    ev = re.search(r"Evidence folder:\s*(\S+)", prompt)
    d = root / ".claude" / "game-studio"
    import estimate  # here, not at the top: most hook calls never launch a worker
    model = str(resp.get("resolvedModel") or tool_input.get("model") or "")
    estimate.head_start(d, session)
    mode = "studio" if str(tool_input.get("subagent_type", "")).startswith("game-studio:") else "hybrid"
    tid = int(task.group(1)) if task else estimate.brief_features(prompt)["task"]
    trial = {}
    if tid and role in ("prep", "integration"):
        arm = ledger.mechanical_arm(tid)
        if brief_line(prompt, "TRIAL") == f"mechanical-v1 {role} {arm}":
            trial = {"trial": "mechanical-v1", "assigned": arm}
    ledger.emit(
        d, "worker_start", agent=agent, est=estimate.at_launch(d, role, model, prompt, mode), session=str(data.get("session_id") or ""), role=role,
        model=model, task=tid, **trial,
        goal=(goal.group(1).strip() if goal else str(tool_input.get("description", "")))[:300],
        skills=brief_line(prompt, "SKILLS"), budget=int(budget.group(0)) if budget else None,
        evidence=ev.group(1) if ev else "", reason=brief_line(prompt, "CHUNK MODEL"),
        long_runs=brief_line(prompt, "LONG RUNS").split("<-")[0].strip(),
        transcript=str(Path(session).with_suffix("") / "subagents" / f"agent-{agent}.jsonl") if session and agent else "")
    if resp.get("status") == "completed":
        ledger.emit(d, "worker_stop", agent=agent, role=role, waiting=False, ms=resp.get("totalDurationMs"))
        worker_finished(d, agent, role)
    import overnight
    overnight.request(d)


def own_run_open(transcript):
    """Whether the worker started a background run that has not exited and that it has not handed back past."""
    open_jobs = set()
    try:
        with Path(transcript).open("rb") as stream:
            for line in stream:
                if b'"SubagentHandback"' in line:
                    open_jobs.clear()
                if b"running in background with ID:" in line:
                    open_jobs.update(re.findall(rb"running in background with ID: (\w+)", line))
                if open_jobs and b"<task-id>" in line:
                    open_jobs.difference_update(re.findall(rb"<task-id>(\w+)</task-id>", line))
    except OSError:
        return True  # no transcript to read: the session's list is all there is
    return bool(open_jobs)


T3_PROVIDERS = {"codex": "codex", "claude": "claudeAgent", "antigravity": "antigravity"}


def _t3_start_event(d, agent):
    """A finished, bound native T3 child receipt matching agent (its delegateId)."""
    matches = []
    try:
        paths = sorted(d.glob("ledger.db.t3-*.json"))
    except OSError:
        return {}
    for path in paths:
        m = re.fullmatch(r"ledger\.db\.t3-(\d+)\.json", path.name)
        if not m:
            continue
        try:
            raw = path.read_bytes()
            if b'"delegateId"' not in raw:
                continue
            record = json.loads(raw)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        tid = int(m.group(1))
        out = record.get("output")
        if (type(record.get("task")) is not int or record["task"] != tid
                or record.get("delegateId") != agent
                or not all(isinstance(record.get(k), str) and record[k]
                           for k in ("title", "agent", "role", "provider", "model",
                                     "parentThreadId", "delegateId", "threadId", "runId"))
                or record["agent"] not in T3_PROVIDERS
                or T3_PROVIDERS.get(record.get("worker", record["agent"])) != record["provider"]
                or not isinstance(out, dict)
                or type(out.get("task")) is not int or out["task"] != tid
                or out.get("role") != record["role"]
                or out.get("result") not in ("ready", "partial", "blocked")):
            continue
        matches.append({"kind": "worker_start", "agent": agent, "role": record["role"],
                        "task": tid, "model": record["model"]})
    return matches[0] if len(matches) == 1 else {}


def start_event(d, agent):
    """The worker_start event of this agent (or finished, bound T3 child receipt), {} when not logged."""
    if not isinstance(agent, str) or not agent:
        return {}
    start = {}
    try:
        key = agent.encode("utf-8")
        with open(d / ledger.EVENTS, "rb") as f:
            for line in f:
                if b'"worker_start"' in line and key in line:
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(event, dict) and event.get("kind") == "worker_start" and event.get("agent") == agent:
                        start = event
    except OSError:
        pass
    return start or _t3_start_event(d, agent)


def worker_finished(d, agent, role, transcript="", start=None):
    """The run's real outcome goes beside the estimate made at its launch: that pair is what the studio learns from."""
    import estimate
    start = start or start_event(d, agent)
    estimate.at_stop(d, agent, role, start.get("model", ""), transcript or start.get("transcript", ""), start.get("est"))


def worker_stopped(data, root, role, start=None):
    """A worker that stops with a background run of its own still going is idle, not finished: it wakes on
    the exit. The list holds the whole session's background work, the other workers' runs included, so
    it only says that something runs; whether a run is this worker's own is read from its transcript."""
    d, agent, transcript = root / ".claude" / "game-studio", str(data.get("agent_id") or ""), str(data.get("agent_transcript_path") or "")
    tasks = data.get("background_tasks")
    waiting = any(isinstance(t, dict) and t.get("type") != "subagent" for t in (tasks if isinstance(tasks, list) else []))
    waiting = waiting and own_run_open(transcript)
    ledger.emit(d, "worker_stop", agent=agent, role=role, waiting=waiting, transcript=transcript)
    if not waiting and agent:
        worker_finished(d, agent, role, transcript, start)
        import overnight
        overnight.request(d)


def engine_started(data, root, command):
    ledger.emit(root / ".claude" / "game-studio", "engine_start", agent=str(data.get("agent_id") or ""),
                role=str(data.get("agent_type") or "coordinator").split(":")[-1].removeprefix("game-studio-"),
                use=str(data.get("tool_use_id") or ""), command=command[:300],
                background=bool((data.get("tool_input") or {}).get("run_in_background")))


def free_slots(data, root):
    """Stop, main session: refuse to end the turn while worker slots are free and ledger tasks can launch.
    Refuses once per stop (stop_hook_active) and stays silent whenever it cannot tell."""
    d = root / ".claude" / "game-studio"
    if (data.get("stop_hook_active") or ledger.on_hold(d)
            or os.environ.get("CLAUDE_PLUGIN_OPTION_ENFORCE_LEDGER", "block").lower() == "warn"):
        return
    import codex_adapter
    try:
        limits = codex_adapter.caps(root)
    except OSError:
        return
    cap = limits["max_workers"]
    if not cap:
        return
    session = str(data.get("session_id") or "")
    try:  # shortcut: only a session that has launched a worker is checked, so a restarted coordinator
        # that goes quiet before its first launch is not; upgrade if Stop input proves to name the agent.
        mine = session and f'"session": "{session}"' in (d / ledger.EVENTS).read_text(encoding="utf-8")
    except OSError:
        return
    con = open_ledger(root) if mine else None
    if not con:
        return
    # Running tasks stand for running workers: a stale one only makes the check quieter.
    free = codex_adapter.worker_slots(limits, ledger.running_count(con, "claude"), ledger.running_count(con, ""))
    if free <= 0:
        return
    rows = ledger.launchable(con, free)  # real work sorts first, and a nice-to-have launch is refused beside it
    ids = [str(r[0]) for r in [r for r in rows if "nice-to-have" not in r[3]] or rows]
    head = f"game-studio: {free} of {cap} worker slots are free (within Claude and studio limits)"
    if ids:
        print(json.dumps({"decision": "block", "reason":
              f"{head} and {len(ids)} task(s) can launch now: {', '.join(ids)} (next {free}). Launch them in this "
              "turn, after the load and disk check. Only a task that edits a file a running worker is editing, or "
              "needs that worker's result, waits: dep ID --after <running task> --why \"<the file or the result>\". "
              "Nice-to-have work opens once these are launched or ordered. If none can start right now (engine "
              "cap, machine load), say which limit holds each and stop. Running workers are no reason to wait "
              "with slots free. hold is for a pause or the user's word only."}))
        return
    # Queued behind a running task with no reason on record: the cheap way to empty next.
    loose = con.execute(
        "SELECT d.needs, group_concat(t.id, ' ') FROM deps d JOIN tasks t ON t.id=d.task JOIN tasks n ON n.id=d.needs"
        " WHERE t.status='queued' AND n.status='running' AND instr(t.note, 'waits on ' || d.needs || ':')=0"
        " GROUP BY d.needs").fetchall()
    if loose:
        print(json.dumps({"decision": "block", "reason":
              f"{head} and nothing can launch, because tasks were made to wait for running ones with no reason "
              "on record: " + "; ".join(f"behind {n}: {ids}" for n, ids in loose) + ". For each, either it edits "
              "a file that worker is editing or needs its result (dep ID --after N --why \"<the file or the "
              "result>\"), or it can run now: dep ID --drop N and launch it in this turn."}))


def question_dialog(event, root):
    """The question dialog holds the session until the user answers: no worker return is handled and
    nothing launches meanwhile. Refused while the ledger has work running or ready to launch."""
    con = open_ledger(root)
    if not con:
        return
    running = con.execute("SELECT count(*) FROM tasks WHERE status='running' AND agent IN ('', ?)",
                          (ledger.me(),)).fetchone()[0]  # another coordinator's workers are not this one's to wait for
    if running or ledger.launchable(con, 1):
        say(event, "game-studio: question dialog refused. It freezes the studio until the user answers "
            f"({running} task(s) running, more can launch), and the user may be away for hours. Never stop work "
            "for a question: write it as the last lines of your reply (NEEDS YOU: the question, the options, "
            "your recommendation) and keep working. Until the answer comes, act on your recommendation when it "
            "can be undone, or leave that one task: block ID --for licence|reserved|access --note when only the "
            "user can give it, a designer ruling for anything else. Launch everything that does not hang on the "
            "answer.", True)


def engine_run(command):
    """True when a segment of the command runs the engine or one of the project's launcher scripts
    (the same two options engine-cap.sh reads). `git add godot/` names the engine but does not run it."""
    name = os.environ.get("CLAUDE_PLUGIN_OPTION_ENGINE_PROCESS", "godot")
    pats = [x for x in (name, os.environ.get("CLAUDE_PLUGIN_OPTION_ENGINE_LAUNCHERS", "")) if x]
    if not pats:
        return False
    first = True
    for tok in tokens(command.replace("\\", "/")):  # PowerShell paths: the shell lexer would eat the backslashes
        if tok in SEPARATORS:
            first = True
        elif first:
            low = tok.lower()
            base = re.split(r"[\\/]", low)[-1]
            if low in WRAPPERS or base.removesuffix(".exe") in WRAPPERS or re.fullmatch(r"\d+[smh]?|\w+=.*", low) \
                    or (low.startswith("-") and low not in ("-c", "-command")):
                continue
            first = False
            try:
                if re.search("|".join(pats), base, re.I):
                    return True
            except re.error:
                return False
    return False


def many_runs(event, d, agent):
    """Every 10th engine run of a worker whose brief names no long runs: a reminder that checks are short."""
    try:
        mine = [json.loads(l) for l in open(d / ledger.EVENTS, encoding="utf-8") if f'"agent": "{agent}"' in l]
    except (OSError, ValueError):
        return
    runs = sum(e["kind"] == "engine_start" for e in mine)
    if runs and runs % 10 == 0 and all(str(e.get("long_runs") or "none").lower().startswith("none") for e in mine):
        say(event, f"game-studio: {runs} engine runs on this task. Use the project verification checkpoint and the smallest required "
                   "test or capture. If the last runs repeated an unchanged check, stop "
                   "repeating and find the root cause. If they were a suite, a walk or a corpus, stop them: long runs "
                   "belong to the final check of the build. Runs that are the task's product (captures, a batch) go on.", False)


def launch(event, data, root):
    tool_input = data.get("tool_input") or {}
    role = str(tool_input.get("subagent_type", ""))
    if not role.startswith("game-studio:") or role == "game-studio:coordinator":
        return
    role = role.split(":", 1)[1]
    prompt = str(tool_input.get("prompt", ""))
    if event == "PostToolUse":
        worker_started(data, role, prompt, root)
    if event == "PreToolUse" and role not in UPKEEP:  # the upkeep roles have no Skill tool
        import codex_adapter
        warning = codex_adapter.capture_warning(prompt)
        if warning:
            say(event, warning, True)
        skills_line(event, role, prompt)
    line = re.search(r"^\s*LEDGER:.*$", prompt, re.M)
    line = line.group(0) if line else ""
    con = open_ledger(root)
    if con is None:
        if event == "PreToolUse":
            say(event, "game-studio: the ledger is empty. Only the worker that fills it should launch now "
                "(studio-resume, step 2); every later launch needs a ledger task.", False)
        return
    task = re.search(r"task\s+#?(\d+)", line)
    if not task:
        if role in UPKEEP and re.search(r"LEDGER:\s*none", line):
            return
        if event == "PreToolUse":
            extra = " Studio upkeep by this role may say LEDGER: none (reason)." if role in UPKEEP else ""
            say(event, f"game-studio: launch refused. The brief for {role} has no line LEDGER: <command>; your "
                "task <id> on scope row <key>. Add the work to the ledger first (add --row, or finding --row) "
                "and put its task ID in the brief." + extra, True)
        return
    tid = int(task.group(1))
    row = con.execute(f"SELECT status, {ledger.WAITS} FROM tasks t WHERE id=?", (tid,)).fetchone()
    if event == "PostToolUse":
        if row and row[0] == "queued":
            ev = re.search(r"Evidence folder:\s*(\S+)", prompt)
            ledger.set_status(con, tid, "running", owner=role, evidence=ev.group(1) if ev else None,
                              execution="delegated")
        return
    if not row:
        say(event, f"game-studio: launch refused. Ledger task {tid} does not exist.", True)
    import codex_adapter
    import workspace
    warning = codex_adapter.claude_warning(root, con, tid, role, tool_input.get("model"), prompt)
    if not warning:
        warning = workspace.native_warning(con, root, tid, prompt) or codex_adapter.batch_warning(
            root, con, tid, prompt, reserved=workspace.enabled(root))
    if warning:
        say(event, "game-studio: launch refused. " + warning, True)
    if ledger.foreign(con, tid):
        say(event, f"game-studio: launch refused. Ledger task {tid} belongs to agent {ledger.foreign(con, tid)}, and "
            f"you are {ledger.me() or 'no agent'}. Take a task from next.", True)
    if row[0] in ("done", "deferred", "blocked"):
        say(event, f"game-studio: launch refused. Ledger task {tid} is {row[0]}. New work on it is a new "
            "finding on its scope row; a blocked task is requeued first.", True)
    if row[0] == "queued":
        warning = codex_adapter.launch_capacity_warning(root, con, "claude")
        if warning:
            say(event, "game-studio: launch refused. " + warning, True)
    if not ledger.checks_left(con, tid)[0]:
        say(event, f"game-studio: launch refused. Ledger task {tid} has no acceptance check. Write what must be shown "
            f"for it to be done before work starts (check add {tid} \"<command to run or result to see>\"), and paste "
            f"check list {tid} into the brief.", True)
    kind, parent, nice, shaped = con.execute(
        "SELECT kind, parent, nice, EXISTS(SELECT 1 FROM deps d WHERE d.task=t.id AND d.needs=t.parent)"
        " FROM tasks t WHERE id=?", (tid,)).fetchone()
    if role.split(":")[-1] in ledger.REVIEWERS and (kind != "task" or not shaped):
        say(event, f"game-studio: launch refused. A review is its own task, made to wait for the task it reviews: add "
            f"\"review of <X>\" --row <key> --from <X> --after <X>, with the checks of X in the brief. Task {tid} is "
            + ("a finding: its fix is reviewed, not the finding." if kind != "task" else "not tied to a built task that "
               "way, so everything the review reported would hold the row open.")
            + " The verdict is check pass / check fail on X; what lies outside those checks is nice to have.", True)
    free = con.execute(f"SELECT count(*) FROM tasks t WHERE status='queued' AND nice=0 AND {ledger.WAITS} IS NULL"
                       f" AND NOT {ledger.REVIEW_ONLY}").fetchone()[0]
    if nice and free and not con.execute(  # a nice-to-have task that others wait for is a blocker: it runs
            f"SELECT 1 FROM deps d JOIN tasks o ON o.id=d.task WHERE d.needs=? AND o.status NOT IN {ledger.CLOSED}", (tid,)).fetchone():
        say(event, f"game-studio: launch refused. Task {tid} is nice to have and {free} task(s) that hold a scope row "
            "open can launch now (next). Nice-to-have work waits until none is left.", True)
    warning = ledger.review_warning(con, tid, prompt, role.split(":")[-1])
    if warning:
        say(event, "game-studio: launch refused. " + warning, True)
    hit = ledger.stuck(con, tid)
    if hit and not re.search(r"^\s*ROOT CAUSE:\s*\S", prompt, re.M):
        first, total, open_ = hit[0]
        say(event, f"game-studio: launch refused. Task {first} has {total} follow-ups and {open_} are still open: more "
            f"fixes are not closing it. The next brief on task {tid} is a root-cause diagnosis of the whole pile (line "
            "ROOT CAUSE: to be found by this worker), and every later brief carries what it found (ROOT CAUSE: <the "
            "cause>, <the diagnosis handoff>).", True)
    moved = ledger.rewritten(con, tid)
    if moved and not re.search(r"^\s*ROOT CAUSE:\s*\S", prompt, re.M):
        say(event, f"game-studio: launch refused. Task {moved[0][0]} is open and its checks were replaced {moved[0][1]} "
            "times: the bar keeps moving. The next brief on it is a top-tier designer's final ruling that settles its "
            "checks and keeps unmet requirements open (line ROOT CAUSE: to be ruled by this worker), and "
            "every later brief carries it (ROOT CAUSE: <the ruling>, <its handoff>).", True)
    if row[0] == "queued" and row[1]:
        say(event, f"game-studio: launch refused. Ledger task {tid} waits for task(s) {row[1]}. Launch those "
            "first, or remove the dependency (dep --drop) if it is wrong.", True)


def queue_doc_growth(event, tool, tool_input, root):
    queue = norm(os.environ.get("CLAUDE_PLUGIN_OPTION_QUEUE_DOC") or "").lstrip("./")
    path = norm(tool_input.get("file_path", ""))
    if not queue or not (path == queue or path.endswith("/" + queue)):
        return
    try:
        size = os.path.getsize(tool_input["file_path"])
    except OSError:
        size = 0
    if tool == "Write":
        new = len(str(tool_input.get("content", "")).encode("utf-8"))
    else:
        edits = tool_input.get("edits") or [tool_input]
        new = size + sum(len(str(e.get("new_string", "")).encode("utf-8"))
                         - len(str(e.get("old_string", "")).encode("utf-8")) for e in edits)
    if new > size and new > QUEUE_LIMIT:
        say(event, f"game-studio: edit refused. The queue doc would grow to {new // 1024} KB (limit 10 KB). It "
            "holds dated user directions only: tasks, checkpoints, status and findings "
            "go in the ledger. An edit that shrinks it is allowed.", True)


def tokens(command):
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars=True)
        lex.whitespace = " \t\r"
        lex.whitespace_split = True
        return list(lex)
    except ValueError:
        return []


def md_targets(command):
    """Existing-doc write targets named by a shell command: (path, how)."""
    found = []
    toks = tokens(command)
    cmd = []
    for i, tok in enumerate(toks + [";"]):
        if tok in SEPARATORS:
            name = os.path.basename(cmd[0]).lower() if cmd else ""
            inplace = name in ("sed", "perl") and any(re.fullmatch(r"-[a-zA-Z]*i[a-zA-Z.]*|--in-place.*", a) for a in cmd[1:])
            if inplace or name == "tee":
                found += [(a, name) for a in cmd[1:] if a.lower().endswith(".md")]
            cmd = []
        elif tok in (">", ">>"):
            if i + 1 < len(toks) and toks[i + 1].lower().endswith(".md"):
                found.append((toks[i + 1], tok))
        else:
            cmd.append(tok)
    for pat, how in ((r"\b(?:Set-Content|Add-Content|Out-File)\b[^|;\n]*?[\s\"']([^\s\"'|;]+\.md)\b", "PowerShell write"),
                     (r"open\(\s*[rRfF]?[\"']([^\"']+\.md)[\"']\s*,\s*[\"'][wa]", "open() for writing"),
                     (r">>?\s*[\"']?([^\s\"'|;&<>]+\.md)\b", "redirect")):
        found += [(m, how) for m in re.findall(pat, command, re.I)]
    return found


def shell_doc_write(event, tool_input, root, cwd):
    command = str(tool_input.get("command", ""))
    if ".md" not in command.lower():
        return
    evidence = norm(os.environ.get("CLAUDE_PLUGIN_OPTION_EVIDENCE_DIR") or "evidence").strip("./")
    bases = [Path(cwd), Path(root)]  # plus every folder the command changes into
    for d in re.findall(r"\bcd\s+[\"']?([^\s\"';&|]+)", command):
        bases += [Path(d)] if os.path.isabs(d) else [Path(cwd) / d, Path(root) / d]
    for target, how in md_targets(command):
        t = norm(target)
        if (evidence and f"{evidence}/" in t) or "/tmp/" in t or "/temp/" in t or "scratch" in t:
            continue
        for base in bases:
            p = Path(target) if os.path.isabs(target) else Path(base) / target
            if p.is_file() and p.stat().st_size > 0:
                say(event, f"game-studio: command refused. It would change the existing doc {t} from the shell "
                    f"({how}). Docs, plans and logs are edited with the Edit tool only, so a failed write never "
                    "empties one and every change is a visible diff. Status and tasks go in the ledger.", True)


def picture_size(event, tool_input, base):
    """Refuse to open a picture so large that the reader is shown a shrunk copy: a judgement of it is a judgement of blur."""
    p = Path(str(tool_input.get("file_path", "")))
    p = p if p.is_absolute() else Path(base) / p
    try:
        with open(p, "rb") as f:
            head = f.read(1 << 18)  # a JPEG's size follows its metadata, which can run to tens of kilobytes
    except OSError:
        return
    w = h = 0
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
    elif head[:2] == b"\xff\xd8":
        i = 2
        while i + 9 <= len(head) and head[i] == 0xFF:  # walk the segments to the frame header, which holds the size
            if 0xC0 <= head[i + 1] <= 0xCF and head[i + 1] not in (0xC4, 0xC8, 0xCC):
                h, w = int.from_bytes(head[i + 5:i + 7], "big"), int.from_bytes(head[i + 7:i + 9], "big")
                break
            i += 2 + int.from_bytes(head[i + 2:i + 4], "big")
    elif head[:6] in (b"GIF87a", b"GIF89a"):
        w, h = int.from_bytes(head[6:8], "little"), int.from_bytes(head[8:10], "little")
    elif head[:4] == b"RIFF" and head[8:12] == b"WEBP" and len(head) >= 30:  # its three encodings each store the size their own way
        kind, bits = head[12:16], int.from_bytes(head[21:25], "little")
        if kind == b"VP8X":
            w, h = int.from_bytes(head[24:27], "little") + 1, int.from_bytes(head[27:30], "little") + 1
        elif kind == b"VP8L":
            w, h = (bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1
        elif kind == b"VP8 ":
            w, h = int.from_bytes(head[26:28], "little") & 0x3FFF, int.from_bytes(head[28:30], "little") & 0x3FFF
    how = "Crop the part you are judging at 1:1 (scripts/board.py --box) and open that."
    if max(w, h) > 2576:
        say(event, f"game-studio: {p.name} is {w}x{h}. A picture over 2576 px on a side is shrunk before you see it, "
            f"so fine detail is lost. {how}", True)
    if max(w, h) > 1568:
        say(event, f"game-studio: {p.name} is {w}x{h}. Some models are shown a picture over 1568 px shrunk: use it for "
            f"the overall read only. {how}", False)


def main():
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd())
    if not (root / ".claude" / "game-studio").is_dir():
        return
    event = data.get("hook_event_name") or "PreToolUse"
    tool, tool_input = data.get("tool_name", ""), data.get("tool_input") or {}
    if event == "Stop":
        free_slots(data, root)
        return
    if event == "SubagentStop":
        if str(data.get("agent_type", "")).startswith("game-studio:"):
            worker_stopped(data, root, str(data["agent_type"]).split(":", 1)[1])
    elif tool in ("Agent", "Task"):
        if not data.get("agent_id"):
            launch(event, data, root)
    elif event == "PreToolUse" and tool in ("Write", "Edit", "MultiEdit"):
        queue_doc_growth(event, tool, tool_input, root)
    elif event == "PreToolUse" and tool == "AskUserQuestion":
        question_dialog(event, root)
    elif event == "PreToolUse" and tool == "Read":
        picture_size(event, tool_input, data.get("cwd") or root)
    elif event == "PreToolUse" and tool in ("Bash", "PowerShell"):
        import run_guard
        if reason := run_guard.from_hook(data, root):
            say(event, reason, True)
        shell_doc_write(event, tool_input, root, data.get("cwd") or root)  # exits when it refuses or warns
        command = str(tool_input.get("command", ""))
        if engine_run(command):
            engine_started(data, root, command)
            if data.get("agent_id"):
                many_runs(event, root / ".claude" / "game-studio", str(data["agent_id"]))


if __name__ == "__main__":
    if sys.argv[1:] in (["--help"], ["-h"]):
        print(__doc__)
        sys.exit(0)
    try:
        main()
    except SystemExit:
        raise
    except Exception:  # a broken gate must never stop the studio
        sys.exit(0)
