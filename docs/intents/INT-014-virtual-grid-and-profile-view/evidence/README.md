# INT-014 evidence

Pinned to commit 1e33fde. Synthetic data only: accounts named "Synthetic A" and the like, made-up legacy IDs and 555 phone numbers, created in the tests over a throwaway data folder. No Salesforce call and no network.

| File | What it shows |
|---|---|
| `red-run.md` | The failing test run before the code existed |
| `gates.md` | Gate summary, timing, the done-when checks and the review |

## Screenshots

`screenshots/` holds the window rendered offscreen at 1,440 by 900 under each skin (standard.png, dark.png, high_contrast.png, glass.png): 240 synthetic accounts, profiled, sorted by Legacy_Id, with the Phone column selected and its formats and the table's issues in the profile panel, for comparison with the grid and profile mockup.
