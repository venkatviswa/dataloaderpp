"""Load a spike script by path; the spikes are scripts, not a package."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SPIKES = Path(__file__).resolve().parents[2] / "spikes"
SPIKE_DIR = SPIKES / "int002"


def load_spike(name: str, folder: str = "int002") -> ModuleType:
    path = SPIKES / folder / f"{name}.py"
    if not path.is_file():
        pytest.fail(f"spike script {path.name} is missing")
    module_name = f"_{folder}_{name}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module
