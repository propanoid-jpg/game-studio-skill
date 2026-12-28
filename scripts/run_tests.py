"""Run test files in separate processes, longest first."""
import argparse
import concurrent.futures
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
TIMINGS = Path(tempfile.gettempdir()) / "game-studio-test-durations.json"


RUNNING = set()


def test_environment():
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    # These tests pass Windows paths to Bash. The System32 WSL launcher can
    # shadow Git Bash even on a machine with no Linux distribution installed.
    if os.name == "nt":
        bash, git = shutil.which("bash"), shutil.which("git")
        system = os.environ.get("SystemRoot")
        if bash and git and system and Path(bash).parent == Path(system) / "System32":
            git_bin = Path(git).parent.parent / "bin"
            if (git_bin / "bash.exe").is_file():
                env["PATH"] = str(git_bin) + os.pathsep + env["PATH"]
    return env


def kill_tree(proc):
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def run_file(path, timeout, env):
    start = time.monotonic()
    options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    proc = subprocess.Popen([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(path)],
                            cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **options)
    RUNNING.add(proc)
    try:
        output, _ = proc.communicate(timeout=timeout)
        error = proc.returncode != 0
    except subprocess.TimeoutExpired:
        kill_tree(proc)
        output, _ = proc.communicate()
        output += b"\nTimed out.\n"
        error = True
    finally:
        RUNNING.discard(proc)
    return path.name, time.monotonic() - start, error, output.decode("utf-8", errors="replace")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--timeout", type=float, default=600)
    args = parser.parse_args()
    if args.workers < 1 or args.timeout <= 0:
        parser.error("workers and timeout must be positive")
    try:
        durations = json.loads(TIMINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        durations = {}
    files = sorted((ROOT / "tests").glob("test_*.py"), key=lambda p: (-durations.get(p.name, float("inf")), p.name))
    start = time.monotonic()
    env = test_environment()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(run_file, p, args.timeout, env) for p in files]
        try:
            rows = [f.result() for f in futures]
        except KeyboardInterrupt:
            # The test processes have their own group, so Ctrl+C reaches only this runner.
            pool.shutdown(wait=False, cancel_futures=True)
            for proc in list(RUNNING):
                kill_tree(proc)
            print("Interrupted. The running test files were stopped.")
            return 130
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=TIMINGS.parent, delete=False) as f:
            json.dump({name: seconds for name, seconds, failed, _ in rows if not failed}, f)
            temp = f.name
        os.replace(temp, TIMINGS)
    except OSError:
        pass
    failures = [row for row in rows if row[2]]
    for name, _, _, output in failures:
        print(f"\nFAILED {name}\n{output}")
    print(f"{len(rows) - len(failures)}/{len(rows)} files passed in {time.monotonic() - start:.1f}s")
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
