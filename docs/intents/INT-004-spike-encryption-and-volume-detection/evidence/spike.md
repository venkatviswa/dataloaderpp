# INT-004 spike: encryption and volume detection

Dec 13, 2026. DuckDB 2.0.1, Polars 2.2.0, CPython 3.14.6. Synthetic rows only (2 million rows: id, md5 digest, bucket, a planted marker note). Reports in this folder: `encryption-linux.json` (cloud workspace), `encryption-windows.json` and `encryption-macos.json` (CI run Spike encryption 49127150394, commit c0bc924), `volume-windows.json`, `volume-macos.json`.

## Finding 1: DuckDB 2.0 writes encrypted files only with OpenSSL from `httpfs`

Without it, `ATTACH … (ENCRYPTION_KEY …)` for writing and `COPY … (ENCRYPTION_CONFIG …)` both refuse: "DuckDB currently has a read-only crypto module loaded. Please ensure httpfs is loaded". `httpfs` is not in the wheel; it is downloaded from DuckDB's extension site, which this cloud workspace cannot reach. The built-in mbedtls can write only with `force_mbedtls_unsafe`, which DuckDB itself calls not securely encrypted. **Every encrypted number below is from that unsafe path** and is for comparison only; the OpenSSL path is still to measure (open question in the intent).

Effect on the app: options A and B of SPEC §13.1 mean bundling and loading DuckDB's `httpfs` extension (signed by DuckDB, MIT). It also carries HTTP and S3 readers; INT-007's lock (external access off, allowed folders, configuration locked) still applies after it is loaded, and it must be loaded before the lock.

## Finding 2: cost (unsafe mbedtls path)

Seconds per GB of file, write plus read:

| Case | Linux | macOS arm64 | Windows x64 |
|---|---|---|---|
| DuckDB database, plain | 40 | 32 | 47 |
| DuckDB database, encrypted | 51 | 55 | 81 |
| Parquet, plain | 14 | 15 | 18 |
| Parquet, encrypted (footer key) | 24 | 26 | 53 |

File sizes do not change (database 39.6 MB both ways; Parquet adds 3 KB). Most of the cost is on read: an encrypted database read took 3 to 7 times as long as a plain one, but on 2 million rows that is still 0.1 to 0.6 seconds. OpenSSL uses the CPU's AES instructions, so the secure path is likely cheaper than these numbers; not yet measured.

## Finding 3: behaviour

- A wrong database key is refused; an encrypted Parquet file read without its key is refused.
- The planted marker shows in the plain database and plain Parquet bytes and in neither encrypted file.
- No leftover files after a clean close.
- **Polars cannot read an encrypted Parquet file** (confirmed on all three platforms). Encrypted artifacts would be read through DuckDB, which affects the "one primary representation per stage" rule (SPEC §4.2).

## Finding 4: volume detection (ENC-01)

The app's probe from INT-007 answered on both hosted runners without admin rights and without errors: `not_encrypted` on Windows Server 2025 (no BitLocker on the runner) and on macOS 25 arm64 (FileVault off on the runner). On Venkat's work Mac (Darwin 27.2.0, arm64, Dec 14, 2026), `probe_volume.py` answered `encrypted` for both the data folder and the home folder (FileVault on). He reported the answer in words; no JSON file was kept.

Windows: not run on a real machine. Venkat has no Windows laptop and chose to skip it for now (Dec 14, 2026). The BitLocker path is covered only by the unit tests and the hosted runner's `not_encrypted` answer until someone runs the probe on a Windows machine with BitLocker.

## Finding 5: the secure path (OpenSSL from `httpfs`), measured Dec 15

CI run Spike encryption 49611520404 (commit 63c2226, Dec 15, 2026) loaded DuckDB's official `httpfs` extension on the hosted runners, as Venkat allowed on Dec 14, and ran the same 2 million synthetic rows with `crypto_module` reported as `openssl-httpfs`. Read from the job logs; the uploaded reports could not be fetched into this workspace.

Seconds per GB of file, write plus read:

| Case | macOS arm64 | Windows x64 |
|---|---|---|
| DuckDB database, plain | 55 | 49 |
| DuckDB database, encrypted | 59 | 46 |
| Parquet, plain | 19 | 19 |
| Parquet, encrypted (footer key) | 20 | 18 |

With OpenSSL, encryption costs little or nothing over the plain path on these runners: the differences are within run-to-run noise. Behaviour matched Finding 3: a wrong database key and an encrypted Parquet file read without its key were refused, the planted marker was found in the plain files and in neither encrypted file, no leftover files, and Polars still cannot read encrypted Parquet.

## Not measured

- The AES-GCM envelope for non-tabular files (option E, ENC-04): needs `cryptography`, not a dependency yet.
- Key wrapping in the keyring and rotation (ENC-05): INT-036.

## Recommendation for DEC-04 (Venkat decides)

1. **MVP (to 0.4.0):** keep the §18.2 interim rule: ENC-01 volume check warns, no encryption inside the app, `state.sqlite` and `registry.sqlite` stay value-free (ENC-06). Nothing measured here argues for pulling encryption into the MVP.
2. **V1 strict mode (INT-036):** C + A + B as SPEC §13.1 proposes, with E for non-tabular files and no SQLCipher, on two conditions: (a) the app bundles DuckDB's `httpfs` extension and loads it before the workspace lock, and (b) encrypted Parquet is read through DuckDB, not Polars.
3. The OpenSSL path is measured (Finding 5): with `httpfs` loaded, encryption adds little or no cost, so the V1 strict mode's cost is not a reason to delay it. The probe's `encrypted` answer is confirmed on a real Mac; a real Windows machine with BitLocker is still untested.
