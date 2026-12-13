"""Scope check: every file a change touches is in the intent's Files that change or Departures.

Standard library only. ain-kit ships a byte copy of this file in new projects as
``scripts/ain/check_scope.py``; ``ain close-intent`` runs the same code on the intent's
commit. Adapted from ``check_plan_sync.py`` in github.com/bashebr/ai-native-sdlc
(MIT License, Copyright (c) 2026 AI-Native SDLC contributors; see THIRD_PARTY_NOTICES.md).

Usage:
    python scripts/ain/check_scope.py --staged            [--intent INT-NNN|PATH]
    python scripts/ain/check_scope.py --commit REV        [--intent INT-NNN|PATH]
    python scripts/ain/check_scope.py --base REV [--head REV] [--intent INT-NNN|PATH]

Without ``--intent`` the one intent whose Status is "in progress" is used.
docs/, CHANGELOG.md, BUILD_PLAN.md and README.md are always allowed. An intent with no
"## Files that change" section is not checked. Exit codes: 0 in scope or not checked,
1 files out of scope, 2 usage error, 3 refused (no intent found, git failed).
"""

import argparse
import fnmatch
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ALWAYS_ALLOWED = ("docs/", "CHANGELOG.md", "BUILD_PLAN.md", "README.md")
INTENTS = Path("docs/intents")
FILES_HEADING = "Files that change"
DEPARTURES_HEADING = "Departures"
BULLET = re.compile(r"^\s*[-*]\s+(.*?)\s*$")
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
STATUS_IN_PROGRESS = re.compile(r"^- \*\*Status:\*\*\s*in progress\s*$", re.MULTILINE)
INTENT_ID = re.compile(r"^INT-\d{3,}$")
CHANGE_KIND = re.compile(r"\s*\((?:new|modified|deleted|renamed|added)\)$", re.IGNORECASE)
DEPARTURE = re.compile(r"^`([^`]+)`\s*(?::\s*(.*))?$|^([^\s:`]+)\s*(?::\s*(.*))?$")


class ScopeError(Exception):
    """The check could not run: no intent found, or git failed."""


@dataclass
class ScopeReport:
    intent: str
    checked: bool
    changed: list[str] = field(default_factory=list)
    out_of_scope: list[str] = field(default_factory=list)
    unreasoned: list[str] = field(default_factory=list)

    def problems(self) -> list[str]:
        found: list[str] = []
        for path in self.out_of_scope:
            message = f"{path} changed but isn't in Files that change or Departures"
            if path in self.unreasoned:
                message += " (its Departures line needs a reason after a colon)"
            found.append(message)
        return found


def _bullets(text: str, heading: str) -> list[str] | None:
    """Bullet texts under ``## heading``, or None when the section is missing."""
    lines = COMMENT.sub("", text).splitlines()
    try:
        start = [line.strip() for line in lines].index(f"## {heading}")
    except ValueError:
        return None
    found: list[str] = []
    for line in lines[start + 1 :]:
        if line.startswith("#"):
            break
        if match := BULLET.match(line):
            found.append(match.group(1))
    return found


def _skip(entry: str) -> bool:
    lowered = entry.lower().rstrip(".")
    return not entry or lowered == "none" or (entry.startswith("<") and entry.endswith(">"))


def manifest(text: str) -> list[str] | None:
    """Paths and globs under Files that change; None when the section is missing."""
    bullets = _bullets(text, FILES_HEADING)
    if bullets is None:
        return None
    entries: list[str] = []
    for bullet in bullets:
        entry = CHANGE_KIND.sub("", bullet.replace("`", "")).strip()
        if not _skip(entry):
            entries.append(entry)
    return entries


def _departure_lines(text: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for bullet in _bullets(text, DEPARTURES_HEADING) or []:
        if _skip(bullet) or not (match := DEPARTURE.match(bullet)):
            continue
        path = match.group(1) or match.group(3)
        reason = (match.group(2) or match.group(4) or "").strip()
        found.append((path.strip(), reason))
    return found


def departures(text: str) -> dict[str, str]:
    """Departures that give a reason: path to reason."""
    return {path: reason for path, reason in _departure_lines(text) if reason}


def departures_without_reason(text: str) -> list[str]:
    return [path for path, reason in _departure_lines(text) if not reason]


def matches(path: str, pattern: str) -> bool:
    if pattern.endswith("/"):
        return path.startswith(pattern)
    return path == pattern or fnmatch.fnmatchcase(path, pattern)


def out_of_scope(changed: list[str], text: str) -> list[str]:
    allowed = [*ALWAYS_ALLOWED, *(manifest(text) or []), *departures(text)]
    return sorted(path for path in changed if not any(matches(path, p) for p in allowed))


def _git(root: Path, *args: str) -> list[str]:
    try:
        done = subprocess.run(  # noqa: S603 - fixed git arguments, revisions passed as data
            ["git", "-C", str(root), *args],  # noqa: S607 - git from PATH
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ScopeError(f"git could not run: {error}") from error
    if done.returncode != 0:
        detail = (done.stderr or done.stdout).strip().splitlines()
        raise ScopeError(f"git {args[0]} failed: {detail[0] if detail else 'no output'}")
    return [line for line in done.stdout.splitlines() if line.strip()]


def changed_files(
    root: Path,
    *,
    staged: bool = False,
    commit: str | None = None,
    base: str | None = None,
    head: str = "HEAD",
) -> list[str]:
    """Files touched by the staged diff, one commit, or base...head. Renames count twice."""
    if staged:
        return _git(root, "diff", "--cached", "--name-only", "--no-renames")
    if commit is not None:
        return _git(
            root, "diff-tree", "--no-commit-id", "--name-only", "--no-renames", "-r", "--root",
            commit,
        )  # fmt: skip
    if base is not None:
        return _git(root, "diff", "--name-only", "--no-renames", f"{base}...{head}")
    raise ScopeError("choose --staged, --commit or --base")


def find_intent(root: Path, given: str | None) -> Path:
    """The intent.md to check: by ID, by path, or the one in progress."""
    folders = sorted(p for p in (root / INTENTS).glob("INT-*") if p.is_dir())
    if given is None:
        active = [
            p / "intent.md"
            for p in folders
            if (p / "intent.md").is_file()
            and STATUS_IN_PROGRESS.search((p / "intent.md").read_text(encoding="utf-8"))
        ]
        if len(active) != 1:
            raise ScopeError(
                f"{len(active)} intents are in progress; pass --intent INT-NNN to choose one"
            )
        return active[0]
    if INTENT_ID.match(given):
        for folder in folders:
            if folder.name == given or folder.name.startswith(f"{given}-"):
                return folder / "intent.md"
        raise ScopeError(f"no intent {given} under {INTENTS.as_posix()}/")
    path = root / given
    path = path / "intent.md" if path.is_dir() else path
    if not path.is_file():
        raise ScopeError(f"no intent file at {given}")
    return path


def check(
    root: Path,
    *,
    intent: str | None = None,
    intent_file: Path | None = None,
    staged: bool = False,
    commit: str | None = None,
    base: str | None = None,
    head: str = "HEAD",
) -> ScopeReport:
    path = intent_file or find_intent(root, intent)
    shown = path.resolve().relative_to(root.resolve()).as_posix()
    text = path.read_text(encoding="utf-8")
    if manifest(text) is None:
        return ScopeReport(intent=shown, checked=False)
    changed = changed_files(root, staged=staged, commit=commit, base=base, head=head)
    outside = out_of_scope(changed, text)
    unreasoned = [p for p in outside if p in departures_without_reason(text)]
    return ScopeReport(
        intent=shown, checked=True, changed=changed, out_of_scope=outside, unreasoned=unreasoned
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="check_scope", description="Check changed files against the intent's plan."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--staged", action="store_true", help="check the staged diff")
    mode.add_argument("--commit", help="check the files one commit touched")
    mode.add_argument("--base", help="check base...head (a pull request)")
    parser.add_argument("--head", default="HEAD", help="head revision with --base")
    parser.add_argument("--intent", help="INT-NNN or a path to intent.md")
    parser.add_argument("--root", default=".", help="repository root")
    args = parser.parse_args(argv)
    try:
        report = check(
            Path(args.root),
            intent=args.intent,
            staged=args.staged,
            commit=args.commit,
            base=args.base,
            head=args.head,
        )
    except ScopeError as error:
        sys.stderr.write(f"check_scope: {error}\n")
        return 3
    if not report.checked:
        sys.stdout.write(f"check_scope: {report.intent} has no Files that change; not checked\n")
        return 0
    for problem in report.problems():
        sys.stdout.write(f"  {problem}\n")
    count = len(report.out_of_scope)
    sys.stdout.write(
        f"check_scope: {report.intent}: {len(report.changed)} changed, {count} out of scope\n"
    )
    return 1 if count else 0


if __name__ == "__main__":
    raise SystemExit(main())
