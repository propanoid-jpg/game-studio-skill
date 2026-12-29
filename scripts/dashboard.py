#!/usr/bin/env python3
"""game-studio dashboard: one local page that shows the studio live.

    dashboard.py start [--open]   start the server for this project unless it runs already; print its URL
    dashboard.py serve DIR        run the server for the studio folder DIR (what start spawns)
    dashboard.py state            print the page's data as JSON

The server listens on 127.0.0.1 only. It reads the ledger read-only and tails the event file
for the burndown, pushing compact snapshots with Server-Sent Events. The state command
retains the detailed diagnostics and reports.
It writes one file, ledger.db.port, and stops by itself after six idle hours.
"""
import json
import math
import os
import random
import re
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from collections import defaultdict
import urllib.request
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import codex_adapter  # noqa: E402
import weekly  # noqa: E402
import overnight  # noqa: E402
import estimate  # noqa: E402
import ledger  # noqa: E402

PORT = "ledger.db.port"   # ignored by git with ledger.db*
QUIET = 30 * 60           # a running worker whose transcript has not grown for this long is quiet
IDLE_EXIT = 6 * 3600      # no page open and nothing written for this long: the server stops
SHOWN = 2 * 3600          # returned workers stay listed, and the timeline reaches back, this long
# shortcut: only the last 2 MB of the event file is read (about 10,000 events) and the file is
# never rotated; rotate it when a project outgrows that.
TAIL = 2 * 1024 * 1024
VERSION = json.loads((HERE.parent / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
COLS = ("id", "row", "title", "kind", "sev", "status", "owner", "note", "created", "updated", "nice", "pri", "parent",
        "evidence", "agent")


def tasks(con, where, args=(), tail=""):
    q = ("SELECT id, coalesce(row,''), title, kind, sev, status, owner, substr(note, -300), created, updated, nice,"
         f" pri, parent, evidence, agent FROM tasks t WHERE {where} {tail}")
    return [dict(zip(COLS, r)) for r in con.execute(q, args)]


PULSE = 30    # minutes of tool calls the activity strip shows
DAYS = 7      # working days of history a forecast draws on
HORIZON = 60  # working days ahead it looks; past that the answer is "not at this pace"


def forecast(left, nets, runs=1000):
    """Working days until `left` open items reach zero, replaying the net daily change of past days at random.

    The usual throughput forecast: returns the day half the replays had finished by and the day 85 in 100 had,
    None for one the replays do not reach inside the horizon.
    """
    rng, took = random.Random(0), []  # seeded: the same ledger must give the same answer on every refresh
    for _ in range(runs):
        n, day = left, 0
        while n > 0 and day < HORIZON:
            n, day = n - rng.choice(nets), day + 1
        took.append(day if n <= 0 else HORIZON + 1)
    took.sort()
    return [d if d <= HORIZON else None for d in (took[runs // 2], took[runs * 85 // 100])]


def read_forecasts(con, milestones):
    """What is still open, and when it reaches zero at the pace of the last working days.

    A day counts when the ledger changed on it. The ledger's first day is left out: it is the import of the
    scope, not a day's work. Today is in, although unfinished, so the pace errs on the slow side.
    """
    first, today = con.execute("SELECT substr(min(created),1,10) FROM tasks").fetchone()[0], ledger.now()[:10]
    cases = [("everything", "All open work", "1", ()), ("findings", "Open findings that hold a row", "kind='finding' AND nice=0 AND row IS NOT NULL", ())]
    cases += [("ms:" + m, m or "No milestone", "nice=0 AND row IN (SELECT key FROM rows WHERE milestone=?)", (m,))
              for m in milestones]
    out = []
    for key, label, where, args in cases:
        left, blocked = con.execute(f"SELECT count(*), coalesce(sum(status='blocked'),0) FROM tasks WHERE {where}"
                                    f" AND status NOT IN {ledger.CLOSED}", args).fetchone()
        opened = dict(con.execute(f"SELECT substr(created,1,10), count(*) FROM tasks WHERE {where} GROUP BY 1", args))
        closed = dict(con.execute(f"SELECT substr(updated,1,10), count(*) FROM tasks WHERE {where}"
                                  f" AND status IN {ledger.CLOSED} GROUP BY 1", args))
        days = sorted(d for d in set(opened) | set(closed) if d > first)[-DAYS:]
        item = {"key": key, "label": label, "left": left, "blocked": blocked, "days": len(days)}
        if left and len(days) >= 3:
            nets = [closed.get(d, 0) - opened.get(d, 0) for d in days]
            span = (datetime.fromisoformat(today) - datetime.fromisoformat(days[0])).days + 1
            item["closed"], item["opened"] = (round(sum(x.get(d, 0) for d in days) / len(days)) for x in (closed, opened))
            item["work"] = forecast(left, nets)
            # the studio does not run every day: calendar days follow from how often it did
            item["calendar"] = [w and math.ceil(w * span / len(days)) for w in item["work"]]
        out.append(item)
    return out


def milestones(con):
    return [{"name": m, "rows": total, "done": done} for m, total, done in con.execute(
        "SELECT milestone, count(*), sum(EXISTS (SELECT 1 FROM tasks t WHERE t.row=r.key) AND NOT EXISTS"
        f" (SELECT 1 FROM tasks t WHERE t.row=r.key AND {ledger.HOLDS})) FROM rows r GROUP BY milestone"
        " ORDER BY min(r.rowid)")]


def read_ledger(d, want=(), *, compact=False):
    """Everything the page shows from the ledger, in one short read. None when there is no ledger yet."""
    db = d / "ledger.db"
    if not db.is_file() or not db.stat().st_size:
        return None
    # Read-only on purpose: ledger.connect() restores, migrates and writes .gitignore.
    con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=5, isolation_level=None)
    try:
        con.execute("BEGIN")  # one consistent picture while workers write
        ledger.prepare_reader(con)
        n = ledger.tally(con)
        if not n["rows"]:
            return None
        day, closed, holds = ledger.now()[:10] + "%", ledger.CLOSED, ledger.HOLDS
        if compact:
            cols = "id,title,kind,sev,status,created,updated"
            def recent(where, order):
                return [dict(zip(cols.split(","), row)) for row in con.execute(
                    f"SELECT {cols} FROM tasks WHERE title<>'imported as done' {where} ORDER BY {order} DESC,id DESC LIMIT 12")]
            return {"tally": n, "milestones": milestones(con), "workers": ledger.running_count(con, ""),
                    "opened": recent("", "created"), "closed": recent(f"AND status IN {closed}", "updated"),
                    "severity": dict(con.execute(f"SELECT sev,count(*) FROM tasks WHERE kind='finding' AND {holds} GROUP BY sev"))}
        waiting = [dict(zip(("id", "row", "title", "kind", "sev", "waits", "updated"), r)) for r in con.execute(
            f"SELECT id, coalesce(row,''), title, kind, sev, {ledger.WAITS} w, updated FROM tasks t WHERE status='queued'"
            " AND w IS NOT NULL ORDER BY nice, pri, id LIMIT 40")]
        running = tasks(con, "status='running'", tail="ORDER BY updated, id")
        ids = {int(x) for w in waiting for x in w["waits"].split(",")} | set(want) | {t["id"] for t in running}
        stuck = [{"id": f, "total": total, "open": open_, "rounds": ledger.rounds(con, f)}
                 for f, total, open_ in ledger.stuck(con)]
        rewritten = [{"id": t, "times": times} for t, times in ledger.rewritten(con)]
        ruled = [{"id": t, "reasons": k} for t, k in con.execute(
            "SELECT c.task, count(DISTINCT c.note) FROM checks c JOIN tasks t ON t.id=c.task WHERE c.state='replaced'"
            f" AND t.status NOT IN {closed} GROUP BY c.task HAVING count(DISTINCT c.note)>=?", (ledger.RULINGS,))]
        ids |= {x["id"] for x in stuck + rewritten + ruled}
        marks = ",".join("?" * len(ids))
        return {
            "tally": n, "line": ledger.status_line(con),
            "forecast": read_forecasts(con, [m for m, in con.execute(
                "SELECT milestone FROM rows GROUP BY milestone ORDER BY min(rowid)")]),
            "milestones": milestones(con),
            "blocked": tasks(con, "status='blocked' AND nice=0", tail="ORDER BY updated, id"),
            "waiting": waiting, "running": running,
            "dep_problems": ledger.dep_problems(con), "stuck": stuck, "rewritten": rewritten, "ruled": ruled,
            "next": [dict(zip(("id", "row", "tag", "kind", "title"), r)) for r in ledger.launchable(con, 8, "")],
            "opened": tasks(con, "title<>'imported as done'", tail="ORDER BY created DESC, id DESC LIMIT 12"),
            "closed": tasks(con, f"status IN {closed} AND title<>'imported as done'",
                            (max(8, n["closed"]),), "ORDER BY updated DESC, id DESC LIMIT ?"),
            "severity": dict(con.execute(f"SELECT sev, count(*) FROM tasks WHERE kind='finding' AND {holds} GROUP BY sev")),
            "open": [dict(zip(("id", "row", "title", "kind", "sev", "status", "since", "nice", "waits", "agent"), r))
                     for r in con.execute(
                         "SELECT id, coalesce(row,''), title, kind, sev, status, updated, nice,"
                         f" {ledger.WAITS} IS NOT NULL, agent FROM tasks t WHERE status NOT IN {closed}"
                         " ORDER BY updated, id LIMIT 400")],
            "duplicates": con.execute("SELECT count(*) FROM tasks WHERE status='done' AND note LIKE '%duplicate of %'"
                                      ).fetchone()[0],
            "titles": {str(i): {"title": t, "status": s, "row": r or ""} for i, t, s, r in con.execute(
                f"SELECT id, title, status, row FROM tasks WHERE id IN ({marks})", tuple(ids))},
        }
    finally:
        con.close()


def read_events(d):
    try:
        with open(d / ledger.EVENTS, "rb") as f:
            size = f.seek(0, 2)
            f.seek(max(0, size - TAIL))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []
    out = []
    for line in lines[1:] if size > TAIL else lines:  # the first line of a tail is cut short
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and isinstance(e.get("ts"), (int, float)) and e.get("kind"):
            out.append(e)
    return out


class Transcript:
    """What a worker's transcript shows so far. Read from where the last read stopped: totals need every line."""

    def __init__(self):
        self.offset, self.tools, self.last, self.usage, self.skills, self.results, self.seen = 0, 0, None, {}, set(), {}, set()
        self.handed = False
        self.pending = {}
        self.intervals = []
        self.times = []  # when the latest tool calls were made, for the activity strip
        self.calls = []  # the latest tool calls; the same call made again and again is one entry with a count

    def read(self, path):
        try:
            with open(path, "rb") as f:
                f.seek(self.offset)
                chunk = f.read()
        except OSError:
            return self
        end = chunk.rfind(b"\n") + 1  # whole lines only: the last one may still be being written
        self.offset += end
        for line in chunk[:end].splitlines():
            try:
                o = json.loads(line)
                msg = o["message"]
                parts = msg.get("content")
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            try:
                ts = datetime.fromisoformat(str(o.get("timestamp"))).timestamp()
            except ValueError:
                ts = None
            u = msg.get("usage")
            if isinstance(u, dict) and msg.get("id"):  # one message spans several lines, each repeating its usage
                self.usage[msg["id"]] = sum(int(u.get(k) or 0) for k in (
                    "input_tokens", "output_tokens", "cache_creation_input_tokens"))
            for part in parts if isinstance(parts, list) else ():
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "tool_use" and part.get("name") == "SubagentHandback":
                    self.handed = True  # the result went back to the coordinator: the worker is done, not idle
                    continue
                if part.get("type") == "tool_use" and part.get("id") not in self.seen:
                    self.handed = False
                    self.seen.add(part.get("id"))
                    self.tools += 1
                    if ts:
                        self.times = self.times[-599:] + [ts]
                        if part.get("id"):
                            self.pending[part["id"]] = ts
                    inp = part.get("input") if isinstance(part.get("input"), dict) else {}
                    if part.get("name") == "Skill":
                        self.skills.add(str(inp.get("skill", "")))
                    detail = next((str(inp[k]) for k in ("command", "file_path", "pattern", "skill", "description", "url")
                                   if inp.get(k)), "")
                    call = {"tool": str(part.get("name", "")), "detail": detail[:140], "ts": ts, "n": 1}
                    if self.last and (self.last["tool"], self.last["detail"]) == (call["tool"], call["detail"]):
                        self.last.update(ts=ts, n=self.last["n"] + 1)
                    else:
                        self.last = call
                        self.calls = self.calls[-11:] + [call]
                elif part.get("type") == "tool_result":
                    start = self.pending.pop(part.get("tool_use_id"), None)
                    if start and ts and ts >= start:
                        self.intervals.append((start, ts))
                    self.results[part.get("tool_use_id")] = {"ts": ts, "error": bool(part.get("is_error"))}
        return self

    def tool_seconds(self):
        """Overlapping calls count once. Include only results actually observed."""
        total = last = 0
        for start, end in sorted(self.intervals):
            total += max(0, end - max(last, start))
            last = max(last, end)
        return round(total) if self.intervals else None


def role_tools(role, memo={}):
    """The MCP servers a role is given in agents/<role>.md: with the SKILLS line, all a worker can ask for."""
    if role not in memo:
        text = ""
        if re.fullmatch(r"[a-z0-9-]+", role):
            try:
                text = (HERE.parent / "agents" / f"{role}.md").read_text(encoding="utf-8")
            except OSError:
                pass
        line = re.search(r"^tools:(.*)$", text, re.M)
        memo[role] = sorted(set(re.findall(r"mcp__(.+?)__", line.group(1)))) if line else []
    return memo[role]


def mtime(path):
    try:
        return os.path.getmtime(path) if path else 0
    except OSError:
        return 0


def read_workers(events, cache, now):
    """Workers from their launch and stop events and their transcripts, newest first, by agent id."""
    ws = {}
    for e in events:
        if e["kind"] == "worker_start":
            ws[e.get("agent") or f"?{e['ts']}"] = {**e, "started": e["ts"], "stopped": None, "waiting": False}
        elif e["kind"] == "worker_stop" and e.get("agent") in ws:
            w = ws[e["agent"]]
            w["stopped"], w["waiting"] = e["ts"], bool(e.get("waiting"))
            w["transcript"] = e.get("transcript") or w.get("transcript", "")
            if e.get("ms"):  # a foreground launch is logged when it returns
                w["started"] = e["ts"] - e["ms"] / 1000
    newest = next((w.get("session") for w in reversed(ws.values())), "")
    for agent, w in ws.items():
        path = w.get("transcript", "")
        seen = mtime(path)
        if w["stopped"] and not w["waiting"] and seen <= w["stopped"] + 5 and now - w["stopped"] > SHOWN:
            w["state"] = "old"  # returned long ago: not read, not shown
            continue
        t = cache.setdefault(path, Transcript()).read(path) if seen else None
        # A stop is not the end: a worker idles on a background run and wakes, and the coordinator can resume one.
        # A handback is the end, whatever touches the file afterwards.
        state = ("returned" if w["stopped"] and t and t.handed else
                 "running" if not w["stopped"] or seen > w["stopped"] + 5 else "idle" if w["waiting"] else "returned")
        if state == "running" and seen and now - seen > QUIET:
            state = "quiet" if w.get("session") == newest else "lost"  # lost: its session is gone
        if state == "idle" and w.get("session") != newest:
            state = "lost"  # a background run lasts hours, but it does not outlive its session
        if state in ("lost", "idle") and now - (seen or w["stopped"]) > 24 * 3600:
            state = "old"
        named = re.findall(r"[A-Za-z0-9_-]+:[A-Za-z0-9_-]+", w.get("skills", ""))
        w.update(state=state, seen=seen or None, t=t, agent=agent,
                 view={"agent": agent, "role": w.get("role", ""), "model": w.get("model", ""), "task": w.get("task"),
                       "goal": w.get("goal", ""), "reason": w.get("reason", ""), "evidence": w.get("evidence", ""),
                       "skills": [{"name": s, "loaded": bool(t and s in t.skills)} for s in dict.fromkeys(named)],
                       "skills_note": "" if named else w.get("skills", ""), "mcp": role_tools(w.get("role", "")),
                       "budget": w.get("budget"), "tools": t.tools if t else None, "est": w.get("est"),
                       "tokens": sum(t.usage.values()) if t else None, "last": t.last if t else None,
                       "calls": t.calls[::-1] if t else [],
                       "pending_since": min(t.pending.values()) if t and t.pending and state in ("running", "quiet") else None,
                       "tool_seconds": t.tool_seconds() if t else None,
                       # tool calls in each of the last PULSE minutes, oldest first
                       "pulse": [sum(1 for x in t.times if now - 60 * (PULSE - i) < x <= now - 60 * (PULSE - i - 1))
                                 for i in range(PULSE)] if t else None,
                       "started": w["started"], "stopped": w["stopped"], "seen": seen or None, "state": state})
    return ws


def read_engine(events, ws, now):
    runs = []
    for e in [e for e in events if e["kind"] == "engine_start"][-40:]:
        w = ws.get(e.get("agent")) or {}
        res = w["t"].results.get(e.get("use")) if w.get("t") and not e.get("background") else None
        if res:  # only a foreground run inside a worker has an end anyone can see
            state, ended = ("failed" if res["error"] else "finished"), res["ts"]
        else:
            state, ended = ("background" if e.get("background") else
                            "running" if w.get("state") in ("running", "quiet") else "unobserved"), None
        runs.append({"ts": e["ts"], "agent": e.get("agent", ""), "role": e.get("role", ""), "task": w.get("task"),
                     "command": e.get("command", ""), "state": state, "ended": ended})
    return runs[::-1]


def engine_count():
    """Engine processes running now, counted as engine-cap.sh counts them. None when it cannot tell."""
    name = os.environ.get("CLAUDE_PLUGIN_OPTION_ENGINE_PROCESS", "godot").lower()
    if not name:
        return None
    try:
        if os.name == "nt":
            out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=15,
                                 creationflags=subprocess.CREATE_NO_WINDOW).stdout
            names = [line.split(",")[0].strip('"').lower() for line in out.splitlines()]
            return sum(name in n and "_console" not in n for n in names)
        return len(subprocess.run(["pgrep", "-i", name], capture_output=True, text=True, timeout=15).stdout.split())
    except (OSError, subprocess.SubprocessError):
        return None


def read_progress(events, now):
    """Ledger milestones shared by the three runtimes. A check is one decision, not a whole review."""
    day = time.localtime(now)[:3]
    rows = []
    for e in reversed(events):
        if not isinstance(e.get("id"), int) or time.localtime(e["ts"])[:3] != day:
            continue
        if e["kind"] == "check" and e.get("action") in ("pass", "fail"):
            kind = e["action"]
        elif e["kind"] == "status" and e.get("to") == "done" and e.get("was") != "done":
            kind = "done"  # accepted is also emitted for the same transition
        elif (e["kind"] == "status" and e.get("was") == "running" and e.get("to") == "queued"
              and str(e.get("note") or "").strip()):
            kind = "handoff"
        else:
            continue
        rows.append({"kind": kind, "id": e["id"], "ts": e["ts"], "n": e.get("n"),
                     "note": str(e.get("note") or "")[:240]})
    return sorted(rows, key=lambda row: row["ts"], reverse=True)


def delivery(events, now):
    """Use full history for first starts. Count each original task once, including auto-closures."""
    roots, findings, failed = set(), set(), set()
    first, done = {}, {}
    net = opened = requeues = refused = 0
    for e in events:
        kind, tid, ts = e.get("kind"), e.get("id"), e["ts"]
        if ts > now + 0.1:
            continue
        recent = now - 43200 <= ts
        if kind == "opened":
            net += recent
            if e.get("item") == "finding":
                findings.add(tid)
                opened += recent
            elif e.get("item") == "task" and not e.get("parent"):
                roots.add(tid)
        elif kind == "check" and e.get("action") == "fail":
            failed.add(tid)
        elif kind == "acceptance_refused":
            refused += recent
        elif kind == "status":
            old, new = e.get("was"), e.get("to")
            if old == new:
                continue
            if new == "running":
                first.setdefault(tid, ts)
            if recent:
                net += int(old in CLOSED) - int(new in CLOSED)
                requeues += old == "running" and new == "queued" and not e.get("verifier")
                if new == "done":
                    done[tid] = ts
                else:
                    done.pop(tid, None)
    finished = roots.intersection(done)
    cycles = [done[i] - first[i] for i in finished if i in first and first[i] <= done[i]]
    return {"through": now, "finished": len(finished), "cycle": round(statistics.median(cycles)) if cycles else None,
            "timed": len(cycles), "failed": len(finished & failed), "net": net, "opened": opened,
            "resolved": len(findings.intersection(done)), "requeues": requeues, "refused": refused}


def read_metrics(events, ws, now):
    """Flow over the last 24 hours. Only the event file has second-exact times, so these start when it does."""
    queued, started, waits, cycles, reopened, closed, allwaits, allcycles = {}, {}, [], [], 0, 0, [], []
    for e in events:
        tid, ts, recent = e.get("id"), e["ts"], now - e["ts"] < 86400
        if e["kind"] == "opened":
            queued[tid] = ts
        elif e["kind"] == "status":
            if e.get("to") == "queued":
                queued[tid] = ts
                reopened += recent and e.get("was") == "done"
            elif e.get("to") == "running":
                if tid in queued:
                    allwaits.append(ts - queued[tid])
                    if recent:
                        waits.append(ts - queued[tid])
                queued.pop(tid, None)
                started.setdefault(tid, ts)
            elif e.get("to") == "done":
                closed += recent
                if tid in started:
                    allcycles.append(ts - started[tid])
                    if recent:
                        cycles.append(ts - started[tid])
                started.pop(tid, None)
    day = [w for w in ws.values() if now - w["started"] < 86400]
    models = {}
    for w in day:
        models[w.get("model") or "role default"] = models.get(w.get("model") or "role default", 0) + 1
    spans = [w["stopped"] - w["started"] for w in day if w["stopped"] and not w["waiting"] and w["stopped"] > w["started"]]
    med = lambda xs: round(statistics.median(xs)) if xs else None  # noqa: E731
    return {"queue_wait": med(waits), "cycle": med(cycles), "worker_span": med(spans), "reopened": reopened,
            "closed": closed, "launches": len(day), "models": models, "since": events[0]["ts"] if events else None,
            "tokens": sum(w["view"]["tokens"] or 0 for w in day if "view" in w),
            # what is usual, to judge an item's age against: [half finish sooner, 85 in 100 finish sooner]
            "usual": {"running": usual(allcycles), "queued": usual(allwaits)}}


def usual(xs):
    xs = sorted(xs)
    return [round(xs[int(q * (len(xs) - 1))]) for q in (0.5, 0.85)] if len(xs) >= 5 else None


CLOSED = {"done": "closed", "deferred": "closed"}


def read_history(events, tally, now, points=48, window=86400):
    """Walk current status totals back through recorded changes, stopping at the first observed event."""
    if not events or not tally:
        return []
    now = max(now, events[-1]["ts"])  # event times are rounded and may sit a moment ahead of the clock
    start = max(events[0]["ts"] - 1, now - window)
    n = {"queued": tally["queued"], "running": tally["running"], "blocked": tally["blocked"],
         "closed": tally["done"] + tally["deferred"]}
    out, i = [], len(events) - 1
    for k in range(points + 1):
        t = now - (now - start) * k / points
        while i >= 0 and events[i]["ts"] > t:
            e = events[i]
            i -= 1
            if e["kind"] == "opened":
                n["queued"] -= 1
            elif e["kind"] == "status" and e.get("was") != e.get("to"):
                for key, step in ((e.get("to"), -1), (e.get("was"), 1)):
                    key = CLOSED.get(key, key)
                    if key in n:
                        n[key] += step
        out.append({"t": round(t), **{key: max(0, v) for key, v in n.items()}})
    first = out[-1]["closed"]
    return [{**pt, "closed": max(0, pt["closed"] - first)} for pt in out[::-1]]


# Proof the page may show. No svg or html: a file served from this origin could script the page and stop the server.
MEDIA = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif",
         ".wav": "audio/wav", ".ogg": "audio/ogg", ".mp3": "audio/mpeg", ".flac": "audio/flac"}
NAMED = re.compile(r"[\w.:/\\~-]+\.(?:%s)\b" % "|".join(e[1:] for e in MEDIA), re.I)
PROOF_MAX, HANDOFF_MAX, WALK_MAX = 60, 6000, 3000
PROOFS = {}  # (studio folder, task id) -> (when read, its proof)
NO_PROOF = {"proof": [], "proof_more": 0, "handoff": None}


def project(d):
    """The project a studio folder belongs to; None when it is not <project>/.claude/game-studio, and then no file is shown or served."""
    d = d.resolve()
    return d.parent.parent if (d.name, d.parent.name) == ("game-studio", ".claude") else None


def inside(root, base, path):
    """The existing file or folder that a recorded path names, or None when it is missing or outside the project."""
    try:
        p = Path(os.path.normpath(base / path))
        if not p.is_relative_to(root):  # by its text first: a network path in a note is never touched
            return None
        p = p.resolve()
        return p if p.is_relative_to(root) and p.exists() else None
    except (OSError, ValueError):
        return None


def read_proof(d, evidence, notes):
    """The pictures and sounds a task's records point at, and the handoff beside them.

    evidence is (source, path) pairs from the task and its checks. A file a record names comes
    first, so the cap never hides it; then the rest of its folder, newest first. The nearest
    handoff.txt at or above is read, and media paths it or the notes name are added, since sounds
    and previews live in asset folders."""
    root = project(d)
    if not root:
        return NO_PROOF
    found, handoff = {}, None

    def add(p, source, walked):
        if p.suffix.lower() in MEDIA and p.is_file() and found.get(p, (2,))[0] > walked:
            found[p] = (walked, source)

    def named(text, base, source):
        for m in NAMED.findall(text):
            p = inside(root, root, m) or inside(root, base, m)
            if p:
                add(p, source, 0)

    for source, path in evidence:
        p = path and inside(root, root, path)
        if not p:
            continue
        add(p, source, 0)
        folder, seen = p if p.is_dir() else p.parent, 0
        near = None  # the handoff at or just above the path marks it as lying in a task's evidence folder
        for f in (folder, *folder.parents)[:4]:
            if f == root or not f.is_relative_to(root):
                break
            if (f / "handoff.txt").is_file():
                near = f / "handoff.txt"
                break
        handoff = handoff or near
        # A named frame is compared with the frames beside it, and a log in an evidence folder sits with its captures.
        # A named script or document elsewhere says nothing about the pictures around it, so its folder is left alone.
        walk = folder != root and (p.is_dir() or p.suffix.lower() in MEDIA or near)
        for top, _, files in os.walk(folder) if walk else ():
            for f in files:
                add(Path(top) / f, source if p.is_dir() else "beside " + source, 1)
            seen += len(files)
            if seen > WALK_MAX:  # shortcut: a huge folder is cut by walk order, not by date; raise the cap if proof goes missing
                break
    text =handoff.read_text(encoding="utf-8", errors="replace") if handoff else ""
    named(text, handoff.parent if handoff else root, "handoff")
    named(notes, root, "note")
    files = sorted(((-walked, p.stat().st_mtime, p, s) for p, (walked, s) in found.items()), reverse=True)
    return {"proof": [{"p": p.relative_to(root).as_posix(), "kind": MEDIA[p.suffix.lower()].split("/")[0], "from": s,
                       "mtime": int(m)} for _, m, p, s in files[:PROOF_MAX]], "proof_more": max(0, len(files) - PROOF_MAX),
            "handoff": handoff and {"p": handoff.relative_to(root).as_posix(), "text": text[:HANDOFF_MAX],
                                    "cut": len(text) > HANDOFF_MAX}}


def task_detail(d, tid):
    """One task with its checks, what it waits for, what came out of it and what happened to it: the page's side panel."""
    con = sqlite3.connect((d / "ledger.db").as_uri() + "?mode=ro", uri=True, timeout=5, isolation_level=None)
    try:
        con.execute("BEGIN")
        ledger.prepare_reader(con)
        found = tasks(con, "id=?", (tid,))
        if not found:
            return None
        brief = "SELECT id, title, status, kind, sev FROM tasks WHERE "
        rows = lambda q: [dict(zip(("id", "title", "status", "kind", "sev"), r)) for r in con.execute(brief + q, (tid,))]  # noqa: E731
        note = con.execute("SELECT note FROM tasks WHERE id=?", (tid,)).fetchone()[0]
        checks = [dict(zip(("n", "text", "state", "evidence", "note", "updated"), r)) for r in con.execute(
            "SELECT n, text, state, evidence, note, updated FROM checks WHERE task=? ORDER BY n", (tid,))]
        detail = {
            **found[0], "note": note[-2000:], "checks": checks,
            "acceptance": ledger.completion_problem(con, tid) if found[0]["status"] not in ("done", "deferred") else None,
            "needs": rows("id IN (SELECT needs FROM deps WHERE task=?)"),
            "frees": rows("id IN (SELECT task FROM deps WHERE needs=?)"),
            "children": rows("parent=? ORDER BY id"),
            "events": [{k: e[k] for k in ("ts", "kind", "was", "to", "owner", "note", "n", "action", "role", "model", "by")
                        if k in e} for e in read_events(d) if tid in (e.get("id"), e.get("task"))][-40:][::-1],
        }
    finally:
        con.close()
    # The folders are walked after the ledger is closed: a walk can take seconds, and a read held open blocks every
    # worker's ledger command. An open panel asks again on every push, so one walk serves 20 s.
    key, held = (str(d), tid), PROOFS.get((str(d), tid))
    if not held or time.time() - held[0] > 20:
        try:
            held = (time.time(), read_proof(d, [("evidence", detail["evidence"]), *(("check %d" % c["n"], c["evidence"]) for c in checks)],
                                            " ".join([note, *(c["note"] for c in checks)])))
        except OSError:  # a worker is deleting captures under us: the task still opens
            held = (0, NO_PROOF)
        PROOFS[key] = held
    return {**detail, **held[1]}


def read_learning(d, cache):
    """What the studio has learned to estimate and how well, for the learning panel (estimate.summary)."""
    stamp = []
    for name in (estimate.MODEL, estimate.RUNS):
        try:
            stamp.append((d / name).stat().st_mtime_ns)
        except OSError:
            stamp.append(0)
    if cache.get("learning", (None,))[0] != stamp:
        cache["learning"] = (stamp, estimate.summary(d))
    return cache["learning"][1]


def blend(pace, size, weight):
    """One figure from two forecasts: the pace of closing, and the size of what is open. The size estimate
    takes over as its answers are checked (weight 0 to 1), so the figure never jumps when it is put to use.
    Either may be missing; the other then answers alone."""
    if pace is None or size is None or not weight:
        return size if pace is None else pace
    return max(1, round((1 - weight) * pace + weight * size))


def read_effort(d, cache, forecast):
    """When all open work is likely done, from how large the open tasks are as well as how many there are.

    Hours come from the per-task estimates (the shipped typical values on day one, the project's own runs
    later), with reruns and follow-ups counted in. They become days once the project has shown how many
    worker hours it runs a day. The pace forecast answers until then, and the two are blended after."""
    stamp = []
    for name in ("ledger.db", estimate.MODEL, estimate.RUNS):
        try:
            stamp.append((d / name).stat().st_mtime_ns)
        except OSError:
            stamp.append(0)
    if cache.get("effort", (None,))[0] == stamp:
        return cache["effort"][1]
    pace = next((f for f in forecast if f["key"] == "everything"), {})
    out = {"left": pace.get("left", 0), "hours": None, "work": pace.get("work"), "calendar": pace.get("calendar"), "weight": 0, "source": "pace"}
    try:
        con = sqlite3.connect((d / "ledger.db").as_uri() + "?mode=ro", uri=True, timeout=5)
        try:
            ids = [r[0] for r in con.execute("SELECT id FROM tasks WHERE status IN ('queued','running')")]
        finally:
            con.close()
        est, model = estimate.for_tasks(d, ids)
        runs = estimate.read_runs(d)
    except Exception:  # the estimates are an extra: the pace forecast stands without them
        est, model, runs = {}, None, []
    if est:
        grow = min(0.8, sum(e["followups"] for e in est.values()) / len(est))  # each run files this many more on average
        minutes = [sum(e["minutes"][i] / (1 - min(0.8, e["again"])) for e in est.values()) / (1 - grow) for i in (0, 1)]
        out["hours"] = [round(m / 60, 1) for m in minutes]
        per_day = defaultdict(float)
        for r in runs:
            per_day[datetime.fromtimestamp(r["start"]).date().isoformat()] += r.get("minutes") or 0
        days = sorted(per_day)[-DAYS:]
        size = calendar = None
        if len(days) >= 3 and sum(per_day[x] for x in days) > 0:
            a_day = sum(per_day[x] for x in days) / len(days)
            span = (datetime.now() - datetime.fromisoformat(days[0])).days + 1
            size = [min(HORIZON, max(1, math.ceil(m / a_day))) for m in minutes]
            calendar = [math.ceil(w * span / len(days)) for w in size]
            out["a_day"] = round(a_day / 60, 1)
        t = model["targets"]["minutes"]
        weight = min(1.0, t.get("scored", 0) / estimate.MIN_SCORED) if size else 0
        work, cal = out["work"] or [None, None], out["calendar"] or [None, None]
        if size:
            out["work"] = [blend(work[i], size[i], weight) for i in (0, 1)]
            out["calendar"] = [blend(cal[i], calendar[i], weight) for i in (0, 1)]
            out["weight"] = round(weight, 2)
            out["source"] = "size" if weight >= 1 or work[0] is None else "both" if weight else "pace"
    if not out["work"] or out["work"][0] is None:
        out["source"] = None if not out["work"] else "pace"
    cache["effort"] = (stamp, out)
    return out


def state(d, cache=None, engine=None):
    """The page's whole picture as one JSON-ready dict."""
    cache = {} if cache is None else cache
    now, project = time.time(), d.parent.parent
    events = read_events(d)
    if now - cache.get("delivery", {}).get("through", 0) >= 60:
        cache["delivery"] = delivery(weekly.events_since(d, 0), now)
    if now - cache.get("weekly", {}).get("through", 0) >= 60:
        try:
            cache["weekly"] = weekly.report(d, now)
        except (ValueError, TypeError, KeyError, sqlite3.Error, OSError) as exc:
            cache["weekly"] = {"through": int(now), "error": str(exc)}
    ws = read_workers(events, cache, now)
    progress = read_progress(events, now)
    stale = False
    try:
        want = {w["task"] for w in ws.values() if w["state"] != "old" and isinstance(w.get("task"), int)}
        led = cache["ledger"] = read_ledger(d, want | {row["id"] for row in progress})
    except sqlite3.Error:  # a writer holds it, or it is mid-restore: keep the last picture and say so
        led, stale = cache.get("ledger"), True
    if led:
        running, latest = {t["id"] for t in led["running"]}, {w.get("task"): a for a, w in ws.items()}
        for a, w in ws.items():
            if (w["state"] == "lost" or (w["state"] == "quiet" and isinstance(w.get("task"), int))) and (
                    w.get("task") not in running or latest[w.get("task")] != a):
                w["state"] = "old"  # its task was requeued, closed or launched again: nothing is left to do about it
    shown = [w for w in ws.values() if w["state"] != "old"]
    views = [w["view"] for w in shown][::-1]
    if led:
        live = {w["task"] for w in shown if w["state"] in ("running", "idle", "quiet")}
        for t in led["running"]:
            ev = t["evidence"]
            t["handoff"] = bool(ev) and ((Path(ev) if os.path.isabs(ev) else project / ev) / "handoff.txt").is_file()
            if t["id"] not in live and not any(v["task"] == t["id"] for v in views):
                # running in the ledger with no launch on record (started by hand, or before the event file existed)
                views.append({"role": t["owner"], "task": t["id"], "state": "untracked", "evidence": ev, "agent": "",
                              "goal": "", "skills": [], "mcp": []})
    cap = os.environ.get("CLAUDE_PLUGIN_OPTION_MAX_ENGINE_RUNS", "10").split(".")[0]
    keep = ("ts", "kind", "id", "item", "sev", "row", "title", "was", "to", "owner", "role", "task", "n", "action",
            "background", "waiting", "model", "by")
    try:
        limits = codex_adapter.caps(project)
        locks = codex_adapter.inspect_leases(project, True)["leases"]
    except (OSError, sqlite3.Error, ValueError) as exc:
        limits, locks = {}, [{"error": str(exc), "review": True}]
    return {
        "capacity": {"cap": limits.get("max_workers"), "studio": limits.get("studio_workers"), "hold": (d / ledger.HOLD).is_file(),
                     "held": sorted(p.name.removeprefix(ledger.HOLD + ".") for p in d.glob(ledger.HOLD + ".*")), "leases": locks},
        "now": now, "project": str(project), "name": project.name, "version": VERSION, "stale": stale,
        "ledger": led, "has_sql": (d / "ledger.sql").is_file(), "saved": mtime(d / "ledger.sql") or None,
        "progress": progress, "delivery": cache["delivery"],
        "workers": views, "engine": {"runs": read_engine(events, ws, now), "count": engine,
                                     "cap": int(cap) if cap.isdigit() else 0,
                                     "name": os.environ.get("CLAUDE_PLUGIN_OPTION_ENGINE_PROCESS", "godot")},
        "activity": [{**{k: e[k] for k in keep if k in e}, "note": str(e.get("note", ""))[:160],
                      "command": str(e.get("command", ""))[:120], "agent": str(e.get("agent", ""))}
                     for e in events[-60:]][::-1],
        "weekly": cache["weekly"], "overnight": overnight.request(d),
        "metrics": read_metrics(events, ws, now), "quiet": QUIET, "shown": SHOWN,
        "history": read_history(events, led and led["tally"], now), "learning": read_learning(d, cache), "effort": read_effort(d, cache, led["forecast"]) if led else None,
        "limits": {k.lower(): getattr(ledger, k) for k in ("ROUNDS", "RULINGS", "REWRITES", "STUCK", "CAP")},
    }


def page_events(d, cache):
    """Read appended complete records only. Do not use the byte-limited diagnostics tail for a month of history."""
    try:
        stream = (d / ledger.EVENTS).open("rb")
    except FileNotFoundError:
        cache.pop("log", None)
        return []
    with stream:
        stat = os.fstat(stream.fileno())
        log = cache.get("log")
        if not log or log["inode"] != stat.st_ino or stat.st_size < log["offset"]:
            log = cache["log"] = {"inode": stat.st_ino, "offset": 0, "events": []}
        stream.seek(log["offset"])
        events = log["events"]
        unordered = False
        for raw in stream:
            if not raw.endswith(b"\n"):
                break
            log["offset"] += len(raw)
            try:
                e = json.loads(raw)
            except (ValueError, UnicodeError):
                continue
            if (not isinstance(e, dict) or e.get("kind") not in ("opened", "status")
                    or not isinstance(e.get("id"), int) or not isinstance(e.get("to", ""), str)
                    or not isinstance(e.get("was", ""), str)
                    or not isinstance(e.get("ts"), (float, int)) or not math.isfinite(e["ts"])):
                continue
            if events and e["ts"] < events[-1]["ts"]:
                unordered = True
            events.append({k: e[k] for k in ("ts", "kind", "id", "item", "parent", "was", "to") if k in e})
        if unordered:
            events.sort(key=lambda e: e["ts"])
        return events


def page_state(d, cache, engine=None):
    now = time.time()
    project = d.parents[1]
    stale = False
    try:
        led = cache["page"] = read_ledger(d, compact=True)
    except sqlite3.Error:
        led, stale = cache.get("page"), True
    events = page_events(d, cache)
    stats = delivery(events, now)
    history = {}
    for days, points in ((1, 48), (7, 84), (30, 120)):
        series = read_history(events, led and led["tally"], now, points, days * 86400)
        history[str(days)] = [[p["t"], p["queued"] + p["running"] + p["blocked"]] for p in series]
    limits = codex_adapter.caps(project)
    return {"name": project.name, "now": now, "stale": stale, "ledger": led, "history": history,
            "hold": (d / ledger.HOLD).exists(),
            "held": sorted(p.name.removeprefix(ledger.HOLD + ".") for p in d.glob(ledger.HOLD + ".*")),
            "worker_cap": limits.get("studio_workers") or limits.get("max_workers"),
            "engine": {"count": engine, "cap": limits["max_engine_runs"]},
            "delivery": {"finished": stats["finished"], "resolved": stats["resolved"]}}


def page_items(d, group, query):
    """Fetch drill-downs on demand. Titles and IDs are data, never SQL expressions."""
    choices = {
        "open": f"status NOT IN {ledger.CLOSED}",
        "blocked": "status='blocked' AND nice=0",
        "workers": "status='running' AND NOT EXISTS (SELECT 1 FROM worker_runs w WHERE w.task=tasks.id "
                   "AND (w.kind='direct' OR w.returned=1))",
        "findings": "kind='finding' AND " + ledger.HOLDS,
        "search": "instr(lower(title),lower(?))>0 OR cast(id AS TEXT)=?",
        "milestone": "row IN (SELECT key FROM rows WHERE milestone=?) AND " + ledger.HOLDS,
    }
    if group not in choices or len(query) > 256:
        return None
    params = (query, query.lstrip("#")) if group == "search" else (query,) if group == "milestone" else ()
    con = sqlite3.connect((d / "ledger.db").as_uri() + "?mode=ro", uri=True, timeout=5)
    try:
        ledger.prepare_reader(con)
        sql = "SELECT id,title,status FROM tasks WHERE " + choices[group] + " ORDER BY updated DESC,id DESC"
        return [dict(zip(("id", "title", "status"), r)) for r in con.execute(sql, params)]
    finally:
        con.close()


class Hub:
    """Holds the latest snapshot and wakes every open page when it changes."""

    def __init__(self, d):
        self.d, self.cache, self.engine = d, {}, None
        self.cond, self.build = threading.Condition(), threading.Lock()
        self.version, self.payload, self.clients, self.touched = 0, b"{}", 0, time.time()
        self.stop = lambda: None

    def rebuild(self):
        with self.build:
            try:
                data = json.dumps(page_state(self.d, self.cache, self.engine))
            except Exception as e:  # the page says what broke instead of going silent
                data = json.dumps({"error": f"{type(e).__name__}: {e}", "now": time.time()})
            with self.cond:
                self.payload, self.version = data.encode("utf-8"), self.version + 1
                self.cond.notify_all()

    def signature(self):
        paths = [self.d / "ledger.db", self.d / ledger.EVENTS, self.d / ledger.HOLD, self.d / "project.md",
                 *(self.d / f"{ledger.HOLD}.{who}" for who in sorted({w for _, w in ledger.HARNESSES}))]
        out = []
        for p in paths:
            try:
                st = os.stat(p)
                out.append((st.st_mtime_ns, st.st_size))
            except OSError:
                out.append(None)
        return out, self.engine

    def watch(self):
        sig, built, counted = None, 0, 0
        while True:
            time.sleep(0.5)
            now = time.time()
            if self.clients and now - counted > 5:
                self.engine, counted = engine_count(), now
            new = self.signature()
            if new != sig:
                self.touched = now
                time.sleep(0.15)  # one ledger command is several commits: let the burst finish
            if self.clients and (new != sig or now - built > 30):  # every 30 s anyway: quiet and stale are about time
                self.rebuild()
                built = now
            if self.clients:
                self.touched = now
            sig = new
            if now - self.touched > IDLE_EXIT:
                return self.stop()


class Handler(BaseHTTPRequestHandler):
    hub = None

    def log_message(self, *args):
        pass

    def reply(self, code, kind, body):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, rel):
        """One picture or sound from inside the project, by its type alone; a Range request lets a sound be scrubbed."""
        root = project(self.hub.d)
        p = root and inside(root, root, rel)
        kind = p and p.is_file() and MEDIA.get(p.suffix.lower())
        if not kind:
            return self.reply(404, "text/plain", b"")
        size = p.stat().st_size
        m = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        start, end = (int(m[1]), min(int(m[2]), size - 1) if m[2] else size - 1) if m else (0, size - 1)
        if m and start > end:
            return self.reply(416, "text/plain", b"")
        self.send_response(206 if m else 200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "private, max-age=3600")  # the page's link carries the file's time, so a new capture is a new link
        if m:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.end_headers()
        try:
            with p.open("rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0 and (chunk := f.read(min(left, 1 << 16))):
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except OSError:  # the page closed the picture, or the file went away mid-read
            pass

    def local(self):
        # A page on another site must not read the ledger through a rebound host name, or stop the server.
        own = self.headers.get("Host", "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost")
        origin = self.headers.get("Origin")
        if own and (not origin or re.fullmatch(r"http://(127\.0\.0\.1|localhost):\d+", origin)):
            return True
        self.reply(403, "text/plain", b"")
        return False

    def do_GET(self):
        if not self.local():
            return
        path = self.path.split("?")[0]
        if path == "/":
            self.reply(200, "text/html; charset=utf-8", (HERE / "dashboard.html").read_bytes())
        elif path == "/ping":
            self.reply(200, "application/json", json.dumps({"dir": str(self.hub.d), "version": VERSION}).encode())
        elif path == "/state":
            self.hub.rebuild()
            self.reply(200, "application/json", self.hub.payload)
        elif path == "/items":
            args = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            try:
                items = page_items(self.hub.d, args.get("group", [""])[0], args.get("q", [""])[0])
            except sqlite3.Error:
                items = None
            self.reply(200 if items is not None else 400, "application/json", json.dumps(items).encode())
        elif path == "/task":
            tid = self.path.partition("?id=")[2]
            try:
                found = task_detail(self.hub.d, int(tid)) if tid.isdigit() else None
            except (sqlite3.Error, OSError):
                found = None
            self.reply(200 if found else 404, "application/json", json.dumps(found).encode())
        elif path == "/file":
            self.send_file(urllib.parse.unquote(self.path.partition("?p=")[2].split("&")[0]))
        elif path == "/events":
            self.stream()
        else:
            self.reply(404, "text/plain", b"")

    def do_POST(self):
        if self.local() and self.path == "/quit":
            self.reply(200, "text/plain", b"")
            threading.Thread(target=self.hub.stop, daemon=True).start()

    def stream(self):
        hub = self.hub
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        hub.clients += 1
        seen = 0
        try:
            hub.rebuild()
            while True:
                with hub.cond:
                    if hub.version == seen:
                        hub.cond.wait(15)
                    version, data = hub.version, hub.payload
                # The heartbeat lets the page tell a quiet studio from a dead server.
                self.wfile.write(b"data: " + data + b"\n\n" if version != seen else b"event: hb\ndata: {}\n\n")
                self.wfile.flush()
                seen = version
        except OSError:
            pass
        finally:
            hub.clients -= 1


def server(d):
    hub = Hub(d)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), type("H", (Handler,), {"hub": hub}))
    srv.daemon_threads = True
    srv.hub, hub.stop = hub, srv.shutdown
    threading.Thread(target=hub.watch, daemon=True).start()
    return srv


def serve(d):
    srv = server(d)
    port = str(srv.server_address[1])
    ledger.write_atomic(d / PORT, port)
    try:
        srv.serve_forever()
    finally:
        try:
            if (d / PORT).read_text(encoding="utf-8") == port:
                (d / PORT).unlink()
        except OSError:
            pass


def call(port, path, post=False):
    try:
        with urllib.request.urlopen(urllib.request.Request(
                f"http://127.0.0.1:{port}{path}", data=b"" if post else None), timeout=2) as r:
            return json.loads(r.read() or b"{}")
    except (OSError, ValueError):
        return None


def running(d):
    """The port of this project's server, or None. A server left by an older plugin version is told to stop."""
    try:
        port = int((d / PORT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    info = call(port, "/ping")
    if not info or info.get("dir") != str(d):
        return None
    if info.get("version") != VERSION:
        call(port, "/quit", post=True)
        for _ in range(30):
            if call(port, "/ping") is None:
                break
            time.sleep(0.1)
        return None
    return port


def start(d, show):
    port = running(d)
    fresh = port is None
    if fresh:
        # Detached, with no inherited pipe and outside the project: the hook that calls this returns at
        # once and the project folder stays free to move or delete.
        # shortcut: two sessions starting in the same second can each spawn a server; the second wins the
        # port file and the first stops after six idle hours.
        ledger.detach([sys.executable, str(Path(__file__).resolve()), "serve", str(d)])
        for _ in range(60):
            time.sleep(0.1)
            port = running(d)
            if port:
                break
    if not port:
        return
    url = f"http://127.0.0.1:{port}/"
    if fresh and show:
        webbrowser.open(url)
    print(f"game-studio: live dashboard at {url} (milestones, recent tasks and burndown). "
          + ("It was opened in the browser." if fresh and show else "Give the user this link if they ask how to watch the studio."))


def main(argv=None):
    import argparse
    from cli import Parser
    parser = Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="cmd", required=True)
    commands.add_parser("weekly", help="print seven-day performance and targets as JSON")
    overnight.configure(commands.add_parser("overnight", help="Claude delivery and usage from midnight to 08:00 local"))
    commands.add_parser("state", help="print full dashboard JSON")
    commands.add_parser("serve", help="run local server in foreground").add_argument("directory", type=Path)
    commands.add_parser("start", help="start or reuse local dashboard").add_argument("--open", action="store_true")
    args = parser.parse_args(argv)
    if args.cmd == "overnight":
        overnight.display(args)
    elif args.cmd == "serve":
        if not args.directory.is_dir():
            parser.error("Pass the existing .claude/game-studio directory to serve")
        serve(args.directory.resolve())
    else:
        d = ledger.studio_dir().resolve()
        if args.cmd == "start":
            start(d, args.open)
        else:
            print(json.dumps(weekly.report(d) if args.cmd == "weekly" else state(d), indent=1))


if __name__ == "__main__":
    from cli import run
    sys.exit(run(main))
