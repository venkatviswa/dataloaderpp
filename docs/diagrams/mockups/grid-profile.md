# Mockup: Data grid and profile view (approved)

Drawn Dec 13, 2026 on the mockups canvas (private artifact, the grid and profile screen). Venkat approved it as drawn on Dec 14: "That's good too". Built in INT-014.

Size 1280 × 800, Standard skin, synthetic data (accounts with Legacy_Id, Name, Industry, Phone, BillingState, AnnualRevenue, Fax, Region).

## Regions

- **Toolbar:** the table and its lineage ("Artifact v2 · recipe v3 applied"), Re-import options, Open in Prepare, "+ Filter", the sort ("Sort: Legacy_Id ↑"), "Columns (8 of 24)" and the row count ("48,213 rows, no filter").
- **Grid:** column headers with the inferred type ("Legacy_Id text · ID?", "AnnualRevenue mixed", "Fax empty"); nulls shown as "∅ null"; 100 rows a page with ‹ Prev, "Rows 1 to 100 of 48,213" and Next ›; under it "Counts exact · first page in 0.4 s".
- **Profile panel (selected column):** "Phone inferred: text", Exact or Sampled, Rows, Null or blank, Unique, Duplicates, Length "10 to 15", Formats; "Formats found" with each format's share, null or blank last.
- **Issues in this dataset:** "⚠ Mixed format Phone, 4 patterns, 1,204 rows"; "All null Fax, Details"; "Constant Region = East, Details"; "Candidate ID Legacy_Id, 2 repeats, 4 rows"; "⚠ Mixed type AnnualRevenue, 212 text, 212 rows". Each row count opens the affected rows in the grid.
- **Advice:** "Excluding Fax or Region is only advice: an empty or constant column can be a required field or an explicit clear." Buttons Add fix step and Exclude column….
- **Status bar:** workers, Salesforce, local storage free, grid page size 100.

## For 0.2.0

- Formats are shown as shapes ("(999) 999-9999"), never as a sample value, so the panel shows no record value by default (§6). Constant columns name no value.
- Tables are named by their step and size ("Imported table · 48,213 rows"); the workspace keeps no source file name.
- Re-import options, Add fix step and Exclude column… open with the Prepare screen (INT-018) and stay disabled here with that reason.
