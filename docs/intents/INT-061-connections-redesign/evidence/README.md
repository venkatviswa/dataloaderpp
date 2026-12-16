# INT-061 evidence

Pinned to commit 7274fef, the INT-061 feature commit. Synthetic data only: `scripts/ui_screenshots.py --connect` builds a registry for client "Acme Synthetic" with the family "Acme Core" and sandboxes UAT and QA, and signs in through the test suite's fake `sf` CLI opener. The org IDs shown are the suite's made-up ones (00D5g00000SyNthEAF, 00D5g00000OtHerEAF). No real org, client, consumer key or record, and no Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The failing test runs before the change |
| `gates.md` | `scripts/check.sh` at the commit, gate by gate |
| `screenshots/connect-choose-<skin>.png` | Choosing: the header with the mark and the declared type and login host; the browser card picked with its consumer key and My Domain fields; the sf CLI card; the certificate card greyed with its V1 chip |
| `screenshots/connect-verifying-<skin>.png` | Verifying with the sf CLI: the first step in progress, the others waiting, only Cancel in the footer |
| `screenshots/connect-confirm-<skin>.png` | A first binding: the sign-in step done, Confirm the org in progress, and the org typed back in the dialog |
| `screenshots/connect-stopped-<skin>.png` | Stopped: an org that blocks the app; the first step marked stopped, the reason on the warning card, What to send your admin, Technical details open (method, state, error kind), Back to sign-in options and Try again |
| `screenshots/rebind-<skin>.png` | The Rebind dialog after a sandbox refresh: the warning card, the plans card (none here), and the profile and new org ID card |

Each state is shown in Standard, Dark, High contrast and Glass (20 pictures). Fonts differ per machine, so the pictures are for looking at, not comparing. They were rendered offscreen on Linux with the bundled Inter and the system's monospace font. High contrast draws a stopped step's mark in white, because its amber can't keep 7:1 on black.
