# Intent ledger

One row per intent: what it was for (SPEC IDs), where it landed (commit or PR) and which release shipped it. Update the row in the intent's own commit. Status is one of planned, in progress, done, dropped (with a reason in Notes).

| Intent | Title | SPEC IDs | Commit / PR | Tag | Status | Notes |
|---|---|---|---|---|---|---|
| INT-001 | Repo skeleton and gates | STD-01–05, STD-08, CLI-17, AC-34 | 7e1a8c6 | v0.1.0 (planned) | done | CI run 49114685780 green on Windows and macOS |
| INT-002 | Spike: wheels and packaging | STD-01, §17, CLI-16, [S29] | 9699fef | v0.1.0 (planned) | done | Spike run 49115833013 green on Windows and macOS; DEC-02 and DEC-03 decided by Venkat Dec 13, 2026 |
| INT-003 | Spike: sign-in | CON-01, CON-04, CON-08, CON-10 | 29c1123 | v0.1.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md); both live runs passed on Venkat's work Mac Dec 14; DEC-05 decided |
| INT-004 | Spike: encryption and volume detection | ENC-01–06, DEC-04 | — | v0.1.0 (planned) | in progress | Venkat said yes to httpfs in the spike's CI job (Dec 14); his Mac answered encrypted; Windows not run on a real machine (no Windows laptop). Waits only on the CI run once GitHub Actions works |
| INT-005 | Core contracts and redacting logger | §5, §11.2, CLI-08, AC-17 | 9dfa900 | v0.1.0 (planned) | done | Gate run 49118675338 green on Windows and macOS; canary covers 10 planted values and found a handler leak, fixed |
| INT-006 | Registry persistence | ENV-01, ENV-02, ENV-05, ENV-10, §5.1.1, STO-01, STO-05, ENC-06 | 07d7a2e | v0.1.0 (planned) | done |  |
| INT-007 | Client-scoped workspace and artifact store | ENV-09, ENC-01, ENC-06, STO-06, STO-07, STO-09, §18.2 | a696e56 | v0.1.0 (planned) | done | Part 1 b856d5e, part 2 a696e56 |
| INT-008 | CLI skeleton and exit codes | CLI-01, CLI-07, CLI-08, STO-02–04 | 85edf7c | v0.1.0 (planned) | done | Gate run 49120573044 green on Windows and macOS; Typer CLI, ADR-0020 exit codes, preferences.toml with STO-04 precedence |
| INT-009 | CSV import | EXP-01, §5.2 | 4012c54 | v0.2.0 (planned) | done | Dec 14 review fix 382c47d: whole __dlpp_ prefix reserved (docs/delivery/review-fix-2026-12-14.md) |
| INT-010 | XLSX import | EXP-01, T-06 | 2f39c35 | v0.2.0 (planned) | done | openpyxl added Dec 13 at Venkat's request. Closed on local checks; CI run owed (docs/delivery/ci-owed.md); Dec 14 review fix 382c47d: whole __dlpp_ prefix reserved (docs/delivery/review-fix-2026-12-14.md) |
| INT-011 | Profiling engine | EXP-03–06 | 5e654ac | v0.2.0 (planned) | done |  |
| INT-012 | Desktop shell | §3.2, NFR accessibility, STO-02–04, STO-08, GUI-01 | d1fd9e5 | v0.2.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md); hand check by Venkat owed; skins Standard, Dark, High contrast and Glass (docs/planning/v0.5-queue.md) |
| INT-013 | Environment Manager dock (offline) | ENV-01–08, ENV-10 | 44e123b | v0.2.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md); hand check on the real window is Venkat's |
| INT-014 | Virtual grid and profile view | EXP-02, EXP-05 | 1e33fde | v0.2.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md); hand check on the real window is Venkat's; Excel and Parquet imports now count as tables |
| INT-015 | Transform operations | PREP-01–03, PREP-05 | abd50fd | v0.2.0 (planned) | done | Dec 14 review fix 382c47d: whole __dlpp_ prefix reserved (docs/delivery/review-fix-2026-12-14.md) |
| INT-016 | Recipe model | PREP-06, §7.2, CLI-09 | 96acde2 | v0.2.0 (planned) | done |  |
| INT-017 | Exact duplicates | PREP-04 | b64d75a | v0.2.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md); Dec 14 review fix 382c47d: whole __dlpp_ prefix reserved (docs/delivery/review-fix-2026-12-14.md), duplicate edge tests added |
| INT-018 | Prepare screen | PREP-01–06 | 7321335 | v0.2.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md); hand check on the real window is Venkat's; recipe steps can be switched off and duplicate survivors picked by hand; Dec 14 review fix 382c47d: a conflict group offers one row per version with its size; Dec 14 addition 28088f3: Import recipe button |
| INT-019 | Export and whole-field handling | PREP-09, §2 privacy row, PRV-06, LDS-04 | 06b6aed | v0.2.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md) |
| INT-020 | Connection profiles and keyring | CON-02, CON-03, CON-07, CON-13, ENV-07 | bb9aa55 | v0.3.0 (planned) | done | keyring and truststore added (Venkat: "Add both", Dec 14). Closed on local checks; CI run owed (docs/delivery/ci-owed.md). |
| INT-021 | Delegated `sf` CLI sign-in | CON-08, CON-04, CON-10, CLI-14, AC-36 | c2b2b1b | v0.3.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md). Live `dlpp login` by Venkat owed. |
| INT-022 | ECA PKCE sign-in | CON-01, CON-04, CON-05, CLI-14, AC-36 | c1ee1bd | v0.3.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md). Live PKCE run owed (Venkat). |
| INT-023 | Connect, verify, switch and rebind | ENV-06, ENV-08, ENV-11, ENV-12 | 6b3897a | v0.3.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md). Live connect owed (with INT-046). |
| INT-024 | Schema service | §9.2, VAL-06 | 1a2fa4c | v0.3.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md) |
| INT-025 | SOQL workbench | §9.2, EXP-02 | bf23123 | v0.3.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md). Icon-only rail built here (Venkat, Dec 14). Live query owed (with INT-046). |
| INT-026 | Mapping engine | VAL-01, VAL-02 | d38025b | v0.3.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md) |
| INT-027 | Validation checks | VAL-03, VAL-05, VAL-07, LDS-10 | 046e2aa | v0.3.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md) |
| INT-028 | Lookup validation | VAL-04 | 25a05dd | v0.3.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md) |
| INT-029 | `.sdl` and Excel mapping import | VAL-09, VAL-10 | d970816 | v0.3.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md) |
| INT-030 | Translation tables | XREF-01–05, XREF-09 | f959d3c | v0.3.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md); DEC-12 block by default with an optional plan default owner |
| INT-031 | Mapping and Validation screens | VAL-01–07, XREF-03 | 2537f20 | v0.3.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md). Metadata from the cache only; live Map and Validate owed (with INT-046). |
| INT-032 | CLI read commands and offline advise stub | CLI-04, CON-04, CON-06, AC-25 (read), AC-32 (read) | fabf292 | v0.3.0 (planned) | done | Adds schema freshness (agreed Dec 14). Closed on local checks; CI run owed (docs/delivery/ci-owed.md). Live run owed with INT-046. |
| INT-033 | Frozen plans and approval records | CLI-05, §11.2, AC-11, AC-24 | f2d0bd6 | v0.4.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md) |
| INT-034 | Load settings and serializers | LDS-01–05, LDS-08, LDS-10 | c6b80d8 | v0.4.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md) |
| INT-035 | API router and budget preflight | §9.3, BUD-01–05, DEC-10, AC-29 | 652235f | v0.4.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md) |
| INT-036 | Job journal and recovery | §11.2, §11.4, T-09, §18.2 | 7b3f68a | v0.4.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md) |
| INT-037 | REST Collections adapter | §9.3, LDS-05 | 88e3d0f | v0.4.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md) |
| INT-038 | Bulk 2.0 ingest adapter | §9.3, LDS-05, LDS-08 | 0b26d92 | v0.4.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md) |
| INT-039 | Bulk 2.0 query adapter | §9.3, EXP-01 | 7eb3763 | v0.4.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md) |
| INT-040 | Reconciliation, error workbench and retry | §11.3, §11.4, AC-12 | 3e15ccc | v0.4.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md) |
| INT-041 | Load Advisor engine and `dlpp advise` | ADV-01–09, ADV-11, AC-35 | ad6b9f3 | v0.4.0 (planned) | done | Closed on local checks; CI run owed (docs/delivery/ci-owed.md) |
| INT-042 | Jobs and Errors screens | §11.3, ENV-06, ENV-08, GUI-04 | f8a36a1 | v0.4.0 (planned) | done | Mockup 08 with Not sent in place of Excluded; Cancel for Running Bulk jobs only, written to the journal and honoured by the Bulk runner; reveal confirmed once per job, at most 200 rows, logged without values. Reads journals only: `dlpp plan create`, `dlpp run` and starting a job from the window are not built yet (INT-044, INT-045 part 2). Closed on local checks; CI run owed (docs/delivery/ci-owed.md). Hand look owed. |
| INT-043 | Load Advisor screen | ADV-01–09, §3.2, GUI-04 | — | v0.4.0 (planned) | planned | |
| INT-044 | Quick Load | QL-01–05, QL-08, REL-03, GUI-04 | — | v0.4.0 (planned) | planned | |
| INT-045 | CLI plan and interactive run | CLI-05, CLI-07, AC-32 | 2980fa8 | v0.4.0 (planned) | done | Part 1 (plan list/show/approve, job commands) closed on local checks; plan create and run reopen with INT-023; CI run owed (docs/delivery/ci-owed.md) |
| INT-046 | MVP acceptance and preview builds | REL-04, REL-05, CLI-16, AC subset in SPEC §16.2 | — | v0.4.0 (planned) | planned | |
| INT-047 | CLI setup commands | CLI-11, CLI-12, CLI-13, ENV-01, ENV-02, ENV-06, ENV-09, ENV-10, STO-09 | 3f5ea91 | v0.2.0 (planned) | done | Added in SPEC v0.6 round 2 |
| INT-048 | GUI test harness | GUI-01, GUI-02, GUI-03, GUI-05, GUI-06 (tooling), GUI-08 | 5179071 | v0.2.0 (planned) | done | Added in SPEC v0.6 round 2. Closed on local checks; CI run owed (docs/delivery/ci-owed.md) |
| INT-049 | Packaged smoke and headless CLI journey | GUI-06, GUI-07, CLI-15, CLI-16, CLI-17, AC-39, AC-40 | — | v0.4.0 (planned) | planned | Added in SPEC v0.6 round 2 |
| INT-050 | Offline CLI commands | CLI-02, CLI-07, CLI-08, CLI-15, AC-32 (offline) | 0845f44 | v0.2.0 (planned) | done | Split from INT-019 on Dec 13. Closed on local checks; CI run owed (docs/delivery/ci-owed.md) |
| INT-051 | Delimiter guess and Parquet import | EXP-01, EXP-07 | d2febc7 | v0.2.0 (planned) | done | Added Dec 13 at Venkat's request; Parquet import pulled from V1 into the MVP. Closed on local checks; CI run owed (docs/delivery/ci-owed.md); Dec 14 review fix 382c47d: whole __dlpp_ prefix reserved (docs/delivery/review-fix-2026-12-14.md) |
| INT-052 | Safe artifact writes, memory and wide profiling | STO-06, STO-07, EXP-05, §14 | e21ec9b | v0.2.0 (planned) | done | Added Dec 14 from an outside code review (Venkat: "Go with that"). Closed on local checks; CI run owed (docs/delivery/ci-owed.md). Recipe runs at 5M x 50 and 1M x 300 still need more memory (BACKLOG) |
| INT-053 | Streaming recipe runs, import spill and memory guard | PREP-01–06, EXP-01, STO-07, §14 | dbeb87f | v0.2.0 (planned) | done | Added Dec 14 (Venkat: "Add INT-053 to MVP", after "Use lazyframes may be ?"). Closed on local checks; CI run owed (docs/delivery/ci-owed.md). |
| INT-054 | UI polish pass | §3.2, NFR accessibility, GUI-01, GUI-06 | 7debda9 | v0.3.0 (planned) | done | Added Dec 14 (Venkat: "Add INT-054"). Closed on local checks; CI run owed (docs/delivery/ci-owed.md). Hand check by Venkat owed. |
| INT-055 | Row banding, polish pass two and add-client prompt | §3.2, GUI-01, GUI-06 | 1298965 | v0.3.0 (planned) | done | Added Dec 15 after Venkat's hand look ("could use some more polishing", alternate row banding, couldn't find add client); Environment Manager rework added the same night (changes mockups 02 and 04). Closed on local checks; CI run owed (docs/delivery/ci-owed.md). Hand look owed. |
