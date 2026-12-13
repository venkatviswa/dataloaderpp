"""INT-001: scripts/check.sh runs every gate and fails when any one of them fails.

Each gate is simulated with a stub `uv` on PATH, so no real tool runs here.
"""

import os
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CHECK = REPO / "scripts" / "check.sh"
BASH = shutil.which("bash")

# One marker per gate in TEST_PLAN §3 plus the secret scan. The stub fails the gate
# whose command line contains the marker.
GATES = [
    "lock --check",
    "ruff check",
    "ruff format --check",
    "mypy",
    "lint-imports",
    "pytest",
    "coverage report",
    "check_models.py",
    "scan_deny_list.py",
    "scan_secrets.py --tracked",
    "audit",
]

STUB = textwrap.dedent(
    """\
    #!/usr/bin/env bash
    printf '%s\\n' "$*" >> "$STUB_LOG"
    if [[ -n "${STUB_FAIL:-}" && "$*" == *"$STUB_FAIL"* ]]; then
      echo "stub: failing on purpose" >&2
      exit 1
    fi
    exit 0
    """
)


def _run(tmp_path: Path, fail: str | None) -> tuple[subprocess.CompletedProcess[str], str]:
    assert CHECK.is_file(), "scripts/check.sh is missing"
    assert BASH is not None, "bash is needed to run scripts/check.sh"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "uv"
    stub.write_text(STUB, encoding="utf-8", newline="\n")
    stub.chmod(0o755)
    log = tmp_path / "calls.log"
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    env["STUB_LOG"] = str(log)
    env.pop("STUB_FAIL", None)
    if fail is not None:
        env["STUB_FAIL"] = fail
    result = subprocess.run(  # noqa: S603  # runs the repo's own gate script with a stub tool
        [BASH, str(CHECK)],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    calls = log.read_text(encoding="utf-8") if log.exists() else ""
    return result, calls


def test_all_gates_pass_and_each_one_runs(tmp_path: Path) -> None:
    result, calls = _run(tmp_path, fail=None)
    assert result.returncode == 0, result.stdout + result.stderr
    for gate in GATES:
        assert gate in calls, f"gate not run: {gate}"


@pytest.mark.parametrize("gate", GATES)
def test_any_one_failing_gate_fails_the_script(tmp_path: Path, gate: str) -> None:
    result, calls = _run(tmp_path, fail=gate)
    assert result.returncode != 0
    assert "FAILED" in result.stdout
    # The script keeps going, so one failure does not hide the others.
    assert "audit" in calls
