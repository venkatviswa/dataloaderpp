# INT-018 evidence

Pinned to commit 7321335. Synthetic data only: Northwind-style accounts with made-up names, legacy IDs and state codes, created in the tests over a throwaway data folder. No Salesforce call and no network.

| File | What it shows |
|---|---|
| `red-run.md` | The failing test run before the code existed |
| `gates.md` | Gate summary, the done-when checks and the review |
| `import-recipe.md` | The Dec 14 Import recipe addition (28088f3): red run and gate |

## Screenshots

`screenshots/` holds the window rendered offscreen at 1,440 by 900 under each skin (standard.png, dark.png, high_contrast.png, glass.png): a 42-row synthetic account table with the recipe "Account cleanup" (trim Name, exact duplicates on Legacy_Id, value map on BillingState), the value-map step selected with its preview and editor, for comparison with mockup 03. Since the Import recipe addition the screenshots show the Import… button beside the recipe choice. `standard-duplicate-groups.png` shows the duplicate step selected, its two conflicting groups each waiting for a survivor, and the step off until they have one.
