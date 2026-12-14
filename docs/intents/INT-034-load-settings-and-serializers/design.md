# INT-034 design: load settings and serializers

## Where things live

- `core/load_settings.py` holds the contract, its plan pairs, the plain-words summary, the REST headers, the Bulk 2.0 job properties, the adapter gaps and the errors. It imports core only, so the zone name is checked by pattern here.
- `engines/load_values.py` holds the date and time rules as Polars expressions, used by both preflight and the serializers so the two can never disagree. `check_time_zone` asks Polars' bundled zone database, so Windows needs no `tzdata`.
- `engines/serialization.py` builds the bytes. ARCHITECTURE listed `connectors/salesforce/serialization`, but connectors may not import engines, and the serializer is data shaping on Polars tables; the adapters (INT-036 onward) take its output as bytes and headers.

## Settings in the plan

Every field of `LoadSettings` becomes `load.<field>`, defaults included, with booleans as `true`/`false` and an empty string for "none". `from_plan_settings` reads only `load.` keys, refuses a missing, unknown or invalid one (naming the key, never the value) and ignores the rest, so the router (INT-035) can add its own keys to the same plan. Because the plan hash sorts and binds every pair, any change to a setting voids an approval (CLI-06).

## Dates and times

- Dates: ISO always; `d/m/yyyy` or `m/d/yyyy` with `/`, `.` or `-` only for the chosen order. The parts are zero-padded and parsed strictly, so 31/02 is refused, not rolled over.
- Date-times: the INT-027 ISO pattern, with the fraction and offset captured. An offset is subtracted to reach UTC. A time without a zone is localized twice, once with `ambiguous="earliest"` and once with `ambiguous="null"`: null in the first means the local time never happened; null only in the second means it happened twice. Neither is guessed.
- Output: `yyyy-MM-ddTHH:mm:ss.SSSZ` (fractions past milliseconds are dropped, as Salesforce stores milliseconds) and `yyyy-MM-dd`.

## Serializers

- One pass prepares the table: each entry's raw text (via the export's `as_text`), its blank mask, its converted value and a clear flag (blank, insert nulls on, entry marked clear, update or upsert). All checks are counted in one `select`; any count above zero raises `SerializationValueError` with fields, check codes and counts only.
- Collections JSON is assembled from fragments so numbers and booleans are JSON literals and key order follows the mapping; `json.dumps(..., ensure_ascii=False)` escapes strings. `allOrNone` and `attributes.type` are always present.
- Bulk CSV uses Python's `csv` writer with the chosen delimiter and line ending and minimal quoting (which also quotes any CR or LF). Rows are encoded one at a time so a part never passes the byte limit; the header repeats in every part.
- A lookup by a parent's key becomes `Relationship.Key` in CSV and a nested object with the parent's type in JSON. Bulk 2.0's form for a polymorphic key is not documented, so it is refused there for now.

## What the golden files pin

Six files in `tests/fixtures/serialization/`, written by hand from the documented formats before the code existed: a two-batch Collections insert (date order, source zone, numbers, booleans, a parent key, a constant), a Collections update with clears and `allOrNone` on, a Bulk upsert with a parent key, a quoted comma and newline and `#N/A`, a pipe and CRLF Bulk insert, and a Bulk delete holding the Id column only. `.gitattributes` stops Git converting their line endings.
