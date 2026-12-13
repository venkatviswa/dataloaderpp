"""INT-001, CLI-17: the CLI never needs PySide6.

The first test runs everywhere. The second runs in the headless CI job, which installs
the package without the `gui` extra and sets DLPP_HEADLESS=1.
"""

import importlib.util
import os
import subprocess
import sys

import pytest


def test_cli_entry_point_does_not_load_pyside6() -> None:
    code = (
        "import sys\n"
        "import dataloaderpp.cli.main\n"
        "print('loaded' if any(m.split('.')[0] == 'PySide6' for m in sys.modules) else 'clean')\n"
    )
    result = subprocess.run(  # noqa: S603  # our own interpreter with a fixed snippet
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "clean"


@pytest.mark.skipif(
    os.environ.get("DLPP_HEADLESS") != "1",
    reason="only the headless CI job installs without the gui extra (CLI-17)",
)
def test_pyside6_is_not_installed_in_the_headless_job() -> None:
    assert importlib.util.find_spec("PySide6") is None
