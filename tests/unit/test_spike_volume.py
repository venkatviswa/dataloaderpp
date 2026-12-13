"""INT-004: the volume spike reports the app's own ENC-01 probe answer per folder."""

import json
from pathlib import Path

import pytest

from dataloaderpp.core.workspace import VolumeStatus
from tests.unit._spike import load_spike


@pytest.fixture(scope="module")
def spike():  # type: ignore[no-untyped-def]
    return load_spike("probe_volume", "int004")


class _Fake:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.NOT_ENCRYPTED


def test_report_names_each_folder_answer(spike, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    report = spike.report({"data": tmp_path, "home": tmp_path}, probe=_Fake())
    assert report["folders"] == {"data": "not_encrypted", "home": "not_encrypted"}
    assert report["platform"]


def test_real_probe_answers_one_of_three(spike, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    out = tmp_path / "volume.json"
    assert spike.main(["--out", str(out), "--folder", str(tmp_path)]) == 0
    answers = json.loads(out.read_text(encoding="utf-8"))["folders"]
    assert set(answers.values()) <= {s.value for s in VolumeStatus}
