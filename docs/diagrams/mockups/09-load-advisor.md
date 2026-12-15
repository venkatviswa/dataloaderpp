# Mockup 09: Load Advisor (approved)

Drawn Dec 13, 2026 on the mockups canvas (private artifact, screen 09 of 11). Venkat approved it as drawn on Dec 14, together with screens 04 to 10. Built in INT-043.

Size 1280 × 800, Standard skin, synthetic data (Northwind accounts and contacts, a made-up org ID).

## Regions

- **Describe the load (left):** Object, Records, Operation; "Account count typed by you · Contact count measured from contacts_clean.parquet"; + Add object; Use files and mapping instead; Target (optional); "Offline: use the schema snapshot only"; Get advice; "Advice only. The advisor never writes to Salesforce or starts a load. A draft plan still goes through mapping, checks, budget and your approval."
- **Advice (right):** "Insert 200 Account, 500 Contact into … (org)"; lines for load order, linking, API, blocks, warnings and cost, each with citation chips; a Not checked box.
- **Actions:** Create draft plan from this advice, Export Markdown, Export JSON; "Same scenario and metadata give the same advice"; "Every line cites the check or estimate that produced it. Exports leave out record values."
- **Status bar:** "Advisor rules v1 · no model used".

## As built in INT-043

- Both panels, the notes and the status bar line as drawn.
- "Use files and mapping instead" became two controls: Use saved mappings (fills a row per saved mapping's object and operation) and Count from table (a workspace table's row count, marked measured).
- A picked target gives Schema snapshot advice by default, named as such on the advice; turning the snapshot off signs in and reads describes and /limits (Connected). The mockup's checkbox wording is kept.
- Citations sit on a second line under each advice line ("Cites ADV-02 describe Contact") instead of chips.
- Create draft plan from this advice is shown off with its reason until plans are made from the window.
- The second outside review (Dec 15) proposes decision cards for this screen; that rework belongs to the redesign intents.
