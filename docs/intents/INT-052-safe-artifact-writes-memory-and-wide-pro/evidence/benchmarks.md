# INT-052 benchmarks

Local measurements, not CI gates. Cloud workspace, Linux x86_64, 4 CPUs, 15.7 GB memory, no swap, CPython 3.14.6, DuckDB 2.0.1, Polars 2.2.0, Dec 14, 2026. Synthetic data only.

`scripts/measure_scale.py --rows R --columns C` builds a CSV of mixed text, number, date and ID columns, then runs `dlpp import`, `dlpp profile`, `dlpp recipe run` (trim three columns, then exact duplicates on the key) and `dlpp export` in turn, each in its own process; seconds and peak resident memory are that process's own. Before: code at 3dd02c1. After: the INT-052 commit.

## Offline flow

Each cell is seconds / peak MB. "Killed" means the kernel stopped the process for lack of memory.

| Size (CSV) | Stage | Before | After |
|---|---|---|---|
| 100K x 30 (33 MB) | import | 1.45 / 393 | 1.49 / 363 |
| | profile | 4.43 / 297 | 4.81 / 271 |
| | recipe | 1.63 / 477 | 2.18 / 435 |
| | export | 0.81 / 280 | 0.90 / 271 |
| 1M x 30 (331 MB) | import | 4.57 / 2,205 | 3.88 / 2,061 (first run 5.41 / 1,900) |
| | profile | 10.37 / 1,766 | 10.49 / 1,680 (12.35 / 1,720) |
| | recipe | 11.25 / 2,211 | 10.81 / 2,151 (14.53 / 2,144) |
| | export | 1.83 / 1,766 | 1.56 / 1,680 (1.72 / 1,720) |
| 5M x 50 (2.8 GB) | import | finished, figures lost* | 37.6 / 10,005 |
| | profile | finished, figures lost* | 86.9 / 7,919 |
| | recipe | killed | killed at 13,583 MB after 109 s |
| 1M x 300 (3.3 GB) | import | killed | 62.7 / 11,116 |
| | profile | not reached | 99.1 / 10,002 (depth `auto` picks light) |
| | recipe | not reached | killed at 13,557 MB after 34 s |

\* The old script printed nothing once a stage failed; the new one keeps the stages before the failure.

At 1M x 30 the two after runs differ by up to a third on this shared machine, so read the small differences as noise: the flow is about as fast as before with slightly lower peaks. The second checksum pass and the fsyncs that make a commit safe were not timed on their own; the import's best run is faster than before, so their cost is within the noise.

## Profiling engine on its own

`profile_table` in one process on a synthetic Parquet table (`scripts/measure_profile.py`'s table), default DuckDB settings.

| Table | Code | Seconds | Peak MB |
|---|---|---|---|
| 1M x 30 | before | 9.8 | 1,165 |
| | after, full | 10.2 to 11.1 | 524 |
| | after, light | 9.0 | 517 |
| 1M x 300 | before | 126.0 | 9,043 |
| | after, full | 116.8 | 2,642 |
| | after, light | 81.3 | 2,625 |

Where the 1M x 300 time and memory went (each part in its own process):

| Part | Before | After |
|---|---|---|
| Null and blank counts | one query, 17.6 s / 3,693 MB | 25 columns per query, 8.1 s / 446 MB |
| Duplicate rows | `DISTINCT` over the row, 6.1 s / 9,105 MB | whole-row hash first, 2.3 s / 2,811 MB |
| Column shapes | one query per column, 73.6 s / 235 MB | unchanged |
| Numeric summaries and top values | 37.5 s / 259 MB | skipped by light depth |

Shapes batched 25 columns per query took 100.4 s / 1,304 MB at 1M x 300 and 12.2 s against 9.6 s for the whole 1M x 30 profile, so they stay one query per column (intent.md, Departures).

## What is left

- The recipe run at 5M x 50 and 1M x 300, and the import's 10 to 11 GB peak, come from Polars holding the whole table while it parses or runs the steps. Running steps out of core is outside this intent; it is in docs/intents/BACKLOG.md with these numbers.
- The CLI profile at 1M x 300 peaks at 10 GB, against 2.6 GB for the engine alone on the profiling script's table. The tables differ, so the gap is not explained yet; one likely part is that the workspace DuckDB sets no memory limit (its default is 80% of memory). A workspace memory limit is in the backlog to measure.
