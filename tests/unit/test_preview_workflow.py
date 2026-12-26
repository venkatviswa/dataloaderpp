"""INT-046: the preview build workflow (REL-05, RELEASE.md steps 7 to 10)."""

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "preview-build.yml"


def _load() -> dict[Any, Any]:
    data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _steps() -> str:
    return "\n".join(str(step) for step in _load()["jobs"]["build"]["steps"])


def test_runs_by_hand_on_a_version_tag_or_on_a_push_to_a_build_branch_only() -> None:
    # GitHub starts a workflow by hand only when the file is on the default branch, and main
    # isn't touched before the first tag, so a push to a build branch starts it too: the
    # foundation branch, and build/0.6.0 for the 0.6.0 hand tests.
    triggers = _load()[True]  # YAML reads the bare key `on` as True
    assert set(triggers) == {"workflow_dispatch", "push"}
    assert triggers["push"] == {
        "tags": ["v*"],
        "branches": ["build/0.1.0-foundation", "build/0.6.0"],
    }


def test_builds_each_target_on_its_own_os() -> None:
    build = _load()["jobs"]["build"]
    assert build["strategy"]["matrix"]["os"] == ["windows-latest", "macos-latest"]
    assert build["runs-on"] == "${{ matrix.os }}"


def test_reads_only_and_publishes_no_release() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert _load()["permissions"] == {"contents": "read"}
    assert "secrets." not in text
    assert "release" not in _steps().lower()
    assert "persist-credentials': False" in _steps()


def test_every_release_step_from_the_checklist_is_there() -> None:
    steps = _steps()
    assert "--group packaging" in steps
    assert "packaging/third_party_notices.py" in steps
    assert "cyclonedx1.5" in steps
    assert "packaging/dataloaderpp.spec" in steps
    assert "packaging/smoke_bundle.py" in steps
    assert "packaging/finish_preview.py" in steps
    assert "DLPP_NOTICES" in steps


def test_the_packaging_spike_workflow_is_gone() -> None:
    assert not (ROOT / ".github" / "workflows" / "spike-packaging.yml").exists()


def test_a_tag_build_stops_when_the_tag_and_the_version_differ() -> None:
    steps = _steps()
    assert "refs/tags/" in steps
    assert "GITHUB_REF_NAME#v" in steps
    assert "exit 1" in steps


def test_the_windows_console_check_needs_printed_output() -> None:
    assert 'findstr /B /C:"dlpp "' in _steps()
