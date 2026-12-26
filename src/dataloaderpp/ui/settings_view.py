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
from dataloaderpp.core.workspace import Retention, StrictStorage, VolumeStatus, Workspace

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


# Board 44 (Venkat's yes, Dec 26): the Privacy and storage card and the job data delete.

DELETE_JOB_DATA: Final = "Delete job data at Salesforce after results are saved"
#: How the Load step's settings line starts when a strict workspace locks the delete on.
_LOCKED_PREFIX: Final = f"{DELETE_JOB_DATA}: on and locked, "


def locked_delete_note(line: str) -> str | None:
    """Board 44: the note under the locked, ticked delete box in the Load step's settings
    ("On and locked: Accounts is a strict workspace."), when ``line`` is the locked delete
    line; None for any other settings line, which stays a line of text."""
    if not line.startswith(_LOCKED_PREFIX):
        return None
    return f"On and locked: {line.removeprefix(_LOCKED_PREFIX)}"


DELETE_JOB_DATA_NOTE: Final = (
    "Off by default. When on, each finished Bulk job is deleted at Salesforce once its "
    "success, failure and unprocessed files are on this computer. Strict workspaces always "
    "delete, query jobs too, whatever this says."
)
_DISK_ON_NOTE: Final = (
    "Strict workspaces open only on a disk that macOS or Windows says is encrypted. "
    "If it can't say, that counts as not encrypted."
)
_CANT_TELL_NOTE: Final = (
    "Strict workspaces won't open here. This shows on Linux and when the check can't run; "
    "it counts as not encrypted."
)


def _disk_tool(platform: str) -> tuple[str, str]:
    """The operating system's disk encryption and where it is turned on."""
    if platform == "win32":
        return "BitLocker", "Windows Settings"
    return "FileVault", "System Settings"


def _keychain(platform: str) -> str:
    if platform == "darwin":
        return "this computer's keychain"
    if platform == "win32":
        return "Windows Credential Manager"
    return "this computer's keyring"


def disk_fact(status: VolumeStatus, platform: str) -> Fact:
    """The disk encryption line, checked for the data folder's disk."""
    tool, where = _disk_tool(platform)
    if status is VolumeStatus.ENCRYPTED and platform in {"darwin", "win32"}:
        return Fact("Disk encryption", f"{tool} is on, for the data folder's disk", _DISK_ON_NOTE)
    if status is VolumeStatus.NOT_ENCRYPTED and platform in {"darwin", "win32"}:
        return Fact(
            "Disk encryption",
            f"{tool} is off",
            f"Strict workspaces won't open here. Turn {tool} on in {where}, or turn strict "
            "privacy off for the workspace.",
        )
    return Fact("Disk encryption", "Can't tell", _CANT_TELL_NOTE)


def privacy_facts(storage: StrictStorage, platform: str) -> tuple[Fact, ...]:
    """The rest of the Privacy and storage card, after the disk line."""
    if storage.sealed == 0 and storage.waiting == 0:
        strict = "None for this client"
    else:
        strict = f"{storage.sealed:,} sealed"
        if storage.waiting:
            strict += f", {storage.waiting:,} waiting to seal on next use"
        strict += ", for this client"
    return (
        Fact(
            "Strict workspaces",
            strict,
            "Raw files, masked tables, results and user-match files are stored encrypted. "
            "Opened copies are cleared when a workspace closes.",
        ),
        Fact(
            "Workspace keys",
            f"Kept in {_keychain(platform)}, one per strict workspace",
            "No copy is kept anywhere else. If the entry is lost, that workspace's stored "
            "files can't be opened.",
        ),
        Fact("Not encrypted yet", "Recipes and mappings stay plain in every workspace."),
    )
