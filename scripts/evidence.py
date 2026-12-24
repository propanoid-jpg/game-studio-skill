#!/usr/bin/env python3
"""Reserve fresh evidence locations or inspect existing text output without changing it."""
from collections import deque
import json
from pathlib import Path
import re
import tempfile

import codex_adapter
import ledger


def short(value, limit=240, *, tail=False):
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return "..." + text[3-limit:] if tail else text[:limit-3] + "..."


def local(project, name):
    """Reject absolute, network, drive-relative and escaping paths, including junctions."""
    name = str(name).replace("\\", "/")
    if not name or name.startswith("/") or ":" in name or ".." in name.split("/"):
        raise ValueError("Expected a project-relative path")
    path = (project / name).resolve()
    # On Windows realpath may retain a device prefix if a sibling worker just
    # created an intermediate directory. Resolve again, still requiring containment.
    if not path.is_relative_to(project):
        path = (project / name).resolve()
    if path == project or not path.is_relative_to(project):
        raise ValueError("Path outside the project")
    return path


def location(project, name):
    """A path is a pointer for a reviewer. Its existence cannot prove a pass."""
    if not name:
        return "none"
    try:
        path = local(project, name)
        if path.is_file():
            return "file" if path.stat().st_size else "empty"
        if path.is_dir():
            return "folder"
        return "missing"
    except (ValueError, OSError, RuntimeError):
        return "unverified"


def reserve(project, label, stream=None, child=None):
    """mkdir is exclusive. A tool that refuses existing targets gets a new child in a private parent."""
    config = codex_adapter.project_text(project)
    match = re.search(r"(?im)^- (?:Evidence folder(?: \([^)]+\))?:|`evidence_dir`)[ \t]*`?([^`<\s]+)", config)
    base = local(project, match[1].rstrip("/") if match else "evidence")
    for part in (label, stream, child):
        if part is not None and (not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,71}", part)
                                 or part.endswith(".") or re.match(r"(?i)^(?:CON|PRN|AUX|NUL|COM\d|LPT\d)(\.|$)", part)):
            raise ValueError("Use a short name without path separators")
    if stream:
        base = local(project, (base / stream).relative_to(project))
    base.mkdir(parents=True, exist_ok=True)
    base = local(project, base.relative_to(project))
    path = Path(tempfile.mkdtemp(prefix=label + "_", dir=base))
    return ((path / child) if child else path).relative_to(project).as_posix()


MARKER = re.compile(r"\b(?:ERROR|SCRIPT ERROR|Parse Error|Failed to load script|FAIL(?:ED|URE)?|"
                    r"Traceback|FATAL|timed? out|timeout|exception)\b", re.I)


def summary(path, lines=4):
    """Scan the full log, retaining bounded diagnostic samples even when the tail looks healthy."""
    first, last = [], deque(maxlen=lines)
    markers = n = 0
    with path.open("rb") as f:
        for n, raw in enumerate(f, 1):
            if b"\0" in raw:
                raise ValueError("Expected a text log, not binary evidence")
            line = raw.decode("utf-8", errors="replace")
            match = MARKER.search(line)
            if match:
                markers += 1
                if len(first) < lines:
                    first.append((n, short(line[max(0, match.start()-80):], 260)))
            last.append((n, short(line, 260, tail=True)))
    return dict(path=str(path), lines=n, marker_lines=markers, first_markers=first,
                tail=[x for x in last if x not in first], empty=not n)


def main():
    from cli import Parser
    parser = Parser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    new = commands.add_parser("new", help="reserve an exclusive directory under the configured evidence root")
    new.add_argument("label", help="short task or run label")
    new.add_argument("--stream", help="subdirectory of the evidence root")
    new.add_argument("--child", help="return a fresh, still absent output name inside the reserved directory")
    log = commands.add_parser("summary", help="show first diagnostic lines and tail, never a pass verdict")
    log.add_argument("path", type=Path)
    log.add_argument("--lines", type=int, default=4, help="samples per section, 1 to 20")
    args = parser.parse_args()
    if args.action == "new":
        project = ledger.studio_dir().resolve().parents[1]
        print(reserve(project, args.label, args.stream, args.child))
    else:
        if not 1 <= args.lines <= 20:
            parser.error("Choose between 1 and 20 lines")
        print(json.dumps(summary(args.path, args.lines)))


if __name__ == "__main__":
    import sys
    from cli import run
    sys.exit(run(main))
