#!/usr/bin/env python3
"""Estimates that learn from the project's own worker runs. No setup: the hooks call this.

  launch  -> predict (minutes at work, tool calls, tokens, follow-ups, chance of another run) and log it
  stop    -> read what really happened from the worker's transcript and append it to ledger.db.runs
  refit   -> every few runs, in a detached process: fit, score each model on the predictions it made
             before the outcome was known, and decide per target which model answers and whether it is
             good enough to act on (trusted)

Two models answer every question. "group" is a typical value per role, shrunk toward the plugin's shipped
prior, so it works from the first run. "trees" is gradient-boosted trees; on a real project it matched
XGBoost and LightGBM and took over from about a hundred runs. Standard library only.

Commands (none is needed in normal use): show | fit | backfill DIR | prior
"""
import json
import math
import os
import random
import re
import sqlite3
import sys
import time
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import ledger

RUNS = "ledger.db.runs"    # one line per finished worker run; ignored by git with ledger.db*
MODEL = "ledger.db.model"  # fitted from RUNS, safe to delete
PRIOR = Path(__file__).with_name("estimate_prior.json")  # typical values per role: numbers only, no project text
# How each target is learned: log = right-skewed amount, count = many zeros, rate = yes/no.
TARGETS = {"minutes": "log", "tools": "log", "tokens": "log", "followups": "count", "again": "rate"}
LABELS = {"minutes": "Minutes at work", "tools": "Tool calls", "tokens": "Tokens", "followups": "Follow-ups filed",
          "again": "Needs another run"}
CATS = ("role", "tier", "kind", "sev", "model", "profile")
NUMS = ("pri", "depth", "checks", "deps", "nth", "rework", "brief_len", "steps", "skills", "budget", "kids_before")
KEEP = 4000     # newest runs a fit uses: older ones describe a different project
SCORED = 200    # newest scored runs the quality figures cover
TREES_FROM = 60
MIN_SCORED = 50  # answers checked against what happened before an estimate may steer anything
EXPLORE = 10     # one launch in this many keeps the fixed rules
NOTICE = "Estimates can be wrong until the studio has more real data from this project"
OFF = os.environ.get("GAME_STUDIO_ESTIMATES") == "off"  # tests: no detached process


# ---- gradient-boosted trees on binned features (Friedman 2001; histogram splits as in LightGBM) ----

def _edges(values, bins=16):
    u = sorted(set(values))
    if len(u) <= bins:
        return u[:-1]
    s = sorted(values)
    return sorted({s[len(s) * k // bins] for k in range(1, bins)})


def gbt_fit(X, y, loss="l2", trees=80, depth=3, rate=0.1, min_leaf=10, lam=1.0, sample=0.8, seed=0):
    """X: rows of numbers. The model is plain lists, so json stores it."""
    n, nf = len(X), len(X[0])
    cuts = [_edges([x[f] for x in X]) for f in range(nf)]
    cols = [[bisect_left(cuts[f], x[f]) for x in X] for f in range(nf)]
    used = [f for f in range(nf) if cuts[f]]
    mean = sum(y) / n
    base = mean if loss == "l2" else math.log(max(mean, 1e-6) / max(1 - mean, 1e-6))
    pred, rng, forest = [base] * n, random.Random(seed), []
    g, h = [0.0] * n, [1.0] * n

    def leaf(idx):
        return rate * sum(g[i] for i in idx) / (sum(h[i] for i in idx) + lam)

    def build(idx, d):
        if d == 0 or len(idx) < 2 * min_leaf:
            return leaf(idx)
        G, H = sum(g[i] for i in idx), sum(h[i] for i in idx)
        best, here = None, G * G / (H + lam)
        for f in used:
            col, size = cols[f], len(cuts[f]) + 1
            sg, sh, sn = [0.0] * size, [0.0] * size, [0] * size
            for i in idx:
                b = col[i]
                sg[b] += g[i]
                sh[b] += h[i]
                sn[b] += 1
            gl = hl = nl = 0
            for b in range(size - 1):
                gl += sg[b]
                hl += sh[b]
                nl += sn[b]
                if nl < min_leaf or len(idx) - nl < min_leaf:
                    continue
                gain = gl * gl / (hl + lam) + (G - gl) ** 2 / (H - hl + lam) - here
                if gain > 1e-9 and (best is None or gain > best[0]):
                    best = (gain, f, b)
        if best is None:
            return leaf(idx)
        _, f, b = best
        col = cols[f]
        return [f, b, build([i for i in idx if col[i] <= b], d - 1), build([i for i in idx if col[i] > b], d - 1)]

    every = list(range(n))
    for _ in range(trees):
        if loss == "l2":
            for i in every:
                g[i] = y[i] - pred[i]
        else:
            for i in every:
                p = 1 / (1 + math.exp(-max(-30, min(30, pred[i]))))
                g[i], h[i] = y[i] - p, max(p * (1 - p), 1e-6)
        tree = build(rng.sample(every, max(2 * min_leaf, int(n * sample))) if n > 4 * min_leaf else every, depth)
        forest.append(tree)
        for i in every:
            t = tree
            while isinstance(t, list):
                t = t[2] if cols[t[0]][i] <= t[1] else t[3]
            pred[i] += t
    return {"loss": loss, "base": base, "cuts": cuts, "trees": forest}


def gbt_predict(model, x):
    b = [bisect_left(c, v) for c, v in zip(model["cuts"], x)]
    out = model["base"]
    for t in model["trees"]:
        while isinstance(t, list):
            t = t[2] if b[t[0]] <= t[1] else t[3]
        out += t
    return out if model["loss"] == "l2" else 1 / (1 + math.exp(-max(-30, min(30, out))))


# ---- what a run was, and what was known when it was launched ----

def _ts(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return None


def tier(model):
    return next((k for k in ("haiku", "sonnet", "opus", "fable") if k in str(model).lower()), "?")


def brief_features(brief):
    task = (re.search(r"^\s*LEDGER:[ \t]*#(\d+)\b", brief, re.M | re.I)
            or re.search(r"your task #?(\d+)", brief, re.I)
            or re.search(r"^\s*LEDGER.*?\btasks?\s+#?(\d+)", brief, re.M | re.I))
    budget = re.search(r"^\s*BUDGET[^\d\n]{0,40}(\d+)", brief, re.M)
    skills = re.search(r"^\s*SKILLS:[ \t]*(.*)$", brief, re.M)
    names = []
    if skills and not re.match(r"none\b", skills[1], re.I):
        # Native workers name installed skills without a plugin prefix. Ignore rationale and instructions.
        selection = re.split(r"\s*(?:\(|<-|;)", skills[1])[0]
        names = re.findall(r"(?:[\w-]+:)?[\w-]+", re.sub(r"\band\b", "", selection))
    return {"task": int(task.group(1)) if task else None, "budget": int(budget.group(1)) if budget else 0,
            "brief_len": len(brief), "steps": len(re.findall(r"^\s*\d+\.\s", brief, re.M)),
            "rework": int(bool(re.search(r"check \d+ failed|failed on review|ROOT CAUSE", brief))),
            "skills": len(names)}


def outcome(path):
    """What a worker's transcript shows: when it started, minutes at work (waits over five minutes are not
    work), tool calls, tokens, and the brief it was given. None when it did nothing."""
    first = last = prev = None
    brief, tools, usage, seen, idle = "", 0, {}, set(), 0.0
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            for i, line in enumerate(f):
                if i and '"tool_use"' not in line and '"usage"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                t = _ts(d.get("timestamp"))
                if t:
                    first = first or t
                    if prev and t - prev > 300:
                        idle += t - prev
                    prev = last = t
                m = d.get("message") or {}
                c = m.get("content")
                if i == 0:
                    brief = c if isinstance(c, str) else " ".join(x.get("text", "") for x in c or [] if isinstance(x, dict))
                u = m.get("usage")
                if isinstance(u, dict) and m.get("id"):
                    usage[m["id"]] = u.get("input_tokens", 0) + u.get("output_tokens", 0) + u.get("cache_creation_input_tokens", 0)
                for part in c if isinstance(c, list) else []:
                    if isinstance(part, dict) and part.get("type") == "tool_use" and part.get("id") not in seen:
                        seen.add(part.get("id"))
                        tools += part.get("name") != "SubagentHandback"
    except OSError:
        return None
    if not first or not tools:
        return None
    return {"start": first, "end": last, "minutes": max((last - first - idle) / 60, 0.05), "tools": tools,
            "tokens": sum(usage.values()), **brief_features(brief)}


def ledger_view(d):
    """The ledger facts the features and the late labels need, read-only. Empty when there is no ledger."""
    try:
        con = sqlite3.connect((Path(d).resolve() / "ledger.db").as_uri() + "?mode=ro", uri=True, timeout=2)
        tasks = {r[0]: r for r in con.execute(
            "SELECT id, kind, sev, pri, parent, status, (SELECT count(*) FROM checks c WHERE c.task=t.id),"
            " (SELECT count(*) FROM deps x WHERE x.task=t.id), nice, coalesce(row,'') FROM tasks t")}
        kids = defaultdict(list)
        for parent, created, nice in con.execute("SELECT parent, created, nice FROM tasks WHERE parent IS NOT NULL"):
            kids[parent].append((datetime.fromisoformat(created).timestamp(), nice))
        con.close()
        return tasks, kids
    except (sqlite3.Error, ValueError, OSError):
        return {}, {}


def task_features(view, task, start, nth):
    tasks, kids = view
    t = tasks.get(task)
    depth, p = 0, t[4] if t else None
    while p and depth < 6:
        depth, p = depth + 1, (tasks.get(p) or [0] * 5)[4]
    return {"kind": t[1] if t else "none", "sev": (t[2] or "") if t else "", "pri": t[3] if t else 2, "depth": depth,
            "checks": t[6] if t else 0, "deps": t[7] if t else 0, "nth": nth,
            "kids_before": sum(1 for c, _ in kids.get(task, []) if c < start - 60)}


def read_runs(d):
    """Finished runs, oldest first, the last line per worker (a resumed worker stops more than once)."""
    rows = {}
    try:
        with open(d / RUNS, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                    rows[r["agent"]] = r
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        pass
    return sorted(rows.values(), key=lambda r: r["start"])


def label(rows, view):
    """Fill what is only known later: follow-ups filed during a run, and whether the task needed another."""
    tasks, kids = view
    by = defaultdict(list)
    for r in rows:
        if r.get("task") in tasks:
            by[r["task"]].append(r)
    for task, runs in by.items():
        for i, r in enumerate(runs):
            end = runs[i + 1]["start"] if i + 1 < len(runs) else float("inf")
            r["followups"] = sum(1 for c, _ in kids.get(task, []) if r["start"] - 60 <= c < end)
            r["again"] = 1 if i + 1 < len(runs) else 0 if tasks[task][5] in ("done", "deferred") else None
    return rows


# ---- the two models ----

def _y(kind, v):
    return math.log(max(v, 0.05)) if kind == "log" else math.log1p(v) if kind == "count" else float(v)


def _back(kind, v):
    return math.exp(v) if kind == "log" else max(math.expm1(v), 0.0) if kind == "count" else min(max(v, 0.0), 1.0)


def _centre(kind, ys):
    s = sorted(ys)
    return s[len(s) // 2] if kind == "log" else sum(s) / len(s)


def _q(xs, p):
    s = sorted(xs)
    return s[min(len(s) - 1, int(len(s) * p))] if s else 0.0


def load_prior():
    try:
        return json.loads(PRIOR.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


GROUPS = (("role",), ("role", "kind"), ("role", "kind", "tier"), ("role", "kind", "rework"))


def group_fit(kind, rows, ys, prior):
    tables = []
    for keys in GROUPS:
        d = defaultdict(list)
        for r, y in zip(rows, ys):
            d["|".join(str(r.get(k, "")) for k in keys)].append(y)
        tables.append({k: [len(v), _centre(kind, v)] for k, v in d.items()})
    return {"prior": prior or {}, "all": _centre(kind, ys) if ys else None, "tables": tables}


def group_predict(m, r, k=8):
    """Role, then role and kind, then two finer splits averaged; each shrunk toward the level above it.
    The top level is the shipped prior for the role, so a project with no runs still gets an answer."""
    p = m["prior"]
    est = p.get("roles", {}).get(str(r.get("role")), p.get("all", m["all"] if m["all"] is not None else 0.0))
    if m["all"] is not None and not p:
        est = m["all"]
    leaves = []
    for i, (keys, table) in enumerate(zip(GROUPS, m["tables"])):
        n, c = table.get("|".join(str(r.get(x, "")) for x in keys), (0, 0.0))
        v = (n * c + k * est) / (n + k)
        if i < 2:
            est = v
        else:
            leaves.append(v)
    return sum(leaves) / len(leaves)


def trees_fit(kind, rows, ys):
    mean, enc = sum(ys) / len(ys), {}
    for c in CATS:
        d = defaultdict(list)
        for r, y in zip(rows, ys):
            d[str(r.get(c, ""))].append(y)
        enc[c] = {k: (sum(v) + 5 * mean) / (len(v) + 5) for k, v in d.items()}  # the level's shrunk mean
    fill = {n: _q([float(r.get(n) or 0) for r in rows], 0.5) for n in NUMS}  # for a task with no brief yet
    m = {"enc": enc, "mean": mean, "fill": fill}
    m["gbt"] = gbt_fit([_x(m, r) for r in rows], ys, "logistic" if kind == "rate" else "l2")
    return m


def _x(m, r):
    # Preserve column positions for a fitted model until its next refresh.
    return [m["enc"][c].get(str(r.get(c, "")), m["mean"]) for c in CATS if c in m["enc"]] + [
        float(r[n] if r.get(n) is not None else m["fill"][n]) for n in NUMS]


def _raw(target, t, r):
    """Each model's answer on the learning scale, before the outcome is known."""
    out = {"group": group_predict(t["group"], r), "base": t["base"]}
    if t.get("trees"):
        out["trees"] = gbt_predict(t["trees"]["gbt"], _x(t["trees"], r))
    return out


def _err(kind, y, f):
    return (y - f) ** 2 if kind == "rate" else abs(y - f)


def fit(d):
    """Refit every target and decide which model answers it and whether to act on it. Writes MODEL."""
    runs = read_runs(d)
    rows = label(runs, ledger_view(d))[-KEEP:]
    old = load(d, fitted_only=True) or {}
    prior, model = load_prior(), {"runs": len(rows), "seen": len(runs), "at": time.time(), "targets": {}}
    for target, kind in TARGETS.items():
        have = [r for r in rows if r.get(target) is not None]
        ys = [_y(kind, r[target]) for r in have]
        p = prior.get(target, {})
        t = {"kind": kind, "n": len(have), "group": group_fit(kind, have, ys, p),
             "base": _centre(kind, ys) if ys else p.get("all", 0.0), "spread": p.get("spread", 1.0)}
        if len(have) >= TREES_FROM:
            t["trees"] = trees_fit(kind, have, ys)
        # Scores come only from answers given before the outcome. A project that arrives with history has
        # none, so the newest fifth is predicted once by models fitted on the rest.
        seed = dict((old.get("targets", {}).get(target) or {}).get("seed") or {})
        scored = [(r, r["pred"][target]) for r in have if (r.get("pred") or {}).get(target)]
        if len(scored) < 50 and len(have) >= 100 and not seed:
            cut = len(have) * 4 // 5
            past = {"group": group_fit(kind, have[:cut], ys[:cut], p), "base": _centre(kind, ys[:cut]),
                    "trees": trees_fit(kind, have[:cut], ys[:cut]) if cut >= TREES_FROM else None}
            seed = {r["agent"]: _raw(target, past, r) for r in have[cut:][-300:]}
        t["seed"] = seed
        scored = ([(r, seed[r["agent"]]) for r in have if r["agent"] in seed and not (r.get("pred") or {}).get(target)]
                  + scored)[-SCORED:]
        t.update(judge(kind, [(_y(kind, r[target]), f) for r, f in scored], (old.get("targets", {}).get(target) or {})))
        model["targets"][target] = t
    ledger.write_atomic(d / MODEL, json.dumps(model, separators=(",", ":")))
    return model


def judge(kind, scored, was):
    """Which model answers (the one with the lower error on its own past answers), how it compares with
    always saying the typical value, and whether that is good enough to act on."""
    out = {"scored": len(scored), "by": "group", "ratio": None, "cover": None, "trusted": False, "resid": [], "errors": {}}
    if not scored:
        return out
    err = {name: sum(_err(kind, y, f[name]) for y, f in scored if name in f) / max(1, sum(name in f for _, f in scored))
           for name in ("base", "group", "trees") if any(name in f for _, f in scored)}
    by = min((n for n in err if n != "base"), key=lambda n: err[n])
    resid = [y - f.get(by, f["group"]) for y, f in scored]
    half = len(resid) // 2
    out.update(by=by, errors={k: round(v, 4) for k, v in err.items()}, resid=[round(x, 3) for x in resid],
               ratio=round(err[by] / err["base"], 3) if err.get("base") else None,
               history=[round(sum(_err(kind, y, f.get(by, f["group"])) for y, f in scored[i:i + 20])
                              / max(1e-9, sum(_err(kind, y, f["base"]) for y, f in scored[i:i + 20])), 3)
                        for i in range(0, len(scored) - 19, 20)])
    if kind == "log" and half >= 15:  # does the cautious figure hold on answers newer than it was set from?
        out["cover"] = round(sum(x <= _q(resid[:half], 0.85) for x in resid[half:]) / (len(resid) - half), 3)
    good, bad = (0.85, 0.95) if kind == "log" else (0.97, 1.0)
    ok = out["ratio"] is not None and out["ratio"] <= (bad if was.get("trusted") else good)
    out["trusted"] = bool(len(scored) >= MIN_SCORED and ok and (out["cover"] is None or 0.72 <= out["cover"] <= 0.98))
    return out


def load(d, fitted_only=False):
    try:
        return json.loads((d / MODEL).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        if fitted_only:
            return None
    prior = load_prior()  # from scratch: the shipped prior answers until the project has runs of its own
    return {"runs": 0, "targets": {t: {"kind": k, "n": 0, "group": group_fit(k, [], [], prior.get(t, {})),
                                       "base": prior.get(t, {}).get("all", 0.0), "spread": prior.get(t, {}).get("spread", 1.0),
                                       **judge(k, [], {})} for t, k in TARGETS.items()}}


def predict(model, r):
    """{target: {p50, p85, by, trusted, raw}} in real units; for 'again' p50 is a probability."""
    out = {}
    for target, t in model["targets"].items():
        raw = _raw(target, t, r)
        by = t["by"] if t["by"] in raw else "group"
        res = t.get("resid") or []
        wide = _q(res, 0.85) if len(res) >= 20 else t.get("spread", 1.0)
        out[target] = {"p50": round(_back(t["kind"], raw[by]), 3), "by": by, "trusted": t["trusted"],
                       "p85": round(_back(t["kind"], raw[by] + (max(0, wide) if t["kind"] == "log" else 0)), 3),
                       "raw": {k: round(v, 4) for k, v in raw.items()}}
    return out


# ---- the loop: launch, stop, refit ----

def explore(task):
    """One launch in ten ignores the estimates (fixed order), so the studio keeps measuring
    what the fixed rules would have done and a prediction cannot simply fulfil itself."""
    return task is not None and int(task) % EXPLORE == 0


def workflow_profile(d, mode=None):
    import codex_adapter
    project = d.resolve().parents[1]
    agents = project / "AGENTS.md"
    if not mode:
        mode = codex_adapter.project_mode(codex_adapter.read(agents)) if agents.is_file() else "studio"
    review = "major" if codex_adapter.major_review(project) else "all"
    return "/".join((mode, codex_adapter.verification_mode(project), review))


def calibrate_minutes(prediction, runs, features):
    """Calibrate the upper quantile on past launch errors without changing median-based scheduling.

    A profile records the instructions at launch. Never relabel older work with today's policy.
    Pool roles within the same model and profile until a role has its own sample.
    """
    if not features.get("model") or not features.get("profile"):
        return
    pooled, role = [], []
    for r in reversed(runs):
        if r.get("profile") != features["profile"] or r.get("model") != features["model"]:
            continue
        said = r.get("forecast")
        if not said or not said[0] or not r.get("minutes"):
            continue
        error = r["minutes"] / said[0]
        if len(pooled) < 80:
            pooled.append(error)
        if r["role"] == features["role"]:
            role.append(error)
            if len(role) == 60:
                break
    sample = role if len(role) >= 20 else pooled
    if len(sample) >= 20:
        # Early returns over-represent short runs while longer jobs are still in flight.
        # Use the finite-sample upper rank and retain ten observations' worth of the
        # broader forecast, gradually reducing its influence as the profile fills.
        n = len(sample)
        factor = sorted(sample)[math.ceil((n + 1) * 0.85) - 1]
        local = prediction["p50"] * max(1, factor)
        prediction["p85"] = round((n * local + 10 * prediction["p85"]) / (n + 10), 3)
        prediction["calibration"] = {"scope": "role" if sample is role else "profile", "n": len(sample)}


def at_launch(d, role, model_name, brief, mode=None):
    """Called by the launch hook: the prediction that goes into the worker_start event."""
    try:
        f = brief_features(brief)
        runs = read_runs(d)
        nth = sum(1 for r in runs if r.get("task") == f["task"]) if f["task"] else 0
        r = {"role": role, "tier": tier(model_name), "model": model_name, "profile": workflow_profile(d, mode),
             **f, **task_features(ledger_view(d), f["task"], time.time(), nth)}
        p = predict(load(d), r)
        calibrate_minutes(p["minutes"], runs, r)
        return {"minutes": [p["minutes"]["p50"], p["minutes"]["p85"]], "tools": [p["tools"]["p50"], p["tools"]["p85"]],
                "again": p["again"]["p50"], "followups": p["followups"]["p50"], "trusted": p["minutes"]["trusted"],
                "profile": r["profile"], "calibration": p["minutes"].get("calibration"),
                "explore": explore(f["task"]), "raw": {k: v["raw"] for k, v in p.items()}}
    except Exception:  # an estimate never fails a launch
        return None


def refit_due(n, model):
    fitted = model.get("seen", model.get("runs", 0))
    return n - fitted >= (5 if n < 100 else 25 if n < 500 else 100)


def background_fit(d):
    """Only one return requests a fit. An abandoned request expires after ten minutes."""
    marker = d / "ledger.db.fitting"
    if marker.exists() and time.time() - marker.stat().st_mtime > 600:
        marker.unlink(missing_ok=True)
    try:
        marker.touch(exist_ok=False)
    except FileExistsError:
        return
    try:
        ledger.detach([sys.executable, str(Path(__file__).resolve()), "fit", str(d.resolve()), "--background"])
    except Exception:
        marker.unlink(missing_ok=True)
        raise


def at_stop(d, agent, role, model_name, transcript, est):
    """Called by the stop hook: append what really happened, with the answer given at launch beside it."""
    try:
        o = outcome(transcript)
        if not o:
            return
        runs = read_runs(d)
        nth = sum(1 for r in runs if r.get("task") == o["task"] and r["agent"] != agent) if o["task"] else 0
        row = {"agent": agent, "runtime": "claude", "model": model_name, "role": role, "tier": tier(model_name), **o,
               **task_features(ledger_view(d), o["task"], o["start"], nth),
               "profile": (est or {}).get("profile") or "", "forecast": (est or {}).get("minutes"),
               "pred": (est or {}).get("raw"), "explore": bool((est or {}).get("explore"))}
        with open(d / RUNS, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        n = len(runs) + int(not any(r["agent"] == agent for r in runs))
        if not OFF and refit_due(n, load(d, fitted_only=True) or {}):
            background_fit(d)
    except Exception:
        pass


def head_start(d, session_transcript):
    """First hook after the upgrade: read the project's earlier worker transcripts once, in the background."""
    try:
        if OFF or (d / RUNS).exists() or not session_transcript:
            return
        (d / RUNS).touch()
        ledger.detach([sys.executable, str(Path(__file__).resolve()), "backfill", str(d), str(Path(session_transcript).parent)])
    except OSError:
        pass


def codex_runs(d, src):
    """Only import this project's completed studio workers. Never store prompt text."""
    project = d.parent.parent.resolve()
    if not src.is_dir():
        raise ValueError("Set the session directory to CODEX_HOME/sessions")
    runs = read_runs(d)
    have = {r["agent"] for r in runs}
    rows = []
    for path in src.rglob("rollout-*.jsonl"):
        if path.stem[-36:] in have:
            continue
        try:
            with path.open(encoding="utf-8") as f:
                meta = json.loads(f.readline())["payload"]
                role = meta.get("agent_role") or ""
                if not role.startswith("game-studio-") or Path(meta["cwd"]).resolve() != project:
                    continue
                agent = meta["id"]
                if agent in have:
                    continue
                first = _ts(meta["timestamp"])
                if not first:
                    continue
                name = (meta.get("agent_path") or "").split("/")[-1]
                match = re.match(r"task[_-](\d+)(?:[_-]|$)", name)
                features = brief_features("")
                if match:
                    features["task"] = int(match[1])
                tools, end, model = 0, None, None
                for line in f:
                    event = json.loads(line)
                    item = event["payload"]
                    kind = item.get("type")
                    if event["type"] == "turn_context":
                        model = item.get("model") or model
                    elif event["type"] == "event_msg":
                        if kind == "task_started":
                            end = None
                        elif kind == "task_complete":
                            end = _ts(event["timestamp"])
                        elif kind == "user_message" and not features["task"]:
                            features = brief_features(item.get("message") or "")
                    elif event["type"] == "response_item" and kind in ("function_call", "custom_tool_call"):
                        tools += 1
                if end and end >= first:
                    rows.append(dict(agent=agent, runtime="codex", role=role[12:], model=model, tier=tier(model),
                                     start=first, end=end, minutes=max(0.05, (end-first)/60), tools=tools,
                                     tokens=None, **features))
                    have.add(agent)
        except (ValueError, KeyError, OSError, TypeError, AttributeError):
            continue  # an incomplete rollout can be read on the next pass
    view = ledger_view(d)
    with (d / RUNS).open("a", encoding="utf-8") as f:
        for r in sorted(rows, key=lambda r: r["start"]):
            nth = sum(x.get("task") == r["task"] and x["start"] < r["start"] for x in runs) if r["task"] else 0
            r.update(task_features(view, r["task"], r["start"], nth))
            f.write(json.dumps(r) + "\n")
            runs.append(r)
    if rows:
        fit(d)
    return len(rows)


def backfill(d, src):
    have = {r["agent"] for r in read_runs(d)}
    rows = []
    for path in Path(src).glob("*/subagents/agent-*.jsonl"):
        agent = path.stem[6:]
        if agent in have:
            continue
        try:
            meta = json.loads(path.with_suffix("").with_suffix(".meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        role = str(meta.get("agentType", ""))
        o = outcome(path) if role.startswith("game-studio:") else None
        if o:
            rows.append({"agent": agent, "runtime": "claude", "model": meta.get("model"), "role": role.split(":", 1)[1], "tier": tier(meta.get("model")), **o})
    rows.sort(key=lambda r: r["start"])
    view, seen = ledger_view(d), defaultdict(int)
    for r in rows:
        r.update(task_features(view, r["task"], r["start"], seen[r["task"]] if r["task"] else 0))
        seen[r["task"]] += 1
    with open(d / RUNS, "a", encoding="utf-8") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)
    fit(d)
    return len(rows)


# ---- what the ledger and the dashboard show ----

def for_tasks(d, ids):
    """Estimates for tasks that have no brief yet. The role is the one that last ran the task or its parent."""
    model, view, runs = load(d), ledger_view(d), read_runs(d)
    last, count = {}, defaultdict(int)
    for r in runs:
        if r.get("task"):
            last[r["task"]], count[r["task"]] = r, count[r["task"]] + 1
    out = {}
    profile = workflow_profile(d)
    for tid in ids:
        t = view[0].get(tid)
        near = last.get(tid) or last.get(t[4] if t else None) or {}
        r = {"role": near.get("role", "?"), "tier": near.get("tier", "?"), "rework": int(count[tid] > 0),
             "model": near.get("model"), "profile": profile,
             **{n: None for n in ("brief_len", "steps", "skills", "budget")},
             **task_features(view, tid, time.time(), count[tid])}
        if model["runs"] == 0 or not model["targets"]["minutes"].get("trees"):
            r.update(brief_len=0, steps=0, skills=0, budget=0)
        p = predict(model, r)
        calibrate_minutes(p["minutes"], runs, r)
        out[tid] = {"minutes": [p["minutes"]["p50"], p["minutes"]["p85"]], "tools": [p["tools"]["p50"], p["tools"]["p85"]],
                    "again": p["again"]["p50"], "followups": p["followups"]["p50"], "explore": explore(tid),
                    "trusted": {k: v["trusted"] for k, v in p.items()}}
    return out, model


def summary(d):
    """Everything the dashboard's learning panel shows."""
    model, runs = load(d), read_runs(d)
    recent = []
    for r in runs[-400:]:
        raw = (r.get("pred") or {}).get("minutes")
        if raw:
            t = model["targets"]["minutes"]
            recent.append({"agent": r["agent"], "role": r["role"], "task": r.get("task"), "start": r["start"],
                           "said": round(r["forecast"][0] if r.get("forecast") else math.exp(raw.get(t["by"], raw["group"])), 1),
                           "took": round(r["minutes"], 1),
                           "explore": bool(r.get("explore"))})
    targets = [{"key": k, "label": LABELS[k], "n": t["n"], "scored": t["scored"], "by": t["by"], "trusted": t["trusted"],
                "ratio": t["ratio"], "cover": t["cover"], "errors": t.get("errors", {}), "history": t.get("history", []),
                "has_trees": bool(t.get("trees"))} for k, t in model["targets"].items()]
    return {"runs": len(runs), "fitted": model.get("runs", 0), "at": model.get("at"), "targets": targets,
            "recent": recent[-40:], "need": MIN_SCORED, "one_in": EXPLORE, "explored": sum(1 for r in runs if r.get("explore")),
            "notice": None if model["targets"]["minutes"]["trusted"] else f"{NOTICE} ({len(runs)} runs so far)."}


def make_prior(d):
    """Plugin maintainers only: typical values per role from one project's runs, as the shipped prior."""
    rows = label(read_runs(d), ledger_view(d))
    out = {}
    for target, kind in TARGETS.items():
        have = [r for r in rows if r.get(target) is not None]
        ys = [_y(kind, r[target]) for r in have]
        by = defaultdict(list)
        for r, y in zip(have, ys):
            by[r["role"]].append(y)
        roles = {k: round(_centre(kind, v), 3) for k, v in by.items() if len(v) >= 20}
        out[target] = {"all": round(_centre(kind, ys), 3), "roles": roles,
                       "spread": round(_q([y - roles.get(r["role"], 0) for r, y in zip(have, ys) if r["role"] in roles], 0.85), 3)}
    return out




def main():
    import argparse
    from cli import Parser
    parser = Parser(description="Inspect, fit or import studio estimates.",
        epilog="Use show for accuracy, fit to retrain, prior for reusable JSON. "
               "Import Claude with backfill STUDIO CLAUDE_PROJECT or Codex with codex STUDIO CODEX_SESSIONS.")
    parser.add_argument("command", choices=["show","fit","prior","backfill","codex"], nargs="?", default="show")
    parser.add_argument("studio", type=Path, nargs="?", help="project/.claude/game-studio (default auto-detected)")
    parser.add_argument("source", type=Path, nargs="?", help="transcript directory for imports only")
    parser.add_argument("--background", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    cmd = args.command
    d = args.studio.resolve() if args.studio else ledger.studio_dir()
    if not d.is_dir():
        parser.error("Run ledger.py init from a configured project and use its .claude/game-studio folder")
    if cmd in ("codex", "backfill"):
        if not args.source or not args.source.is_dir():
            parser.error("Give the studio folder followed by an existing transcript directory")
    elif args.source:
        parser.error("Only backfill and codex accept a source directory")
    if cmd == "fit":
        try:
            fit(d)
        finally:
            if args.background:
                (d / "ledger.db.fitting").unlink(missing_ok=True)
    elif cmd == "backfill":
        print(backfill(d, args.source), "runs read")
    elif cmd == "codex":
        print(codex_runs(d, args.source), "runs read")
    elif cmd == "prior":
        print(json.dumps(make_prior(d), indent=1, sort_keys=True))
    else:
        s = summary(d)
        print(f"{s['runs']} runs recorded, {s['fitted']} in the last fit" + (f". {s['notice']}" if s["notice"] else ""))
        for t in s["targets"]:
            print(f"  {t['label']:18} answered by {t['by']:6} {'TRUSTED' if t['trusted'] else 'shown only':10} "
                  f"error vs typical value: {t['ratio'] if t['ratio'] is not None else 'not scored yet'}"
                  f" ({t['scored']} scored of {t['n']})" + (f", cautious figure held {t['cover']:.0%}" if t["cover"] else ""))
if __name__ == "__main__":
    from cli import run
    sys.exit(run(main))
