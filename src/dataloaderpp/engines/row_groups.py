"""Row group size for the tables the app writes (INT-053).

Polars and DuckDB read a Parquet row group as one piece, so a streaming pass holds a few
row groups per thread. Both write 122,880-row groups by default whatever the width, which
at 300 text columns is several hundred megabytes a group: a streaming pass over a
1M x 300 table peaked at 4.3 GB with those groups and 1.1 GB with 8,192-row groups. The
size here keeps a group to about two million cells, in whole 2,048-row vectors, which is
how DuckDB counts rows (it rounds any other size up).
"""

from __future__ import annotations

from typing import Final

CELLS_PER_GROUP: Final = 2_000_000
MIN_ROWS: Final = 2_048
MAX_ROWS: Final = 122_880


def row_group_rows(columns: int) -> int:
    """Rows per row group for a table of ``columns`` columns (the lineage column included)."""
    rows = CELLS_PER_GROUP // max(columns, 1) // MIN_ROWS * MIN_ROWS
    return max(MIN_ROWS, min(MAX_ROWS, rows))
