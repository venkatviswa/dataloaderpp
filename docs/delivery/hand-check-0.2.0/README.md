# 0.2.0 hand check (20 to 30 minutes, Mac)

A short look at the offline studio before 0.3.0 starts. The full hand test is at the MVP. `sample-accounts.csv` here is made-up data (500 rows plus one repeated row, blank emails, `n/a` amounts, untidy regions, names with accents).

In 0.2.0 the window has no import or export button yet (Quick offline import is greyed out), so steps 3 and 9 use `dlpp`.

1. Get the code: `git fetch origin && git checkout build/0.1.0-foundation && git pull`
2. Install with the window: `uv sync --frozen --extra gui`
3. Make a workspace and import the sample:
   `uv run dlpp workspace create "Hand check" --unassigned`
   `uv run dlpp import docs/delivery/hand-check-0.2.0/sample-accounts.csv --workspace "Hand check" --unassigned`
   It should say 501 rows and 6 columns, delimiter comma (guessed). Keep the table ID it prints.
4. Open the app: `uv run dataloaderpp-gui`. On Home, open "Hand check" under Unassigned workspaces.
5. Data page: open the table, press Profile now. Look for the repeated row in Duplicates, blank Email values, and `n/a` flagged in Amount. Try a filter and a sort on the grid.
6. Press Open in Prepare. Add steps: trim and change case on Region, then cast Amount to decimal with quarantine. Check that the preview shows before and after, and that the ten `n/a` rows are set aside. Undo and redo once. Save.
7. Export recipe… to a file, then Import recipe and pick that file. The steps should come back the same.
8. Narrow the window to about 1,440 px wide and note how the preview reads (known to feel tight).
9. Run the exported recipe and export the result:
   `uv run dlpp recipe run <recipe.json> <table ID from step 3> --workspace "Hand check" --unassigned`
   `uv run dlpp export <new table ID> ~/Desktop/hand-check.csv --workspace "Hand check" --unassigned`
   It should say 501 rows in, 491 out. Open the CSV: no `__dlpp_row` column, and a manifest file beside it.
10. Switch the skin in the status bar: Standard, Dark, High contrast, Glass. Note anything hard to read.

Send back: what looked wrong or confusing, with a screenshot where it helps. When done, `uv run dlpp workspace archive "Hand check" --unassigned` tidies up (the files stay on disk).
