# INT-051 design

## Problem

Venkat asked on Dec 13 for two things in the MVP: CSV import should guess the delimiter (comma, tab, semicolon, pipe, tilde and others) for the user to confirm or change, and Parquet files should import directly (EXP-07, planned for V1). Both must land in the shape the rest of the offline studio reads: two immutable artifacts, a Parquet table with a lineage column and every value as text. A Parquet file is untrusted input (T-06).

## Options considered

| Question | Options | Chosen |
|---|---|---|
| How to guess | Python's `csv.Sniffer`; DuckDB's CSV sniffer; count fields per candidate | Count fields per candidate in a fixed order of preference. `Sniffer` guesses quotes and delimiters together and picks letters and spaces on short files; DuckDB's sniffer also guesses types and needs the file inside the workspace. A fixed rule is easy to explain and test |
| Which candidates | Any punctuation; a fixed list | Comma, tab, semicolon, pipe, tilde, caret. Colon is left out: times hold colons, and two time columns would outvote a comma |
| How much to read | The whole file; a sample | 64 KiB and at most 100 records; a record cut by the sample's end is dropped and a character cut at the boundary is held back by the decoder |
| When lines disagree | Refuse; pick the best and say so | Pick the candidate whose most common field count covers most records, mark it not consistent, and say so in the result; the import itself then refuses or skips the malformed lines as before |
| Parquet reader | Polars; DuckDB | DuckDB, with the workspace's locked connection: it reads the file's metadata (`parquet_metadata`, `parquet_schema`) without loading data, and converts and writes in one streamed `COPY` |
| Value text | Keep Parquet types; text by fixed rules | Text by fixed rules (intent.md), matching XLSX where the types overlap (`TRUE`/`FALSE`); time zones become UTC with `Z` |
| Nested and binary columns | Flatten or encode; refuse | Refuse by column position: no text form a load file could use |
| Size limits | Declared size only; declared size and decoded text size | Both. The declared size is checked before any data is read; the decoded text size catches dictionary-encoded repetition |

## Chosen approach

`engines/delimiter_guess.py` decodes the first 64 KiB with an incremental decoder for the chosen encoding (UTF-8 with or without a byte order mark, UTF-16, latin-1), drops text after the last line break when the file is longer, and runs Python's `csv.reader` once per candidate with the chosen quote, counting fields in each non-blank record. The first candidate that splits every record into the same count of two or more wins; otherwise the candidate whose most common count of two or more covers the most records, marked not consistent; otherwise the first candidate (comma) for a one-column file. The result is a `DelimiterGuess` with the delimiter and counts only.

`engines/parquet_import.py` sums `total_uncompressed_size` from `parquet_metadata`, lists columns with `DESCRIBE` and takes their names as written from `parquet_schema` (DuckDB renames a blank name; the shared name rule turns it into `column<position>`). Each column type maps to one SQL expression; any type without one is refused by position. A streaming `SELECT sum(strlen(...))` counts the text the table would hold, and then `COPY (SELECT file_row_number + 1 AS __dlpp_row, ... ORDER BY file_row_number)` writes the table. Every DuckDB error becomes `ParquetInvalidError` with fixed text, and the target is removed on any failure.

`ImportService.guess_delimiter` is static and reads the user's file in place. `ImportService.import_parquet` follows `import_xlsx`: scope and archive checks, a copy in `tmp/` under the workspace database lock, `_store_pair` with step version `parquet_import/1`, a record in the new `parquet_imports` table (state migration 8) and a log event with IDs and counts. `dlpp import` defaults `--delimiter` to `auto`, reports `delimiter` (`used`, `guessed`, `consistent`) in the result and names it in the text; `.parquet` files take no CSV, workbook or header option.

## Interfaces

- `guess_delimiter(source, *, encoding, quote) -> DelimiterGuess`
- `parse_parquet(con, source, target, *, max_uncompressed=MAX_PARQUET_UNCOMPRESSED) -> ParsedParquet`
- `ImportService.guess_delimiter(source_path, *, encoding, quote) -> DelimiterGuess`
- `ImportService.import_parquet(workspace_id, source_path, *, active_client) -> ParquetImport`
- `FileWorkspaceStore.record_parquet_import` and `list_parquet_imports`
- CLI result: `delimiter: {used, guessed, consistent}` for CSV; `format: "parquet"` for Parquet

## Risks

- A guess can be wrong on a file whose header and rows contain another candidate the same number of times. The text names the delimiter and how to change it, and the import screen will ask the user to confirm it.
- The text size check reads the file twice. That costs time on large files but keeps memory bounded; streaming imports are on the backlog for all formats.
- DuckDB's text for floats and intervals is its own; a DuckDB upgrade that changes it would change imported text. The engine tests pin each form.
