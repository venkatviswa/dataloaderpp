"""INT-001: tests never touch the real data folder or the real home folder.

The session fixture in conftest points DLPP_DATA_DIR and HOME at temporary folders.
At the end of the run, conftest fails the session if the real default data folder
was created by the run (see pytest_sessionfinish there).
"""

import importlib
import os
from pathlib import Path
from types import ModuleType

import pytest


def _conftest() -> ModuleType:
    try:
        module = importlib.import_module("tests.conftest")
    except ModuleNotFoundError:
        pytest.fail("tests/conftest.py is missing")
    assert hasattr(module, "REAL_DEFAULT_DATA_DIR"), "conftest has no data-dir guard"
    return module


def _env_path(name: str) -> Path:
    value = os.environ.get(name)
    assert value is not None, f"{name} is not set during tests"
    return Path(value).resolve()


def test_data_dir_points_at_a_temp_folder(tmp_path_factory: pytest.TempPathFactory) -> None:
    base = tmp_path_factory.getbasetemp().resolve()
    data_dir = _env_path("DLPP_DATA_DIR")
    assert data_dir.is_relative_to(base)


def test_home_points_at_a_temp_folder(tmp_path_factory: pytest.TempPathFactory) -> None:
    base = tmp_path_factory.getbasetemp().resolve()
    assert _env_path("HOME").is_relative_to(base)
    if "USERPROFILE" in os.environ:
        assert Path(os.environ["USERPROFILE"]).resolve().is_relative_to(base)


def test_real_default_folder_is_outside_the_temp_folders(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    base = tmp_path_factory.getbasetemp().resolve()
    real = _conftest().REAL_DEFAULT_DATA_DIR
    assert not real.resolve().is_relative_to(base)
    assert real.name == "DataLoaderPP"


def test_session_check_flags_a_created_real_folder(tmp_path: Path) -> None:
    conftest = _conftest()
    folder = tmp_path / "DataLoaderPP"
    assert conftest.real_folder_created(folder, existed_before=False) is False
    folder.mkdir()
    assert conftest.real_folder_created(folder, existed_before=False) is True
    assert conftest.real_folder_created(folder, existed_before=True) is False
