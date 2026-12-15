# INT-062: Mapping redesign

- **Release:** 0.3.0 (visual standard, seventh slice)
- **SPEC IDs:** §9.2, MAP-01 to MAP-08, VAL-01, VAL-02, GUI-01, GUI-02, GUI-05
- **ADRs touched:** none
- **Size:** about a day; the page is re-laid, the grid gains status chips, and a Connect view draws links as arrows (added the same afternoon at Venkat's ask)
- **Status:** done
- **Mockup:** mockup 06 (approved Dec 14) in the Dec 15 visual standard, with the outside review's Mapping notes (relayed Dec 15, 04:51Z)

## Why

Venkat accepted the Data Explorer in the new look on Dec 15, 2026 ("This new data explorer rocks. Let's do the next ones"). Mapping is next in the BACKLOG's order, after Home (INT-057), the Environment Manager (INT-058), Prepare (INT-059), the SOQL workbench (INT-060) and Connections (INT-061). The review he shared scores the Mapping mockup 7/10 and asks for a mapping studio: a structured grid (source column, an arrow, the Salesforce field, the confidence and a status), a compact completion summary above it ("9 mapped · 2 need review · 3 excluded · All required fields covered"), and an inspector on the right that changes with the kind of mapping. It warns against drawing lines between fields and keeps the mapping engine.

While the grid version was being finished, Venkat asked on Dec 15 at 15:47Z: "Can you make the mapping like a drag and drop or able to draw an arrow from field in source to field in target and make it searchable etc. also same field in source can make it to two target field etc." His ask outranks the review's warning on lines, so the page gets both: a Connect view where a column is dragged onto a field and the link is drawn as an arrow, with a search on each side, and the grid as a second view for long files.

The saved mapping format already allows one column to fill several fields: `fields` is one entry per target field, and only a field filled twice is blocked (`target_duplicate`); the serializer and preflight read each entry on its own. So the format doesn't change. The page did not allow it: it kept one field per column, and opening a saved mapping or an import with one column on two fields kept only the last. That is fixed here.

## Scope

- `ui/mapping_view.py` (no Qt), added beside the presenter's existing words:
  - `MapStatus` and each row's status: Review (a suggestion not yet accepted), Upsert key (the field upsert matches on), Lookup (a reference field), Mapped (anything else with a target) and Excluded (no target), each with a chip tone.
  - The confidence in words for a suggestion: High (95% and over), Medium (80% to 94%) or Low, with the percent.
  - `summary()`: the counts line (mapped, to review, excluded) and whether every required field has a column, for insert and upsert.
  - `inspector(source)`: what the inspector shows for the picked row: its status, the source column and target, how it was matched, and a sentence for the kind (direct, lookup, upsert key, excluded, suggestion to review).
  - Links (Venkat's ask): `link(source, target)` (a field takes one column, so a field another column fills moves to this one; a column can fill several fields, each one more grid row under the column), `unlink`, `links`, `targets_of`, `source_of`, `row_index`, and per grid row `set_row_target`, `accept_row`, `status_at`, `inspector_at`, `facts_at`; `target_fields()` lists the fields with their label, type and whether the operation needs them. Opening a saved mapping or an import keeps every link.
- `ui/mapping_canvas.py` (new): `MapCanvas`, the Connect view. Source columns on the left and Salesforce fields on the right, each list with its own search; between them a lane where each link is painted as an arrow in its status color (QPainter, no library). Dragging a column draws a dashed arrow to the pointer, and the drop on a field asks for the link. Clicking an arrow picks it; Delete or Remove link takes it away. With the keyboard: pick a column and a field and press Link, or double-click the field. An arrow whose end is scrolled out of sight is dashed at the list's edge; links hidden by a search are counted under the lists.
- `ui/skins.py`: a warning tone for chips, kept at 4.5:1 in every skin.
- `ui/mapping_page.py`, laid out as the review draws it:
  - A title row: the mark, Map, and the target line under it (the banner's words); Open saved mapping, Import .sdl or Excel and Save on the right, Save as the one primary.
  - The target card: the table, the arrow, the object, the operation and the upsert key on one line.
  - The grid card: Columns with Auto-suggest beside it, the summary line, Connect and Grid tabs (Connect first), then the Connect view or the grid with Source column, Salesforce field (with an arrow, Not mapped in the secondary color), Confidence and Status (a chip painted in the row), and the review note under it.
  - The inspector on the right (300 px): the status chip and field name, the source and target, the field picker and Keep this suggestion, the kind's sentence, the field's facts as label and value rows, and the mapping's checks with a readiness mark.
- `ui/shell.py`: the Context pane steps aside on Map, as it does on Query and Prepare; the page takes the window's skin.
- `scripts/ui_screenshots.py --map`: the page over a synthetic 9-column accounts table and the suite's Account describe after Auto-suggest, with one suggestion accepted, a lookup chosen and one column excluded, and a second column linked to two fields with one arrow picked, at 1280x800, 1440x900 and 1920x1080 in all four skins; plus the Grid tab and a drag in progress at 1440x900.

## Out of scope

- Translation, constant and default value rows: the inspector kinds the review lists for them need the mapping rows that mockup 06's constant and owner translation use, which stay in the BACKLOG ("Constant rows on the Map page", "Owner translation and the default owner in the window").
- Matching a lookup on another key (`lookup: {object, field}` in the mapping file): the engine has it; the page doesn't set it yet (BACKLOG).
- Dragging from a field back to a column, and drawing links in the grid view: the drag starts on a column; the grid edits a row's field with the picker.
- Moving the grid to a QTableView with its own model: the grid stays a QTableWidget so `tests/gui/test_mapping_page.py` keeps reading its items; status chips are painted by a delegate.

## Constraints

- No new Python library and no new icon file.
- The presenter's rules (suggest, accept, save, import, open, checks) stay (GUI-01); no new Salesforce call.
- Synthetic data only.
- Tests that must not change: `tests/gui/test_mapping_page.py`, `tests/unit/test_mapping_view.py`, `tests/gui/test_shell_map_validate.py`, `tests/gui/test_ui_polish.py`.
- The mapping file format doesn't change.

## Decisions made before starting

- Every suggestion shows as Review until accepted, whatever its confidence, because Save already refuses unaccepted suggestions.
- A field takes one column (Salesforce gets one value per field), so linking a field another column fills moves it, and the status line says so; choosing that field in the grid's picker does the same.
- The Connect view opens first, since Venkat asked for it; the grid stays one tab away.
- The Match column leaves the grid; how a row was matched (API name, label, alias, similar name, chosen by you, from file, reviewed) moves to the inspector, and the row's note to the status chip's tooltip.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/mapping_view.py
- src/dataloaderpp/ui/mapping_page.py
- src/dataloaderpp/ui/mapping_canvas.py (new)
- src/dataloaderpp/ui/skins.py
- src/dataloaderpp/ui/shell.py
- scripts/ui_screenshots.py
- tests/unit/test_ui_mapping_status.py
- tests/gui/test_mapping_redesign.py
- tests/unit/test_ui_mapping_links.py
- tests/gui/test_mapping_connect.py

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_ui_mapping_status.py | each row's status and tone; confidence words at the boundaries; the summary counts and the required-field part for insert, upsert and update; the inspector's facts for a suggestion, a lookup, the upsert key and an excluded column; the warning chip keeps 4.5:1 in every skin | names missing |
| tests/unit/test_ui_mapping_links.py | a column fills two fields (two grid rows, two entries in the file, no duplicate finding); a field takes one column, so a new link moves it; linking twice does nothing; fields the operation can't fill and unknown columns are refused; unlinking leaves the column excluded; a grid row is repointed or removed; each link has its own status and inspector; accepting one row leaves the others; the summary counts links; a saved mapping and an import with one column on two fields reopen with both; the field list marks required fields | names missing |
| tests/gui/test_mapping_connect.py | Connect first and Grid second; both lists; a mouse drag from a column to a field links them and draws the arrow; a second drag adds a second field; a drop off the fields or a click without a drag links nothing; each search filters its side and the hidden links are counted; clicking an arrow picks it and Delete removes it; Remove link; Link and double-click from the keyboard; a drop on a taken field moves it; picking a second grid row shows that link; arrow colors follow the skin | module missing |
| tests/gui/test_mapping_redesign.py | title row with the mark and one primary; target card on one line; grid headers; status chip text and tone per row; summary line; inspector shows the kind and facts and changes with the row; Not mapped drawn muted; the Context pane steps aside on Map; colors follow the skin | page parts missing |

## Done when

- [x] The Map page matches the layout over synthetic data
- [x] Screenshots at 1280x800, 1440x900 and 1920x1080 in Standard, Dark, High contrast and Glass in `evidence/screenshots/`, plus the Grid tab and a drag at 1440x900
- [x] A column can be dragged onto two fields, both lists search, and a saved mapping keeps every link
- [x] Every skin passes its contrast tests
- [x] Full gate green apart from the offline dependency audit (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/`
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
