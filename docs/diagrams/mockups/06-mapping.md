# Mockup 06: Mapping (approved)

Drawn Dec 13, 2026 on the mockups canvas (private artifact, screen 06 of 11). Venkat approved it as drawn on Dec 14, together with screens 04 to 10: "Screens look good. Yes show the icons. And make them very elegant". Built in INT-031.

Size 1280 × 800, Standard skin, synthetic data (Northwind contacts).

## Regions

- **Header:** "Mapping", the table, then Object ▾, Operation ▾ and "on" the external ID field ▾ for upsert.
- **Chips and actions:** mapped, need review, excluded and required counts; Import .sdl, Import Excel, Auto-suggest and Save mapping vN (primary).
- **Grid:** Source column, Target field, Match, Confidence, Note. Rows that need review are tinted. A column can be left out ("Excluded"), and a constant can fill a field on every row.
- **Review note under the grid:** "Suggestions are never applied without your review. Every change is saved in the mapping version history."
- **Details (right):** the selected row's target field facts (type, required on create, updateable), and for an owner column the User.Email translation counts with the choice for values that don't match: a named user, a named queue, or exclude those rows with a manifest.
- **Status bar:** workers, the verified environment, "Describe cached 10:51 AM", "Mapping v2 unsaved".

## As built in INT-031

- Header, actions, grid, review note, field facts and status line as drawn; the page reads the environment's cached metadata only and never signs in.
- The chips are one counts line ("N of M columns mapped · K suggested, to review"); Save stays off until every suggestion is accepted or changed.
- Not built in the window yet (backlog): constant rows, and the owner translation panel with the default owner choice. `dlpp xref build` and `dlpp validate` cover translation from the terminal.
