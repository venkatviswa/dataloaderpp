# INT-108: Say which steps need a connected org, and name the connect button for what it does

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** ENV-06, CON-04, MAP-01, GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** a few hours
- **Status:** done
- **Mockup:** none; the wording is shown to Venkat with screenshots

## Why

Venkat, Dec 17, after the step tips (INT-107): "Also mention which step required them to connect. If they have not connected to any org yet by the time they get to Map they need to create a connection. In the connection screen in the environment manager it just says test connection the button label. It doesn't mean that will be the actual connection which is what it is." He said "Build both".

## Scope

- `ui/home_view.py`: the tips for Map and Load say "Needs a connected org" on their first line. Map reads a Salesforce object's fields from a connected org, and Load sends the rows to it. Validate checks the rows on this computer from the fields Map saved, so its tip does not say this.
- `ui/mapping_view.py` and `ui/mapping_page.py`: with a table picked and no connected org (no environment picked, or one with no saved sign-in), Map shows one card, "Connect an org to see its fields", with a Connect button in place of "Pick a Salesforce object to start" (INT-105). A saved mapping opened with its object still shows its rows under the banner, which now says to connect in the Environment Manager.
- `ui/shell.py`: Connect on that card opens the Environment Manager; once a sign-in to the picked environment finishes and the org checks pass, the window goes back to Map, which reads the environment again.
- `ui/environments.py` and `ui/environment_dock.py`: the main button that signs in with the saved sign-in (it was "Test connection") reads Connect until this session has verified the org and Reconnect after, with one line under it saying what pressing it does. The first sign-in stays "Connect…" (it opens the sign-in); once a sign-in profile exists that action reads "New sign-in…", so two buttons never both say Connect. The status line and the empty history line say the same thing.

## Out of scope

- What signing in does (INT-022, INT-023): the button still runs the same sign-in and checks.
- The Validate and Load pages' own messages when no org is connected.
- Quick Load.

## Constraints

- No new library. Tests that must not change: `tests/security/`.
- No live Salesforce call; the tests use the fake sign-in.

## Decisions made before starting

- There is no check-only action to keep apart: "Test connection" always signed in with the saved sign-in and checked the org, so it is renamed, not split.
- "Connected" on the Environment Manager means what the header already says (INT-058): the org was verified this session.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/home_view.py
- src/dataloaderpp/ui/mapping_view.py
- src/dataloaderpp/ui/mapping_page.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/environments.py
- src/dataloaderpp/ui/environment_dock.py
- src/dataloaderpp/ui/connect_view.py
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Departures

- Tests that named the old words now name the new ones: "Test connection" in the dock's menu list (now Reconnect), "Test passed" in the last-check message (now "Connected"), Map's line for an environment with no binding (now "isn't connected to an org yet. Connect it in the Environment Manager first."), and the first line of the Map tip in `tests/gui/test_step_tips.py`.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/gui/test_step_tips.py | Map and Load say "Needs a connected org"; no other step does | No such words |
| tests/unit/test_ui_environments.py | The saved-sign-in action reads Connect before this session's check and Reconnect after, with a line saying what it does | "Test connection", no line |
| tests/unit/test_ui_environments.py | With a sign-in profile the first-sign-in action reads "New sign-in…" | "Connect…" |
| tests/unit/test_mapping_view.py | Map says it needs an org with no environment or no saved sign-in, and stops once there is one | No such check |
| tests/gui/test_map_connect_card.py | Map with a table and no connected org shows the Connect card | The object start shows |
| tests/gui/test_map_connect_card.py | A mapping with its object picked keeps its rows | (guard) |
| tests/gui/test_map_connect_card.py | Connect opens the Environment Manager; a passed sign-in goes back to Map with the org read | Stays on the Environment Manager |
| tests/gui/test_map_connect_card.py | A failed sign-in, or going elsewhere first, does not go back to Map | No such rule |
| tests/gui/test_map_connect_card.py | The details panel draws the line under the main button | No such line |

## Done when

- [x] The tests above pass
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] Screenshots in `evidence/screenshots/`
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

## What changed from the plan

- The card shows only while no object is picked, as "Pick a Salesforce object to start" did (INT-105). A first version also covered a saved mapping opened with its object, which hid its rows and broke the Enter key test on the canvas; a saved mapping now keeps its rows under the banner.
- Map's banner for an environment with no binding said "Verify it in Environments first"; it now says to connect it in the Environment Manager, so the page and the card say the same thing.
