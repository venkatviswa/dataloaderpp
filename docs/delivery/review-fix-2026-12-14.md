# Reserved column names and duplicate edge cases (Dec 14, 2026)

One fix from the outside code review that Venkat approved on Dec 14 ("Go with that"), not a new intent. Recorded against INT-009, INT-010, INT-015, INT-017, INT-018 and INT-051 in the intent ledger. Code commit 382c47d, on top of 7321335 (INT-018). Synthetic data only; no Salesforce call and no network.

## What changed

- Every column name starting `__dlpp_`, in any case, is kept for DataLoader++'s own columns (`core.transforms.RESERVED_PREFIX`, `is_reserved_name`). CSV, Excel and Parquet imports refuse it with their existing reserved-column errors, whose message now names the prefix. Before, imports refused only `__dlpp_row`, and since DuckDB compares column names without case, `__DLPP_ROW` got through too.
- No transform can name, rename to or create such a column: `ColumnName` refuses the prefix, which covers every step's columns, `rename`, `split` and `concatenate` targets, `derive_copy`, duplicate keys and `order_by`, and filter conditions.
- New duplicate tests (INT-017): empty text versus null in keys and in other columns, several conflicting columns in one group under each conflict rule and a hand pick, and every input row accounted for (kept + quarantined + removed, each removed row an exact copy of a kept one) over 25 seeded random tables and seven settings.
- A one-million-row group as a local benchmark, under a new `benchmark` marker that `scripts/check.sh` leaves out (`uv run pytest -m benchmark`). It found that a large group offered every row as a survivor choice on the Prepare screen (INT-018). A conflict group now offers one row per version (the earliest row with those values, at most 100, plus the picked row) and carries its size and number of versions; the group's label shows them when the choices leave rows out ("Group of row 1: 500 rows, 2 versions").

## Red run (before the code)

The new test files could not be collected, and a check on the code as it stood showed the gap:

```
E   ImportError: cannot import name 'MAX_GROUP_CHOICES' from 'dataloaderpp.core.prepare' (/home/user/dlpp-repo/src/dataloaderpp/core/prepare.py)
E   ImportError: cannot import name 'MAX_GROUP_CHOICES' from 'dataloaderpp.core.prepare' (/home/user/dlpp-repo/src/dataloaderpp/core/prepare.py)
E   ImportError: cannot import name 'MAX_GROUP_CHOICES' from 'dataloaderpp.core.prepare' (/home/user/dlpp-repo/src/dataloaderpp/core/prepare.py)
ERROR tests/unit/test_reserved_prefix.py
ERROR tests/unit/test_dedup_edges.py
ERROR tests/unit/test_core_prepare.py
ERROR tests/unit/test_ui_prepare_view.py
4 errors in 0.79s
CSV import accepted __dlpp_pick
CSV import accepted __DLPP_ROW
CSV import accepted __dlpp_duplicate_group
trim accepted __dlpp_pick
rename to __dlpp_pick accepted
trim accepted __DLPP_ROW
rename to __DLPP_ROW accepted
```

## Gate

`bash scripts/check.sh` on 382c47d: 10 of 11 gates passed; 3,485 passed, 2 skipped, 1 deselected (the benchmark). The dependency audit is blocked in this workspace (api.osv.dev refused by network policy). CI run owed (`ci-owed.md`).

## Benchmark (Linux x86_64, 4 CPUs, CPython 3.14.6, synthetic)

| Case | Result |
|---|---|
| One key group of 1,000,000 rows, two versions, keep survivor | dedupe 0.37 s, conflict list 0.20 s; the group offers 2 rows |
