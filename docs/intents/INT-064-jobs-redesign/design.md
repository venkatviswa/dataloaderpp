# INT-064 design

The layout follows the outside review's Jobs notes; the services, journal and presenter rules stay.

## Chosen approach

- `jobs_view.py` (no Qt) works out everything the page shows: each row's state word, icon, chip tone and API word; `matches()` for the search; the outcome headline and counts line; the quality bar's segments; five stages with their times; the journal as timeline lines; the stored result files; and the reconciled rows (row, outcome, Salesforce ID, error codes, never values).
- `jobs_page.py` paints the history rows (`JobRowDelegate`) and the timeline rail (`TimelineDelegate`) with QPainter, and lists records through `RecordsModel`, a table model, so a large job needs no widget per cell. Everything it paints takes the window's skin through `set_skin`.
- The job list stays a `QTableWidget` named `jobsList` with one painted column, and every INT-042 object name, button word and signal stays, so `tests/gui/test_jobs_page.py` runs unchanged.

## Interfaces

- `jobs_view`: `STATE_ICONS`, `RECORD_OUTCOMES`, `RECORDS_LIVE`, `matches(row, text) -> bool`, `Stage`, `TimelineLine`, `ArtifactLine`, `RecordLine`; new fields on `JobRow` and `JobDetail` with defaults.
- `jobs_page`: `CHIP_ROLE`, `ICON_ROLE`, `DETAIL_ROLE`, `STATE_ROLE`, `TIME_ROLE`, `COUNTS_ROLE`, `JobRowDelegate`, `TimelineDelegate`, `RecordsModel`, `JobsPage.set_skin(skin)` and `JobsPage.skin()`.

## Risks and how the tests cover them

- Values leaking into Records: `test_ui_jobs_console.py` checks that no planted value appears in any record line.
- An unknown row read as committed: unknown rows take the neutral tone and their own bar segment.
- Old flows breaking: `test_jobs_page.py` (cancel, retry, reveal, timer) runs unchanged.
