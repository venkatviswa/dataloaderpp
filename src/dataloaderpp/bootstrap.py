"""Composition root (INT-008, ARCHITECTURE §2): the one place that wires infrastructure
into the clients. The CLI and, from INT-012, the desktop shell build their services here.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.exports import ExportService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.profiling import ProfileService
from dataloaderpp.application.recipes import RecipeService
from dataloaderpp.application.transforms import TransformService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.infrastructure.locations import data_dir
from dataloaderpp.infrastructure.preferences import PreferencesStore, preferences_path
from dataloaderpp.infrastructure.registry import SqliteRegistry, registry_path
from dataloaderpp.infrastructure.volume import OsVolumeProbe
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore


@dataclass(frozen=True, slots=True)
class CliServices:
    """What the CLI needs from outside ``core``."""

    preferences: PreferencesStore


def build_cli_services(environ: Mapping[str, str] | None = None) -> CliServices:
    """Build the CLI's services for this environment."""
    env = os.environ if environ is None else environ
    return CliServices(preferences=PreferencesStore(preferences_path(env)))


@contextmanager
def registry_service(environ: Mapping[str, str] | None = None) -> Iterator[RegistryService]:
    """Open registry.sqlite in the data folder and yield its service; closes on exit."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        yield RegistryService(store)


@contextmanager
def workspace_services(
    environ: Mapping[str, str] | None = None,
) -> Iterator[tuple[RegistryService, WorkspaceService]]:
    """Open the registry and yield its service with the workspace service over the data
    folder; closes on exit."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        registry = RegistryService(store)
        yield (
            registry,
            WorkspaceService(store, registry, FileWorkspaceStore(data_dir(env)), OsVolumeProbe()),
        )


@contextmanager
def import_service(environ: Mapping[str, str] | None = None) -> Iterator[ImportService]:
    """Open the registry and yield the CSV import service over the data folder; closes on
    exit."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        registry = RegistryService(store)
        files = FileWorkspaceStore(data_dir(env))
        workspaces = WorkspaceService(store, registry, files, OsVolumeProbe())
        yield ImportService(workspaces, files)


@contextmanager
def profile_service(environ: Mapping[str, str] | None = None) -> Iterator[ProfileService]:
    """Open the registry and yield the profile service over the data folder; closes on
    exit."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        registry = RegistryService(store)
        files = FileWorkspaceStore(data_dir(env))
        workspaces = WorkspaceService(store, registry, files, OsVolumeProbe())
        yield ProfileService(workspaces, files)


@contextmanager
def transform_service(environ: Mapping[str, str] | None = None) -> Iterator[TransformService]:
    """Open the registry and yield the transform service over the data folder; closes on
    exit."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        registry = RegistryService(store)
        files = FileWorkspaceStore(data_dir(env))
        workspaces = WorkspaceService(store, registry, files, OsVolumeProbe())
        yield TransformService(workspaces, files)


@contextmanager
def recipe_service(environ: Mapping[str, str] | None = None) -> Iterator[RecipeService]:
    """Open the registry and yield the recipe service over the data folder; closes on
    exit."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        registry = RegistryService(store)
        files = FileWorkspaceStore(data_dir(env))
        workspaces = WorkspaceService(store, registry, files, OsVolumeProbe())
        yield RecipeService(workspaces, files)


@contextmanager
def export_service(environ: Mapping[str, str] | None = None) -> Iterator[ExportService]:
    """Open the registry and yield the export service over the data folder; closes on
    exit."""
    env = os.environ if environ is None else environ
    with SqliteRegistry.open(registry_path(env)) as store:
        registry = RegistryService(store)
        files = FileWorkspaceStore(data_dir(env))
        workspaces = WorkspaceService(store, registry, files, OsVolumeProbe())
        yield ExportService(workspaces, files)
