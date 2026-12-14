"""INT-052: services read tables where they are stored, and store their results in one
commit (STO-06, §14).

No service reads a whole table into memory as bytes to run an engine on it: the table
reads below fail if one does. Each writer stores its files and its record together, so a
failure before the commit leaves nothing behind. Synthetic data only.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dataloaderpp.application.diffs import DiffService
from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.exports import ExportService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.preview import PreviewService
from dataloaderpp.application.profiling import ProfileService
from dataloaderpp.application.recipes import RecipeService
from dataloaderpp.application.transforms import TransformService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.exports import ExportFormat
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.profiling import ProfileOptions
from dataloaderpp.core.recipes import parse_recipe
from dataloaderpp.core.transforms import DeduplicateExact, Trim
from dataloaderpp.core.workspace import VolumeStatus
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore

CSV = b"Id,Name,City\n1, Ann ,Oslo\n2,Bob,Rome\n2,Bob,Rome\n3,  Cy,Lima\n"
RECIPE = (
    b'{"schema_version": 1, "recipe_id": "tidy", "name": "Tidy", "steps": ['
    b'{"id": "s1", "op": "trim", "columns": ["Name"]},'
    b'{"id": "s2", "op": "deduplicate_exact", "keys": ["Id"], "on_conflict": "quarantine"}]}'
)


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 14, 20, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


class Setup:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.registry_store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
        clock = Clock()
        registry = RegistryService(self.registry_store, now=clock)
        self.store = FileWorkspaceStore(tmp_path / "data")
        self.workspaces = WorkspaceService(
            self.registry_store, registry, self.store, Volume(), now=clock
        )
        self.imports = ImportService(self.workspaces, self.store, now=clock)
        self.profiles = ProfileService(self.workspaces, self.store, now=clock)
        self.transforms = TransformService(self.workspaces, self.store, now=clock)
        self.recipes = RecipeService(self.workspaces, self.store, now=clock)
        self.exports = ExportService(self.workspaces, self.store, now=clock)
        self.diffs = DiffService(self.workspaces, self.store)
        self.previews = PreviewService(self.workspaces)
        self.client = registry.create_client("Acme")
        self.workspace = self.workspaces.create(self.client.id, "Q4").workspace
        self.folder = Path(self.workspace.folder)

    def import_csv(self) -> str:
        source = self.tmp / "accounts.csv"
        source.write_bytes(CSV)
        return self.imports.import_csv(
            self.workspace.id, source, CsvOptions(), active_client=self.client.id
        ).table.id

    def artifact_ids(self) -> set[str]:
        return {
            a.id
            for a in self.workspaces.list_artifacts(self.workspace.id, active_client=self.client.id)
        }

    def files(self) -> set[str]:
        return {p.name for p in (self.folder / "artifacts").iterdir()}

    def tmp_files(self) -> list[Path]:
        return [p for p in (self.folder / "tmp").rglob("*") if p.is_file()]


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    made = Setup(tmp_path)
    try:
        yield made
    finally:
        made.registry_store.close()


@pytest.fixture
def no_table_reads(setup: Setup, monkeypatch: pytest.MonkeyPatch) -> set[str]:
    """Fail any read of a table's bytes; other artifacts (profiles, job results) may still
    be read whole."""
    tables: set[str] = set()
    real = FileWorkspaceStore.read_artifact

    def guarded(self: FileWorkspaceStore, folder: str, artifact_id: str) -> bytes:
        if artifact_id in tables:
            pytest.fail("a table was read into memory as bytes")
        return real(self, folder, artifact_id)

    monkeypatch.setattr(FileWorkspaceStore, "read_artifact", guarded)
    return tables


def test_engines_read_tables_where_they_are(setup: Setup, no_table_reads: set[str]) -> None:
    scope = {"active_client": setup.client.id}
    table = setup.import_csv()
    no_table_reads.add(table)
    profiled = setup.profiles.profile(setup.workspace.id, table, ProfileOptions(), **scope)
    assert profiled.profile.rows == 4
    trimmed = setup.transforms.apply(
        setup.workspace.id, table, Trim(columns=("Name",)), **scope
    ).table.id
    no_table_reads.add(trimmed)
    ran = setup.recipes.run(setup.workspace.id, table, parse_recipe(RECIPE), **scope)
    no_table_reads.add(ran.table.id)
    assert ran.table.row_count == 3
    diff = setup.diffs.compare(setup.workspace.id, table, trimmed, **scope)
    assert diff.rows_matched == 4
    out = setup.tmp / "out.csv"
    setup.exports.export(setup.workspace.id, ran.table.id, str(out), ExportFormat.CSV, **scope)
    assert out.read_text(encoding="utf-8").splitlines()[0] == "Id,Name,City"
    preview = setup.previews.open(setup.workspace.id, table, **scope)
    assert preview.rows == 4
    assert setup.tmp_files() == []


def _inject(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(self: FileWorkspaceStore, db: object, record: object) -> None:
        raise RuntimeError("injected before the commit")

    monkeypatch.setattr(FileWorkspaceStore, "_insert_record", broken)


def test_a_failed_import_leaves_nothing(setup: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    _inject(monkeypatch)
    with pytest.raises(RuntimeError, match="injected"):
        setup.import_csv()
    assert setup.artifact_ids() == set()
    assert setup.files() == set()
    assert setup.tmp_files() == []


def test_a_failed_transform_leaves_nothing(setup: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    table = setup.import_csv()
    before, files = setup.artifact_ids(), setup.files()
    _inject(monkeypatch)
    with pytest.raises(RuntimeError, match="injected"):
        setup.transforms.apply(
            setup.workspace.id,
            table,
            DeduplicateExact(keys=("Id",), on_conflict="quarantine"),
            active_client=setup.client.id,
        )
    assert setup.artifact_ids() == before
    assert setup.files() == files
    assert setup.tmp_files() == []


def test_a_failed_recipe_run_leaves_nothing(setup: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    table = setup.import_csv()
    before, files = setup.artifact_ids(), setup.files()
    _inject(monkeypatch)
    with pytest.raises(RuntimeError, match="injected"):
        setup.recipes.run(
            setup.workspace.id, table, parse_recipe(RECIPE), active_client=setup.client.id
        )
    assert setup.artifact_ids() == before
    assert setup.files() == files
    assert setup.tmp_files() == []


def test_an_import_is_one_commit(setup: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[int, int]] = []
    real = FileWorkspaceStore.commit

    def counted(self: FileWorkspaceStore, folder: str, staged, records=()) -> None:  # type: ignore[no-untyped-def]
        calls.append((len(staged), len(records)))
        real(self, folder, staged, records)

    monkeypatch.setattr(FileWorkspaceStore, "commit", counted)
    setup.import_csv()
    assert calls == [(2, 1)]  # source and table, with the import record
