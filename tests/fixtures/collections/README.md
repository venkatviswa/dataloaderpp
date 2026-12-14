# Collections answer fixtures (INT-037)

Synthetic answers in the shape Salesforce documents for REST sObject Collections create,
update and upsert [S5]: a JSON array with one entry per record, in request order, each with
`id`, `success`, `errors` (`statusCode`, `message`, `fields`) and, for upsert, `created`.
Every ID, name and message here is made up. No file came from a real org.

| File | Shape |
|---|---|
| insert-partial.json | three inserts, allOrNone false: two saved, the middle one failed with a missing required field |
| insert-rolled-back.json | three inserts, allOrNone true: one failed, the other two rolled back |
| update-ok.json | two updates, both saved, answered with 18-character IDs |
| upsert-mixed.json | three upserts: one created, one updated, one failed on a duplicate external ID |
| refused.json | a refusal of the whole request, as the usual error array |
