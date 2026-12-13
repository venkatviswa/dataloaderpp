"""INT-002 spike: prove each heavy dependency imports and works on this Python and platform.

Prints one JSON report; exit 1 if any package fails to import or to answer its one call.
No secret is written to the keyring: only the backend's class name is read.
"""

from __future__ import annotations

import argparse
import importlib
import importlib.metadata
import json
import platform
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

PACKAGES = ("PySide6", "polars", "duckdb", "keyring")

_import_module: Callable[[str], Any] = importlib.import_module


def _distribution_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _check_pyside6(module: Any, import_module: Callable[[str], Any]) -> str:
    return f"Qt {import_module('PySide6.QtCore').qVersion()}"


def _check_polars(module: Any, import_module: Callable[[str], Any]) -> str:
    return f"sum={module.DataFrame({'a': [1, 2, 3]})['a'].sum()}"


def _check_duckdb(module: Any, import_module: Callable[[str], Any]) -> str:
    # DuckDB 2.0 removed Relation.fetchone(); fetchall() runs the query once.
    return f"select={module.sql('select 42').fetchall()[0][0]}"


def _check_keyring(module: Any, import_module: Callable[[str], Any]) -> str:
    return f"backend={type(module.get_keyring()).__name__}"


CHECKS: dict[str, Callable[[Any, Callable[[str], Any]], str]] = {
    "PySide6": _check_pyside6,
    "polars": _check_polars,
    "duckdb": _check_duckdb,
    "keyring": _check_keyring,
}


def probe(import_module: Callable[[str], Any] | None = None) -> dict[str, Any]:
    """Import each package, run its check and return the report."""
    importer = import_module if import_module is not None else _import_module
    packages: dict[str, dict[str, Any]] = {}
    for name in PACKAGES:
        entry: dict[str, Any] = {"ok": False, "version": None, "check": None, "error": None}
        try:
            module = importer(name)
            version = getattr(module, "__version__", None)
            entry["version"] = str(version) if version else _distribution_version(name)
            entry["check"] = CHECKS[name](module, importer)
            entry["ok"] = True
        except Exception as exc:  # noqa: BLE001 - the spike reports every failure kind
            entry["error"] = f"{type(exc).__name__}: {exc}"
        packages[name] = entry
    return {
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.machine()} {platform.platform()}",
        "executable": sys.executable,
        "packages": packages,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="also write the report to this file")
    args = parser.parse_args(argv)
    report = probe()
    text = json.dumps(report, indent=2)
    print(text)
    if args.out is not None:
        args.out.write_text(text, encoding="utf-8")
    return 0 if all(p["ok"] for p in report["packages"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
