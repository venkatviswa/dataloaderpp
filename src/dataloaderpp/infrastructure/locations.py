"""Where the app keeps its files (INT-006, SPEC §5.4, ADR-0017).

``DLPP_DATA_DIR`` puts everything in one folder (tests and portable installs). Otherwise
the platform folders from ``platformdirs`` are used: local, not roaming, on Windows, so
client data never follows a roaming profile. Nothing here creates a folder.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Final

import platformdirs

APP_FOLDER: Final = "DataLoaderPP"
DATA_DIR_VARIABLE: Final = "DLPP_DATA_DIR"


def _override(environ: Mapping[str, str]) -> Path | None:
    value = environ.get(DATA_DIR_VARIABLE)
    return Path(value) if value else None


def data_dir(environ: Mapping[str, str]) -> Path:
    """The user data folder: ``registry.sqlite`` and client folders live here."""
    return _override(environ) or platformdirs.user_data_path(
        APP_FOLDER, appauthor=False, roaming=False
    )


def config_dir(environ: Mapping[str, str]) -> Path:
    """The user config folder: ``preferences.toml`` lives here."""
    return _override(environ) or platformdirs.user_config_path(
        APP_FOLDER, appauthor=False, roaming=False
    )


def schema_cache_dir(environ: Mapping[str, str]) -> Path:
    """The schema cache folder, inside the data folder (INT-024): safe to delete anytime."""
    return data_dir(environ) / "cache" / "schema"
