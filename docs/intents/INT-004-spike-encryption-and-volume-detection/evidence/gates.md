# INT-004 gate run

Spike code in commit c0bc924 (Dec 13, 2026); closed Dec 16, 2026.

- GitHub Actions, Spike encryption: run 49127150394 (Dec 13, mbedtls path) and run 49611520404 (Dec 15, OpenSSL path with `httpfs`), both green on Windows and macOS.
- GitHub Actions, Gate: run 49629079689 on 19b96a9 (Dec 15), green on Linux, Windows and macOS, including `tests/unit/test_spike_encryption.py` and `tests/unit/test_spike_volume.py`.
- Local gate on Dec 16 (with INT-082, 7225f49): 10 of 11 gates; the dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

No new library in the app. `httpfs` is installed and loaded only in the spike's CI job, as Venkat allowed on Dec 14.
