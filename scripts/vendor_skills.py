#!/usr/bin/env python3
"""Re-vendor the third-party skills at the commits pinned in vendor/sources.json.

Usage: python scripts/vendor_skills.py [source ...]   (default: every source)
To update a source, change its commit in sources.json, run this, then run the tests.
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
    subprocess.run(["git", "-c", "core.autocrlf=false", *args], cwd=cwd, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def vendor(name, src):
    with tempfile.TemporaryDirectory() as tmp:
        git(tmp, "init", "-q")
        git(tmp, "fetch", "-q", "--depth", "1", src["repo"], src["commit"])
        git(tmp, "checkout", "-q", "FETCH_HEAD")
        dest = VENDOR / name
        if dest.exists():
            shutil.rmtree(dest)
        skills = dest / "skills"
        skills.mkdir(parents=True)
        for target, origin in src.get("files", {}).items():
            shutil.copyfile(Path(tmp) / origin, dest / target)
        ignore = shutil.ignore_patterns(".git", *src.get("exclude", []))
        count = 0
        for pattern in src["skills"]:
            found = sorted(glob.glob(str(Path(tmp) / pattern)))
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
        print(name, src["commit"][:8], count, "skills")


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
