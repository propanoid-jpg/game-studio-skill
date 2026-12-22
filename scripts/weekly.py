"""Seven-day studio metrics shared by dashboard state and dashboard.py weekly."""
from collections import defaultdict
import json
import time
from pathlib import Path
import re

import estimate
import ledger

WEEK = 7 * 86400


def ratio(n, d):
    return round(100 * n / d, 2) if d else None


def events_since(d, since):
    # The activity panel's byte tail can be shorter than a week.
    try:
        with (d / ledger.EVENTS).open("rb") as stream:
            for line in stream:
                try:
                    event = json.loads(line)
                    if isinstance(event, dict) and event["ts"] >= since:
                        yield event
                except (TypeError, ValueError, KeyError):
                    continue
    except FileNotFoundError:
        return


def legacy_runtime(agent):
    # A legacy identifier alone is ambiguous. Confirm against the local AGY worker directory.
    if re.fullmatch(r"[0-9a-fA-F-]{36}", agent):
        if (Path.home() / ".gemini/antigravity-cli/brain" / agent / ".system_generated/logs/transcript.jsonl").is_file():
            return "agy"
    return "unknown"


def report(d, now=None):
    now = time.time() if now is None else now
    since = now - WEEK
    records = [e for e in events_since(d, since - WEEK)
               if e.get("kind") in ("status", "accepted", "acceptance_refused", "show", "lease_audit",
                                     "capacity", "worker_start", "check", "review_start", "review_end")]
    current = [e for e in records if since <= e["ts"] <= now]
    previous = [e for e in records if e["ts"] < since]

    def acceptance(events):
        refused = sum(e.get("kind") == "acceptance_refused" for e in events)
        tasks = {e.get("id") for e in events if e.get("kind") == "status" and e.get("to") in ("running", "done")}
        tasks.update(e.get("id") for e in events if e.get("kind") == "acceptance_refused")
        measured = any(e.get("kind") in ("acceptance_refused", "accepted") for e in events)
        return dict(refused=refused if measured else None, tasks=len(tasks),
                    per100=ratio(refused, len(tasks)) if measured else None)

    this, last = acceptance(current), acceptance(previous)
    change = None
    if last["per100"] and this["per100"] is not None:
        change = round(100 - 100 * this["per100"] / last["per100"], 1)
    shows = [e for e in current if e.get("kind") == "show"]
    audits = [e for e in current if e.get("kind") == "lease_audit"]
    resumes = [e for e in audits if e.get("resume")]
    refused = [e for e in current if e.get("kind") == "acceptance_refused"]
    capacity = [e for e in current if e.get("kind") == "capacity" and e.get("cap") and not e.get("hold")]
    eligible = [e for e in capacity if e["ready"]]
    idle = sum(max(0, e["cap"] - e["running"]) for e in eligible)
    view = estimate.ledger_view(d)
    runs = estimate.label(estimate.read_runs(d), view)
    groups = defaultdict(list)
    launches = {}
    launched = defaultdict(int)
    hybrid = defaultdict(lambda: dict(direct=0, delegated=0, unspecified=0, accepted=0,
                                     reviews=defaultdict(int), seconds=0, unfinished=0))
    finished = {e.get("attempt") for e in current if e["kind"] == "review_end"}
    for e in current:
        if e.get("kind") == "worker_start" and e.get("agent"):
            launches[e["agent"]] = e.get("runtime", "claude")
        if e["kind"] == "status" and e.get("to") == "running":
            runtime = e.get("by") or "unknown"
            launched["agy" if runtime == "antigravity" else runtime] += 1
            mode = e.get("execution")
            hybrid[runtime][mode if mode in ("direct", "delegated") else "unspecified"] += 1
        runtime = e.get("by") or "unknown"
        if e["kind"] == "accepted":
            hybrid[runtime]["accepted"] += 1
        elif e["kind"] == "review_end":
            hybrid[runtime]["reviews"][e["outcome"]] += 1
            hybrid[runtime]["seconds"] += e["seconds"]
        elif e["kind"] == "review_start" and e["attempt"] not in finished:
            hybrid[runtime]["unfinished"] += 1
    for r in runs:
        if since <= r["start"] <= now:
            runtime = r.get("runtime") or launches.get(r["agent"]) or legacy_runtime(r["agent"])
            launches[r["agent"]] = runtime
            groups[runtime, r.get("role") or "?"].append(r)
    known = sum(v in ("agy", "claude", "codex") for v in launches.values())
    starts = sum(launched.values())
    identified = sum(launched.get(name, 0) for name in ("agy", "claude", "codex"))
    minutes = sum(r["minutes"] for rows in groups.values() for r in rows)
    failures = [e for e in current if e.get("kind") == "check" and e.get("action") == "fail"]
    rows = []
    for (runtime, role), batch in sorted(groups.items()):
        linked = [r for r in batch if r.get("task") in view[0]]
        done = sum(view[0][r["task"]][5] == "done" for r in linked)
        duration = sum(r["minutes"] for r in batch)
        tasks = {r["task"] for r in linked}
        failed = {e["id"] for e in failures if e.get("id") in tasks}
        rows.append(dict(runtime=runtime, role=role, runs=len(batch), linked=len(linked),
                         tasks=sorted(tasks, reverse=True), failed=sorted(failed),
                         models=sorted({r.get("model") or r.get("tier") or "?" for r in batch}),
                         acceptance=ratio(done, len(linked)), rework=ratio(sum(bool(r.get("rework") or r.get("nth")) for r in linked), len(linked)),
                         again=ratio(sum(r.get("again") == 1 for r in linked), sum(r.get("again") is not None for r in linked)),
                         minutes=round(duration / len(batch), 1), share=ratio(duration, minutes),
                         tools=sum(r.get("tools", 0) for r in batch)))
    return dict(through=int(now), acceptance=this, previous=last, reduction=change, check_failures=len(failures),
                invalid_show=sum(not e["ok"] for e in shows) if shows else None, shows=len(shows),
                refused_tasks=sorted({e["id"] for e in refused}),
                failed_tasks=sorted({e["id"] for e in failures if e.get("id")}),
                resumes=len(resumes), undiagnosed=sum(e.get("unknown", 0) for e in resumes) if resumes else None,
                audits=len(audits), lease_review=audits[-1]["review"] if audits else None,
                samples=len(capacity), eligible=len(eligible), idle=ratio(idle, sum(e["cap"] for e in eligible)),
                utilisation=ratio(sum(e["running"] for e in capacity), sum(e["cap"] for e in capacity)),
                hybrid=dict(hybrid), starts=dict(launched), starts_identified=ratio(identified, starts),
                launches=len(launches), attributed=known, attribution=ratio(known, len(launches)), groups=rows)
