# INT-031 evidence

Pinned to commit `<code-commit>`. Synthetic data only (a six-row made-up accounts table, a fake Account schema and a fake record finder); no real org, token, client or record value. No live Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The failing test runs before the change |
| `gates.md` | `scripts/check.sh` at the commit, gate by gate |
| `screenshots/mapping-*.png` | The Map page at 1,440 × 900: the table mapped to Account (upsert on Legacy_Key__c), two suggestions waiting for review and the field facts for Tier__c, in Standard, Dark, High contrast and Glass |
| `screenshots/validation-*.png` | The Validate page at 1,440 × 900 after a run: the four tiles (2 ready, 4 blocked), the issues by check and the rows behind the first issue, in all four skins |
