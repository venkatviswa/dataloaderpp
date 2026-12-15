# INT-055 design

## Problem

Venkat's hand look on Dec 15 (four photos, Dark, Standard and Glass): the app looked better but not finished. Rows had no banding, drop-down lists drew a black platform frame, check boxes in Glass were black squares, Standard and Glass panels melted into the window, secondary buttons were pale, Home showed a tall empty Recent card, and he couldn't find how to add a client. He also asked for a better Environment Manager: adding a client sat on the left while the environment and profile buttons sat on the right.

## Options considered

| Option | For | Against |
|---|---|---|
| Set banding and the list delegate on each widget where it is built | Explicit | Easy to miss one; dialogs and pages built later stay plain |
| One application event filter that polishes tables, trees and combo boxes as Qt first shows them | Every view gets it, now and later | One more piece of global set-up |
| Keep "+ Client" and add "+ Family" and "+ Environment" buttons | Visible | Three buttons in a 260 px dock; the family and environment ones need a selection anyway |
| One "+ Add" menu that follows the selection | One button, says where the new thing goes | A click more |

## Chosen approach

- `ui.theme` installs one `_Polisher` on the application. On a widget's first Polish event it turns on alternate row colors for tables and trees, and gives each combo box a `QStyledItemDelegate` (so the stylesheet's item rows apply), a frameless view and a frameless, shadowless popup. The popup is see-through for its rounded corners except on X11 (`xcb`), where that paints black without a compositor.
- Skins gain two tokens, `band` and `control_border`; the stylesheet uses them for banding, for a border that shows on buttons, combos and fields, and for check boxes, whose tick is Lucide's check drawn in the text-on-accent color into a per-run temporary folder.
- Standard's window darkens a step and Glass's panels get more alpha and a deeper gradient, so cards stand apart; the contrast tests guard every text pair, including text on the band.
- Home shows "Add client…" while there is no client; the empty Recent card is one muted line; Assign to client asks to create a client when there is none.
- Settings buttons keep their natural width; the status bar picker is compact; the Add environment dialog is at least as wide as its title plus room.
- The Environment Manager has one "+ Add" menu that follows the selection (a client always, an org family in the selected client, an environment in the selected family), a "…" button on the hovered row that opens the same menu as a right-click, and "Add your first client" on an empty tree. The details pane shows one main button (Connect or Test connection for an environment, Add org family for a client, Add environment for a family, none when archived) and a More menu with the rest. Mockups 02 and 04 are superseded on these points.

## Interfaces

- `skins.Tokens.band`, `skins.Tokens.control_border`; `skins.stylesheet(skin, *, base_pt=10.0, check_image: str | None = None)`.
- `theme.band(view)`, `theme.polish_combo(combo)`, `theme.tick_image(color) -> str`.
- `EnvironmentPresenter.has_clients() -> bool`, `EnvironmentPresenter.add_menu(kind, node_id) -> list[AddChoice]`; `NodeDetails.main`.
- `EnvironmentDock.add_client()`, `add_menu() -> QMenu`, `row_menu() -> QMenu`.

## Risks and how the tests cover them

- Contrast regressions from the new colors: `tests/unit/test_ui_skins.py` checks every text pair, text on the band and the control border in all skins.
- A view built later missing the look: `test_banding_reaches_a_table_made_later`.
- Layout overflow at 1,440 px: `test_the_work_pages_fit_1440_with_both_panes_open` still passes.
- Losing an action when the details column became a menu: `test_details_show_one_main_button_and_more` checks Connect is the main button and Set as source and Archive are under More.
