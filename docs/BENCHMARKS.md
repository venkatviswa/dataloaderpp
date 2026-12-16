# Benchmarks

How fast DataLoader++ prepares data on one machine, and how to measure it yourself. These are local measurements of the offline flow (import, profile, recipe run, export). They don't measure loading into Salesforce, which depends on the org and the API.

## Results

Measured on Dec 14, 2026: Linux x86_64, 4 CPUs, 15.7 GB memory, no swap, CPython 3.14.6, DuckDB 2.0.1, Polars 2.2.0. Synthetic data only. Each cell is seconds / peak memory in MB.

| Size (CSV on disk) | Import | Profile | Recipe run | Export |
|---|---|---|---|---|
| 100,000 rows x 30 columns (33 MB) | 1.33 / 365 | 3.19 / 203 | 1.35 / 350 | 0.89 / 240 |
| 1 million x 30 (331 MB) | 4.27 / 2,150 | 9.69 / 581 | 3.39 / 863 | 1.45 / 459 |
| 5 million x 50 (2.8 GB) | 31.83 / 6,726 | 71.49 / 757 | 17.31 / 1,434 | 6.67 / 859 |
| 1 million x 300 (3.3 GB) | 71.74 / 7,014 | 110.51 / 841 | 25.69 / 1,417 | 7.98 / 990 |

The recipe trims three columns, then removes exact repeats on the key. Recipe runs stream and stay under 1.5 GB at every size. Large imports are held to DuckDB's memory cap.

The full write-up, with the before-and-after numbers and what the widest table found, is in [the INT-053 evidence](intents/INT-053-streaming-recipe-runs-import-spill-and-m/evidence/benchmarks.md).

## Run it yourself

```bash
uv run python scripts/measure_scale.py --rows 1000000 --columns 30 --out report.json
```

The script builds a synthetic CSV, then runs the real `dlpp import`, `profile`, `recipe run` and `export` commands against a throwaway data folder, each in its own process, and reports seconds and peak memory. It reads nothing of yours and makes no network calls. Peak memory is reported on Linux and macOS; on Windows the report gives seconds only.

Numbers vary with the machine, the disk and other work running at the same time. Expect a few tens of percent between runs on a shared machine.
