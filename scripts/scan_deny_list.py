"""No-client-names scan (CLAUDE.md rule 5).

Reads the deny list from the file named by DLPP_DENY_LIST (one name per line, # for
comments), skips when the variable is unset, and matches whole words, ignoring case,
over the files git tracks (the index, so run it after `git add`). It reports the file
and line of each hit and never prints the list or the matched text.
"""

import argparse
import os
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _patterns(path: Path) -> list[re.Pattern[str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    terms = [line.strip() for line in lines if line.strip() and not line.lstrip().startswith("#")]
    return [
        re.compile(
            r"(?<!\w)" + r"\s+".join(map(re.escape, term.split())) + r"(?!\w)", re.IGNORECASE
        )
        for term in terms
    ]


def _tracked_files() -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],  # noqa: S607  # git from PATH, as every developer runs it
        cwd=REPO,
        capture_output=True,
        check=True,
    )
    return [REPO / name for name in result.stdout.decode("utf-8").split("\0") if name]


def _hits(path: Path, patterns: Sequence[re.Pattern[str]]) -> list[int]:
    try:
        data = path.read_bytes()
    except OSError:
        return []
    if b"\0" in data[:8192]:
        return []
    lines = data.decode("utf-8", errors="replace").splitlines()
    return [n for n, line in enumerate(lines, 1) if any(p.search(line) for p in patterns)]


def main(argv: Sequence[str] | None = None) -> int:
    """0 when clean or skipped, 1 on any hit, 2 when the list file cannot be read."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--files", nargs="*", type=Path, help="scan these instead of git's index")
    args = parser.parse_args(argv)
    name = os.environ.get("DLPP_DENY_LIST")
    if not name:
        print("deny-list scan skipped: DLPP_DENY_LIST is not set")
        return 0
    try:
        patterns = _patterns(Path(name))
    except OSError, UnicodeDecodeError:
        print("deny-list scan failed: the file named by DLPP_DENY_LIST cannot be read")
        return 2
    files = args.files if args.files is not None else _tracked_files()
    found = 0
    for path in files:
        for line in _hits(path, patterns):
            print(f"{path}:{line}: matches a deny-list entry")
            found += 1
    if found:
        print(f"deny-list scan failed: {found} line(s) match")
        return 1
    print(f"deny-list scan passed: {len(files)} file(s), {len(patterns)} entr(ies)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
