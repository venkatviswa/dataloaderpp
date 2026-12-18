# Hand tests, Dec 17 (0.4.0 Loader)

Run by Venkat on his Mac against his own sandbox, with the made-up files in the test-data pack (`dataloaderpp-test-data-2026-12-17.zip`, files 01 to 09). No client data was used.

| Area | What was run | Result |
| --- | --- | --- |
| Step flow | Import, Profile, Prepare, Map, Validate, Load on 01 Accounts | Done. The screen problems found on the way were fixed in INT-109 to INT-115. |
| Upsert | 06 Accounts upsert with BillingCountryCode | Done. 100 of 100 rows succeeded after the fixes. |
| Other files | 02, 03, 04, 05 | Done |
| Quick Load | Ad hoc load from one file | Done |
| Query | SOQL workbench, read-only | Done |

Venkat reported the hand tests complete on Dec 18 ("hand tests finished I thought yesterday itself"). Only the results above were reported in detail.

Still open before the v0.4.0 tag, and separate from these hand tests: the packaged Windows and Mac runs (INT-049), the Developer Edition end-to-end run (INT-046), and the Disconnect vs Delete sign-in choice.
