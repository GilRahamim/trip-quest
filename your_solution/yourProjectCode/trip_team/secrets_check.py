"""Scan git-tracked text files for secrets. Exit 1 and list path:line:pattern if any."""
import re
import subprocess
import sys

from trip_team.paths import REPO_ROOT

PATTERNS = [r"sk-ant-[\w-]{20,}", r"sk-[\w]{20,}", r"AIza[\w-]{30,}", r"gh[pousr]_\w{30,}"]
_COMPILED = [(p, re.compile(p)) for p in PATTERNS]


def find_secrets(text: str) -> list:
    hits = []
    for i, line in enumerate(text.splitlines(), 1):
        for pat, rx in _COMPILED:
            if rx.search(line):
                hits.append((i, pat))
    return hits


def main() -> int:
    files = subprocess.run(
        ["git", "ls-files"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    found = False
    for rel in files:
        path = REPO_ROOT / rel
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        if b"\0" in raw:
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        for line_no, pat in find_secrets(text):
            print(f"{rel}:{line_no}:{pat}")
            found = True
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
