"""What the Help menu shows (INT-084), with no Qt in it.

- ``KEY_SHEET``: every key the app binds, by screen, for the keyboard shortcut sheet. A test
  checks it against the keys the window and its pages really bind, both ways.
- ``GUIDE_PAGES``: the user guide pages bundled with the app, so the guide opens offline.
- ``notices()``: the third-party notices that About shows, the same text as NOTICE.
- ``ISSUES_URL``: where Report a problem goes, in the browser, only when clicked.
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib.resources import files
from typing import Final

ISSUES_URL: Final = "https://github.com/venkatviswa/dataloaderpp/issues"

MAC_NOTE: Final = (
    "On a Mac, Cmd stands in for Ctrl. Each key is also named in its button's tooltip."
)


@dataclass(frozen=True)
class KeyRow:
    """One line of the shortcut sheet.

    ``owner`` is the object name of the button, page or window action that holds the keys;
    ``keys`` are Qt's portable key names, the first one shown. A row with no keys is a mouse
    action, and ``shown`` says it in words.
    """

    where: str
    what: str
    keys: tuple[str, ...] = ()
    owner: str = ""
    shown: str = ""


ANYWHERE: Final = "Anywhere"

KEY_SHEET: Final[tuple[KeyRow, ...]] = (
    KeyRow(ANYWHERE, "Go to Home", ("Ctrl+0",), "keyHome"),
    KeyRow(ANYWHERE, "Go to Import", ("Ctrl+1",), "keyStep1"),
    KeyRow(ANYWHERE, "Go to Profile", ("Ctrl+2",), "keyStep2"),
    KeyRow(ANYWHERE, "Go to Prepare", ("Ctrl+3",), "keyStep3"),
    KeyRow(ANYWHERE, "Go to Mask", ("Ctrl+4",), "keyStep4"),
    KeyRow(ANYWHERE, "Go to Map", ("Ctrl+5",), "keyStep5"),
    KeyRow(ANYWHERE, "Go to Validate", ("Ctrl+6",), "keyStep6"),
    KeyRow(ANYWHERE, "Go to Load", ("Ctrl+7",), "keyStep7"),
    KeyRow(ANYWHERE, "Next step", ("Ctrl+]",), "keyNextStep"),
    KeyRow(ANYWHERE, "Previous step", ("Ctrl+[",), "keyPreviousStep"),
    KeyRow(ANYWHERE, "Settings", ("Ctrl+,",), "keySettings"),
    KeyRow(ANYWHERE, "New workspace", ("Ctrl+N",), "keyNewWorkspace"),
    KeyRow(
        ANYWHERE,
        "Import a file (into the open workspace, or a new one)",
        ("Ctrl+I",),
        "keyQuickImport",
    ),
    KeyRow(ANYWHERE, "This list of keys", ("F1", "Ctrl+/"), "keyShortcuts"),
    KeyRow(ANYWHERE, "Quit", ("Ctrl+Q",), "keyQuit"),
    KeyRow(
        "Home",
        "Double-click a workspace, or press Enter on it, to open it",
        shown="Enter or double-click",
    ),
    KeyRow(
        "Anywhere",
        "Drop a CSV, XLSX or Parquet file on the window to import it",
        shown="Mouse",
    ),
    KeyRow("Import", "Add a filter", ("Ctrl+F",), "addFilterButton"),
    KeyRow("Import", "Clear the filters", ("Esc",), "clearFiltersButton"),
    KeyRow("Import", "Next page of rows", ("Ctrl+PgDown",), "nextButton"),
    KeyRow("Import", "Previous page of rows", ("Ctrl+PgUp",), "prevButton"),
    KeyRow("Prepare", "Undo", ("Ctrl+Z",), "undoButton"),
    KeyRow("Prepare", "Redo", ("Ctrl+Shift+Z",), "redoButton"),
    KeyRow("Prepare", "Apply the step", ("Ctrl+Return", "Ctrl+Enter"), "applyButton"),
    KeyRow("Prepare", "Cancel the step", ("Esc",), "cancelButton"),
    KeyRow("Prepare", "Save the recipe", ("Ctrl+S",), "saveButton"),
    KeyRow("Mask", "Scan the table", ("Ctrl+Return", "Ctrl+Enter"), "maskScan"),
    KeyRow("Map", "Save the mapping", ("Ctrl+S",), "mapSave"),
    KeyRow("Map", "Keep the suggestion for the picked column", ("Return", "Enter"), "mapAccept"),
    KeyRow("Validate", "Run the checks again", ("F5",), "valRun"),
    KeyRow("Load", "Show the errors of the picked job", shown="Enter or double-click"),
    KeyRow("Load", "Refresh the jobs", ("F5",), "jobsPage"),
    KeyRow("Query", "Run the query", ("Ctrl+Return", "Ctrl+Enter"), "runButton"),
    KeyRow("Query", "Cancel the query", ("Esc",), "cancelButton"),
    KeyRow("Query", "Copy the selected cells", ("Ctrl+C",), "resultsGrid"),
    KeyRow("Advisor", "Ask the Load Advisor", ("Ctrl+Return", "Ctrl+Enter"), "advGo"),
)

#: The user guide inside the app: (title, file). The files are copies of docs/, bundled so
#: the guide opens offline; a test checks they match. Other docs are not bundled.
GUIDE_PAGES: Final[tuple[tuple[str, str], ...]] = (
    ("Getting started", "GETTING_STARTED.md"),
    ("Features", "FEATURES.md"),
    ("Command line", "CLI_GUIDE.md"),
    ("Security and privacy", "SECURITY_AND_PRIVACY.md"),
)

GUIDE_NOTE: Final = (
    "That page isn't in the built-in guide. It's in the docs folder of the source repository."
)

_HELP = files("dataloaderpp.ui") / "help"


def guide_text(name: str) -> str:
    """The Markdown of one bundled guide page."""
    return (_HELP / name).read_text(encoding="utf-8")


def guide_page(target: str) -> str | None:
    """The bundled page a relative link points to, or None when it isn't bundled."""
    name = target.split("#", 1)[0].rsplit("/", 1)[-1]
    return name if any(name == page for _title, page in GUIDE_PAGES) else None


def notices() -> str:
    """The third-party notices: the same text as NOTICE at the top of the repository."""
    return (_HELP / "NOTICE").read_text(encoding="utf-8")


@dataclass(frozen=True)
class AboutFact:
    label: str
    value: str


def about_facts(version: str, python: str, qt: str, system: str) -> tuple[AboutFact, ...]:
    return (
        AboutFact("Version", version),
        AboutFact("Python", python),
        AboutFact("Qt", qt),
        AboutFact("Operating system", system),
        AboutFact("License", "Apache License 2.0"),
    )
