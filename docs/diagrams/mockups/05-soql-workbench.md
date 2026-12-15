# Mockup 05: SOQL workbench (approved)

Drawn Dec 13, 2026 on the mockups canvas (private artifact, screen 05 of 11). Venkat approved it as drawn on Dec 14, together with screens 04 to 10: "Screens look good. Yes show the icons. And make them very elegant". Built in INT-025.

Size 1280 × 800, Standard skin, synthetic data (Northwind accounts).

## Regions

- **Object explorer (left):** "Objects" with a filter; an object opens to its fields, each with its API name and type ("Name string(255)", "Legacy_Key__c ext ID, unique", "OwnerId ref User"); "Metadata cached 10:42 AM · Refresh" at the foot.
- **Banner:** "Production · read-only. Running against Northwind / Sales / PROD (00D…). Only SELECT queries run here." Production is said in words, never by color alone.
- **Query (centre):** a tab name, "Include deleted and archived records", the SOQL editor, Run and Cancel, the scope check ("about 1,940 rows, 1 query call") and "✓ Valid SELECT".
- **Results:** "Results: 1,940 rows in 1.8 s", Open as dataset, Export with manifest…, the virtual grid (EXP-02) and "Rows 1 to 100 of 1,940 ‹ Prev Next ›".
- **Export with manifest (right):** Format Parquet or CSV, Name, "Manifest records source org ID, query hash, row count, time, API, file checksum", "Default row cap 50,000; larger reads go through a Bulk query job. The query text is saved; literal values are never written to logs." Export and Cancel.
- **Status bar:** workers, the verified environment, API calls today, "History: 12 queries".

## Answers to the screen's open questions (approved as drawn)

- Row cap before a full export: 50,000.
- Object explorer: on the left.
- Saved SOQL queries: not drawn, so they come in V1 with the SQL console (SQL-01); 0.3.0 keeps this session's history.

## Rail

Venkat chose the icon-only rail on Dec 14 ("Yes show the icons. And make them very elegant"): every screen's rail shows icons with the page name in a tooltip and as the accessible name.
