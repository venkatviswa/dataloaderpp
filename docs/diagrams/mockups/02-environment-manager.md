# Mockup 02: Environment Manager dock (approved)

Drawn Dec 13, 2026 on the mockups canvas (private artifact, screen 02 of 11). Venkat approved it as drawn on Dec 14: "Good with mockups 02 and 03 too". Built in INT-013.

Size 1280 × 800, Standard skin, synthetic data (Northwind, Contoso Bank).

## Regions

- **Dock toolbar:** "+ Client", Expand all, Collapse all, and a button that hides the dock.
- **Filter:** a search box with "Filter keeps parents of matches visible", and Show archived.
- **Tree:** client → org family ("org · 5 environments") → environment. Each environment shows its declared type and its connection state as a symbol and words ("✓ Verified", "○ Disconnected", "— Not configured", "⚠ Refresh review"); production also shows "■ Production · read-only". Non-matching branches hide while filtering.
- **Context menu (environment):** Connect…, Disconnect, Test connection, Refresh metadata, View org details, Set as source, Set as target, Open query editor, Open scoped workspace, Rename, Edit…, Archive…. Environment actions appear on leaves only.
- **Footer:** Active, Source and Target, each a full client / org / environment breadcrumb; source and target add the verified org ID.
- **Details panel (context pane):** breadcrumb; declared type "(your label, not proof)"; verified type; org ID; state with last verification; API version; writes; environment ID "(stable, renaming is safe)"; sign-in profiles with "+ Add profile" and "Each operation pins one profile."; Connect, Test connection, Set as source, Set as target, Open scoped workspace, Archive….
- **Add environment dialog:** name, type, My Domain; an inline message when the family already has a production environment, with Add disabled.
- **Archive dialog:** "Jobs, plans and audit links stay for history. New operations are blocked. Stored sign-ins are not deleted unless you choose Delete stored sign-in separately."

## For 0.2.0 (offline)

Every environment shows Not configured and Connect is disabled. The drawn mix of states, the My Domain field and Delete stored sign-in arrive with sign-in in 0.3.0.

## Changed by INT-055 (Venkat's hand look, Dec 15)

- **Dock toolbar:** "+ Client" became one "+ Add" menu that follows the selection: Client… always, "Org family in {client}…" when a client, family or environment is selected, and "Environment in {family}…" when a family or environment is selected. Nothing is offered under an archived node.
- **Tree:** rows band; the hovered row shows a "…" button that opens the same menu as a right-click. An empty tree shows "Add your first client".
- **Details panel:** one main button (Connect… or Test connection for an environment, Add org family… for a client, Add environment… for a family, none when archived) and a More menu with the other actions.
