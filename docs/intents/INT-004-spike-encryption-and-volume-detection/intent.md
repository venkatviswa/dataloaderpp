# INT-004: Spike: encryption and volume detection

- **Release:** 0.1.0 (foundation)
- **SPEC IDs:** ENC-01, ENC-02, ENC-03, ENC-04, ENC-05, ENC-06, DEC-04
- **ADRs touched:** none (ADR-0011 is the interim storage rule; DEC-04's answer may become an ADR later)
- **Size:** one day part-time
- **Status:** done
- **Mockup:** none

## Why

DEC-04 (encryption at rest) is Venkat's, and INT-036 needs it before the first restricted artifact is written. SPEC §13.1 recommends OS volume check + DuckDB encrypted databases + Parquet modular encryption + an AES-GCM envelope for other files. This spike measures what that costs and what it needs on the stack we now ship (DuckDB 2.0, Polars 2.2), so the recommendation rests on runs, not documentation.

## Scope

- `spikes/int004/measure_encryption.py`: on synthetic rows only, times write and read of a plain and an encrypted DuckDB database (`ATTACH … (ENCRYPTION_KEY …)`) and a plain and an encrypted Parquet file (DuckDB `ENCRYPTION_CONFIG`), reports file sizes, cost per GB, whether a wrong key is refused, whether plaintext shows in the encrypted file, whether Polars can read an encrypted Parquet file, which crypto module DuckDB has loaded, and leftover temp files. Prints JSON with counts and timings only, never a row value.
- `spikes/int004/probe_volume.py`: runs the app's own ENC-01 probe (`infrastructure/volume.py`) on the data folder and the home folder and prints what it answered.
- `.github/workflows/spike-encryption.yml`: runs both scripts on windows-latest and macos-latest and uploads the reports.
- `evidence/spike.md`: results, cost per GB, the DuckDB crypto-module finding and a recommendation for DEC-04.
- Unit tests for both scripts with small row counts.

## Out of scope

- Any encryption in the app itself: INT-036 after DEC-04.
- Key management (ENC-05), key-encryption keys in the keyring and rotation: INT-036.
- The AES-GCM envelope (ENC-04): it needs `cryptography`, which is not a dependency yet; the spike notes it and does not measure it.
- Strict regulated mode blocking on ENC-01.

## Constraints

- Synthetic rows only; no record values, keys or paths with names in any report.
- No new Python dependency. DuckDB extensions are never installed or loaded in the app; the spike may load one only where Venkat agrees.
- `DuckDB` writes of encrypted files without OpenSSL use `force_mbedtls_unsafe`; such timings are labelled unsafe in every report and are for comparison only.
- Tests that must not change: all of INT-001's, 002's, 003's, 005's, 006's, 007's, 008's and 047's. Assertions that may change, and why: none.

## Decisions made before starting

- `httpfs` in the spike's CI job only (Venkat, Dec 14, 2026); never in the app.
- Volume detection reuses the INT-007 probe; the spike only runs it on real runners and, later, Venkat's machines.
- Cost per GB is measured on 2 million synthetic rows locally and in CI; small row counts in tests.

## Open questions

- [x] DuckDB 2.0 writes encrypted databases and Parquet only with its `httpfs` extension loaded (OpenSSL); it is not in the wheel and this cloud workspace cannot download it. May the spike's CI job install and load DuckDB's official `httpfs` extension on the Windows and macOS runners to measure the secure path?
  Answered Dec 14, 2026 (Venkat): yes. The spike's CI job may install and load DuckDB's official `httpfs` extension on the Windows and macOS runners, only to measure the secure path; the app still never installs or loads it. It runs once GitHub Actions starts jobs again.
- [x] Venkat's machines: `probe_volume.py` output on his Windows and Mac laptops (hosted runners have no BitLocker or FileVault to find).
  Answered Dec 14, 2026: his work Mac (Darwin 27.2.0, arm64) answered `encrypted` for the data and home folders. He has no Windows laptop and chose to skip it; Windows is recorded as not run on a real machine (evidence/spike.md, Finding 4).

## Files that change

- spikes/int004/*
- tests/unit/test_spike_encryption.py
- tests/unit/test_spike_volume.py
- .github/workflows/spike-encryption.yml

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| `tests/unit/test_spike_encryption.py` | Plain database and Parquet round trips report rows, sizes and timings; the crypto-module check names read-only mbedtls when `httpfs` is not loaded; an encrypted write without OpenSSL and without the unsafe flag is reported as needing `httpfs`, not raised; with the unsafe flag the encrypted database reads back with its key, refuses a wrong key and shows no planted plaintext; encrypted Parquet is unreadable without its key in DuckDB and in Polars; the JSON report holds no planted row value | Script missing |
| `tests/unit/test_spike_volume.py` | Report names each folder's answer from a fake probe; the real probe answers one of the three statuses | Script missing |

## Done when

- [x] Both scripts and their tests (one commit, c0bc924, Dec 13); the red run wasn't saved, see Notes below
- [x] CI reports from Windows and macOS uploaded and summarized in `evidence/spike.md`, with cost per GB (mbedtls Dec 13, OpenSSL Dec 15)
- [x] Recommendation for DEC-04 written in `evidence/spike.md` and handed to Venkat (he kept the interim rule for the MVP)
- [x] Full gate green (`bash scripts/check.sh`) and the Windows and macOS gate job green
- [x] TEST_PLAN, intent ledger and CHANGELOG Unreleased updated

## Notes

- Red run: these tests can't fail first now. The scripts and their tests went in together in c0bc924 on Dec 13, 2026, and no failing run was saved.
- A real Windows machine with BitLocker is still untested (Venkat has no Windows laptop and chose to skip it, Dec 14).
