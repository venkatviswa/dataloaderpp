"""INT-136 to INT-140: the privacy studio keeps no record value and no key where it
shouldn't. A scan report holds shapes and counts only; its log names no value or column;
a masking key never reaches a repr or a log; no privacy module but the keyring store
touches the OS keyring; a masked field keeps none of the values it replaced."""

from __future__ import annotations

import io
import logging
from pathlib import Path

import duckdb
import polars as pl

import dataloaderpp.application.privacy as privacy_package
from dataloaderpp.application.privacy import MaskKeyService, parse_policy
from dataloaderpp.core.masking import NamePools
from dataloaderpp.core.masking_keys import MaskKey, MaskKeyRef
from dataloaderpp.core.privacy import BUILT_IN
from dataloaderpp.core.privacy_policy import FieldRule
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.masking import mask_table
from dataloaderpp.engines.privacy_scan import scan_table
from tests.security._planted import RECORD_VALUES


def test_a_scan_report_holds_no_record_value(tmp_path: Path) -> None:
    path = tmp_path / "t.parquet"
    pl.DataFrame(
        {
            LINEAGE_COLUMN: list(range(1, len(RECORD_VALUES) + 1)),
            "Name": list(RECORD_VALUES),
            "Email": list(RECORD_VALUES),
            "Notes": [
                v + " and some more words to make a long text value here" for v in RECORD_VALUES
            ],
        }
    ).write_parquet(path)
    con = duckdb.connect()
    try:
        report = scan_table(con, path, BUILT_IN)
    finally:
        con.close()
    text = report.model_dump_json()
    for value in RECORD_VALUES:
        assert value not in text
        for word in value.split():
            if len(word) > 4:
                assert word not in text


class _Keyring:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], str] = {}

    def put(self, ref: MaskKeyRef, value: str) -> None:
        self.items[(ref.service, ref.account)] = value

    def get(self, ref: MaskKeyRef) -> str | None:
        return self.items.get((ref.service, ref.account))

    def delete(self, ref: MaskKeyRef) -> bool:
        return self.items.pop((ref.service, ref.account), None) is not None


def test_a_masking_key_never_reaches_a_repr_or_a_log() -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test.security.mask_keys")
    configure_logging(stream, Redactor(), logger=logger)
    store = _Keyring()
    service = MaskKeyService(store, logger=logger)
    policy = parse_policy(
        'policy_id = "p"\npolicy_version = 1\nidentity_namespace = "n"\nkey_ref = "k/r"\n'
    )
    client = "client_" + "d" * 32
    service.create(client, policy)
    key = service.key(client, policy)
    (secret,) = store.items.values()
    assert secret not in repr(key)
    assert secret not in stream.getvalue()


def test_only_the_keyring_store_imports_keyring() -> None:
    root = Path(privacy_package.__file__).parent
    for module in root.glob("*.py"):
        assert "import keyring" not in module.read_text(encoding="utf-8")
    core = Path(privacy_package.__file__).parents[2] / "core" / "masking_keys.py"
    assert "import keyring" not in core.read_text(encoding="utf-8")


def test_a_masked_field_keeps_no_record_value(tmp_path: Path) -> None:
    """INT-140: every value-changing strategy leaves none of the planted values."""
    pools = NamePools(
        version="t",
        first_names=("Avery",),
        last_names=("Stone",),
        streets=("1 Elm St",),
        cities=("Springfield",),
        postal_codes=("10001",),
    )
    strategies = (
        "synthetic_full_name",
        "synthetic_email",
        "synthetic_phone",
        "synthetic_street",
        "synthetic_username",
        "deterministic_token",
        "redact",
        "null",
    )
    columns = {f"F{i}": list(RECORD_VALUES) for i in range(len(strategies))}
    source = tmp_path / "in.parquet"
    pl.DataFrame({LINEAGE_COLUMN: list(range(1, len(RECORD_VALUES) + 1))} | columns).write_parquet(
        source
    )
    plan = [
        (
            f"F{i}",
            FieldRule.model_validate(
                {"classification": "direct_identifier", "strategy": strategy, "token_domain": "t"}
            ),
        )
        for i, strategy in enumerate(strategies)
    ]
    target = tmp_path / "out.parquet"
    mask_table(
        source,
        target,
        plan,
        MaskKey(b"s" * 32, "n"),
        pools,
        {},
        identity_column=None,
        object_name="Contact",
    )
    written = pl.read_parquet(target).write_csv()
    for value in RECORD_VALUES:
        assert value not in written
