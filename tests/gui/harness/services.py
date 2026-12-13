"""Fake services for GUI tests (GUI-01, GUI-02): the real application services over a
throwaway data folder, with the fake transport as the only way out."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.bootstrap import build_cli_services, workspace_services
from dataloaderpp.infrastructure.preferences import PreferencesStore
from tests.gui.harness.transport import FakeTransport


@dataclass(frozen=True, slots=True)
class FakeServices:
    data_dir: Path
    registry: RegistryService
    workspaces: WorkspaceService
    preferences: PreferencesStore
    transport: FakeTransport


@contextmanager
def open_fake_services(data_dir: Path, transport: FakeTransport) -> Iterator[FakeServices]:
    """Build the services the way the composition root does, over ``data_dir``."""
    data_dir.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "DLPP_DATA_DIR": str(data_dir)}
    with workspace_services(env) as (registry, workspaces):
        yield FakeServices(
            data_dir=data_dir,
            registry=registry,
            workspaces=workspaces,
            preferences=build_cli_services(env).preferences,
            transport=transport,
        )
