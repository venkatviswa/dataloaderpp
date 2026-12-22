"""INT-048, GUI-02, GUI-03: static rules for the GUI test layer. Runs without PySide6."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
GUI_TEST_DIRS = (ROOT / "tests" / "gui", ROOT / "tests" / "e2e")
UI_PACKAGE = ROOT / "src" / "dataloaderpp" / "ui"
GATE = ROOT / ".github" / "workflows" / "gate.yml"
MODEL_BASES = re.compile(
    r"^Q(Abstract(Item|Table|List)|Identity|SortFilter|Transpose|Concatenate|StandardItem)"
    r"(Proxy)?Model$"
)
_FIXED_WAITS = re.compile(r"\btime\.sleep\(|\bsleep\(|\bqWait\(|\bqSleep\(|\bqtbot\.wait\(")


def _python_files(folders: tuple[Path, ...]) -> list[Path]:
    return sorted(p for folder in folders if folder.is_dir() for p in folder.rglob("*.py"))


def fixed_waits(source: str) -> list[int]:
    """Line numbers that wait on time rather than on a signal or condition."""
    return [n for n, line in enumerate(source.splitlines(), 1) if _FIXED_WAITS.search(line)]


def model_classes(source: str) -> list[str]:
    """Names of classes in ``source`` that subclass a Qt item model."""
    names = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef):
            bases = [
                b.attr if isinstance(b, ast.Attribute) else getattr(b, "id", "") for b in node.bases
            ]
            if any(MODEL_BASES.match(base) for base in bases):
                names.append(node.name)
    return names


def test_fixed_waits_are_found() -> None:
    assert fixed_waits(
        "qtbot.waitUntil(ok)\nqtbot.waitSignal(s)\ntime.sleep(1)\nQTest.qWait(5)\n"
    ) == [3, 4]
    assert fixed_waits("qtbot.wait(100)\n") == [1]


def test_gui_tests_never_wait_on_time() -> None:
    found = {
        str(path.relative_to(ROOT)): fixed_waits(path.read_text(encoding="utf-8"))
        for path in _python_files(GUI_TEST_DIRS)
    }
    assert {path: lines for path, lines in found.items() if lines} == {}


def test_model_classes_are_found() -> None:
    source = (
        "from PySide6 import QtCore\n"
        "class Tree(QAbstractItemModel): ...\n"
        "class Proxy(QtCore.QSortFilterProxyModel): ...\n"
        "class Plain(QObject): ...\n"
    )
    assert model_classes(source) == ["Tree", "Proxy"]


def test_every_ui_model_has_a_model_test() -> None:
    tests = "\n".join(
        p.read_text(encoding="utf-8")
        for p in _python_files(GUI_TEST_DIRS)
        if "qtmodeltester" in p.read_text(encoding="utf-8")
    )
    missing = [
        name
        for path in _python_files((UI_PACKAGE,))
        for name in model_classes(path.read_text(encoding="utf-8"))
        if not re.search(rf"\b{name}\b", tests)
    ]
    assert missing == []


def test_the_app_never_sets_the_offscreen_platform() -> None:
    sources = [
        *_python_files((ROOT / "src",)),
        *(p for d in ("spikes", "packaging") for p in sorted((ROOT / d).rglob("*.spec"))),
    ]
    assert [
        str(p.relative_to(ROOT))
        for p in sources
        if "QT_QPA_PLATFORM" in p.read_text(encoding="utf-8")
    ] == []


def _jobs() -> dict[str, dict[str, object]]:
    workflow = yaml.safe_load(GATE.read_text(encoding="utf-8"))
    jobs = workflow["jobs"]
    assert isinstance(jobs, dict)
    return jobs


def test_offscreen_is_set_only_in_the_linux_full_gate_job() -> None:
    jobs = _jobs()
    offscreen = [name for name, job in jobs.items() if "QT_QPA_PLATFORM" in yaml.safe_dump(job)]
    assert offscreen == ["linux"]
    job = jobs["linux"]
    # The screenshot baselines (GUI-06) are drawn with the system FreeType, so the reference
    # job stays on one Ubuntu release: ubuntu-latest moved to 26.04 and changed every screen.
    assert job["runs-on"] == "ubuntu-24.04"
    assert job["env"] == {"QT_QPA_PLATFORM": "offscreen"}
    assert "QT_QPA_PLATFORM" not in yaml.safe_dump(
        yaml.safe_load(GATE.read_text(encoding="utf-8")).get("env", {})
    )


def test_the_linux_full_gate_installs_the_gui_extra() -> None:
    steps = yaml.safe_dump(_jobs()["linux"]["steps"])
    assert "uv sync --frozen --extra gui" in steps
