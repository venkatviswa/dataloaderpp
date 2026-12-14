"""Published JSON Schemas (CLI-15).

Each file here is generated from its model; ``render`` gives the text it must hold, and a
test fails when a file is out of date. Regenerate with::

    uv run python -m dataloaderpp.schemas
"""

from __future__ import annotations

import json
from collections.abc import Callable
from importlib import resources
from pathlib import Path
from typing import Any, Final

from dataloaderpp.core.mapping import mapping_json_schema
from dataloaderpp.core.recipes import recipe_json_schema
from dataloaderpp.core.xref import overrides_json_schema

RECIPE_SCHEMA: Final = "recipe.schema.json"
MAPPING_SCHEMA: Final = "mapping.schema.json"
XREF_OVERRIDES_SCHEMA: Final = "xref-overrides.schema.json"
_SOURCES: Final[dict[str, Callable[[], dict[str, Any]]]] = {
    RECIPE_SCHEMA: recipe_json_schema,
    MAPPING_SCHEMA: mapping_json_schema,
    XREF_OVERRIDES_SCHEMA: overrides_json_schema,
}


def render(name: str) -> str:
    """The text the published file ``name`` must hold."""
    return json.dumps(_SOURCES[name](), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def published(name: str) -> str:
    """The published file ``name`` as shipped with the package."""
    return (resources.files(__name__) / name).read_text(encoding="utf-8")


def write_all(folder: Path) -> list[Path]:
    """Write every schema into ``folder``; returns the paths written."""
    written = []
    for name in _SOURCES:
        path = folder / name
        path.write_text(render(name), encoding="utf-8", newline="\n")
        written.append(path)
    return written
