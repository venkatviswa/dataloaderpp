# Changelog

Release notes for DataLoader++. Each version lists Highlights first (what a user notices), then Upgrade notes (anything they must do), then Added, Changed, Fixed, Security and Known issues. Versions follow semantic versioning; the MVP track is 0.1.0 to 0.4.0 and the V1 track is 0.5.0 to 1.0.0. Add to Unreleased in the same commit as the change; at release, Unreleased becomes the version.

## Unreleased

### Highlights

- Repository starter: specification v0.6, architecture, test plan, threat model, support matrix, release checklist, ADR-0001 to ADR-0019 and the MVP build plan (INT-001 to INT-049).

### Upgrade notes

- None (no code yet).

### Added

- Documentation set and coding standards (profiles A and D).
- ain-kit 0.2.0 guardrails: intent template with Out of scope, Constraints, Open questions, Files that change and Departures; `docs/REVIEW.md`; `scripts/ain/` scope check, secret scanner and the Salesforce write guard, wired as a Claude Code hook in `.claude/settings.json`.

### Changed

- Nothing yet.

### Fixed

- Nothing yet.

### Security

- Rules that every release must keep are listed in AGENTS.md "This repository" and docs/THREAT_MODEL.md.

### Known issues

- See BUILD_PLAN.md "Known issues".

<!--
Template for a release:

## X.Y.Z (YYYY-MM-DD)

### Highlights
### Upgrade notes
### Added
### Changed
### Fixed
### Security
### Known issues
-->
