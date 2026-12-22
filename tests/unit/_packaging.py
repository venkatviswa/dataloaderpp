"""Load a packaging script by path; packaging/ holds scripts, not a package (INT-046)."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

PACKAGING = Path(__file__).resolve().parents[2] / "packaging"


def load_packaging(name: str) -> ModuleType:
    path = PACKAGING / f"{name}.py"
    if not path.is_file():
        pytest.fail(f"packaging script {path.name} is missing")
    module_name = f"_packaging_{name}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module
