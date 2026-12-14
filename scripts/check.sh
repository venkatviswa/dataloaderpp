#!/usr/bin/env bash
# Full gate (docs/TEST_PLAN.md §3). Every gate runs, each exit code is checked, and the
# script fails if any one gate fails. Run it before every commit: bash scripts/check.sh
set -uo pipefail
cd "$(dirname "$0")/.." || exit 2

failed=()
gate() {
  local name="$1"
  shift
  echo "==> ${name}"
  if "$@"; then
    echo "    ok: ${name}"
  else
    echo "    FAILED: ${name}"
    failed+=("${name}")
  fi
}

gate "lockfile is current" uv lock --check
gate "ruff lint" uv run --frozen ruff check .
gate "ruff format" uv run --frozen ruff format --check .
gate "mypy (strict)" uv run --frozen mypy
gate "import contracts" uv run --frozen lint-imports
gate "tests" uv run --frozen pytest -m "not live and not benchmark" --cov --cov-branch --cov-report= -q --tb=short
gate "core branch coverage of at least 90%" uv run --frozen coverage report --include="*/dataloaderpp/core/*" --fail-under=90
gate "model allowlist" uv run --frozen python scripts/check_models.py
gate "deny-list scan" uv run --frozen python scripts/scan_deny_list.py
gate "secret scan" uv run --frozen python scripts/ain/scan_secrets.py --tracked
gate "dependency audit" uv audit --frozen

if ((${#failed[@]})); then
  echo
  echo "FAILED gates: ${failed[*]}"
  exit 1
fi
echo
echo "All gates passed."
