# INT-003 gate run

Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 14, 2026, at commit 072f141 (the scripts are unchanged since 29c1123). `bash scripts/check.sh`: 10 of 11 gates passed. Tests: 3,066 passed, 2 skipped. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy).

GitHub Actions is stopped, so the Windows and macOS gate job is owed (`docs/delivery/ci-owed.md`).

The live runs were Venkat's, on his work Mac on Dec 14, 2026; results in `spike.md` Part 2. The cloud workspace made no Salesforce call.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Security] The live results in `spike.md` hold key names and outcomes only: no token, consumer key, org ID, user ID, username or instance URL.
- [Spec] The spike code lives in `spikes/int003/`, outside `src/`, so mypy does not check it; ruff does. INT-021 and INT-022 replace it.
- [Bugs] `pkce_loopback.py` waits for one callback and times out; a browser that upgrades the loopback to https looks like a timeout. INT-022 must say why.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
