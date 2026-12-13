# INT-004 encryption spike

Throwaway scripts for DEC-04 (SPEC §13.1). Synthetic rows only; reports hold counts, sizes and timings, never a row value, key or path.

- `measure_encryption.py`: plain and encrypted DuckDB database, plain and encrypted Parquet file; write and read time, size, cost per GB, wrong-key refusal, planted-plaintext check, whether Polars reads the file.
- `probe_volume.py`: the app's own ENC-01 probe (BitLocker on Windows, FileVault on macOS) on the data and home folders.

DuckDB 2.0 writes encrypted files only with OpenSSL from its `httpfs` extension. The scripts never install an extension: `--httpfs` loads one already installed, and `--unsafe` lets the built-in mbedtls write for timing comparison only (marked `unsafe` in the report).

On your own machine, from the repository folder:

```
uv run python spikes/int004/probe_volume.py --out volume.json
```

CI runs both on Windows and macOS (`.github/workflows/spike-encryption.yml`) and uploads the reports.
