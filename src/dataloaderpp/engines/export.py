"""The export engine (INT-019, PREP-09, LDS-04).

``export_table`` reads a parsed table from Parquet and writes the columns meant to leave:
never the lineage column, and never a column marked ``exclude_from_payload``. Date-times
are converted to UTC. CSV is UTF-8 without a byte order mark, comma separated, with a
header row, quoted only where needed, ``\\n`` line endings and null as an empty field;
dates are ``yyyy-MM-dd`` and date-times ``yyyy-MM-ddTHH:mm:ss.SSSZ``, as Salesforce reads
them. Parquet keeps native types and carries no DataLoader++ metadata.

The file is written beside the target under a temporary name, then renamed into place, so a
failed export never leaves a partial file at the target.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

import polars as pl

from dataloaderpp.core.exports import (
    ExportColumnTypeError,
    ExportExistsError,
    ExportFolderMissingError,
    ExportFormat,
    ExportNoColumnsError,
    ExportResult,
)
from dataloaderpp.core.models import sha256_file
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.transforms import payload_excluded

DATETIME_FORMAT: Final = "%Y-%m-%dT%H:%M:%S%.3fZ"
DATE_FORMAT: Final = "%Y-%m-%d"
_PARTIAL: Final = ".dlpp-partial"


def _payload(source: Path) -> tuple[pl.LazyFrame, tuple[str, ...], int]:
    """The columns that leave, as a lazy scan: the table is streamed to the file, never
    held whole in memory (INT-052)."""
    scan = pl.scan_parquet(source)
    schema = scan.collect_schema()
    marked = set(payload_excluded(source))
    columns = [name for name in schema.names() if name != LINEAGE_COLUMN and name not in marked]
    if not columns:
        raise ExportNoColumnsError
    out = scan.select(columns)
    for name in columns:
        dtype = schema[name]
        if isinstance(dtype, pl.Datetime):
            if dtype.time_zone is None:
                raise ExportColumnTypeError(name)
            out = out.with_columns(pl.col(name).dt.convert_time_zone("UTC"))
    return out, tuple(columns), len(marked & set(schema.names()))


def export_table(
    source: Path, target: Path, fmt: ExportFormat, *, overwrite: bool = False
) -> ExportResult:
    """Write the table at ``source`` to ``target`` as ``fmt``."""
    if not target.parent.is_dir():
        raise ExportFolderMissingError
    if target.exists() and not overwrite:
        raise ExportExistsError
    frame, columns, excluded = _payload(source)
    rows = int(pl.scan_parquet(source).select(pl.len()).collect().item())
    partial = target.with_name(f".{target.name}{_PARTIAL}")
    try:
        if fmt is ExportFormat.CSV:
            frame.sink_csv(
                partial,
                include_bom=False,
                include_header=True,
                separator=",",
                line_terminator="\n",
                quote_style="necessary",
                null_value="",
                date_format=DATE_FORMAT,
                datetime_format=DATETIME_FORMAT,
            )
        else:
            frame.sink_parquet(partial)
        digest = sha256_file(partial)
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return ExportResult(rows=rows, columns=columns, columns_excluded=excluded, sha256=digest)
