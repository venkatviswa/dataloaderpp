# Mockup 03: Prepare (approved)

Drawn Dec 13, 2026 on the mockups canvas (private artifact, screen 03 of 11). Venkat approved it as drawn on Dec 14: "Good with mockups 02 and 03 too". Built in INT-018.

Size 1280 × 800, Standard skin, synthetic data (Northwind accounts).

## Regions

- **Applied steps panel (left, 290 px):** "Recipe · applied steps" with Undo and Redo; a numbered list of steps, each with a drag handle, an on/off box and a one-line summary ("4 Map values: BillingState · 14 values → 2-letter codes"); the selected step is outlined; an off step is greyed and can carry a warning ("⚠ 2 groups need a survivor"). "+ Add step ▾" and Replay all; an Add step box in four groups: Text (trim, case, replace, regex, split, join), Columns (rename, reorder, exclude, derive, cast), Rows (fill blanks, filter, exact duplicates), Values (dates and time zones, decimals, value map). Footer: Save and Export recipe.
- **Preview (centre):** "Preview: step 4" with "312 rows changed" and "0 errors", "Showing changed rows only" and a Changed only box; a table of row ID, a context column, and the step's column before and after; a changed cell shows ▲ and the new value, a value the step left alone shows ⚠ and "(no map)".
- **Duplicate groups:** "Step 6 duplicate groups: pick a survivor", a row per group with its conflicting columns, its rule and a choice; "Groups with conflicting values are never dropped silently. The step stays off until each group has a survivor."
- **Step editor (right, 280 px):** "Edit step 4: value map": column, From → To rows, "+ Add mapping", Values with no map (Leave as is and flag, Set to null, Fail the step), Match ignoring case; Apply, Cancel, Delete step.
- **Status bar:** "Changes apply on Save; the source file is never changed".

## For 0.2.0

- One file per recipe: Save replaces it, so the button reads "Save recipe" and the header shows the recipe's name, not a version number.
- The preview runs on the first 1,000 rows (the dry-run sample) and says so.
- Value maps match exact values; "Match ignoring case" is not offered until the transform supports it.
