# INT-053 benchmarks

Local measurements, not CI gates. Cloud workspace, Linux x86_64, 4 CPUs, 15.7 GB memory, no swap, CPython 3.14.6, DuckDB 2.0.1, Polars 2.2.0, Dec 14, 2026. Synthetic data only.

`scripts/measure_scale.py --rows R --columns C` builds a CSV of mixed text, number, date and ID columns, then runs `dlpp import`, `dlpp profile`, `dlpp recipe run` (trim three columns, then exact duplicates on the key, quarantine on conflict) and `dlpp export`, each in its own process. Before: 0434ef9 (INT-052 and the cp1252 follow-up). After: the INT-053 code. Both sides ran the same fixed script (below).

## A fix to the measurement first

On Linux a child process starts with its parent's peak memory. The script built the CSV in its own process, so every stage's reading had a floor of that build's peak: 1.7 GB at 1M x 30, more at the big sizes. INT-052's profile and export peaks were that floor, not readings (its "10 GB CLI profile" note was the 1M x 300 build). The script now builds the CSV in a child process of its own, and both sides below were measured with it.

## Offline flow

Each cell is seconds / peak MB. "Killed" means the kernel stopped the process for lack of memory.

| Size (CSV) | Stage | Before | After |
|---|---|---|---|
| 100K x 30 (33 MB) | import | 1.67 / 382 | 1.33 / 365 |
| | profile | 4.98 / 215 | 3.19 / 203 |
| | recipe | 1.90 / 408 | 1.35 / 350 |
| | export | 0.90 / 250 | 0.89 / 240 |
| 1M x 30 (331 MB) | import | 4.67 / 1,919 | 4.27 / 2,150 |
| | profile | 13.26 / 597 | 9.69 / 581 |
| | recipe | 12.80 / 2,129 | 3.39 / 863 |
| | export | 2.05 / 648 | 1.45 / 459 |
| 5M x 50 (2.8 GB) | import | 38.58 / 10,166 | 31.83 / 6,726 |
| | profile | 77.79 / 1,682 | 71.49 / 757 |
| | recipe | killed at 13,615 MB after 99 s | 17.31 / 1,434 |
| | export | not reached | 6.67 / 859 |
| 1M x 300 (3.3 GB) | import | 64.26 / 10,991 | 71.74 / 7,014 |
| | profile | 99.27 / 3,051 | 110.51 / 841 |
| | recipe | killed at 13,609 MB after 33 s | 25.69 / 1,417 |
| | export | not reached | 7.98 / 990 |

- Recipe runs now finish at every size and stay under 1.5 GB; at 1M x 30 the run is almost four times faster.
- Imports of big files stop at DuckDB's cap (40% of 15.7 GB, 6.3 GB) plus the app, instead of 10 to 11 GB. Small imports are unchanged; the 1M x 30 import's 230 MB rise is within run-to-run noise on this shared machine (INT-052 saw a third between two runs).
- Profiles and exports of wide tables hold far less, because tables are written in smaller row groups: 3.1 GB to 0.8 GB for the 1M x 300 profile.
- Disk: the workspace after the flow was 4.3 GB for 1M x 300 (raw CSV copy, table, profile, step outputs), 3.5 GB for 5M x 50.

## What the 1M x 300 run found

The first after-run at 1M x 300 stopped with an internal error after 103 s. Run on its own, the duplicate step ran out of DuckDB memory in its "which column differs" query, which used 300 `count(DISTINCT ...)` aggregates; DuckDB can't spill those. It now compares `min` and `max` (plus a null check), which give the same answer and spill. Measuring the steps on their own also showed that every streaming pass over this table peaked near 4 GB, because both Polars and DuckDB wrote 122,880-row groups whatever the width and read a group as one piece:

| Step on the 1M x 300 table, run alone | Before the row group change | After |
|---|---|---|
| Duplicates on the unique key | 8.4 s / 6,261 MB | 9.6 s / 1,331 MB |
| Duplicates on a 2,000-value column (every row conflicts, all 1M rows to quarantine) | 15.8 s / 9,719 MB | 17.5 s / 1,887 MB |
| A filter over the table (8,192-row groups against 122,880) | 4.9 s / 4,280 MB | 4.4 s / 1,089 MB |

## Guard numbers taken from these runs

- Recipe run memory: 2 GiB free (every run above peaked under 1.5 GB; the worst-case duplicate step at 1.9 GB).
- Import memory: DuckDB's cap, or seven times the file if that is smaller, plus 1 GiB for the app (1M x 30: 6.5 times the file; 1M x 300: the cap plus 0.7 GB).
- Disk: three times the file for an import (raw copy, table, DuckDB spill), five for cp1252 (the UTF-8 copy); four times the table for a recipe run (step outputs, quarantine, spill).
