"""Composition root (INT-008, ARCHITECTURE §2): the one place that wires infrastructure
into the clients. The CLI and, from INT-012, the desktop shell build their services here.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

from dataloaderpp.infrastructure.preferences import PreferencesStore, preferences_path


@dataclass(frozen=True, slots=True)
class CliServices:
    """What the CLI needs from outside ``core``."""

    preferences: PreferencesStore


def build_cli_services(environ: Mapping[str, str] | None = None) -> CliServices:
    """Build the CLI's services for this environment."""
    env = os.environ if environ is None else environ
    return CliServices(preferences=PreferencesStore(preferences_path(env)))
