# INT-039 red run

Tests and fixtures were written before any code (commits 8a7a446 and e9cee86 hold the intent only). Run on Dec 13, 2026:

```text
E   ModuleNotFoundError: No module named 'dataloaderpp.connectors.salesforce.bulk_query'
=========================== short test summary info ============================
ERROR tests/unit/test_core_bulk_query.py
ERROR tests/unit/test_bulk_query_client.py
ERROR tests/unit/test_bulk_query_service.py
ERROR tests/security/test_bulk_query_read_only.py
!!!!!!!!!!!!!!!!!!! Interrupted: 4 errors during collection !!!!!!!!!!!!!!!!!!!!
4 errors in 0.22s
```
