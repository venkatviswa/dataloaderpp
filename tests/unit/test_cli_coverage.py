"""INT-049, CLI-15: every MVP step in the workbench has a command-line or file-based path.

docs/CLI_GUIDE.md keeps the table "Every step from the command line". Each step of the
app's rail and each tool beside it has a row, and each command a row names exists in
`dlpp`, so the table can't drift from the commands.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import typer

from dataloaderpp.cli.main import build_app

GUIDE = Path(__file__).resolve().parents[2] / "docs" / "CLI_GUIDE.md"
HEADING = "## Every step from the command line"
#: The rail's six steps, the tools beside them and the setup the app does (INT-080, ENV).
MVP_STEPS = (
    "Clients and workspaces",
    "Environments and sign-in",
    "Import",
    "Profile",
    "Prepare",
    "Map",
    "Validate",
    "Load",
    "Jobs",
    "Quick Load",
    "Query",
    "Advisor",
)
#: A command in a cell: the lowercase words after `dlpp`, up to an option or the backtick.
#: Lowercase arguments may follow the command's own words; `_named` keeps only the command.
COMMAND = re.compile(r"`dlpp ([a-z]+(?: [a-z]+)*)")


def _rows() -> dict[str, str]:
    text = GUIDE.read_text(encoding="utf-8")
    assert HEADING in text, f"{GUIDE.name} has no section {HEADING!r}"
    section = text.split(HEADING, 1)[1].split("\n## ", 1)[0]
    rows: dict[str, str] = {}
    for line in section.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 3 and cells[0] not in {"Step", ""} and not set(cells[0]) <= {"-"}:
            rows[cells[0]] = cells[2]
    return rows


def _command_paths(group: Any, prefix: tuple[str, ...] = ()) -> set[tuple[str, ...]]:
    """Every command path under a group; a group is anything with ``commands``."""
    paths: set[tuple[str, ...]] = set()
    for name, command in getattr(group, "commands", {}).items():
        path = (*prefix, name)
        paths.add(path)
        paths |= _command_paths(command, path)
    return paths


def _known() -> set[tuple[str, ...]]:
    known = _command_paths(typer.main.get_command(build_app()))
    assert ("import",) in known
    return known


#: Groups that run a command of theirs when given none: `dlpp advise FILE` runs
#: `dlpp advise scenario FILE` (INT-131).
RUNS_A_DEFAULT = {("advise",): ("advise", "scenario")}


def _leaves() -> set[tuple[str, ...]]:
    """The command paths that run something, not the groups that hold them."""
    known = _known()
    leaves = {
        path for path in known if not any(other[: len(path)] == path for other in known - {path})
    }
    assert set(RUNS_A_DEFAULT.values()) <= leaves
    return leaves | set(RUNS_A_DEFAULT)


def _named(words: str, leaves: set[tuple[str, ...]]) -> tuple[str, ...] | None:
    """The command the words start with, or None when they name no runnable command.

    `dlpp import accounts.csv` names `import`; `dlpp job rerun` names none, since `job`
    alone is a group.
    """
    parts = tuple(words.split())
    for end in range(len(parts), 0, -1):
        if parts[:end] in leaves:
            return parts[:end]
    return None


def test_every_mvp_step_has_a_row() -> None:
    rows = _rows()
    assert [step for step in MVP_STEPS if step not in rows] == []


def test_every_row_names_at_least_one_command() -> None:
    assert [step for step, path in _rows().items() if not COMMAND.search(path)] == []


def test_every_command_a_row_names_exists() -> None:
    leaves = _leaves()
    missing = [
        found
        for path in _rows().values()
        for found in COMMAND.findall(path)
        if _named(found, leaves) is None
    ]
    assert missing == []


def test_a_command_that_does_not_exist_is_caught() -> None:
    leaves = _leaves()
    assert ("job", "export") in leaves
    assert COMMAND.findall("`dlpp job rerun JOB`") == ["job rerun"]
    assert _named("job rerun", leaves) is None
    assert _named("job", leaves) is None


def test_lowercase_arguments_after_a_command_are_not_read_as_its_name() -> None:
    leaves = _leaves()
    [found] = COMMAND.findall("`dlpp import accounts.csv --workspace q4`")
    assert _named(found, leaves) == ("import",)
    assert _named("job show latest", leaves) == ("job", "show")
