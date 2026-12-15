# INT-064 evidence

Pinned to commit `133239b`. Synthetic data only: `scripts/ui_screenshots.py --jobs` builds three jobs on the test suite's made-up five-row plan (an insert with three rows committed and two failed, one that succeeded, and a Bulk job still running) against the fake environment "Acme UAT" with a made-up org ID, and picks the partial one. No real org, client or record, and no Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The failing test runs before the change |
| `gates.md` | `scripts/check.sh` at the commit, gate by gate |
| `screenshots/jobs-<skin>-<width>x<height>.png` | The Jobs page: the title row with the job count; the job history with its search box and each job as a painted row (icon in the state's tone, environment, API and time, the state as a chip); the selected job with "Insert to Acme UAT completed with errors", "3 committed · 2 failed · 0 not sent", the line that adds them up, Review 2 errors and Create retry table… as the one primary; the five tabs with their counts; Overview with the target, org ID, plan hash, approval, five tiles, the quality bar and the stages with their times |
| `screenshots/jobs-errors-<skin>-1280x800.png` | The Errors tab: errors by code with what each usually means; the picked code's rows with values hidden and Reveal |
| `screenshots/jobs-timeline-<skin>-1280x800.png` | The Timeline tab: the journal as a rail, each step with its time, what happened and the counts |

Each skin (Standard, Dark, High contrast, Glass) is shown at 1280x800, 1440x900 and 1920x1080, plus the two tabs at 1280x800 (20 pictures). Fonts differ per machine, so the pictures are for looking at, not comparing. They were rendered offscreen on Linux with the bundled Inter. The Context pane steps aside on this page, as on Map and Validate.
