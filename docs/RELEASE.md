# Release

How a version goes from a green branch to a tag. CLAUDE.md §5 has the git flow; this file has the checklist and the packaging details. Signing certificates cost money and are Venkat's decision; MVP builds ship unsigned and labelled "preview, unsigned" (SPEC REL-05).

## Versioning

Semantic versions. MVP track 0.1.0 to 0.4.0, V1 track 0.5.0 to 1.0.0 (SPEC §18.1). Branch `build/X.Y.Z-slug`, annotated tag `vX.Y.Z`, `main` fast-forwarded to the tag.

## Checklist

1. Every intent in the release is green on the full gate and its done-when is met; the intent ledger has its commit.
2. Every exit-gate item in SPEC §18.1 for this release has a test or recorded evidence.
3. ARCHITECTURE and TEST_PLAN checked against what was built; gaps listed.
4. One `/code-review medium main...HEAD`; confirmed bugs fixed test-first in one commit.
5. Deny-list scan run once with the real list (`DLPP_DENY_LIST` set); nothing printed.
6. `uv audit` clean, or each finding recorded with a reason in Known issues.
7. License review of new dependencies (ARCHITECTURE tech stack table); third-party notices regenerated.
8. SBOM generated (CycloneDX) from `uv.lock` and attached to the release.
9. Builds produced on each target OS (not cross-built); smoke test: app starts, CLI `--version`, offline import and export of a synthetic file.
10. Checksums (SHA-256) published beside each artifact.
11. Venkat's acceptance check (for 0.4.0: one end-to-end run on a Developer Edition or scratch org with synthetic data).
12. CHANGELOG: Unreleased becomes the version, with Highlights, Upgrade notes, Added, Changed, Fixed, Security and Known issues.
13. Tag, fast-forward `main`, push branch, tag and main.

## Packaging

| Target | MVP | V1 |
|---|---|---|
| Windows x64 | PyInstaller one-folder bundle in a zip, unsigned | Installer (builder chosen by spike) with Authenticode signing |
| macOS Apple Silicon | `.app` in a DMG, unsigned (users must allow it in System Settings) | Developer ID signed `.app`, hardened runtime, notarized and stapled DMG, Gatekeeper test |

Signing keys and Apple credentials live only in protected CI secrets, never in the repository. No auto-updater in V1; upgrades are explicit, and schema migrations are transactional with recovery.

## Open items

- Code-signing certificate (Windows) and Apple Developer Program membership: cost, owner and timing are Venkat's call, needed before 1.0.0.
- Installer builder for Windows: picked in a V1 spike.
- Reproducible-build and provenance attestation level: decide before 1.0.0.
