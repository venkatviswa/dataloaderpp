"""INT-004: the encryption spike measures DuckDB and Parquet encryption on synthetic rows."""

import json
from pathlib import Path

import pytest

from tests.unit._spike import load_spike

CANARY = "Canary-plaintext-7Q"
ROWS = 2_000


@pytest.fixture(scope="module")
def spike():  # type: ignore[no-untyped-def]
    return load_spike("measure_encryption", "int004")


def test_crypto_module_is_read_only_without_httpfs(spike) -> None:  # type: ignore[no-untyped-def]
    assert spike.crypto_module() == "mbedtls-read-only"


def test_plain_database_round_trip(spike, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    result = spike.measure_database(tmp_path, ROWS, encrypted=False)
    assert result["status"] == "ok"
    assert result["rows_read"] == ROWS
    assert result["bytes"] > 0
    assert result["write_seconds"] >= 0
    assert result["read_seconds"] >= 0


def test_encrypted_database_without_openssl_is_reported(spike, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    result = spike.measure_database(tmp_path, ROWS, encrypted=True)
    assert result["status"] == "needs_httpfs"
    assert "rows_read" not in result


def test_encrypted_database_unsafe_reads_back_and_hides_plaintext(  # type: ignore[no-untyped-def]
    spike, tmp_path: Path
) -> None:
    result = spike.measure_database(tmp_path, ROWS, encrypted=True, unsafe=True, marker=CANARY)
    assert result["status"] == "ok"
    assert result["unsafe"] is True
    assert result["rows_read"] == ROWS
    assert result["wrong_key_refused"] is True
    assert result["plaintext_found"] is False


def test_plain_database_shows_planted_plaintext(spike, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    result = spike.measure_database(tmp_path, ROWS, encrypted=False, marker=CANARY)
    assert result["plaintext_found"] is True


def test_plain_parquet_round_trip_and_polars_reads_it(spike, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    result = spike.measure_parquet(tmp_path, ROWS, encrypted=False)
    assert result["status"] == "ok"
    assert result["rows_read"] == ROWS
    assert result["polars_reads"] is True


def test_encrypted_parquet_without_openssl_is_reported(spike, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    assert spike.measure_parquet(tmp_path, ROWS, encrypted=True)["status"] == "needs_httpfs"


def test_encrypted_parquet_unsafe_needs_its_key(spike, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    result = spike.measure_parquet(tmp_path, ROWS, encrypted=True, unsafe=True, marker=CANARY)
    assert result["status"] == "ok"
    assert result["rows_read"] == ROWS
    assert result["read_without_key_refused"] is True
    assert result["polars_reads"] is False
    assert result["plaintext_found"] is False


def test_report_holds_no_row_value(spike, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    out = tmp_path / "report.json"
    assert spike.main(["--rows", str(ROWS), "--unsafe", "--out", str(out), "--marker", CANARY]) == 0
    text = out.read_text(encoding="utf-8")
    assert CANARY not in text
    report = json.loads(text)
    assert report["rows"] == ROWS
    assert report["crypto_module"] == "mbedtls-read-only"
    assert {c["case"] for c in report["cases"]} == {
        "database-plain",
        "database-encrypted",
        "parquet-plain",
        "parquet-encrypted",
    }
    assert all("seconds_per_gb" in c for c in report["cases"] if c["status"] == "ok")
