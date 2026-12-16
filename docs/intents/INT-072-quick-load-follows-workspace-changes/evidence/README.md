# INT-072 evidence

Pinned to commit 59fbd29. Synthetic data only (a made-up client, two made-up workspaces and a two-row file). No Salesforce call. Each step is held on its worker by an event in the tests, so the change lands while the page is busy.

| File | What it shows |
|---|---|
| `red-run.md` | The new tests failing before the change |
| `gates.md` | The local gate run and what CI still owes |

No screenshot: the page looks the same; only what happens after a busy step changed.
