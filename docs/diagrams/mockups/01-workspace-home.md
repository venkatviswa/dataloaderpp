# Mockup 01: desktop shell and Home (approved)

Drawn Dec 13, 2026 on the mockups canvas (private artifact, screen 01 of 11). Venkat approved it as drawn on Dec 14: "Good with mockup 01". Built in INT-012.

Size 1280 × 800, Standard skin (accent #2457d6, window #f4f5f7, text #1b1f24, borders #d5d8de, Inter 13 px).

## Regions, top to bottom and left to right

- **Title bar:** "DataLoader++" and a "Preview, unsigned" chip.
- **Header:** workspace selector button; breadcrumb Client / Org / Environment with a type chip and a "Not connected" chip; "Activity (0 running)" and Help buttons.
- **Environment Manager dock (240 px, left):** search box; client → org family → environment tree with text chips ("Prod · read-only", "Not configured"), never color alone; footer Active / Source / Target. The tree is INT-013 (mockup 02).
- **Navigation rail (84 px):** text links Home, Data, Profile, Query, Prepare, Privacy (greyed, marked V1, not selectable), Map, Validate, Jobs; divider; Quick Load, Advisor; Settings at the bottom.
- **Main page "Workspaces":** Open workspace…, New workspace, Quick offline import (primary); guided start Import → Profile → Prepare → Map → Validate → Load (renamed Dec 16, INT-080); "Recent in <client>" table (Workspace, Last opened, Datasets, State) with Clear recents; Unassigned workspaces panel with "Assign to client…".
- **Context pane (260 px, right):** workspace details (client, folder, datasets, recipe, last job) with Open; settings shortcuts (Remember recents, Reset preferences…, theme).
- **Status bar:** workers idle; Salesforce not connected; local storage; "Disk encryption not detected" warning as text; theme switch.

## Choices settled at approval

- Text navigation rail, not tabs.
- Privacy shown greyed and marked V1, not hidden.
- Context pane beside the main page, not a tab.
- Quick Load confirmation by typing the environment name (built with Quick Load, INT-044).
