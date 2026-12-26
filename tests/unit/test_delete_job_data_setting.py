"""INT-128: ``jobs.delete_job_data`` is off by default and read each time, and a strict
privacy workspace deletes an ended Bulk job's data at Salesforce whatever it says."""

from __future__ import annotations

from pathlib import Path

import pytest

import dataloaderpp.bootstrap as bootstrap
from dataloaderpp.core.preferences import Preferences
from dataloaderpp.infrastructure.preferences import PreferencesStore, preferences_path
from tests.unit._workbench import Workbench


def test_the_setting_is_off_by_default(tmp_path: Path) -> None:
    assert Preferences().jobs.delete_job_data is False
    assert bootstrap.delete_job_data_on({"DLPP_DATA_DIR": str(tmp_path)}) is False


def test_the_file_and_the_variable_turn_it_on(tmp_path: Path) -> None:
    env = {"DLPP_DATA_DIR": str(tmp_path)}
    store = PreferencesStore(preferences_path(env))
    store.save(store.load().preferences.with_setting("jobs.delete_job_data", True))
    assert bootstrap.delete_job_data_on(env) is True
    assert (
        bootstrap.delete_job_data_on(
            {"DLPP_DATA_DIR": str(tmp_path / "other"), "DLPP_JOBS_DELETE_JOB_DATA": "true"}
        )
        is True
    )


@pytest.mark.parametrize(
    ("strict", "setting", "expected"),
    [
        (False, False, False),
        (False, True, True),
        (True, False, True),
        (True, True, True),
    ],
)
def test_a_strict_workspace_deletes_whatever_the_setting_says(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, strict: bool, setting: bool, expected: bool
) -> None:
    bench = Workbench(tmp_path)
    try:
        bench.registry.set_client_strict_privacy(bench.cid, on=strict)
        env = {"DLPP_DATA_DIR": str(tmp_path / "data")}
        monkeypatch.setattr(bootstrap, "delete_job_data_on", lambda _env: setting)
        with bootstrap.load_services(env) as services:
            ask = services.sender._delete_job_data
            assert ask is not None
            assert ask(bench.ws, bench.cid) is expected
    finally:
        bench.close()
