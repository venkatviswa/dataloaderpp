# INT-038 evidence

Pinned to commit 0b26d92. Synthetic data only: a five-row CSV table, uploads built in the tests and Salesforce answers written by hand in `tests/fixtures/bulk_ingest/` in the documented shape. No Salesforce call; a fake transport, a fake sink and a fake clock stand in.

| File | What it shows |
|---|---|
| `red-run.md` | The failing test run before the code existed |
| `gates.md` | Gate summary, the done-when checks and the review |
