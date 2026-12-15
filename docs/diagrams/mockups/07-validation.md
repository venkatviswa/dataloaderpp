# Mockup 07: Validate (approved)

Drawn Dec 13, 2026 on the mockups canvas (private artifact, screen 07 of 11). Venkat approved it as drawn on Dec 14, together with screens 04 to 10. Built in INT-031.

Size 1280 × 800, Standard skin, synthetic data (Northwind contacts).

## Regions

- **Title line:** "Validate · table · mapping vN → Object operation on the environment", "Checked 10:58 AM, 5,000 rows" and Re-run checks.
- **Four tiles:** Ready locally, Warning, Blocked, Unknown.
- **Issues by check (left):** one line per check and field with its row count, blocked first, then warnings, then unknown.
- **The selected issue (right):** its heading with the row count, a plain explanation, the rows (Row, the key, the value, and Length for a too-long value), "Showing 4 of 22", then Fix in recipe, Exclude these rows and Export issue rows.
- **Footer:** "These checks run on your computer against cached metadata. They are not a Salesforce dry run: triggers, flows and validation rules can still reject rows.", Export clean rows, and Go to load (N blocked), off while any row is blocked.
- **Status bar:** workers, the verified environment, metadata cached time, "Excluded rows are listed in the run manifest".

## As built in INT-031

- Title, tiles, issues by check, the selected issue's rows, footer and Go to load as drawn. Go to load stays off in 0.3.0 and says loading arrives in 0.4.0.
- "Fix in recipe" reads "Fix in Prepare": it opens Prepare with a fix step on that column. A truncate step is Venkat's call (backlog), so the button never truncates by itself.
- The rows table shows up to 200 rows of the issue in a scrolling list ("Showing 200 of 1,240").
- A "Look up parent keys in the org" box signs in for the lookup checks; without it lookups stay unknown and nothing reaches Salesforce.
- "Put rows back" undoes Exclude these rows.
- Checks run off the window's thread, so the window stays usable.
