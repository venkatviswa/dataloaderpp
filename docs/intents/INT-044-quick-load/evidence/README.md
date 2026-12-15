# INT-044 evidence

Part 1 is pinned to its feature commit fba5c45, part 2 to its own feature commit (see `gates-part2.md`). Synthetic names only (Northwind, Northwind Corp, NW UAT, Contoso, the made-up org ID 00D5g00000QLOAD and accounts Alder Works and Birch Supply); no real org, token, client or record value. No live Salesforce call: routing and the advisor run offline.

| File | What it shows |
|---|---|
| `red-run.md` | The new tests failing before the change |
| `gates.md` | `scripts/check.sh` at the part 1 commit, gate by gate |
| `red-run-part2.md` | The page's new tests failing before the page existed |
| `gates-part2.md` | `scripts/check.sh` at the part 2 commit, gate by gate |
| `screenshots/quick_load-<skin>-<size>.png` | The target step in each skin at 1280x800, 1440x900 and 1920x1080 |
| `screenshots/quick_load-mapping-<skin>-1280x800.png` | The mapping step: one field box per column, Not mapped to leave a column out |
| `screenshots/quick_load-check-<skin>-1280x800.png` | A check that blocks: the mapping tile, What blocks this load and the Load Advisor lines with rule IDs |
| `screenshots/quick_load-ready-<skin>-1280x800.png` | Approve and run with a fake runner and the code typed: summary, safeguards, settings and Run under the code |
| `screenshots/quick_load-production-<skin>-1280x800.png` | A production target: the read-only banner in words |
| `screenshots/quick_load-strict-<skin>-1280x800.png` | A strict workspace: the strict privacy banner in words |

Skins: standard, dark, high_contrast, glass. The ready screenshots use a fake runner: the window itself has none until INT-066.
