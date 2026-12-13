"""Column names for imported tables (INT-009, INT-010).

A blank name becomes ``column<position>`` and a repeated one gets ``_1``, ``_2`` …, so every
table has unique, non-empty column names whatever the file held.
"""

from __future__ import annotations


def unique_names(names: list[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for index, raw in enumerate(names):
        name = raw.strip() or f"column{index}"
        candidate, n = name, 1
        while candidate in seen:
            candidate, n = f"{name}_{n}", n + 1
        seen.add(candidate)
        result.append(candidate)
    return tuple(result)
