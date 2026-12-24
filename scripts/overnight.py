#!/usr/bin/env python3
"""Claude overnight delivery and usage from midnight to 08:00 local time. No prompt text leaves the reader."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import re
import statistics
import sys
import time

import estimate
import ledger
import weekly

CACHE = "ledger.db.overnight"
PENDING = CACHE + ".pending"
FORMAT = 2
NUMBERS = ("input", "created", "cached", "output")
FAILURES = {
    "existing_output": r"(?:comparison )?output (?:directory |folder )?already exists|refus(?:e|ing) to overwrite",
    "unknown_test": r"unknown test\b|no tests? matched",
    "missing_path": r"file does not exist|no such file or directory|cannot find (?:the )?path",
    "missing_reason": r"mm: (?:use mm --reason|.*requires? --reason)",
}


def window(day=None, now=None):
    now = datetime.fromtimestamp(time.time() if now is None else now)
    if not day:
        day = now.date() - timedelta(days=int(now.hour < 8))
    if isinstance(day, str):
        day = date.fromisoformat(day)
    start = datetime.combine(day, datetime.min.time())
    return day.isoformat(), start.timestamp(), (start + timedelta(hours=8)).timestamp()


def project_sessions(d):
    root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    return root / "projects" / re.sub("[^a-zA-Z0-9]", "-", str(d.resolve().parents[1]))


def transcripts(base, begin, end):
    """Discover the project's files locally. Never open paths supplied by a ledger event."""
    base = base.resolve()
    for path in (*base.glob("*.jsonl"), *base.glob("*/subagents/agent-*.jsonl")):
        try:
            if not path.resolve().is_relative_to(base) or path.stat().st_mtime < begin:
                continue
            # Filter out sessions that only began after the requested window.
            with path.open("rb") as stream:
                for line in stream:
                    if b'"timestamp"' not in line:
                        continue
                    try:
                        first = estimate._ts(json.loads(line).get("timestamp"))
                    except (ValueError, AttributeError):
                        continue
                    if first:
                        if first < end:
                            yield path
                        break
        except OSError:
            continue


def transcript_usage(base, launches, begin, end):
    """A message may span many JSONL records. Count its final usage once and tools by tool ID."""
    messages, tools, errors, boundaries, images, verifications = {}, set(), set(), set(), set(), set()
    agents, models, issues = defaultdict(Counter), Counter(), Counter()
    files = skipped = 0
    for path in transcripts(base, begin, end):
        files += 1
        worker = path.parent.name == "subagents"
        agent = path.stem.removeprefix("agent-") if worker else "director/" + path.stem
        try:
            with path.open("rb") as stream:
                for line in stream:
                    if b'"usage"' not in line and b'"is_error"' not in line and b'compact_boundary' not in line:
                        continue
                    try:
                        e = json.loads(line)
                    except ValueError:
                        skipped += 1
                        continue
                    if not isinstance(e, dict):
                        continue
                    stamp = estimate._ts(e.get("timestamp"))
                    if stamp is None or not begin <= stamp < end:
                        continue
                    if e.get("type") == "system" and e.get("subtype") == "compact_boundary":
                        key = e.get("uuid") or (agent, stamp)
                        if key not in boundaries:
                            boundaries.add(key)
                            agents[agent]["compactions"] += 1
                    msg = e.get("message") or {}
                    if not isinstance(msg, dict):
                        continue
                    mid, model, usage = msg.get("id"), msg.get("model"), msg.get("usage")
                    if mid and model and model != "<synthetic>" and isinstance(usage, dict) and usage:
                        values = tuple(usage.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens",
                                                                   "cache_read_input_tokens", "output_tokens"))
                        if all(isinstance(x, int) and x >= 0 for x in values):
                            messages[mid] = (agent, model, values)
                    content = msg.get("content")
                    if not isinstance(content, list):
                        continue
                    for b in content:
                        if not isinstance(b, dict):
                            continue
                        if b.get("type") == "tool_result" and b.get("is_error"):
                            key = b.get("tool_use_id") or (agent, stamp)
                            if key not in errors:
                                errors.add(key)
                                agents[agent]["errors"] += 1
                                text = str(b.get("content", ""))[:1500]
                                for name, pattern in FAILURES.items():
                                    if re.search(pattern, text, re.I):
                                        issues[name] += 1
                                        break
                        if b.get("type") != "tool_use" or not b.get("id") or b["id"] in tools:
                            continue
                        tools.add(b["id"])
                        agents[agent]["tools"] += 1
                        inp = b.get("input") or {}
                        if not isinstance(inp, dict):
                            continue
                        name = b.get("name")
                        if name == "Poll":
                            agents[agent]["poll_calls"] += 1
                        if name in ("Bash", "PowerShell"):
                            command = str(inp.get("command", ""))
                            if re.search(r"(?i)(?:^|[;&]\s*)\s*(?:sleep|Start-Sleep)\s+\d+", command):
                                agents[agent]["sleep_calls"] += 1
                            # Compare test arguments for the same worker, ignoring reason and output redirection.
                            # A rerun after a fix is legitimate. Never label the match as wasted work.
                            for match in re.finditer(r'''(?:^|[\s;&])(?:mm\s+(?:--reason\s+(?:"[^"]*"|'[^']*')\s+)?test|'''
                                                     r'''(?:\./)?tools/run_tests\.sh)\s+([^;|&>\n]+)''', command):
                                key = (agent, match[1].strip())
                                if key in verifications:
                                    agents[agent]["repeat_tests"] += 1
                                verifications.add(key)
                        if name == "Read" and str(inp.get("file_path", "")).lower().endswith((".png", ".webp", ".jpg", ".jpeg")):
                            key = (agent, inp["file_path"])
                            agents[agent]["image_reads"] += 1
                            if key in images:
                                agents[agent]["repeat_image_reads"] += 1
                            images.add(key)
        except OSError:
            skipped += 1
    by_role, total, workers = defaultdict(Counter), Counter(), []
    for agent, model, values in messages.values():
        models[model] += 1
        agents[agent].update(dict(zip(NUMBERS, values)))
        agents[agent]["messages"] += 1
    for agent, counts in agents.items():
        role = "director" if agent.startswith("director/") else launches.get(agent, {}).get("role") or "unlinked"
        counts["tokens"] = counts["input"] + counts["created"] + counts["output"]
        counts["sessions"] = 1
        by_role[role].update(counts)
        total.update(counts)
        if role != "director":
            workers.append(dict(agent=agent, role=role, task=launches.get(agent, {}).get("task"),
                                compactions=counts["compactions"], tokens=counts["tokens"]))
    workers.sort(key=lambda w: (-w["compactions"], -w["tokens"], w["agent"]))
    missing = sum(agent not in agents or not agents[agent]["messages"] for agent, e in launches.items()
                  if begin <= e["ts"] < end)
    return dict(files=files, skipped=skipped, missing_workers=missing, models=models, workers=workers,
                compactions_per_worker=round(statistics.mean(w["compactions"] for w in workers), 2) if workers else None,
                by_role=by_role, total=total, error_signatures=issues), agents


def delivery(events, tasks, begin, end):
    starts, accepted, replacements, previous, reopened = {}, {}, set(), set(), set()
    counts = Counter()
    waits, outcomes, commands = Counter(), Counter(), Counter()
    reviews = defaultdict(dict)
    for e in events:
        kind, t, i = e["kind"], e["ts"], e.get("id")
        if t >= end:
            continue
        if kind == "accepted":
            previous.add(i)
        if t < begin or e.get("by") not in ("claude", None):
            continue
        if kind == "status" and e.get("to") == "running":
            starts.setdefault(i, t)
        if kind == "accepted":
            accepted.setdefault(i, t)
        if kind == "opened" and e.get("item") == "finding":
            counts["opened_findings"] += 1
            if e.get("parent") in previous and e.get("sev") in ("S0", "S1"):
                counts["major_after_acceptance"] += 1
        if kind == "check":
            action = e.get("action")
            if action == "replace":
                replacements.add(i)
            if action == "fail":
                counts["failed_checks"] += 1
                if i in previous:
                    reopened.add(i)
            if e.get("reviewer") and action in ("pass", "fail"):
                attempts = reviews[i]
                attempts[e["reviewer"]] = attempts.get(e["reviewer"], True) and action == "pass"
        if kind == "acceptance_refused":
            counts["refused"] += 1
        if kind == "resource_wait":
            waits[e.get("resource", "?")] += e.get("seconds", 0)
            outcomes[e.get("outcome", "?")] += 1
        if kind == "engine_start":
            command = e.get("command") or ""
            if 0 < len(command) < 300:
                commands[e.get("agent"), command] += 1
    finished = {i for i, t in starts.items() if accepted.get(i, -1) >= t}
    cohort = {i for i, t in starts.items() if t + 14400 <= end}
    within = sum(i in finished and accepted[i] - starts[i] <= 14400 for i in cohort)
    primary = {i for i in accepted if tasks.get(i, (None, None))[1] == "task"}
    findings = {i for i in accepted if tasks.get(i, (None, None))[1] == "finding"}
    passed = sum(next(iter(attempts.values())) for attempts in reviews.values())
    return dict(accepted=len(accepted), primary=len(primary), findings=len(findings),
                unclassified=len(accepted)-len(primary)-len(findings), started=len(starts),
                started_and_accepted=len(finished), started_primary=len(primary & finished),
                backlog_closures=len(accepted)-len(finished), with_replacements=len(accepted.keys() & replacements),
                eligible_4h=len(cohort), completed_4h=within, percent_4h=weekly.ratio(within, len(cohort)),
                check_failures=counts["failed_checks"], acceptance_refused=counts["refused"],
                new_findings=counts["opened_findings"], post_acceptance_failures=sorted(reopened),
                major_after_acceptance=counts["major_after_acceptance"],
                reviews_recorded=len(reviews), first_review_pass_percent=weekly.ratio(passed, len(reviews)),
                first_review_passes=passed if reviews else None,
                wait_seconds=round(sum(waits.values()), 1) if waits else None, waits_by_resource=waits, waits=outcomes,
                repeated_engine_commands=sum(n-1 for n in commands.values())), accepted


def forecasts(launches, runs, end):
    groups = defaultdict(list)
    for agent, launch in launches.items():
        forecast = (launch.get("est") or {}).get("minutes")
        run = runs.get(agent)
        if not run or not forecast or not run.get("end") or run["end"] > end:
            continue
        groups[launch["role"]].append((*forecast, run["minutes"]))
    rows = {}
    for role, sample in groups.items():
        n = len(sample)
        med, high, actual = (round(statistics.median(col), 1) for col in zip(*sample))
        rows[role] = dict(n=n, median_p50=med, median_p85=high, median_actual=actual,
                          at_p50=weekly.ratio(sum(t <= m for m, h, t in sample), n),
                          at_p85=weekly.ratio(sum(t <= h for m, h, t in sample), n))
    return rows


def trial_results(launches, agents, accepted, events, end):
    groups = defaultdict(list)
    failures = {e.get("id") for e in events if e["kind"] == "check" and e.get("action") == "fail"
                and e["ts"] < end and e.get("by") == "claude"}
    for agent, launch in launches.items():
        if launch.get("trial") == "mechanical-v1":
            groups[launch["role"], launch["assigned"]].append((agent, launch))
    result = []
    for (role, arm), rows in sorted(groups.items()):
        ids = {e["task"] for _, e in rows}
        observed = [agents[a] for a, _ in rows if a in agents and agents[a].get("messages")]
        result.append(dict(role=role, assigned=arm, launches=len(rows), tasks=len(ids),
                           mismatches=sum(estimate.tier(e.get("model")) != arm for _, e in rows),
                           accepted=len(ids & accepted.keys()), failed_checks_on_tasks=len(ids & failures),
                           measured=len(observed), tokens=sum(r["tokens"] for r in observed) if observed else None))
    return result


def report(d, day=None, sessions=None, *, now=None, ledger_only=False):
    day, begin, end = window(day, now)
    through = min(end, time.time() if now is None else now)
    events = sorted((e for e in weekly.events_since(d, 0) if e.get("kind") and e["ts"] < through),
                    key=lambda e: e["ts"])
    launches = {e["agent"]: e for e in events if e["kind"] == "worker_start" and e.get("agent")
                and e.get("runtime", "claude") == "claude"}
    started = {a: e for a, e in launches.items() if e["ts"] >= begin}
    tasks, _ = estimate.ledger_view(d)
    runs = {r["agent"]: r for r in estimate.read_runs(d)}
    current = [e for e in events if begin <= e["ts"]]
    work, accepted = delivery(events, tasks, begin, through)
    usage, agents = (None, {}) if ledger_only else transcript_usage(
        sessions or project_sessions(d), launches, begin, through)
    # No efficiency claim with missing launches or no coordinator transcript.
    complete = bool(usage and not usage["missing_workers"] and not usage["skipped"]
                    and usage["by_role"].get("director", {}).get("messages"))
    tokens = usage["total"]["tokens"] if complete else 0
    for key in ("accepted", "started_primary"):
        work[key + "_per_million"] = round(work[key] * 1e6 / tokens, 3) if tokens else None
    return dict(format=FORMAT, day=day, start=begin, end=end, through=through, complete_window=through == end,
                events=len(current), launches=len(started), launch_models=Counter(e.get("model") for e in started.values()),
                profiles=Counter((e.get("est") or {}).get("profile") or "unknown" for e in started.values()),
                delivery=work, usage=usage, coverage_ok=complete, forecasts=forecasts(started, runs, through),
                trials=trial_results(started, agents, accepted, current, through))


def cached(d, day):
    try:
        data = json.loads((d / CACHE).read_text(encoding="utf-8"))
        if data.get("format") == FORMAT and data.get("day") == day and data.get("complete_window"):
            return data
    except (OSError, ValueError, AttributeError):
        pass
    return None


def request(d):
    """On project activity, build the latest completed window once, off the hook/dashboard thread."""
    if os.environ.get("GAME_STUDIO_OVERNIGHT") == "off":
        return None
    day = window()[0]
    result = cached(d, day)
    if result or not (d / ledger.EVENTS).is_file() or not project_sessions(d).is_dir():
        return result
    marker = d / PENDING
    try:
        if marker.exists() and time.time() - marker.stat().st_mtime > 1800:
            marker.unlink(missing_ok=True)
        marker.touch(exist_ok=False)
        try:
            ledger.detach([sys.executable, str(Path(__file__).resolve()), "--build", str(d.resolve())])
        except Exception:
            marker.unlink(missing_ok=True)
            raise
    except OSError:
        pass
    return None


def build(d):
    try:
        result = report(d)
        ledger.write_atomic(d / CACHE, json.dumps(result, separators=(",", ":")))
    finally:
        (d / PENDING).unlink(missing_ok=True)


def configure(parser):
    parser.add_argument("date", nargs="?", help="local YYYY-MM-DD, default last complete midnight to 08:00")
    parser.add_argument("--sessions", type=Path, help="Claude project transcript folder for an offline replay")
    parser.add_argument("--ledger-only", action="store_true", help="skip transcripts")
    parser.add_argument("--json", action="store_true", help="print the complete aggregate data")


def display(args):
    if args.sessions and (not args.sessions.is_dir() or args.ledger_only):
        raise ValueError("Use an existing Claude project directory without --ledger-only")
    d = ledger.studio_dir().resolve()
    data = report(d, args.date, args.sessions, ledger_only=args.ledger_only)
    if args.json:
        print(json.dumps(data, indent=2))
        return
    work = data["delivery"]
    print(f"{data['day']} 00:00-08:00 local | Claude | {data['launches']} launches" +
          ("" if data["complete_window"] else " | INCOMPLETE WINDOW"))
    print(f"Accepted {work['accepted']} ({work['primary']} primary, {work['findings']} findings), "
          f"{work['started_and_accepted']} started here ({work['started_primary']} primary), "
          f"{work['backlog_closures']} without a start here, {work['with_replacements']} with replacements")
    print(f"Within 4h {work['completed_4h']}/{work['eligible_4h']} | failed checks {work['check_failures']} | "
          f"refused {work['acceptance_refused']} | post-acceptance failures {len(work['post_acceptance_failures'])}")
    print("First recorded review passes", f"{work['first_review_passes']}/{work['reviews_recorded']}"
          if work["reviews_recorded"] else "unavailable", "| measured wait seconds",
          work["wait_seconds"] if work["wait_seconds"] is not None else "unavailable")
    if data["usage"]:
        u = data["usage"]
        if not data["coverage_ok"]:
            print(f"Incomplete transcript coverage. {u['missing_workers']} missing workers, {u['skipped']} skipped records/files.")
        for role, counts in [("Total", u["total"]), *sorted(u["by_role"].items())]:
            print(f"{role:18} {counts['tokens']:>11,} tokens excluding cache reads | {counts['cached']:>13,} cached | "
                  f"{counts['compactions']} compactions | {counts['errors']} tool errors")
        if data["coverage_ok"]:
            print("Accepted per million", work["accepted_per_million"], "| started primary completions per million",
                  work["started_primary_per_million"])
        if u["total"]["messages"]:
            print("Repeat test arguments", u["total"]["repeat_tests"], "| repeat image reads", u["total"]["repeat_image_reads"],
                  "| error signatures", json.dumps(u["error_signatures"]))
    for role, f in sorted(data["forecasts"].items()):
        print(f"{role:18} {f['n']} finishes | median predicted {f['median_p50']} min, actual {f['median_actual']} min "
              f"| {f['at_p85']}% within p85")
    if data["trials"]:
        print("Mechanical trial", json.dumps(data["trials"]))


def main():
    from cli import Parser
    import argparse
    parser = Parser(description=__doc__)
    configure(parser)
    parser.add_argument("--build", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.build:
        build(args.build)
    else:
        display(args)


if __name__ == "__main__":
    from cli import run
    sys.exit(run(main))
