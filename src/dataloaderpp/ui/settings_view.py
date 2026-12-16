"""What the Settings page says (INT-077), kept apart from Qt so it can be tested plainly.

The page shows each saved preference, grid density included (INT-075), with where its value came from (STO-04), and the
rules the loader works by as read-only facts taken from the same constants it uses.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final

from dataloaderpp.core.load_settings import LoadSettings
from dataloaderpp.core.preferences import (
    GridDensity,
    OutputFormat,
    ResolvedSetting,
    SettingSource,
    environment_variable,
)
from dataloaderpp.core.routing import DEFAULT_THRESHOLD
from dataloaderpp.core.schema import MIN_API_VERSION
from dataloaderpp.core.workspace import Retention, Workspace

NOT_KNOWN: Final = "Not known"
TEXT_SIZES: Final[tuple[float, ...]] = (0.75, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0)
TEXT_SIZE_NOTE: Final = "Takes effect the next time DataLoader++ starts"
_OUTPUTS: Final = {OutputFormat.TEXT: "Text", OutputFormat.JSON: "JSON"}
DENSITY_NOTE: Final = "Applies to every grid at once"
_DENSITIES: Final = {GridDensity.COMFORTABLE: "Comfortable", GridDensity.COMPACT: "Compact"}
_RETENTION: Final = {
    Retention.KEEP: "Keep their files",
    Retention.DELETE_ON_CLOSE: "Delete on close",
}


@dataclass(frozen=True, slots=True)
class Fact:
    """One read-only line on a card: a label, its value and an optional muted note."""

    label: str
    value: str
    note: str = ""


@dataclass(frozen=True, slots=True)
class InstallInfo:
    """What the composition root knows about this install, handed to the window."""

    version: str
    data_folder: Path | None
    preferences_file: Path | None


def source_text(key: str, resolved: ResolvedSetting) -> str:
    """Say where a setting's value came from, in words (STO-04)."""
    match resolved.source:
        case SettingSource.ENVIRONMENT:
            return f"Set by {environment_variable(key)} for this session"
        case SettingSource.FILE:
            return "Saved on this computer"
        case SettingSource.OPTION:
            return "Set on the command line"
        case _:
            return "Default"


def text_size_label(scale: float) -> str:
    return f"{round(scale * 100)}%"


def text_size_choices(current: float) -> list[float]:
    """The sizes to offer, keeping a saved value that is not one of them."""
    return sorted({*TEXT_SIZES, current})


def density_label(density: GridDensity) -> str:
    return _DENSITIES[density]


def density_choices() -> tuple[GridDensity, ...]:
    """Grid rows on the Appearance card (INT-075): comfortable first, the default."""
    return tuple(_DENSITIES)


def output_label(output: OutputFormat) -> str:
    return _OUTPUTS[output]


def output_choices() -> tuple[OutputFormat, ...]:
    return tuple(_OUTPUTS)


def loading_facts() -> tuple[Fact, ...]:
    per_job = LoadSettings.model_fields["bulk_records_per_job"].default
    return (
        Fact(
            "Bulk API above",
            f"{DEFAULT_THRESHOLD:,} records",
            "Smaller loads use REST sObject Collections, unless a plan picks the API",
        ),
        Fact(
            "Records per Bulk job",
            f"{per_job:,}",
            "A plan's load settings can set a lower number",
        ),
        Fact(
            "Salesforce API version",
            f"{MIN_API_VERSION} or newer",
            "Older API versions are never used",
        ),
    )


def workspace_facts() -> tuple[Fact, ...]:
    default = Workspace.model_fields["retention"].default
    return (
        Fact(
            "New workspaces",
            _RETENTION[default],
            "Imported files stay in the workspace folder until you delete them",
        ),
    )


def install_facts(info: InstallInfo | None) -> tuple[Fact, ...]:
    def shown(path: Path | None) -> str:
        return str(path) if path is not None else NOT_KNOWN

    if info is None:
        return (
            Fact("Version", NOT_KNOWN),
            Fact("Data folder", NOT_KNOWN),
            Fact("Preferences file", NOT_KNOWN),
        )
    return (
        Fact("Version", info.version),
        Fact("Data folder", shown(info.data_folder)),
        Fact("Preferences file", shown(info.preferences_file)),
    )
