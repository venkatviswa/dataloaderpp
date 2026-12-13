"""AC-38 two-client scan (INT-047, STO-02, STO-03, STO-09, T-23).

After a full CLI session for two clients, ``preferences.toml`` holds only the allowlisted
setting it started with, and no folder or file name under the data folder carries a
client, family, environment or workspace name.
"""

from pathlib import Path

import pytest

from dataloaderpp.cli.main import main
from dataloaderpp.core.preferences import Preferences
from dataloaderpp.infrastructure.preferences.store import PreferencesStore, preferences_path

NAMES = ("Canary Acme Holdings", "Canary Globex Retail")
FAMILY = "Canary Core CRM"
ALIASES = ("Canary Prod", "Canary UAT")
WORKSPACES = ("Canary Q4 cleanup", "Canary Loose sheet")


def test_two_client_session_leaves_preferences_clean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env = {"DLPP_DATA_DIR": str(tmp_path / "data")}
    prefs = PreferencesStore(preferences_path(env))
    prefs.save(Preferences().with_setting("cli.output", "json"))
    before = preferences_path(env).read_text(encoding="utf-8")
    chosen = tmp_path / "chosen folder"
    session = [
        *(["client", "create", name] for name in NAMES),
        *(
            ["env", "create", name, FAMILY, alias, "--type", kind]
            for name in NAMES
            for alias, kind in zip(ALIASES, ("production", "sandbox"), strict=True)
        ),
        ["env", "list", NAMES[0]],
        ["workspace", "create", WORKSPACES[0], "--client", NAMES[0]],
        ["workspace", "create", WORKSPACES[0], "--client", NAMES[1], "--path", str(chosen)],
        ["workspace", "create", WORKSPACES[1], "--unassigned"],
        ["workspace", "assign", WORKSPACES[1], "--client", NAMES[1]],
        ["workspace", "list", "--client", NAMES[1]],
        ["workspace", "archive", WORKSPACES[0], "--client", NAMES[0], "--yes"],
        ["client", "rename", NAMES[0], NAMES[0] + " Ltd"],
        ["client", "list", "--all"],
    ]
    for argv in session:
        assert main(argv, environ=env) == 0, argv
    output = capsys.readouterr().out
    assert NAMES[1] in output
    after = preferences_path(env).read_text(encoding="utf-8")
    assert after == before
    ids = [part for part in output.replace('"', " ").split() if "_" in part and len(part) > 30]
    assert ids
    for value in (*NAMES, FAMILY, *ALIASES, *WORKSPACES, str(chosen), *ids):
        assert value.casefold() not in after.casefold()
    for path in Path(env["DLPP_DATA_DIR"]).rglob("*"):
        for value in (*NAMES, FAMILY, *ALIASES, *WORKSPACES):
            for word in value.split()[1:]:
                assert word.casefold() not in path.name.casefold(), path.name
