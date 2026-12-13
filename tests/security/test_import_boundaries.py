"""INT-001: the import-linter contracts in .importlinter catch a bad import.

The source tree is copied to a temporary folder, a bad import is planted in the copy
and lint-imports runs against the copy. The real tree is never changed.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PACKAGE = REPO / "src" / "dataloaderpp"
CONFIG = REPO / ".importlinter"

PLANTS = [
    ("core", "import PySide6\n"),
    ("core", "import httpx\n"),
    ("core", "from dataloaderpp import infrastructure\n"),
    ("engines", "from dataloaderpp import application\n"),
    ("application", "from dataloaderpp.connectors import salesforce\n"),
    ("connectors/salesforce", "from dataloaderpp import engines\n"),
    ("infrastructure", "import PySide6\n"),
    ("cli", "import PySide6.QtWidgets\n"),
    ("cli", "from dataloaderpp import ui\n"),
    ("ui", "from dataloaderpp import infrastructure\n"),
]


def _lint_imports() -> str:
    found = shutil.which("lint-imports", path=str(Path(sys.executable).parent))
    assert found is not None, "lint-imports is not installed next to this Python"
    return found


def _copy_tree(tmp_path: Path) -> Path:
    assert PACKAGE.is_dir(), "src/dataloaderpp is missing"
    assert CONFIG.is_file(), ".importlinter is missing"
    shutil.copytree(PACKAGE, tmp_path / "src" / "dataloaderpp")
    shutil.copy(CONFIG, tmp_path / ".importlinter")
    return tmp_path


def _run(root: Path) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(root / "src")
    return subprocess.run(  # noqa: S603  # import-linter from this environment, on a temp copy
        [_lint_imports(), "--config", str(root / ".importlinter"), "--no-cache"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_clean_tree_keeps_the_contracts(tmp_path: Path) -> None:
    result = _run(_copy_tree(tmp_path))
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(("layer", "line"), PLANTS)
def test_planted_bad_import_breaks_a_contract(tmp_path: Path, layer: str, line: str) -> None:
    root = _copy_tree(tmp_path)
    planted = root / "src" / "dataloaderpp" / layer / "_planted.py"
    planted.write_text(line, encoding="utf-8")
    result = _run(root)
    assert result.returncode != 0, result.stdout
    assert "BROKEN" in result.stdout
