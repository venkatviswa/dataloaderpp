# INT-055: Row banding, polish pass two and add-client prompt

- **Release:** 0.3.0 (connected read)
- **SPEC IDs:** §3.2, GUI-01, GUI-05, GUI-06
- **ADRs touched:** none
- **Size:** one day; one intent with two parts (the look, then the Environment Manager rework), kept together because Venkat listed them as one polish pass
- **Status:** in progress
- **Mockup:** docs/diagrams/mockups/01-workspace-home.md, 02-environment-manager.md (the dock rework changes the approved mockup; noted there)

## Why

Venkat's hand look on Dec 15 (photos in Dark, Standard and Glass): "UI looks better but could use some more polishing to get modern look", "can we add some alternate row banding", "I am unable to add a client", "awkward looking borders around pick lists everywhere", and "Environment manager could use some usability improvements. Buttons to environment, profile are in right. Adding client is in left. Is there something we can do better" ("Add it to the polish").

## Scope

- `ui/skins.py`: a band token and a control-border token in each skin; tables and trees band their rows; Standard and Glass panels stand apart from the window (Standard window a shade darker, Glass more opaque panels over a richer gradient); buttons, fields and drop-downs use the stronger control border so secondary buttons read as enabled; drop-down popups get a thin border in the skin's border color, rounded corners, padding and hover and selected rows; check boxes draw a clear box and a tick in every skin; the status bar's skin picker is compact. Every new pair passes the contrast checks.
- `ui/theme.py`: one application event filter that, for every table and tree, turns banding on, and for every drop-down gives its list the stylesheet's rows and a frameless, borderless popup; the tick image for check boxes, drawn in the skin's colors.
- `ui/components.py`: `style_table` bands rows.
- `ui/shell.py`: the empty Recent card shrinks to a one-line hint; Home shows "Add client" while there is no client; "Assign to client…" offers to create a client when none exist; Settings keeps its picker and buttons at their natural width.
- `ui/environment_dock.py` and `ui/environments.py`: every add action on the left in one "+ Add" menu that follows the selection (Client always; Org family when a client is selected; Environment when an org family or an environment is selected); a "…" button on the row under the pointer with the same menu as right-click; the details pane shows the facts and status with one main button (Connect, Test connection, Add org family or Add environment) and the rest under "More"; an empty tree shows "Add your first client"; the Add environment dialog opens wide enough for its title and fields.

## Out of scope

- Screenshot comparisons against baselines (GUI-06 proper, 0.4.0).
- New icons beyond the Lucide set already in the repo.
- Moving the dock to the right or changing the tree's columns.

## Constraints

- No new library. Fusion stays the style. No platform-specific code paths beyond window flags Qt documents for all three platforms.
- Every page still fits 1,440 × 900 with both side panels open (`tests/gui/test_ui_polish.py`).
- Text contrast 4.5:1 (7:1 in High contrast) on every background, the band included.
- Tests that must not change: none. Assertions that may change, and why: `tests/gui/test_environment_dock.py::test_dock_parts_match_mockup_02` ("+ Client" becomes "+ Add", Venkat's rework) and `::test_add_client_and_family_from_the_dock` (the add goes through the menu); `tests/gui/test_ui_polish.py` (banding on).

## Decisions made before starting

- Banding on every table and tree, not on plain lists (the issues list, the unassigned list), which are short and selectable as items.
- "Org" in Venkat's words is an org family in the tree.
- With an environment selected, "+ Add" also offers an environment in the same org family, so the menu is never just "Client" while inside a family.
- The details pane's main button: for an environment, Connect when it has no sign-in, otherwise Test connection; for a client, Add org family; for an org family, Add environment. Archived nodes have no main button.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/skins.py
- src/dataloaderpp/ui/theme.py
- src/dataloaderpp/ui/components.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/environment_dock.py
- src/dataloaderpp/ui/environments.py
- src/dataloaderpp/ui/icons/**
- tests/unit/test_ui_skins.py
- tests/unit/test_ui_environments.py
- tests/gui/test_polish_two.py
- tests/gui/test_environment_dock.py
- tests/gui/test_ui_polish.py
- tests/gui/test_shell.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_ui_skins.py | every skin has a band and control border; text on the band passes contrast; the stylesheet names alternate-background-color, check box indicators and combo popup rows | AttributeError: Tokens has no band |
| tests/unit/test_ui_environments.py | add menu follows the selection; main action per node | AttributeError: no add_menu / main_action |
| tests/gui/test_polish_two.py | tables and trees band; combo popups frameless with item rows; Home Add client and the empty Recent hint; Assign to client creates a client when none exist; Settings buttons at natural width; Add environment dialog wide enough | assertion errors |
| tests/gui/test_environment_dock.py | "+ Add" menu items per selection; hover "…" opens the row menu; details show one main button and More; empty tree shows Add your first client | no such widget |

## Done when

- [x] Tables and trees band their rows in all four skins, and text on the band passes the contrast checks.
- [x] Drop-down lists have a thin skin-colored border, rounded corners, padding and hover and selected rows, with a frameless popup.
- [x] Check boxes show a box and a tick in every skin.
- [x] Standard and Glass panels stand apart from the window; secondary buttons have a visible border.
- [x] Home: Add client while there are no clients; the empty Recent card is a one-line hint; Assign to client offers to create a client.
- [x] Settings buttons and the status bar skin picker at their natural width; the Add environment dialog fits its title.
- [x] Environment Manager: "+ Add" menu that follows the selection, "…" row menu on hover, one main button with More, "Add your first client" on an empty tree.
- [x] Screenshots of Home (empty and with clients), the Environment Manager with its details and Settings in the four skins at 1,440 × 900.
- [x] Full gate green apart from the offline dependency audit (`bash scripts/check.sh`).
