# INT-046 gates (preview build part)

Run on Dec 22, 2026, Linux, `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, on the working tree that became the INT-046 commit.

| Gate | Result |
|---|---|
| Lockfile | ok (`uv lock` changed only the dependency group's name, `spike` to `packaging`) |
| ruff lint and format | ok |
| mypy strict (242 files) | ok, no issues |
| Import contracts (7) | ok, all kept |
| Tests with coverage | 6,170 passed, 2 skipped, 5 deselected in 722 s |
| Core branch coverage | 99% (at least 90% needed) |
| Model allowlist | ok, 0 models |
| Deny-list scan | skipped (DLPP_DENY_LIST not set) |
| Secret scan | 0 findings |
| Dependency audit | could not run here: api.osv.dev is not reachable from this workspace (HTTP 403). It runs in CI. No dependency was added; PyInstaller was already in the lock under the old group name. |

## Trial build on Linux

The real spec, built with `uv run --frozen --group packaging pyinstaller packaging/dataloaderpp.spec` and `DLPP_NOTICES` set, then `python packaging/smoke_bundle.py --dist dist`:

- one folder `DataLoaderPP` with the windowed program and the console `dlpp`, the package's data files (brand, fonts, help, icons), its version metadata and `THIRD_PARTY_NOTICES.txt`;
- smoke: `dlpp --version` printed the project's version, `dlpp` alone printed the welcome, the console import read 42 rows and the recipe kept 37, and the window opened, drew and closed with exit code 0;
- the notices list 32 packages and the 2 bundled assets (Inter and Lucide); the two Windows-only packages are skipped on Linux and listed on Windows.

## Owed

The Windows and macOS builds run only on GitHub's runners: `preview-build.yml` by hand (`workflow_dispatch`) once the branch is pushed. Their smoke reports, archives, SBOMs and checksums are the evidence for the rest of INT-046 and for INT-049's packaged smoke.
