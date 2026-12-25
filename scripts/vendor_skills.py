#!/usr/bin/env python3
"""Re-vendor the third-party skills at the commits pinned in vendor/sources.json.

Usage: python scripts/vendor_skills.py [source ...]   (default: every source)
To update a source, change its commit in sources.json, run this, then run the tests.
Local fixes are kept in the diff named by a source's "patch" entry, relative to vendor/, with paths
from the upstream root. Record each fix there and name the file in THIRD_PARTY_NOTICES.md. The run
stops, and leaves vendor/ alone, when a fix no longer applies or a local change is not recorded.
"""
import glob
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "vendor"


def git(cwd, *args):
    done = subprocess.run(["git", "-c", "core.autocrlf=false", *args], cwd=cwd, capture_output=True)
    if done.returncode:
        raise SystemExit("git " + args[0] + " failed: " + done.stderr.decode(errors="replace").strip())
    return done.stdout


def build(name, src, patch, tmp):
    """Build one source in the empty folder tmp and return the finished folder."""
    tree, dest = tmp / "upstream", tmp / "built"
    tree.mkdir(parents=True)
    git(tree, "init", "-q")
    git(tree, "fetch", "-q", "--depth", "1", src["repo"], src["commit"])
    git(tree, "checkout", "-q", "FETCH_HEAD")
    if patch:
        (tmp / "local.patch").write_bytes(patch)
        try:
            git(tree, "apply", "--whitespace=nowarn", str(tmp / "local.patch"))
        except SystemExit as exc:  # upstream changed the same lines: the fix needs a fresh look
            raise SystemExit(name + ": a local fix in vendor/" + src["patch"] + " no longer applies\n" + str(exc))
    skills = dest / "skills"
    skills.mkdir(parents=True)
    for target, origin in src.get("files", {}).items():
        shutil.copyfile(tree / origin, dest / target)
    ignore = shutil.ignore_patterns(".git", *src.get("exclude", []))
    count = 0
    for pattern in src["skills"]:
        found = sorted(glob.glob(str(tree / pattern)))
        for folder in map(Path, found):
            if not (folder / "SKILL.md").is_file() or folder.name in src.get("skip", []):
                continue
            if (skills / folder.name).exists():
                raise SystemExit(name + ": duplicate skill " + folder.name)
            shutil.copytree(folder, skills / folder.name, ignore=ignore)
            count += 1
    if not count:
        raise SystemExit(name + ": no skills matched")
    for old, new in src.get("replace", []):
        hits = 0
        for doc in skills.rglob("*.md"):
            data = doc.read_bytes()
            if old.encode() in data:
                doc.write_bytes(data.replace(old.encode(), new.encode()))
                hits += 1
        if not hits:  # upstream text moved: the replacement needs a fresh look
            raise SystemExit(name + ": replacement matched nothing: " + old)
    if src.get("preface"):  # a note for every skill of the source, right after its frontmatter
        for doc in skills.glob("*/SKILL.md"):
            head, front, body = doc.read_bytes().split(b"---", 2)
            doc.write_bytes(head + b"---" + front + b"---\n\n" + src["preface"].encode() + b"\n" + body)
    return dest


def contents(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes().replace(b"\r\n", b"\n")
            for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts}


def changed(a, b):
    return {path for path in a.keys() | b.keys() if a.get(path) != b.get(path)}


def unrecorded(name, src, patch, live, built, tmp):
    """Files whose present content comes from neither the new recipe nor the committed one."""
    live, built = contents(live), contents(built)
    lost = changed(live, built)
    if not lost:
        return lost
    old = json.loads(git(ROOT, "show", "HEAD:vendor/sources.json")).get(name)
    if not old:
        return lost
    old_patch = git(ROOT, "show", "HEAD:vendor/" + old["patch"]) if "patch" in old else b""
    if (old, old_patch) == (src, patch):
        return lost
    return lost & changed(live, contents(build(name, old, old_patch, tmp)))


def vendor(name, src):
    patch = (VENDOR / src["patch"]).read_bytes().replace(b"\r\n", b"\n") if "patch" in src else b""
    with tempfile.TemporaryDirectory() as folder:
        tmp, dest = Path(folder), VENDOR / name
        built = build(name, src, patch, tmp / "new")
        if dest.exists():
            lost = unrecorded(name, src, patch, dest, built, tmp / "old")
            if lost:
                raise SystemExit(name + ": nothing replaced, these local changes are not recorded in a patch:\n  "
                                 + "\n  ".join(sorted(lost)))
            shutil.move(dest, tmp / "previous")
        try:
            shutil.move(built, dest)
        except OSError:
            if (tmp / "previous").exists():
                shutil.rmtree(dest, ignore_errors=True)
                shutil.move(tmp / "previous", dest)
            raise
        print(name, src["commit"][:8], len(list((dest / "skills").iterdir())), "skills")


def main():
    sources = json.loads((VENDOR / "sources.json").read_text(encoding="utf-8"))
    from cli import Parser
    parser = Parser(description=__doc__)
    parser.add_argument("sources", nargs="*", help="Pinned sources: " + ", ".join(sources))
    names = parser.parse_args().sources
    if set(names) - sources.keys():
        parser.error("Choose pinned source names from --help")
    for name in names or sources:
        vendor(name, sources[name])


if __name__ == "__main__":
    from cli import run
    sys.exit(run(main))
