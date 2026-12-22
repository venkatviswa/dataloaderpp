# INT-046: MVP acceptance and preview builds

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** REL-04, REL-05, CLI-16, AC subset in SPEC §16.2
- **ADRs touched:** none
- **Size:** about a day, most of it Venkat's live run
- **Status:** in progress. Dec 22, 2026: the preview build (workflow, spec, smoke, notices, SBOM, checksums) is committed locally on build/0.1.0-foundation and passes a trial build and smoke run on Linux; the Windows and macOS builds need a push and a run on GitHub's runners, then Venkat's Developer Edition run (Venkat, Dec 22: "Let's tag 0.4.0 and stabilize it")
- **Mockup:** none

## Why

The MVP is done when a real load works end to end on a Salesforce org that holds no client data, and when there are preview builds a person can install on Windows and macOS.

## Scope

- A synthetic end-to-end run on a Developer Edition or scratch org, run by Venkat.
- Unsigned preview bundles for Windows and macOS with checksums, each holding the windowed app and the console `dlpp` (CLI-16).
- README and CHANGELOG describe a loader, not a masking tool.
- The release checklist in RELEASE.md, done.

## Out of scope

- Signed builds (a signing certificate is Venkat's call before 1.0).
- The packaged smoke test and headless CLI journey, which are INT-049.

## Constraints

- Synthetic data only. No client org.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- The live run is Venkat's.

## Open questions

- None.

## How the preview build works

- `.github/workflows/preview-build.yml` runs by hand, on a `v*` tag or on a push to `build/0.1.0-foundation`, on `windows-latest` (x64) and `macos-latest` (arm64). It never publishes a release: the files stay as run artifacts for 30 days, and the release step stays Venkat's.
- `packaging/dataloaderpp.spec` builds one PyInstaller folder holding the windowed `DataLoaderPP` (the real app, `packaging/app_entry.py`) and the console `dlpp` (the real CLI, `packaging/dlpp_entry.py`), with the package's own files, its version metadata and `THIRD_PARTY_NOTICES.txt`. The console program leaves Qt and `dataloaderpp.ui` out. macOS: `DataLoaderPP.app`, named DataLoader++, macOS 14 or later.
- `packaging/third_party_notices.py` writes the notices from the `uv export` package list, the installed packages' licenses and license files, and the bundled Inter font and Lucide icons; a package with no license stops the build.
- The SBOM is CycloneDX 1.5 from `uv.lock` (`uv export --format cyclonedx1.5`); no new tool.
- `packaging/smoke_bundle.py` runs on the runner with a throwaway data folder and Qt offscreen: `dlpp --version` matches pyproject.toml, `dlpp` alone prints the welcome, the console program creates a workspace, imports `examples/accounts.csv` (42 rows) and runs `examples/tidy-accounts.recipe.json` (37 rows out), the app opens, draws and closes (`--smoke`), and the PE subsystems (Windows) or Info.plist names (macOS) are right.
- `packaging/finish_preview.py` makes `DataLoaderPP-VERSION-preview-unsigned-windows-x64.zip` or `...-macos-arm64.dmg` (hdiutil) and `SHA256SUMS-TARGET.txt` over every file kept.

## Departures

- The INT-002 spike workflow `.github/workflows/spike-packaging.yml` is removed, as this intent said; `spikes/int002/` stays as the spike's record. The `spike` dependency group is renamed `packaging` (same PyInstaller pin; `uv.lock` changes only that name).
- The smoke run's recipe step runs from the console program, not by clicking in the app: a runner has no person to click. The app's own part on a runner is open, draw and close. The steps in the window stay in Venkat's run sheet (INT-049).

## Files that change

- .github/workflows/preview-build.yml
- .github/workflows/spike-packaging.yml
- packaging/dataloaderpp.spec
- packaging/app_entry.py
- packaging/dlpp_entry.py
- packaging/smoke_bundle.py
- packaging/finish_preview.py
- packaging/third_party_notices.py
- pyproject.toml
- uv.lock
- spikes/int002/README.md
- tests/unit/_packaging.py
- tests/unit/test_preview_spec.py
- tests/unit/test_preview_smoke.py
- tests/unit/test_preview_finish.py
- tests/unit/test_preview_workflow.py
- docs/intents/INT-046-mvp-acceptance-and-preview-builds/intent.md
- docs/intents/INT-046-mvp-acceptance-and-preview-builds/evidence/red-run.md
- docs/intents/INT-046-mvp-acceptance-and-preview-builds/evidence/gates.md
- docs/ARCHITECTURE.md
- docs/TEST_PLAN.md
- docs/RELEASE.md
- CHANGELOG.md
- BUILD_STATUS.md

## Done when

- [ ] Venkat's synthetic end-to-end run on a Developer Edition or scratch org passes.
- [ ] Preview bundles for both targets exist with checksums (workflow ready; needs a push and a run on GitHub).
- [ ] RELEASE.md checklist done.
