# DataLoader++: build brief for Claude Code

Coding standards: @AGENTS.md (read it whole; it is short on purpose).

## 1. What this is

DataLoader++ is a local-first, open-source desktop app and CLI (`dlpp`) for Salesforce administrators and consultants: import and profile files, prepare data, map and preflight it, and load it with frozen, approved plans. The property that matters most: nothing reaches a Salesforce org that a person did not approve, against an org the app has verified. The first release track is the loader-first MVP (0.1.0 to 0.4.0); the privacy studio comes in V1.

Stack: Python 3.14, uv, PySide6, Polars, DuckDB, SQLite, Pydantic v2, HTTPX, keyring, pytest + pytest-qt + Hypothesis, ruff, mypy, import-linter. Runs on: Windows 11 x64 and macOS on Apple Silicon.

## 2. Context hygiene (read first)

**Start of every session (including after /clear):** read this file, then `git branch --show-current` and `git log --oneline -5`, then the next unfinished intent in `BUILD_PLAN.md` and its folder `docs/intents/INT-NNN-*/intent.md`. Say in three lines what the intent needs, then write its first failing test. Failing tests should exist within about 10 minutes.

**The human will /clear** after every intent commit, at every release boundary, and mid-release once context passes about 150k tokens. So commit and push as soon as an intent is green, never leave work uncommitted, and keep `BUILD_PLAN.md` "Known issues" current.

**Keep context small:**
- Never read SPEC, ARCHITECTURE or TEST_PLAN whole: `rg -n` the intent's IDs (for example `rg -n "CON-08|AC-36" docs/`) and read only those lines.
- Run pytest with `-q --tb=short`; pipe long output through `tail -n 40`; read files by line range.
- Run the full gate once per intent, before the commit.

**If compaction happened:** run the full gate, commit what is green, say "compacted, INT-NNN committed" and stop.

**Handoff note** (when asked, or close to auto-compact mid-intent): `.task-notes/INT-NNN-handoff.md` (gitignored), under 40 lines: files changed, tests and status, decisions made, next 3 actions. Then stop.

## 3. Where things are

| Path | What it is | How to read it |
|---|---|---|
| `BUILD_PLAN.md` | Releases in order; MVP releases broken into intents INT-001 onward; Known issues | Read the current intent only |
| `docs/intents/INT-NNN-*/` | `intent.md` (scope, guardrails, done-when), `design.md` when needed, `evidence/` | Read the current intent's folder |
| `docs/SPEC.md` | Requirements with IDs, decisions (§19.1), roadmap (§18). Source of truth | `rg` the intent's IDs |
| `docs/ARCHITECTURE.md` | Layers, modules, boundaries, data model, tech stack table | `rg` the module's section |
| `docs/TEST_PLAN.md` | Test layers, fixtures, tests per module, gates | `rg` the module's rows |
| `docs/adr/` | One ADR per decision | Read the ADRs that touch a module before changing it |
| `docs/THREAT_MODEL.md`, `docs/SUPPORT_MATRIX.md`, `docs/RELEASE.md` | Threats and their tests; supported objects, operations, API versions; release checklist | `rg` the topic |
| `docs/delivery/intent-ledger.md` | INT to SPEC IDs to commit and tag | Update when an intent lands |
| `docs/REVIEW.md`, `scripts/ain/` | Review standard; scope check, secret scanner and the Salesforce write guard from ain-kit | Before a commit or PR; `scripts/ain/README.md` says how to turn each off |
| `docs/intents/BACKLOG.md` | Parked ideas, no IDs | Add one line; never build from it |
| `AGENTS.md`, `docs/standards/` | Coding standards core and topic files (profiles A and D) | Open only the file AGENTS.md names for the task |

## 4. Rules that are never relaxed

1. **Test first.** Write the intent's tests from TEST_PLAN, run them, see them fail, and save the failing run (test names and the failure line, pasted, not summarized) to `.task-notes/INT-NNN-red.md` and to the intent's `evidence/`. Tests written against code that already exists can't fail first; say so in the report. The intent closes only when the full suite and gates are green: the full suite, not just the new tests, passes and ruff, mypy and import-linter are clean on Windows and macOS CI, with GUI tests part of that suite (SPEC STD-04, GUI-08).
2. **Never delete or weaken a safety test to make an intent pass:** approval binding, org verification, production read-only, redaction, no-password, import boundaries, advisor read-only. If a test must move, name its replacement and show it covers the same case first.
3. **No write without approval.** Any code path that can send a create, update, upsert or delete to Salesforce goes through the frozen plan, its hash and an approval record. A fake transport that fails on any non-GET guards every read-only path (advisor, schema, preflight).
4. **Boundaries:** only `connectors/salesforce/` talks to Salesforce; only `infrastructure/` touches keyring, files and SQLite; `core`, `engines`, `application` import neither PySide6 nor HTTPX; `cli` never imports PySide6. import-linter enforces it.
5. **Synthetic data only** in code, tests, fixtures, docs and defaults (Northwind-style names, `example.com` addresses, fake org IDs). Tests point the app's data folder at a temporary folder through `DLPP_DATA_DIR`, from a session-wide fixture, and a test checks the real default folder is still absent after the suite. The no-client-names scan reads its deny list from the file named by `DLPP_DENY_LIST`, skips when unset, matches whole words, runs after `git add`, and never prints the list.
6. **Python 3.14 and uv only:** `uv add`, never pip; commit `uv.lock`; `uv sync --frozen` in CI.
7. **No secrets or record values in logs, stdout, stderr, arguments, `registry.sqlite` or `state.sqlite`, and nothing but allowlisted UI preferences in `preferences.toml`** (no paths, names, IDs, URLs, secrets or record values; recents go in `registry.sqlite`, never in the TOML file; SPEC STO-01–03, STO-08). Secrets live only in the OS keyring. Never ask for, store or print passwords, tokens or keys. There is no password sign-in of any kind (CON-13).
8. **Decisions are recorded.** A change that makes or reverses a design decision adds an ADR in the same commit, with the next free number in `docs/adr/`. Open decisions in SPEC §19.1 (DEC-04 beyond the MVP interim rule, DEC-06, DEC-15) are Venkat's: if an intent needs one, stop and ask.
9. **No live or paid calls without asking.** Tests use fake transports. Tests marked `live` skip unless `-m live` is given, and only ever target a Developer Edition, scratch org or sandbox with synthetic data. Stop and ask before any live call or network install. In Claude Code, `scripts/ain/sf_guard.py` (wired in `.claude/settings.json`) blocks `sf` writes, deploys, anonymous Apex, `curl` posts to Salesforce and live-marked tests until Venkat approves the session; never edit or bypass it.
10. **Models:** no model is bundled or downloaded unless it is on `models/allowlist.yaml`; no Chinese-origin models (STD-06–08). The MVP ships no model.

## 5. Git and releases

- One branch per release: `build/X.Y.Z-slug` (for example `build/0.1.0-foundation`). One commit per intent: `<type>: INT-NNN <what>`. Push after each commit.
- Never `git stash`; for a baseline count use a worktree. Use `set -o pipefail`; check each gate's exit code; never chain a gate and `git commit` in one command.
- Before each push, check `git status` for untracked fixtures that `.gitignore` may drop.
- Release done = every intent's done-when met and green on the full gate, then a short ARCHITECTURE and TEST_PLAN check against what was built, then one `/code-review medium main...HEAD` of the release diff (fix only confirmed bugs, test-first, one commit), then the deny-list scan with the real list, then Venkat's acceptance check, then CHANGELOG (Unreleased becomes the version), annotated tag `vX.Y.Z`, fast-forward `main`, push branch, tag and main, and stop. See `docs/RELEASE.md`.

## 6. How to work

1. One intent at a time. Finish, commit, then the next. Don't read ahead. An intent that adds several modules commits at each green sub-step.
2. Before a new kind of module (adapter, CLI command, Qt widget), open the standards file AGENTS.md names for it.
3. Fast loop: only the affected test folder. Full gate (`bash scripts/check.sh`) only before a commit.
4. Stop after 3 failures of the same test; report what you tried and your best guess.
5. Log, don't rabbit-hole: anything outside the intent is one line in BUILD_PLAN "Known issues" or `docs/intents/BACKLOG.md`.
6. Before a commit, run `python scripts/ain/scan_secrets.py --staged` and review the diff with the three passes in `docs/REVIEW.md`; list the findings in the PR. `ain close-intent` checks the commit against the intent's Files that change list.
7. Docs move with the code: in the same commit, update ARCHITECTURE for new modules, TEST_PLAN rows, the intent ledger and CHANGELOG Unreleased.
8. Open design choices are decided before an intent starts. If the intent needs a choice SPEC leaves open, raise it in one line within 10 minutes and wait.
9. Every UI intent names its mockup (`docs/diagrams/mockups/`). Before the commit, render the screen with fake data and compare; after the commit, stop for Venkat's hand check.
10. Network-blocked downloads: use what is installed (`uv run --no-sync`), note it in the commit, don't retry in a loop.

## 7. End-of-intent report

INT-NNN and commit hash · tests added / total passing · each gate and its result · red run quoted from `.task-notes/INT-NNN-red.md` · what was not verified (live calls, other OS) · Known issues added · next intent · "ready for /clear".

## 8. Status

Current release: 0.1.0 Foundation (not started). Next intent: INT-001.
