# Backlog

Parked ideas. No IDs, no estimates, no commitment. An idea leaves this file only when Venkat moves it into SPEC (with requirement IDs) and BUILD_PLAN (as an intent or a release scope line). Never build from this file.

| Idea | Why it might matter | Where it would land | Added |
|---|---|---|---|
| Load Advisor LLM follow-up layer: ask follow-up questions about the advice, answered from advisor findings and schema metadata only, never rows; opt-in per client; cannot act | Users ask "why" and "what if" after the rule-based answer | V2, SPEC ADV-10, ADR-0014 | Dec 9, 2026 |
| Shared Quick Load templates between team members, as exported versioned files | Teams repeat the same loads | V1.x | Dec 9, 2026 |
| Optional authorized sandbox inventory discovery | Saves manual registration of many sandboxes | Later, SPEC ENV-11 | Dec 9, 2026 |
| Auto-update channel for signed releases | Fewer manual upgrades | After V1, SPEC §17 | Dec 9, 2026 |
| Restore an archived client, org family or environment | Archive is one-way in INT-006; a mistaken archive needs a new entry | V1.x, SPEC ENV-02 | Dec 13, 2026 |
| Recovery check for an interrupted workspace assign | A crash between the folder move and the index write leaves the index on the old folder; open refuses, but nothing repairs it | With INT-012 or the first workspace repair tool | Dec 13, 2026 |
| Stream large CSV imports | INT-009 reads the whole file into memory to hash and store it; very large files need streaming | With the performance fixtures (SPEC §14) | Dec 13, 2026 |
