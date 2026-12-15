# INT-056 design

## Shape

```
ui/design/tokens.py      spacing, sizes, type scale, density (no Qt)
ui/design/typography.py  Inter registered from ui/fonts; apply() on one page, install() for all
ui/skins.py              palette per skin + stylesheet rules that read the tokens
ui/grid/model.py         GridTableModel: names, META_ROLE, MISSING_ROLE, alignment
ui/grid/header.py        GridHeader: icon, name, quality bar, selected underline
ui/grid/delegates.py     GridDelegate: selected-column tint, muted nulls (on RowDelegate)
ui/grid/bars.py          MetricBar (inspector), BarListDelegate (formats)
ui/grid/colors.py        GridColors.for_skin: the painters' colors from a skin
ui/data_view.py          ColumnMeta and the inspector's text (no Qt)
ui/data_page.py          the Data Explorer layout
ui/theme.py              repaints grid parts, page mark and search magnifier per skin
```

The presenter decides what a column is and how full it is; the header and bars only paint those shares. Cells stay one `QStyledItemDelegate` paint each, no per-cell widget, so a 5,000-row page scrolls as before.

## Quality bar

A column's bar has three parts: filled (success), flagged (warning: off the main digit shape of a mixed-format text column, or off the main type of a mixed column) and the rest missing (track). The tooltip says the same in words, so color is never the only signal (GUI-05).

## Layout

Title row (page mark, title, size line and table picker, Open in Prepare), toolbar (search 104 to 320 px, Filter, Sort, Columns, More, Clear filters, sort and count), the grid, the pager; the inspector on the right at 280 to 320 px, scrolling as one column, with the formats and findings lists sized to their rows. On the Data and Profile pages the docks give way to the grid and come back on any other page or on close, so the saved layout stays the user's.

## Choices

- Re-import moved into More: it is off until re-import options exist, and a disabled toolbar button drew the eye.
- The column title is the name alone; the kind and method sit under it, as in the concept.
- Inter is on the Data Explorer only, at the application's size, so the font scale and the text roles still agree. Made app-wide, it widened the Map and Validate pages past 1,440 px with both panes open; each later screen takes Inter with its own redesign, and `install()` makes it the window font once all have.
- The Columns button always reads "Columns". The count is in its tooltip and hidden columns are named after the row count ("11 rows, no filter · 1 hidden column"), so the button's width never changes and the page keeps fitting 1,440 px.
- The size line, the sort and count labels and the timing give up width first (1 px minimum), the table picker shrinks to 140 px and the search box to 104 px: with both panes open at 1,440 px the window needs 1,430 px at most (`test_the_work_pages_fit_1440_with_both_panes_open`).
- The selected column is shown three ways: accent name, underline and tint, so it reads in High contrast too.
