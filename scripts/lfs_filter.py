"""Selective Git LFS smudge filter and on-demand hydration for linked Studio worktrees."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys


LFS_MAGIC = b"version https://git-lfs.github.com/spec/v1\n"
FULL_ENV = "GAME_STUDIO_FULL_LFS"
_EOF = object()


def find_checkout(cwd: Path | None = None) -> tuple[Path | None, Path | None, bool]:
    """Return (worktree_root, primary_root, is_linked_worktree)."""
    cur = (cwd or Path.cwd()).resolve()
    for candidate in (cur, *cur.parents):
        dot_git = candidate / ".git"
        if dot_git.is_dir():
            return candidate, candidate, False
        if dot_git.is_file():
            try:
                first = dot_git.read_text(encoding="utf-8", errors="replace").splitlines()[0].strip()
            except (OSError, IndexError):
                return candidate, None, True
            if not first.lower().startswith("gitdir:"):
                return candidate, None, True
            raw_gitdir = first[7:].strip()
            gitdir = Path(raw_gitdir)
            if not gitdir.is_absolute():
                gitdir = (candidate / gitdir).resolve()
            else:
                gitdir = gitdir.resolve()
            commondir_file = gitdir / "commondir"
            if commondir_file.is_file():
                rel_common = commondir_file.read_text(encoding="utf-8", errors="replace").strip()
                common_git = (gitdir / rel_common).resolve()
            else:
                common_git = gitdir
            return candidate, common_git.parent, True
    return None, None, False


def _read_setting(primary: Path, key: str) -> str:
    pattern = rf"^\s*-\s*`?{re.escape(key)}`?(?:\s*:\s*|\s+)`?([^`\r\n]+?)`?\s*$"
    for rel in (".claude/game-studio/project.md", "project.md"):
        cfg = primary / rel
        if cfg.is_file():
            text = cfg.read_text(encoding="utf-8", errors="replace")
            match = re.search(pattern, text, re.M)
            if match:
                return match.group(1).strip()
    return ""


def normalize_prefix(raw: str) -> str:
    clean = raw.strip().replace("\\", "/")
    while clean.startswith("./"):
        clean = clean[2:]
    return clean.strip("/")


def skip_prefixes(primary: Path | None) -> list[str]:
    if not primary:
        return []
    raw = _read_setting(primary, "worktree_lfs_skip")
    if not raw:
        return []
    out = []
    for token in raw.split():
        norm = normalize_prefix(token)
        if norm and norm not in out:
            out.append(norm)
    return out


def is_skipped(relpath: str, prefixes: list[str]) -> bool:
    rel = relpath.replace("\\", "/").lstrip("/")
    while rel.startswith("./"):
        rel = rel[2:]
    return any(rel == pref or rel.startswith(pref + "/") for pref in prefixes)


def prefixes_overlap(owned_paths: list[str] | tuple[str, ...], prefixes: list[str]) -> list[str]:
    """Return owned path specs that overlap any skipped LFS prefix."""
    if not prefixes:
        return []
    matched = []
    for raw in owned_paths:
        norm = normalize_prefix(raw)
        if not norm:
            continue
        if any(norm == pref or norm.startswith(pref + "/") or pref.startswith(norm + "/") for pref in prefixes):
            if norm not in matched:
                matched.append(norm)
    return matched


def _read_exact(stream, count: int) -> bytes:
    buf = bytearray()
    while len(buf) < count:
        chunk = stream.read(count - len(buf))
        if not chunk:
            break
        buf.extend(chunk)
    return bytes(buf)


def _read_pkt(stream):
    hdr = _read_exact(stream, 4)
    if not hdr:
        return _EOF
    if len(hdr) < 4:
        raise RuntimeError("Truncated pkt-line header")
    if hdr == b"0000":
        return None
    size = int(hdr.decode("ascii"), 16)
    if size <= 4:
        return b""
    payload = _read_exact(stream, size - 4)
    if len(payload) != size - 4:
        raise RuntimeError("Truncated pkt-line payload")
    return payload


def _write_pkt(stream, payload: bytes) -> None:
    stream.write(f"{len(payload) + 4:04x}".encode("ascii"))
    stream.write(payload)


def _write_flush(stream) -> None:
    stream.write(b"0000")


def _read_section(stream) -> list[bytes] | object:
    first = _read_pkt(stream)
    if first is _EOF:
        return _EOF
    if first is None:
        return []
    packets = [first]
    while True:
        pkt = _read_pkt(stream)
        if pkt is None:
            return packets
        if pkt is _EOF:
            raise RuntimeError("Unexpected EOF inside pkt-line section")
        packets.append(pkt)


def run_smudge(filepath: str) -> int:
    if os.environ.get(FULL_ENV) != "1":
        _, primary, is_linked = find_checkout()
        if is_linked:
            prefixes = skip_prefixes(primary)
            if prefixes and is_skipped(filepath, prefixes):
                while True:
                    chunk = sys.stdin.buffer.read(65536)
                    if not chunk:
                        break
                    sys.stdout.buffer.write(chunk)
                sys.stdout.buffer.flush()
                return 0
    return subprocess.run(["git-lfs", "smudge", "--", filepath]).returncode


def run_process() -> int:
    if os.environ.get(FULL_ENV) == "1":
        return subprocess.run(["git-lfs", "filter-process"]).returncode
    _, primary, is_linked = find_checkout()
    prefixes = skip_prefixes(primary) if is_linked else []
    if not is_linked or not prefixes:
        return subprocess.run(["git-lfs", "filter-process"]).returncode

    git_in = sys.stdin.buffer
    git_out = sys.stdout.buffer

    hello = _read_section(git_in)
    if hello is _EOF:
        return 0
    if b"git-filter-client\n" not in hello or b"version=2\n" not in hello:
        raise RuntimeError(f"Unsupported git filter handshake: {hello!r}")
    _write_pkt(git_out, b"git-filter-server\n")
    _write_pkt(git_out, b"version=2\n")
    _write_flush(git_out)
    git_out.flush()

    caps = _read_section(git_in)
    if caps is _EOF:
        return 0
    for cap in (b"capability=clean\n", b"capability=smudge\n"):
        if cap in caps:
            _write_pkt(git_out, cap)
    _write_flush(git_out)
    git_out.flush()

    child: subprocess.Popen | None = None

    def get_child() -> subprocess.Popen:
        nonlocal child
        if child is not None:
            return child
        proc = subprocess.Popen(["git-lfs", "filter-process"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        assert proc.stdin is not None and proc.stdout is not None
        _write_pkt(proc.stdin, b"git-filter-client\n")
        _write_pkt(proc.stdin, b"version=2\n")
        _write_flush(proc.stdin)
        proc.stdin.flush()
        srv_hello = _read_section(proc.stdout)
        if srv_hello is _EOF or b"git-filter-server\n" not in srv_hello:
            raise RuntimeError("git-lfs filter-process handshake failed")
        _write_pkt(proc.stdin, b"capability=clean\n")
        _write_pkt(proc.stdin, b"capability=smudge\n")
        _write_flush(proc.stdin)
        proc.stdin.flush()
        srv_caps = _read_section(proc.stdout)
        if srv_caps is _EOF:
            raise RuntimeError("git-lfs filter-process capabilities failed")
        child = proc
        return proc

    try:
        while True:
            headers = _read_section(git_in)
            if headers is _EOF:
                return 0
            if not headers:
                continue
            cmd = ""
            pathname = ""
            for pkt in headers:
                line = pkt.decode("utf-8", errors="replace").rstrip("\n")
                if line.startswith("command="):
                    cmd = line[8:]
                elif line.startswith("pathname="):
                    pathname = line[9:]

            if cmd == "smudge" and is_skipped(pathname, prefixes):
                chunks = _read_section(git_in)
                if chunks is _EOF:
                    raise RuntimeError("Unexpected EOF reading smudge payload")
                _write_pkt(git_out, b"status=success\n")
                _write_flush(git_out)
                for chunk in chunks:
                    _write_pkt(git_out, chunk)
                _write_flush(git_out)
                _write_flush(git_out)
                git_out.flush()
                continue

            proc = get_child()
            assert proc.stdin is not None and proc.stdout is not None
            for pkt in headers:
                _write_pkt(proc.stdin, pkt)
            _write_flush(proc.stdin)
            while True:
                chunk = _read_pkt(git_in)
                if chunk is None:
                    break
                if chunk is _EOF:
                    raise RuntimeError("Unexpected EOF forwarding filter payload")
                _write_pkt(proc.stdin, chunk)
            _write_flush(proc.stdin)
            proc.stdin.flush()

            resp_headers = _read_section(proc.stdout)
            if resp_headers is _EOF:
                raise RuntimeError("Unexpected EOF from git-lfs filter-process")
            status = ""
            for pkt in resp_headers:
                line = pkt.decode("utf-8", errors="replace").rstrip("\n")
                if line.startswith("status="):
                    status = line[7:]
                _write_pkt(git_out, pkt)
            _write_flush(git_out)

            if status == "success":
                while True:
                    chunk = _read_pkt(proc.stdout)
                    if chunk is None:
                        break
                    if chunk is _EOF:
                        raise RuntimeError("Unexpected EOF streaming smudged output")
                    _write_pkt(git_out, chunk)
                _write_flush(git_out)
                trailing = _read_section(proc.stdout)
                if trailing is _EOF:
                    raise RuntimeError("Unexpected EOF reading trailing filter status")
                for pkt in trailing:
                    _write_pkt(git_out, pkt)
                _write_flush(git_out)
            git_out.flush()
    finally:
        if child is not None:
            try:
                if child.stdin:
                    child.stdin.close()
                child.wait(timeout=10)
            except Exception:
                child.kill()


def is_lfs_pointer(path: Path) -> bool:
    try:
        st = path.lstat()
        if not (40 < st.st_size < 1024) or (getattr(st, "st_file_attributes", 0) & 0x400):
            return False
        if not path.is_file() or path.is_symlink():
            return False
        with path.open("rb") as fh:
            head = fh.read(len(LFS_MAGIC))
        return head == LFS_MAGIC
    except OSError:
        return False


def hydrate_lfs(tree: Path, rel_paths: list[str] | tuple[str, ...] = ()) -> list[str]:
    """Hydrate unsmudged LFS pointer files under rel_paths (or all tracked files if empty)."""
    tree = tree.resolve()
    specs = [normalize_prefix(p) for p in rel_paths if normalize_prefix(p)]
    if rel_paths and not specs:
        return []
    cmd = ["git", "--no-optional-locks", "-C", str(tree), "ls-files", "-z"]
    if specs:
        cmd.extend(["--", *specs])
    raw = subprocess.check_output(cmd)
    tracked = [p.decode("utf-8") for p in raw.split(b"\0") if p]
    pointers = [rel for rel in tracked if is_lfs_pointer(tree / rel)]
    if not pointers:
        return []

    dirty = set()
    for diff_args in (["diff", "--no-renames", "--name-only", "-z"],
                      ["diff", "--cached", "--no-renames", "--name-only", "-z"]):
        out = subprocess.check_output(["git", "--no-optional-locks", "-C", str(tree), *diff_args])
        dirty.update(p.decode("utf-8") for p in out.split(b"\0") if p)

    targets = [rel for rel in pointers if rel not in dirty]
    if not targets:
        return []

    spec_bytes = b"\0".join(rel.encode("utf-8") for rel in targets) + b"\0"
    for rel in targets:
        (tree / rel).unlink(missing_ok=True)
    env = dict(os.environ, **{FULL_ENV: "1"})
    res = subprocess.run(
        ["git", "--no-optional-locks", "-C", str(tree), "checkout", "-q",
         "--pathspec-from-file=-", "--pathspec-file-nul"],
        input=spec_bytes,
        env=env,
        capture_output=True,
    )
    if res.returncode != 0:
        subprocess.run(
            ["git", "--no-optional-locks", "-C", str(tree), "checkout", "-q",
             "--pathspec-from-file=-", "--pathspec-file-nul"],
            input=spec_bytes,
            capture_output=True,
        )
        msg = (res.stderr or res.stdout).decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"Failed to hydrate LFS files in {tree}: {msg}")
    return targets


def is_configured(project: Path) -> bool:
    cfg = project.resolve() / ".git/config"
    if not cfg.is_file():
        return False
    script = Path(__file__).resolve().as_posix()
    text = cfg.read_text(encoding="utf-8", errors="replace")
    return script in text and "--process" in text and "--smudge" in text


def ensure_configured(project: Path, python_exe: str | None = None) -> dict:
    project = project.resolve()
    if not (project / ".git").is_dir():
        return {"enabled": False, "skip": []}
    prefixes = skip_prefixes(project)
    configured = is_configured(project)
    if prefixes and configured:
        return {"enabled": True, "skip": prefixes}
    if not prefixes and not configured:
        return {"enabled": False, "skip": []}
    return configure_repo(project, python_exe=python_exe)


def configure_repo(project: Path, python_exe: str | None = None) -> dict:
    """Configure or reset the repository's local Git LFS filter according to worktree_lfs_skip."""
    project = project.resolve()
    if not (project / ".git").is_dir():
        raise ValueError(f"Expected primary repository root with .git directory: {project}")
    prefixes = skip_prefixes(project)
    script = Path(__file__).resolve().as_posix()
    cur_proc = subprocess.run(
        ["git", "-C", str(project), "config", "--local", "--get", "filter.lfs.process"],
        capture_output=True, text=True,
    ).stdout.strip()
    if prefixes:
        py = Path(python_exe or sys.executable).resolve().as_posix()
        proc_cmd = f'"{py}" -B "{script}" --process'
        smudge_cmd = f'"{py}" -B "{script}" --smudge %f'
        subprocess.check_call(["git", "-C", str(project), "config", "--local", "filter.lfs.process", proc_cmd])
        subprocess.check_call(["git", "-C", str(project), "config", "--local", "filter.lfs.smudge", smudge_cmd])
        subprocess.check_call(["git", "-C", str(project), "config", "--local", "filter.lfs.clean", "git-lfs clean -- %f"])
        subprocess.check_call(["git", "-C", str(project), "config", "--local", "filter.lfs.required", "true"])
        return {"enabled": True, "skip": prefixes, "process": proc_cmd}
    if "lfs_filter.py" in cur_proc:
        subprocess.check_call(["git", "-C", str(project), "config", "--local", "filter.lfs.process", "git-lfs filter-process"])
        subprocess.check_call(["git", "-C", str(project), "config", "--local", "filter.lfs.smudge", "git-lfs smudge -- %f"])
        subprocess.check_call(["git", "-C", str(project), "config", "--local", "filter.lfs.clean", "git-lfs clean -- %f"])
        subprocess.check_call(["git", "-C", str(project), "config", "--local", "filter.lfs.required", "true"])
    return {"enabled": False, "skip": []}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--process", action="store_true", help="Run Git long-running filter-process v2")
    group.add_argument("--smudge", metavar="FILE", help="Run single-file Git smudge filter")
    group.add_argument("--configure", metavar="PROJECT", help="Configure local Git LFS filter on primary checkout")
    group.add_argument("--hydrate", metavar="WORKTREE", help="Hydrate LFS pointer files in a worktree")
    parser.add_argument("paths", nargs="*", help="Optional relative paths to hydrate")
    args = parser.parse_args()
    if args.process:
        return run_process()
    if args.smudge is not None:
        return run_smudge(args.smudge)
    if args.configure:
        print(configure_repo(Path(args.configure)))
        return 0
    hydrated = hydrate_lfs(Path(args.hydrate), args.paths)
    print(f"Hydrated {len(hydrated)} LFS files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
