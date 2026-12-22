# INT-049 gates (the parts that need no person)

Run on Dec 22, 2026, Linux, `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, on the working tree that became the INT-049 commit, the preview build review fixes and the 0.4.0 release draft that follow it (one run covers all three).

| Gate | Result |
|---|---|
| Lockfile | ok (the version moved to 0.4.0; nothing else changed) |
| ruff lint and format | ok |
| mypy strict (242 files) | ok, no issues |
| Import contracts (7) | ok, all kept |
| Tests with coverage | 6,201 passed, 2 skipped, 5 deselected in 634 s |
| Core branch coverage | 99% (at least 90% needed) |
| Model allowlist | ok, 0 models |
| Deny-list scan | skipped (DLPP_DENY_LIST not set) |
| Secret scan | 0 findings |
| Dependency audit | could not run here: api.osv.dev is not reachable from this workspace (HTTP 403). It runs in CI. No dependency was added. |

## Screenshots

An earlier full run drew the 12 screens inside the test process and found every one about 1% off its baseline (text antialiasing), though the same screens matched when drawn alone. The screens are now drawn in a fresh process, and the baselines were written again that way. They then matched on a second run, inside the whole GUI suite in random order (770 passed), and in the full run above.

## Owed

- The first CI run: the screenshot baselines were made in this workspace, and the CI Linux runner may draw text differently. If it does, the baselines are written again on CI's image in a reviewed change.
- The packaged smoke on Windows and macOS: the Preview build workflow, once pushed.
- Venkat's runs in docs/delivery/run-sheet-0.4.0.md.
