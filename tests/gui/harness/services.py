"""Fake services for GUI tests (GUI-01, GUI-02): the real application services over a
throwaway data folder, with the fake transport as the only way out."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.exports import ExportService, LoadReadyService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.mappings import MappingService
from dataloaderpp.application.preview import PreviewService
from dataloaderpp.application.profiling import ProfileService
from dataloaderpp.application.recipes import RecipeService
from dataloaderpp.application.validation import ValidationService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.bootstrap import build_cli_services, offline_services
from dataloaderpp.infrastructure.preferences import PreferencesStore
from tests.gui.harness.transport import FakeTransport


@dataclass(frozen=True, slots=True)
class FakeServices:
    data_dir: Path
    registry: RegistryService
    workspaces: WorkspaceService
    imports: ImportService
    previews: PreviewService
    profiles: ProfileService
    recipes: RecipeService
    exports: ExportService
    load_ready: LoadReadyService
    mappings: MappingService
    validation: ValidationService
    preferences: PreferencesStore
    transport: FakeTransport


@contextmanager
def open_fake_services(data_dir: Path, transport: FakeTransport) -> Iterator[FakeServices]:
    """Build the services the way the composition root does, over ``data_dir``."""
    data_dir.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "DLPP_DATA_DIR": str(data_dir)}
    with offline_services(env) as services:
        yield FakeServices(
            data_dir=data_dir,
            registry=services.registry,
            workspaces=services.workspaces,
            imports=services.imports,
            previews=services.previews,
            profiles=services.profiles,
            recipes=services.recipes,
            exports=services.exports,
            load_ready=services.load_ready,
            mappings=services.mappings,
            validation=services.validation,
            preferences=build_cli_services(env).preferences,
            transport=transport,
        )
