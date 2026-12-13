"""Secret scanner: find high-signal credentials before they reach a commit. Output is redacted.

Standard library only, no network. ain-kit ships a byte copy of this file in new projects as
``scripts/ain/scan_secrets.py``. Adapted from ``scan_secrets.py`` in
github.com/bashebr/ai-native-sdlc (MIT License, Copyright (c) 2026 AI-Native SDLC
contributors; see THIRD_PARTY_NOTICES.md), with Salesforce and LLM provider patterns added.

Usage:
    python scripts/ain/scan_secrets.py --staged                 # added lines in the index
    python scripts/ain/scan_secrets.py --base REV --head REV    # added lines in base...head
    python scripts/ain/scan_secrets.py --tracked                # every file git tracks
    python scripts/ain/scan_secrets.py --path FILE_OR_DIR ...   # files on disk

Allowlist: a line containing ``nosecret``, ``gitleaks:allow`` or ``pragma: allowlist secret``
is skipped; globs in ``.secretsignore`` (one per line, # comments) skip whole paths. The matched
value is never printed, in text or JSON. Exit codes: 0 clean, 1 findings, 2 usage or git error.
"""

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

DEFAULT_IGNORE = ".secretsignore"
MAX_FILE_BYTES = 2_000_000
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "dist", "build", "__pycache__"}
SUPPRESS = ("nosecret", "gitleaks:allow", "pragma: allowlist secret")
PLACEHOLDER = re.compile(
    r"(?i)(example|sample|placeholder|changeme|change_me|redacted|dummy|fake|your[_-]|"
    r"xxx+|todo|not[_-]?a[_-]?real|test[_-]?only|<[^>]*>)"
)
PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("aws-access-key-id", re.compile(r"\b(?:AKIA|ASIA|ABIA|ACCA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("github-fine-grained-pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("stripe-live-key", re.compile(r"\b(?:sk|rk)_live_[A-Za-z0-9]{16,}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("anthropic-api-key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}")),
    ("openai-api-key", re.compile(r"\bsk-(?!ant-)(?:proj-)?[A-Za-z0-9_\-]{20,}")),
    ("salesforce-access-token", re.compile(r"\b00D[0-9A-Za-z]{12,15}![0-9A-Za-z._]{40,}")),
    ("salesforce-refresh-token", re.compile(r"\b5Aep8[0-9A-Za-z._]{40,}")),
    ("sfdx-auth-url", re.compile(r"force://[^\s:@]+::[^\s@]+@\S+")),
    ("private-key-block", re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----")),
    (
        "quoted-secret-assignment",
        re.compile(
            r"(?i)\b(?:api[_-]?key|apikey|secret|client[_-]?secret|access[_-]?key|"
            r"auth[_-]?token|token|passwd|password|passphrase|private[_-]?key)\b"
            r"\s*[:=]\s*['\"]([^'\"\s]{12,})['\"]"
        ),
    ),
)

Finding = dict[str, str | int]


def scan_line(line: str) -> list[str]:
    """Names of the patterns that fire on one line. The value itself is never returned."""
    lowered = line.lower()
    if any(marker in lowered for marker in SUPPRESS):
        return []
    hits: list[str] = []
    for name, pattern in PATTERNS:
        for match in pattern.finditer(line):
            value = match.group(1) if match.lastindex else match.group(0)
            if not PLACEHOLDER.search(value):
                hits.append(name)
                break
    return hits


def load_ignore(root: Path, given: str | None) -> list[str]:
    path = Path(given) if given else root / DEFAULT_IGNORE
    if given and not path.is_file():
        raise FileNotFoundError(f"allowlist file not found: {given}")
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def ignored(name: str, globs: list[str]) -> bool:
    return any(fnmatch.fnmatch(name, g) or fnmatch.fnmatch(Path(name).name, g) for g in globs)


def _text(path: Path) -> str | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if len(data) > MAX_FILE_BYTES or b"\x00" in data[:4096]:
        return None
    return data.decode("utf-8", errors="replace")


def scan_text(name: str, text: str) -> list[Finding]:
    return [
        {"path": name, "line": number, "pattern": hit}
        for number, line in enumerate(text.splitlines(), start=1)
        for hit in scan_line(line)
    ]


def _files(paths: list[str]) -> Iterator[Path]:
    for raw in paths:
        path = Path(raw)
        if path.is_file():
            yield path
        elif path.is_dir():
            for child in sorted(path.rglob("*")):
                if child.is_file() and not SKIP_DIRS.intersection(child.parts):
                    yield child
        else:
            raise FileNotFoundError(f"path not found: {raw}")


def _git(root: Path, *args: str) -> str:
    try:
        done = subprocess.run(  # noqa: S603 - fixed git arguments, revisions passed as data
            ["git", "-C", str(root), *args],  # noqa: S607 - git from PATH
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError(f"git could not run: {error}") from error
    if done.returncode != 0:
        detail = (done.stderr or done.stdout).strip().splitlines()
        raise RuntimeError(f"git {args[0]} failed: {detail[0] if detail else 'no output'}")
    return done.stdout


def added_lines(diff: str) -> Iterator[tuple[str, int, str]]:
    """(path, line number, text) for every added line of a ``git diff -U0``."""
    path: str | None = None
    number = 0
    for line in diff.splitlines():
        if line.startswith("+++ "):
            target = line[4:].strip()
            path = None if target == "/dev/null" else target.removeprefix("b/")
        elif line.startswith("@@"):
            match = re.search(r"\+(\d+)", line)
            number = int(match.group(1)) if match else 0
        elif line.startswith("+") and path is not None:
            yield path, number, line[1:]
            number += 1


def scan_diff(root: Path, diff_args: list[str], globs: list[str]) -> list[Finding]:
    findings: list[Finding] = []
    for path, number, text in added_lines(_git(root, "diff", "-U0", "--no-color", *diff_args)):
        if not ignored(path, globs):
            findings += [{"path": path, "line": number, "pattern": h} for h in scan_line(text)]
    return findings


def run(args: argparse.Namespace) -> list[Finding]:
    root = Path(args.repo)
    globs = load_ignore(root if not args.path else Path.cwd(), args.config)
    if args.staged:
        return scan_diff(root, ["--cached"], globs)
    if args.base is not None:
        return scan_diff(root, [f"{args.base}...{args.head}"], globs)
    findings: list[Finding] = []
    if args.tracked:
        for name in _git(root, "ls-files", "-z").split("\0"):
            text = _text(root / name) if name and not ignored(name, globs) else None
            findings += scan_text(name, text) if text is not None else []
        return findings
    for path in _files(args.path):
        name = path.as_posix()
        text = None if ignored(name, globs) else _text(path)
        findings += scan_text(name, text) if text is not None else []
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scan_secrets", description="Find secrets, redacted.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--path", action="append", help="file or folder to scan (repeatable)")
    mode.add_argument("--staged", action="store_true", help="added lines in the git index")
    mode.add_argument("--base", help="added lines in base...head")
    mode.add_argument("--tracked", action="store_true", help="every file git tracks")
    parser.add_argument("--head", help="head revision, with --base")
    parser.add_argument("--repo", default=".", help="repository root (default: current folder)")
    parser.add_argument("--config", help=f"allowlist file (default: {DEFAULT_IGNORE} if present)")
    parser.add_argument("--json", action="store_true", help="print findings as JSON")
    args = parser.parse_args(argv)
    if args.base is not None and not args.head:
        parser.error("--base needs --head")
    try:
        findings = run(args)
    except (FileNotFoundError, RuntimeError) as error:
        sys.stderr.write(f"scan_secrets: {error}\n")
        return 2
    if args.json:
        sys.stdout.write(json.dumps(findings, indent=2) + "\n")
    else:
        for item in findings:
            sys.stdout.write(
                f"{item['path']}:{item['line']}  {item['pattern']}  (value redacted)\n"
            )
        sys.stdout.write(f"scan_secrets: {len(findings)} finding(s)\n")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
