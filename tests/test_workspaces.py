"""Real Git, SQLite and worker profiles. Only the T3 transport is simulated."""
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import codex_adapter as studio
import dispatch
import ledger
import t3_adapter as t3
import workspace as w


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    root = (tmp_path / "game project").resolve()
    d = root / ".claude/game-studio"
    d.mkdir(parents=True)
    monkeypatch.setenv("GAME_STUDIO_DIR", str(d))
    monkeypatch.setenv("GAME_STUDIO_TEST_HARNESS", "codex")
    monkeypatch.setattr(ledger, "_me", [])
    monkeypatch.setattr(ledger, "_studio", [])
    (root / "AGENTS.md").write_text(studio.HYBRID)
    (root / ".gitignore").write_text(".validation/\n")
    config = d / "project.md"
    config.write_text("Workers (<max_workers>): 4\n- `worker_workspace` `worktree`\n")
    w.git(root, "init", "-q", "-b", "main")
    w.git(root, "config", "user.name", "Test")
    w.git(root, "config", "user.email", "test@example.invalid")
    con = ledger.connect(d)
    con.execute("INSERT INTO rows(key,title) VALUES('R','Road')")
    for i in range(3):
        ledger.add_task(con, f"Repair gate {i}", "R", checks=["The repaired gate opens correctly"])
    ledger.dump(con, d)
    w.git(root, "add", ".")
    w.git(root, "commit", "-qm", "Base")
    try:
        yield root, con
    finally:
        con.close()


def task(root, number, *owned, **options):
    path = root.parent / f"brief {number}.txt"
    path.write_text(f"SKILLS: none (local check)\nCHUNK MODEL: test; complexity: medium; reason: logic\n"
                    f"LEDGER: #{number}\nLONG RUNS: none\nVERIFY: Check the gate.\n", encoding="utf-8")
    return SimpleNamespace(task=number, task_file=path, model="test", role="feature-dev",
                           project=root, own=owned, resource=[], min_free_gib=0, wait=False,
                           previous_exited=False, **options)


def launch(root, con, number, *owned, **options):
    run = ledger.set_status(con, number, "running", owner="feature-dev", execution="delegated")
    args = task(root, number, *owned, task_name=run, **options)
    msg = studio.brief(args)["message"]
    info = w.get(con, number)
    tree = Path(info["path"])
    assert str(tree) in msg
    assert not w.native_warning(con, root, number, msg)
    assert w.native_warning(con, root, number, "LEDGER: #1")
    w.enter(tree, number, run)
    return tree, run


def test_worker_check_permissions(repo):
    import run_guard
    main, con = repo
    tree, token = launch(main, con, 1, "src/")
    check = lambda cmd: run_guard.refusal(tree, cmd)
    case = 'mm --reason "check the affected case" test test_gate'
    assert not check('mm --reason "check declarations" project static --all')
    assert not check('mm --reason "review test coverage" results')
    assert not check("git apply --check .validation/7/main_candidate/change.patch")
    assert not check("rg 'cargo test' scripts")
    assert not check('mm --reason "check planned cases" batch plan.json --dry-run')
    assert not run_guard.refusal(main, case)
    assert "baseline" in check(case)
    assert "baseline" in check('M=./tools/mm/target/release/mm.exe; $M --reason "baseline" test test_gate')
    assert "baseline" in check("mm rust build --profile both")
    assert "suite" in check("$M --reason 'check modules' rust test --tools")
    assert "job wait" in check("sleep 30; tail -2 progress.log")
    assert not check("mm job wait 42")
    assert "PowerShell" in run_guard.refusal(tree, "git status && git diff", powershell=True)
    assert "PowerShell" in run_guard.refusal(tree, "rg foo src/{a,b}", powershell=True)
    assert not run_guard.refusal(tree, "rg 'a && b' src", powershell=True)
    assert not run_guard.refusal(tree, "git status && git diff")
    assert "baseline" in run_guard.refusal(main, case, str(tree))
    assert "baseline" in run_guard.refusal(main, f'cd "{tree}" && {case}')
    (tree / "extra.rs").write_text("implementation outside the hint")
    assert not check(case)
    (tree / "extra.rs").unlink()
    (tree / "src").mkdir()
    (tree / "src/test_only.rs").write_text("test")
    (tree / "src/notes.md").write_text("docs")
    assert "baseline" in check(case)
    (tree / "src/foo").write_text("change")
    assert not check(case)
    assert not check('mm --reason "exercise fixed function" rust test -p core -- feature::specific')
    assert not check("cargo test -p mm_core --test visibility_records")
    assert "suite" in check("cargo test -p mm_godot --offline --locked --lib render_bridge::")
    assert "suite" in check("mm rust test --tools")
    assert "fresh" in check(case + " --fresh")
    assert "fresh" in check("mm job start -- test test_gate --fresh")
    assert "private-cli" in check('mm --reason "compare tooling" self update --check')
    assert "director" in check("mm self update")
    assert "integration" in check('export T=1; cd .validation/7/main_candidate/rust; (cargo test -p core --test gate)')
    assert "integration" in check('cd .validation/7/main_candidate; for t in test_a test_b; do (timeout 110 python -B tools/rust_validation/$t.py); done')
    assert "suite" in check('timeout 600 bash .validation/7/scratch/prove.sh proof_final')
    assert "integration" in check('Set-Location .validation\\7\\main_candidate; cargo test --lib render_bridge::')
    w.save(tree, 1, "scoped", [], token)
    assert not check(case)
    auth = SimpleNamespace(task=1, key="wrong", allow_run=["integration"], run_reason="integrated visibility")
    with pytest.raises(ValueError, match="Wrong worktree"):
        w.authorize(main, auth)
    auth.key = token
    with pytest.raises(ValueError, match="original ledger"):
        w.authorize(tree, auth)
    w.authorize(main, auth)
    assert not check('cd .validation/7/main_candidate/rust && cargo test --test gate')
    assert "suite" in check("cargo test --workspace")
    assert "private-cli" in check("mm self update --check")
    assert "director" in check("python workspace.py authorize --task 1")
    con.execute("UPDATE worker_runs SET returned=1 WHERE task=1")
    assert "stale" in check(case)


def test_worker_baseline_grant_and_hook_delivery(repo, capsys):
    import run_guard
    import hybrid_hook
    main, con = repo
    a, _ = launch(main, con, 1, "first", allow_run=["baseline"], run_reason="measure initial latency")
    b, _ = launch(main, con, 2, "second")
    case = 'mm --reason "measure initial latency" test test_gate'
    assert not run_guard.refusal(a, case)
    assert "suite" in run_guard.refusal(a, "cargo test")
    assert "baseline" in run_guard.refusal(b, case)
    data = {"cwd": str(b), "tool_input": {"command": case}}
    capsys.readouterr()
    with pytest.raises(SystemExit):
        hybrid_hook.shell("PreToolUse", data, b)
    assert json.loads(capsys.readouterr().out)["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "baseline" in run_guard.from_hook({"cwd": str(main), "tool_input": {"cmd": case, "workdir": str(b)}}, main)
    assert "baseline" in studio.hook(SimpleNamespace(project=main), {"toolCall": {"name": "run_command",
            "args": {"CommandLine": case, "Cwd": str(b)}}})["reason"]


def test_worker_receipts_staged_before_early_removal(repo, monkeypatch):
    import migration_mm
    main, con = repo
    project = main / ".claude/game-studio/project.md"
    project.write_text(project.read_text() + "- `migration_guard` `mm`\n- `worktree_cleanup` `remove`\n")
    w.save(main, None, "enable portable checks", [".claude/game-studio/project.md"])
    tree, run = launch(main, con, 1, "src/")
    index = tree / ".validation/mm/verification.sqlite"
    index.parent.mkdir(parents=True)
    index.touch()
    (tree / "src").mkdir()
    (tree / "src/script").write_text("updated")
    tip = w.save(tree, 1, "edit", [], run)["commit"]
    def stage(root, reason, *args):
        assert index.exists() and root == main
        assert args == ("cache", "stage-worker", str(tree))
        return {"staged": 2}
    monkeypatch.setattr(migration_mm, "mm", stage)
    monkeypatch.setattr(w, "native_tree", lambda *args: False)
    out = w.returned(con, main, 1, run, tip, ready=True, evidence=["src/script"])
    assert out["worker_tests"] == {"staged": 2}
    assert out["retired"] and not tree.exists()


def test_repeat_reads_and_refill(repo):
    import run_guard
    main, con = repo
    file = main / "big.rs"
    file.write_text("x" * 9000)
    check = lambda command: run_guard.refusal(main, command, session="same")
    assert not check("Get-Content -Raw big.rs")
    assert "large file read" in check("cat big.rs")
    assert "large file read" in check("$env:PYTHONUTF8='1'\nGet-Content -Raw big.rs")
    assert not run_guard.refusal(main, "cat big.rs", session="other")
    file.write_text("small")
    assert not check("cat big.rs")
    refill = "python scripts/t3_adapter.py refill --goal 42"
    assert not check(refill)
    assert "refill" in check(refill)
    (main / ".claude/game-studio/ledger.db.hold").touch()
    assert not check(refill)


def test_companions_and_incomplete_commit(repo):
    main, con = repo
    config = main / ".claude/game-studio/project.md"
    config.write_text(config.read_text() + "- `worker_companions` `src/*.rs` `proofs.rs mm/tests/case.gd`\n")
    (main / "mm").mkdir()
    (main / "mm/project.godot").touch()
    w.save(main, None, "scope", [".claude/game-studio/project.md", "mm/project.godot"])
    tree, key = launch(main, con, 1, "src/test.rs")
    assert set(w.get(con, 1)["owned"]) == {"proofs.rs", "mm/tests/case.gd", "mm/tests/case.gd.uid", "src/test.rs"}
    (tree / "mm/tests").mkdir()
    (tree / "mm/tests/case.gd").touch()
    with pytest.raises(ValueError, match="Missing script identifier"):
        w.save(tree, 1, "incomplete", [], key)
    (tree / "mm/tests/case.gd.uid").write_text("uid://example")
    sha = w.save(tree, 1, "complete", ["mm/tests/case.gd"], key)["commit"]
    assert "mm/tests/case.gd.uid" in w.git(tree, "ls-files")
    result = w.returned(con, main, 1, key, sha + " requires probes.patch")
    assert result["blocked"] and not w.get(con, 1)["ready"] and tree.exists()
    con.execute("UPDATE worker_runs SET returned=1 WHERE task=1")
    ledger.set_status(con, 1, "queued", note="additional companion")
    again, new_run = launch(main, con, 1, resume=True)
    assert again == tree and new_run != key
    (again / "extra.rs").write_text("companion")
    w.save(again, 1, "finish", [], new_run)
    result = dispatch.returned(con, main / ".claude/game-studio", [new_run])
    assert not result.get("blocked") and w.get(con, 1)["ready"]


def test_two_workers_and_coordinator(repo):
    main, con = repo
    d = main / ".claude/game-studio"
    a, ra = launch(main, con, 1, "one file.txt")
    b, rb = launch(main, con, 2, "sub/")
    assert not (a / ".claude/game-studio/ledger.db").exists()
    with pytest.raises(SystemExit, match="worker ledger"):
        ledger.connect(a / ".claude/game-studio")
    (main / "foreign").write_text("pending")
    w.git(main, "add", "foreign")
    (main / "own").write_text("director")
    w.save(main, None, "director", ["own"])
    assert w.git(main, "diff", "--cached", "--name-only") == "foreign"
    (a / "one file.txt").write_text("first")
    (b / "sub").mkdir()
    (b / "sub/two.txt").write_text("second")
    first = w.save(a, 1, "Part one", [], ra)["commit"]
    second = w.save(b, 2, "Part two", [], rb)["commit"]
    assert w.git(main, "diff", "--cached", "--name-only") == "foreign"
    assert not (main / "one file.txt").exists()
    with pytest.raises(ValueError, match="inactive"):
        w.review(main, 1, first)
    result = dispatch.returned(con, d, [ra, rb])
    assert [x["commit"] for x in result["workspaces"]] == [first, second]
    with pytest.raises(SystemExit, match="unintegrated"):
        ledger.set_status(con, 1, "done")
    with pytest.raises(SystemExit, match="unintegrated"):
        ledger.stage(con, [1], 3, "batch")
    with pytest.raises(ValueError, match="tracked changes"):
        w.review(main, 1, first)
    w.git(main, "commit", "-qm", "Other director")
    with pytest.raises(ValueError, match="exact"):
        w.review(main, 2, first)
    w.review(main, 2, second)
    w.review(main, 1, first)
    assert (main / "one file.txt").read_text() == "first"
    assert (main / "sub/two.txt").read_text() == "second"
    assert w.git(main, "merge-base", first, "HEAD") == first
    assert w.git(main, "merge-base", second, "HEAD") == second
    assert not w.changes(main)
    ledger.set_status(con, 1, "done")
    (main / "foreign").write_text("do not snapshot")
    w.git(main, "add", "foreign")
    (main / "untouched").write_text("untracked")
    ledger.snapshot(con, d, "checkpoint")
    assert w.git(main, "diff", "--cached", "--name-only") == "foreign"
    assert w.git(main, "show", "--pretty=", "--name-only", "HEAD") == ".claude/game-studio/ledger.sql"
    assert sorted(w.changes(main)) == ["foreign", "untouched"]


def test_parallel_edits_to_one_file_merge_without_grants(repo, capsys):
    main, con = repo
    source = main / "engine.py"
    body = "first = 0\n" + "# context\n" * 12 + "last = 0\n# end\n"
    source.write_text(body)
    w.save(main, None, "base", ["engine.py"])
    source.write_text(body + "# director\n")
    a, ra = launch(main, con, 1, "engine.py")
    b, rb = launch(main, con, 2, "engine.py")
    assert "overlap" in capsys.readouterr().err
    assert (a / "engine.py").read_text() == body
    w.save(main, None, "director update", ["engine.py"])
    (a / "engine.py").write_text(body.replace("first = 0", "first = 1"))
    (b / "engine.py").write_text(body.replace("last = 0", "last = 2"))
    (a / "other.py").write_text("companion")
    first = w.save(a, 1, "first", [], ra)["commit"]
    second = w.save(b, 2, "last", [], rb)["commit"]
    dispatch.returned(con, main / ".claude/game-studio", [ra, rb])
    w.review(main, 1, first)
    w.review(main, 2, second)
    assert source.read_text() == body.replace("first = 0", "first = 1").replace("last = 0", "last = 2") + "# director\n"
    assert (main / "other.py").read_text() == "companion"


def test_ownership_and_recovery(repo):
    main, con = repo
    a, run = launch(main, con, 1, "gate/")
    for invalid in ("../bad", "/root", "C:/foo", "h/*", "dir/../foo", ".git/config"):
        with pytest.raises(ValueError):
            w.assignment(main, task(main, 2, invalid))
    with pytest.raises(ValueError, match="assignment key"):
        w.enter(a, 1, "old")
    (a / "gate").mkdir()
    (a / "gate/one").write_text("partial")
    protected = a / ".claude/game-studio/ledger.sql"
    before = protected.read_bytes()
    protected.write_text("forbidden")
    with pytest.raises(ValueError, match="ledger"):
        w.save(a, 1, "bad", [], run)
    assert not w.git(a, "diff", "--cached", "--name-only")
    protected.write_bytes(before)
    sha = w.save(a, 1, "WIP", [], run)["commit"]
    (a / "gate/two").write_text("interrupted")
    with pytest.raises(ValueError, match="Unsaved"):
        dispatch.returned(con, main / ".claude/game-studio", [run])
    ledger.set_status(con, 1, "queued", note="Confirmed exit", exited=run)
    with pytest.raises(ValueError, match="inactive"):
        w.save(a, 1, "late", [], run)
    same, fresh = launch(main, con, 1, "gate/", resume=True)
    assert fresh != run and same == a and w.head(same) == sha
    assert (same / "gate/two").read_text() == "interrupted"
    with pytest.raises(ValueError, match="assignment key"):
        w.enter(same, 1, run)
    with pytest.raises(ValueError, match="assignment key"):
        w.save(same, 1, "late predecessor", [], run)
    w.save(same, 1, "Done", [], fresh)
    dispatch.returned(con, main / ".claude/game-studio", [fresh])
    (main / "gate").mkdir()
    (main / "gate/one").write_text("a different edit")
    w.commit(main, ["gate/one"], "Conflict")
    with pytest.raises(ValueError, match="conflict"):
        w.review(main, 1, w.head(same))
    assert not (main / ".git/MERGE_HEAD").exists()


def test_ready_checks_every_commit(repo):
    main, con = repo
    a, run = launch(main, con, 1)
    extra = ".codex/game-studio/locks/slot"
    (a / extra).parent.mkdir(parents=True, exist_ok=True)
    (a / extra).write_text("forbidden")
    w.commit(a, [extra], "outside")
    (a / extra).unlink()
    w.commit(a, [extra], "undo outside")
    (a / "gate").write_text("within scope")
    w.save(a, 1, "ready", [], run)
    with pytest.raises(ValueError, match="ledger"):
        dispatch.returned(con, main / ".claude/game-studio", [run])
    assert ledger.running_count(con) == 1


def test_release_preserves_proof_and_never_forces_a_dirty_tree(repo):
    main, con = repo
    a, run = launch(main, con, 1, "gate")
    assert "locked Studio task" in w.git(main, "worktree", "list", "--porcelain")
    with pytest.raises(ValueError, match="locked"):
        w.git(main, "worktree", "remove", str(a))
    (a / "gate").write_text("worker")
    sha = w.save(a, 1, "gate", [], run)["commit"]
    proof = ".validation/task 1/proof.txt"
    (a / proof).parent.mkdir(parents=True)
    (a / proof).write_text("the proof")
    dispatch.returned(con, main / ".claude/game-studio", [run])
    result = w.review(main, 1, sha, [proof])
    saved = main / result["preserved"][0]
    assert saved.read_text() == "the proof"
    with pytest.raises(ValueError, match="accepted"):
        w.release(main, 1, sha, remove=True)
    ledger.set_status(con, 1, "done")
    (a / "dirty").write_text("new work")
    with pytest.raises(ValueError, match="Unsaved"):
        w.release(main, 1, sha, remove=True)
    (a / "dirty").unlink()
    (a / proof).write_text("updated proof")
    with pytest.raises(ValueError, match="differs"):
        w.release(main, 1, sha, remove=True)
    assert saved.read_text() == "the proof"
    (a / proof).write_text("the proof")
    (a / ".claude/game-studio/ledger.db.secret").write_text("keep")
    with pytest.raises(ValueError, match="Outside"):
        w.release(main, 1, sha, remove=True)
    (a / ".claude/game-studio/ledger.db.secret").unlink()
    w.release(main, 1, sha, remove=True)
    assert not a.exists() and saved.read_text() == "the proof"
    assert w.git(main, "merge-base", sha, "HEAD") == sha


def server(monkeypatch, main):
    rows, calls = {}, []

    def call(project, *args, **kwargs):
        if project == main.parent:
            raise ValueError("No T3 Code project matches '.'.")
        assert project == main
        if args[1] == "list":
            return [row for row in rows.values() if not row.get("parentThreadId")]
        if args[1] == "show":
            return {"thread": rows[args[2]], "messages": []}
        assert args[1] == "start"
        calls.append((args, kwargs))
        return {"threadId": "worker", "runId": "run"}
    monkeypatch.setattr(t3, "t3", call)
    return rows, calls


def test_t3_child(repo, monkeypatch):
    main, con = repo
    rows, calls = server(monkeypatch, main)
    rows["parent"] = dict(threadId="parent", projectId="project", providerInstanceId="codex",
                          status="running", worktreePath=None)
    args = task(main, 1, "gate", parent_thread="parent", provider="claude",
                allow_run=["private-cli"], run_reason="compiler mismatch")
    payload = t3.launch(main, args)
    assert "private-cli (compiler mismatch)" in payload["task"]
    assert not calls and payload["isolation"] == "worktree"
    assert "whoami reports claude" in payload["task"]
    a = main.parent / "T3 assigned path"
    w.git(main, "worktree", "add", "-qb", "t3/feature", str(a), "HEAD")
    row = rows["thread:child"] = dict(threadId="thread:child", projectId="project", parentThreadId="parent",
        title=payload["title"], providerInstanceId="claudeAgent", model="test", runCount=1, branch="t3/feature",
        latestRunId="run", status="running", worktreePath=str(a))
    t3.bind(main, SimpleNamespace(task=1, title=payload["title"], delegate_id="node:child"))
    w.enter(a, 1, payload["clientRequestId"])
    import run_guard
    assert not run_guard.refusal(a, "mm self update --check")
    assert "suite" in run_guard.refusal(a, "cargo test --workspace")
    (a / "gate").write_text("worker")
    sha = w.save(a, 1, "gate", [], payload["clientRequestId"])["commit"]
    row["status"] = "completed"
    data = dict(task=1, role=args.role, result="ready", summary=sha + " gate", evidence=["proof"], next="test")
    result = dict(taskId="node:child", childThreadId="thread:child", childRunId="run", latestTerminalRunId="run",
                  workState="result_available", status="completed", latestTerminalStatus="completed",
                  hasPendingChildRuns=False, **payload["target"])
    (main / "proof").write_text("wrong tree")
    with pytest.raises(ValueError, match="Missing"):
        t3.finish(main, 1, dict(result, summary=data))
    data["evidence"] = ["gate"]
    with pytest.raises(ValueError, match="commit"):
        t3.finish(main, 1, dict(result, summary=dict(data, summary="ready")))
    assert ledger.running_count(con) == 1
    reply = t3.finish(main, 1, dict(result, summary=data))
    assert reply["workspace"]["commit"] == sha
    assert ledger.running_count(con) == 0
    assert t3.collect(main, 1)["ok"]
    row["worktreePath"] = str(main)
    assert not t3.collect(main, 1)["ok"]
    assert not (main / "gate").exists()
    row["worktreePath"] = str(a)
    w.review(main, 1, sha)
    assert t3.collect(main, 1)["ok"]
    (a / ".validation").mkdir()
    (a / ".validation/check").write_text("extra proof")
    assert "locked Studio task" in w.git(main, "worktree", "list", "--porcelain")
    ledger.main(["check", "pass", "1", "1", "--evidence", "gate"])
    ledger.main(["done", "1", "--evidence", "gate"])
    assert "locked" not in w.git(main, "worktree", "list", "--porcelain")
    assert (main / f".validation/worktrees/1/{sha}/check").read_text() == "extra proof"
    assert a.exists()  # T3 owns removal on its own schedule.


def test_t3_cli_and_resume(repo, monkeypatch):
    main, con = repo
    rows, calls = server(monkeypatch, main)
    first = t3.launch(main, task(main, 1))
    cmd, opts = calls[0]
    assert cmd[cmd.index("--worktree") + 1] == w.head(main)
    name = cmd[cmd.index("--branch") + 1]
    a = main.parent / "worker"
    w.git(main, "worktree", "add", "-qb", name, str(a), "HEAD")
    w.enter(a, 1, first["title"].split()[-1])
    (a / "gate").write_text("checkpoint")
    sha = w.save(a, 1, "WIP", [], first["title"].split()[-1])["commit"]
    rows["worker"] = dict(threadId="worker", projectId="project", title=first["title"],
                          providerInstanceId="codex", model="test", runCount=1,
                          latestRunId="run", status="completed", worktreePath=str(a))
    partial = dict(task=1, role="feature-dev", result="partial", summary=sha, next="continue", evidence=["gate"])
    t3.collect_one(main, first, rows, partial)
    with pytest.raises(ValueError, match="Review"):
        w.review(main, 1, sha)
    ledger.set_status(con, 1, "queued", note="Resume from checkpoint")
    with pytest.raises(ValueError, match="resume"):
        t3.launch(main, task(main, 1, "gate"))
    second = t3.launch(main, task(main, 1, "gate", resume=True))
    b = main.parent / "replacement"
    w.git(main, "worktree", "add", "-qb", second["workspace"]["branch"], str(b), "HEAD")
    w.enter(b, 1, second["title"].split()[-1])
    assert (b / "gate").read_text() == "checkpoint"
    assert w.head(a) == sha and not w.changes(b)
    assert not (main / "gate").exists()
    t3.launch(main, task(main, 2, read_only=True))
    assert "--worktree" not in calls[-1][0] and "SHARED READ ONLY" in calls[-1][1]["message"]


def _make_dir_link(link_path: Path, target_path: Path):
    import os
    import subprocess
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link_path), str(target_path)],
                       check=True, capture_output=True)
    else:
        link_path.symlink_to(target_path, target_is_directory=True)


def test_release_unlinks_junctions_skips_disposable_and_retires_superseded_and_t3(repo, monkeypatch):
    main, con = repo
    (main / ".gitignore").write_text(
        ".validation/*\n!.validation/tracked/\n.tmp/\nunowned_ignored/\n__pycache__/\n*.pyc\n",
        encoding="utf-8",
    )
    (main / ".validation/tracked").mkdir(parents=True)
    (main / ".validation/tracked/keep.json").write_text("{\"ok\": true}\n", encoding="utf-8")
    (main / "assets").mkdir()
    (main / "assets/hero.png").write_text("precious-live-asset", encoding="utf-8")
    config = main / ".claude/game-studio/project.md"
    config.write_text(
        "Workers (<max_workers>): 4\n"
        "- `worker_workspace` `worktree`\n"
        "- `worktree_cleanup` `remove`\n"
        "- `worktree_disposable` `.tmp/ .validation/mm/`\n",
        encoding="utf-8",
    )
    w.git(main, "add", ".gitignore", ".validation/tracked/keep.json", "assets/hero.png",
          ".claude/game-studio/project.md")
    w.git(main, "commit", "-qm", "Track validation baseline and live asset")
    con.execute("INSERT INTO deps(task, needs) VALUES (3, 1), (3, 2)")

    rows, calls = server(monkeypatch, main)
    first = t3.launch(main, task(main, 1, "gate"))
    a = main.parent / "attempt_one"
    w.git(main, "worktree", "add", "-qb", calls[0][0][calls[0][0].index("--branch") + 1], str(a), "HEAD")
    w.enter(a, 1, first["title"].split()[-1])
    (a / "gate").write_text("checkpoint")
    sha1 = w.save(a, 1, "WIP", [], first["title"].split()[-1])["commit"]
    # Add junction pointing into main/assets and proof inside superseded Attempt 1
    (a / ".tmp/mm_state/1").mkdir(parents=True)
    _make_dir_link(a / ".tmp/mm_state/1/live_assets", main / "assets")
    (a / ".validation/1").mkdir(parents=True)
    (a / ".validation/1/attempt1.log").write_text("first-attempt-log", encoding="utf-8")
    rows["worker"] = dict(threadId="worker", projectId="project", title=first["title"],
                          providerInstanceId="codex", model="test", runCount=1,
                          latestRunId="run", status="completed", worktreePath=str(a))
    t3.collect_one(main, first, rows,
                   dict(task=1, role="feature-dev", result="partial", summary=sha1, next="continue", evidence=["gate"]))
    ledger.set_status(con, 1, "queued", note="Resume from checkpoint")

    second = t3.launch(main, task(main, 1, "gate", resume=True))
    b = main.parent / "attempt_two"
    w.git(main, "worktree", "add", "-qb", second["workspace"]["branch"], str(b), "HEAD")
    w.enter(b, 1, second["title"].split()[-1])
    (b / "gate").write_text("final-gate")
    sha2 = w.save(b, 1, "Finish gate", [], second["title"].split()[-1])["commit"]

    # Create disposable junction, disposable .validation/mm cache, __pycache__, and real proof in Attempt 2
    (b / ".tmp/mm_state/1").mkdir(parents=True)
    _make_dir_link(b / ".tmp/mm_state/1/live_assets", main / "assets")
    (b / ".validation/mm/run1").mkdir(parents=True)
    _make_dir_link(b / ".validation/mm/run1/assets_link", main / "assets")
    (b / ".validation/mm/run1/temp.txt").write_text("scratch", encoding="utf-8")
    (b / "tools/pkg/__pycache__").mkdir(parents=True)
    (b / "tools/pkg/__pycache__/helper.cpython-312.pyc").write_bytes(b"\x00\x01")
    (b / ".validation/1").mkdir(parents=True)
    (b / ".validation/1/final.log").write_text("final-proof", encoding="utf-8")

    # An unapproved link inside an ignored non-disposable dir blocks auto-retire on return and integrate, keeping b locked
    (b / "unowned_ignored").mkdir()
    _make_dir_link(b / "unowned_ignored/bad_link", main / "assets")
    rows["worker"] = dict(threadId="worker", projectId="project", title=second["title"],
                          providerInstanceId="codex", model="test", runCount=1,
                          latestRunId="run", status="completed", worktreePath=str(b))
    t3.collect_one(main, second, rows,
                   dict(task=1, role="feature-dev", result="ready", summary=sha2 + " gate",
                        next="verify", evidence=["gate"]))
    assert b.exists()  # Kept locked on return because of unowned_ignored/bad_link
    w.review(main, 1, sha2)
    assert not a.exists()  # Clean superseded Attempt 1 retired immediately on integrate!
    assert b.exists()      # Attempt 2 still kept locked because of unowned_ignored/bad_link
    with pytest.raises(ValueError, match="Directory link present"):
        w.release(main, 1, sha2, remove=True)
    w.unlink_reparse(b / "unowned_ignored/bad_link", True)
    (b / "unowned_ignored").rmdir()

    # In worktree_cleanup=remove mode, manual retry works while staged (before done)
    ledger.stage(con, [1], 3, "milestone batch")
    w.release(main, 1, sha2, remove=True)
    assert not b.exists()

    # Normal clean T3 task under worktree_cleanup=remove retires IMMEDIATELY on return, then inspects & integrates from .git!
    third = t3.launch(main, task(main, 2, "other_gate"))
    c = main.parent / "task_two_tree"
    w.git(main, "worktree", "add", "-qb", calls[-1][0][calls[-1][0].index("--branch") + 1], str(c), "HEAD")
    w.enter(c, 2, third["title"].split()[-1])
    (c / "other_gate").write_text("gate-2")
    sha3 = w.save(c, 2, "Task 2", [], third["title"].split()[-1])["commit"]
    (c / ".validation/2").mkdir(parents=True)
    (c / ".validation/2/proof2.log").write_text("task2-proof", encoding="utf-8")
    rows["worker"] = dict(threadId="worker", projectId="project", title=third["title"],
                          providerInstanceId="codex", model="test", runCount=1,
                          latestRunId="run", status="completed", worktreePath=str(c))
    ret_res = t3.collect_one(main, third, rows,
                             dict(task=2, role="feature-dev", result="ready", summary=sha3 + " other_gate",
                                  next="verify", evidence=["other_gate"]))
    assert not c.exists() and ret_res["workspace"].get("retired")
    assert (main / f".validation/worktrees/2/{sha3}/2/proof2.log").read_text(encoding="utf-8") == "task2-proof"
    assert t3.collect(main, 2)["ok"]
    inspected = w.review(main, 2)
    assert inspected["head"] == sha3 and not inspected["pending"]
    int_res = w.review(main, 2, sha3, [".validation/2/proof2.log"])
    assert (main / "other_gate").read_text(encoding="utf-8") == "gate-2"
    assert int_res["preserved"] == [f".validation/worktrees/2/{sha3}/2/proof2.log"]
    ledger.stage(con, [2], 3, "milestone batch")

    # Target of the directory junctions in main/assets is 100% intact!
    assert (main / "assets/hero.png").read_text(encoding="utf-8") == "precious-live-asset"
    # Real proof from both attempts is preserved, while .validation/mm scratch was NOT copied
    assert (main / f".validation/worktrees/1/{sha2}/1/final.log").read_text(encoding="utf-8") == "final-proof"
    assert (main / f".validation/worktrees/1/{sha1}/1/attempt1.log").read_text(encoding="utf-8") == "first-attempt-log"
    assert not (main / f".validation/worktrees/1/{sha2}/mm").exists()
    assert not w.inventory(con)


@pytest.mark.skipif(w.shutil.which("git-lfs") is None, reason="git-lfs required")
def test_worktree_lfs_skip_and_owned_hydration(repo, monkeypatch):
    main, con = repo
    monkeypatch.setattr(studio, "disk_minimum", lambda project: 1)
    w.subprocess.check_call(["git", "-C", str(main), "lfs", "install", "--local"], stdout=w.subprocess.DEVNULL)
    (main / ".gitattributes").write_text("*.bin filter=lfs diff=lfs merge=lfs -text\n", encoding="utf-8")
    p = main / ".claude/game-studio/project.md"
    p.write_text(
        p.read_text(encoding="utf-8")
        + "- `worktree_cleanup` `remove`\n"
        + "- `worktree_lfs_skip` `art_source/ art/generated/`\n",
        encoding="utf-8",
    )
    b_runtime = b"\x89PNG\r\n\x1a\n" + w.os.urandom(2048)
    b_source = b"BLENDER-v502" + w.os.urandom(4096)
    b_plate = b"\x89PNG\r\n\x1a\n" + w.os.urandom(3072)
    for rel, raw in (
        ("mm/assets/hero.bin", b_runtime),
        ("art_source/hero.bin", b_source),
        ("art_source/spec.json", b'{"rig": "hero"}\n'),
        ("art/generated/plate.bin", b_plate),
    ):
        dest = main / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
    w.git(main, "add", ".")
    w.git(main, "commit", "-qm", "Add LFS fixtures")

    # Code worker owning only gate: art_source/hero.bin and art/generated/plate.bin stay 130-byte LFS pointers!
    d = main / ".claude/game-studio"
    run1 = ledger.set_status(con, 1, "running", owner="feature-dev", execution="delegated")
    opened1 = w.open_native(main, 1, run1, SimpleNamespace(own=["gate"], read_only=False, resume=False))
    wt1 = Path(opened1["path"])
    entered1 = w.enter(wt1, 1, run1)
    assert "hydrated_lfs" not in entered1
    assert (wt1 / "mm/assets/hero.bin").read_bytes() == b_runtime
    assert (wt1 / "art_source/spec.json").read_text(encoding="utf-8") == '{"rig": "hero"}\n'
    assert w.lfs_filter.is_lfs_pointer(wt1 / "art_source/hero.bin")
    assert w.lfs_filter.is_lfs_pointer(wt1 / "art/generated/plate.bin")
    assert w.changes(wt1) == []
    (wt1 / "gate").write_text("code-ok\n", encoding="utf-8")
    sha1 = w.save(wt1, 1, "Code edit", [], run1)["commit"]
    dispatch.returned(con, d, [run1])
    w.review(main, 1, sha1)
    assert not wt1.exists()

    # Art worker owning art_source/: enter() automatically hydrates art_source/hero.bin while keeping art/generated/ skipped!
    run2 = ledger.set_status(con, 2, "running", owner="art-owner", execution="delegated")
    opened2 = w.open_native(main, 2, run2, SimpleNamespace(own=["art_source/"], read_only=False, resume=False))
    wt2 = Path(opened2["path"])
    assert w.lfs_filter.is_lfs_pointer(wt2 / "art_source/hero.bin")
    entered2 = w.enter(wt2, 2, run2)
    assert entered2.get("hydrated_lfs") == 1
    assert (wt2 / "art_source/hero.bin").read_bytes() == b_source
    assert w.lfs_filter.is_lfs_pointer(wt2 / "art/generated/plate.bin")
    assert w.changes(wt2) == []

    # Modifying hydrated LFS asset in wt2 commits via LFS clean and merges back into main smudged!
    b_source_v2 = b"BLENDER-v502-UPDATED" + w.os.urandom(5120)
    (wt2 / "art_source/hero.bin").write_bytes(b_source_v2)
    sha2 = w.save(wt2, 2, "Update hero blend", [], run2)["commit"]
    dispatch.returned(con, d, [run2])
    w.review(main, 2, sha2)
    assert not wt2.exists()
    assert (main / "art_source/hero.bin").read_bytes() == b_source_v2
    assert w.changes(main) == []
