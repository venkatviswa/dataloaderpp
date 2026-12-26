# Release

How a version goes from a green branch to a tag. CLAUDE.md §5 has the git flow; this file has the checklist and the packaging details. Signing certificates cost money and are Venkat's decision; MVP builds ship unsigned and labelled "preview, unsigned" (SPEC REL-05).

## Versioning

Semantic versions. MVP track 0.1.0 to 0.4.0, V1 track 0.5.0 to 1.0.0 (SPEC §18.1). No version before 0.6.0 was tagged: on December 26, 2026 Venkat chose 0.6.0 as the first tag, holding everything built for 0.1.0 to 0.6.0. Branch `build/X.Y.Z-slug`, annotated tag `vX.Y.Z`, `main` fast-forwarded to the tag. Patch releases (for example 0.6.1 after 0.6.0) carry bug fixes only, on a branch `fix/X.Y.Z` cut from the release tag; each fix is also carried into the next feature release's branch.

## Checklist

1. Every intent in the release is green on the full gate and its done-when is met; the intent ledger has its commit.
2. Every exit-gate item in SPEC §18.1 for this release has a test or recorded evidence.
3. ARCHITECTURE and TEST_PLAN checked against what was built; gaps listed.
4. One `/code-review medium main...HEAD`; confirmed bugs fixed test-first in one commit.
5. Deny-list scan run once with the real list (`DLPP_DENY_LIST` set); nothing printed.
6. `uv audit` clean, or each finding recorded with a reason in Known issues.
7. License review of new dependencies (ARCHITECTURE tech stack table); third-party notices regenerated.
8. SBOM generated (CycloneDX) from `uv.lock` and attached to the release.
9. Builds produced on each target OS (not cross-built), each holding the windowed app and the console `dlpp` (CLI-16); the packaged smoke test below passes on each supported OS, with evidence saved (GUI-07, from 0.4.0).
10. Checksums (SHA-256) published beside each artifact.
11. Venkat's acceptance check (for 0.6.0: the run sheet in `docs/delivery/run-sheet-0.6.0.md`, including one end-to-end run on a Developer Edition org with synthetic data).
12. CHANGELOG: Unreleased becomes the version, with Highlights, Upgrade notes, Added, Changed, Fixed, Security and Known issues.
13. Tag, fast-forward `main`, push branch, tag and main.

## Packaged smoke test

Run on a real display, on each supported OS, for every release from the 0.4.0 preview (SPEC GUI-07). Automate it where a runner allows; otherwise work through this list by hand and save the evidence (screenshots or terminal output, with synthetic data only) in the release's evidence folder.

1. Install the Windows build, or open the DMG and copy the `.app` on macOS.
2. PATH step. Windows installer (V1): check that the install option to add the `bin` folder to the user's PATH is on by default, then open a new terminal and confirm `dlpp` resolves; after uninstall, confirm the PATH entry is gone. Windows MVP preview zip: how `dlpp.exe` reaches the PATH is TBC (INT-002), so run it by its full path. macOS: run `dlpp` from `Contents/MacOS/dlpp` inside the `.app`, then, where the build has it, use the opt-in "Install command-line tool" action and confirm `~/.local/bin/dlpp` runs.
3. Launch the app; open the synthetic demo workspace.
   On macOS, while it runs, Cmd-Tab and the menu bar both show the name DataLoader++ with the DL++ icon, not Python (INT-089; a run from source with `uv run dataloaderpp-gui` still shows Python, which is expected). Check the bundle's names too: `/usr/libexec/PlistBuddy -c 'Print :CFBundleName' DataLoaderPP.app/Contents/Info.plist` and the same with `:CFBundleDisplayName` each print `DataLoader++`.
4. Run one offline recipe and check its row count.
5. Quit cleanly.
6. Run `dlpp --version` and one offline command from the installed console executable, and confirm on Windows that output appears in the terminal.

## Packaging

| Target | MVP | V1 |
|---|---|---|
| Windows x64 | PyInstaller one-folder bundle in a zip, unsigned, with the windowed app and a console `dlpp.exe` (CLI-16) | Installer (builder chosen by spike) with Authenticode signing of both executables; `dlpp.exe` in a `bin` folder added to the user's PATH (option, on by default, removed on uninstall) |
| macOS Apple Silicon | `.app` in a DMG, unsigned (users must allow it in System Settings), with `dlpp` at `Contents/MacOS/dlpp` | Developer ID signed `.app`, hardened runtime, notarized and stapled DMG, Gatekeeper test; opt-in link of `dlpp` into `~/.local/bin` |

The MVP preview is built by `.github/workflows/preview-build.yml` (INT-046), by hand, on a `v*` tag or on a push to `build/0.1.0-foundation` or `build/0.6.0` (GitHub starts a workflow by hand only when the file is on `main`): `packaging/dataloaderpp.spec`, then `packaging/smoke_bundle.py` (the runner's share of the packaged smoke test), `packaging/third_party_notices.py`, a CycloneDX SBOM from `uv.lock` and `packaging/finish_preview.py` (archive and `SHA256SUMS`). It keeps the files as run artifacts and publishes nothing.

Signing keys and Apple credentials live only in protected CI secrets, never in the repository. No auto-updater in V1; upgrades are explicit, and schema migrations are transactional with recovery.

## Open items

- Code-signing certificate (Windows) and Apple Developer Program membership: cost, owner and timing are Venkat's call, needed before 1.0.0.
- Installer builder for Windows: picked in a V1 spike.
- Reproducible-build and provenance attestation level: decide before 1.0.0.
- Two executables from one PyInstaller bundle, and signing and notarizing both: TBC in the packaging spike (INT-002, SPEC CLI-16).
