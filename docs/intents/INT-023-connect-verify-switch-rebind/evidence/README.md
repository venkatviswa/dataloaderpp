# INT-023 evidence

Pinned to the feat commit named in `gates.md`. Synthetic data only (fake sign-in openers, made-up org and user IDs, a made-up client); no real org, token or client detail. No live Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The failing test runs before the change |
| `gates.md` | `scripts/check.sh` at the commit, gate by gate |
| `screenshots/connect-dialog-*.png` | The Connect dialog for a sandbox leaf with the `sf` alias filled in, in Standard, Dark, High contrast and Glass |
| `screenshots/rebind-banner-*.png` | The window at 1,440 × 900 after a sandbox refresh: the Rebind needed banner, Identity mismatch in the tree and the last verification in the context pane, in all four skins |
