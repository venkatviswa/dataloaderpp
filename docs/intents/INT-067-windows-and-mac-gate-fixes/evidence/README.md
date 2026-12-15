# INT-067 evidence

Pinned to its feature commits 238497e and 56e04e8. Synthetic data only: the wide-file tests build their own Parquet files with made-up columns. No live Salesforce call and no screenshots: the changes are to a size check, a Windows type check, keyboard focus and tests.

| File | What it shows |
|---|---|
| `red-run.md` | The five new tests failing before the fixes |
| `gates.md` | The local gate run and what CI still owes (Windows x64, macOS arm64) |
