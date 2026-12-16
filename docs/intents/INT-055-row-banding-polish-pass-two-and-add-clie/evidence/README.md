# INT-055 evidence

Pinned to commit 1298965, the INT-055 feature commit. Synthetic names only (Northwind, Contoso Bank, Fabrikam); no real org, token, client or record value. No live Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The failing test run before the change |
| `gates.md` | `scripts/check.sh` at the commit, gate by gate |
| `screenshots/home-empty-standard.png` | Home with no client: "Add client…" first, the one-line Recent hint, and "Add your first client" under the empty tree |
| `screenshots/environments-*.png` | Home with Northwind selected: banded tree, the "…" on the hovered Sales row, "+ Add", and UAT's details with Connect and More, in Standard, Dark, High contrast and Glass |
| `screenshots/settings-*.png` | Settings with buttons at their natural width and the ticked check box, in all four skins |

Connect shows disabled in these shots because the screenshot window has no sign-in controller; in the app it is the filled main button.
