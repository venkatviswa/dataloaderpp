"""INT-147: encryption at rest for strict privacy workspaces (ENC-01, ENC-04, ENC-05,
ENC-06, AC-33, DEC-04).

A strict workspace is refused unless its volume is confirmed encrypted; once sealed, every
artifact file is AES-256-GCM with the workspace's key from the keyring, the plain copies an
engine reads live in ``opened/`` and go when the workspace opens or closes, and DuckDB runs
in memory. Synthetic bytes only: a marker string that must never be found on disk.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.models import Artifact, Classification, new_id
from dataloaderpp.core.registry import new_client_id
from dataloaderpp.core.workspace import (
    ArtifactIntegrityError,
    DataKeyRef,
    StagedArtifact,
    StrictVolumeError,
    VolumeStatus,
    WorkspaceKeyMissingError,
    WorkspaceState,
    data_key_ref,
    new_workspace_id,
)
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.secrets import KeyringWorkspaceKeys
from dataloaderpp.infrastructure.workspace import (
    STATE_FILE,
    STATE_SCHEMA_VERSION,
    FileWorkspaceStore,
    sealing,
)

NOW = datetime(2026, 12, 26, 18, 0, tzinfo=UTC)
MARKER = b"SYNTHETIC-MARKER-7Q4Z"
CONTENT = b"Id,Name\n1," + MARKER + b"\n" + b"2,row two\n" * 5000


class Keyring:
    """An in-memory keyring with the store's put and get."""

    def __init__(self) -> None:
        self.saved: dict[tuple[str, str], str] = {}

    def put(self, ref: DataKeyRef, value: str) -> None:
        self.saved[ref.service, ref.account] = value

    def get(self, ref: DataKeyRef) -> str | None:
        return self.saved.get((ref.service, ref.account))


class Volume:
    def __init__(self, status: VolumeStatus = VolumeStatus.ENCRYPTED) -> None:
        self.status = status
        self.asked = 0

    def check(self, folder: Path) -> VolumeStatus:
        self.asked += 1
        return self.status


def _artifact(content: bytes) -> Artifact:
    return Artifact(
        id=new_id("art"),
        dataset_id=new_id("ds"),
        classification=Classification.RAW_RESTRICTED,
        sha256=hashlib.sha256(content).hexdigest(),
        schema_hash="0" * 64,
        row_count=2,
        created_at=NOW,
    )


def _staged(folder: Path, content: bytes) -> StagedArtifact:
    path = folder / "tmp" / f"{new_id('stg')}.bin"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return StagedArtifact(artifact=_artifact(content), path=path)


def _on_disk(folder: Path) -> bytes:
    """Every byte stored in the workspace folder, but the plain copies in ``opened/``."""
    return b"".join(
        path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file() and "opened" not in path.relative_to(folder).parts
    )


@pytest.fixture
def keyring() -> Keyring:
    return Keyring()


@pytest.fixture
def store(tmp_path: Path, keyring: Keyring) -> FileWorkspaceStore:
    return FileWorkspaceStore(tmp_path / "data", keys=KeyringWorkspaceKeys(keyring))


@pytest.fixture
def folder(store: FileWorkspaceStore) -> Path:
    state = WorkspaceState(
        workspace_id=new_workspace_id(),
        client_id=new_client_id(),
        schema_version=STATE_SCHEMA_VERSION,
    )
    path = store.default_folder(state.client_id, state.workspace_id)
    store.create(path, state)
    return Path(path)


# The sealed file format


def test_a_sealed_file_opens_only_with_its_key_and_its_own_name(tmp_path: Path) -> None:
    plain = tmp_path / "plain.csv"
    plain.write_bytes(CONTENT)
    key = sealing.new_key()
    aad = sealing.associated_data("ws_a", "art_a")
    sealed = tmp_path / "sealed"
    sealing.seal_file(plain, sealed, key, aad)

    assert sealing.is_sealed(sealed)
    assert MARKER not in sealed.read_bytes()
    back = tmp_path / "back"
    sealing.open_file(sealed, back, key, aad)
    assert back.read_bytes() == CONTENT
    assert sealing.open_bytes(sealed, key, aad) == CONTENT

    wrong = tmp_path / "wrong"
    for other_key, other_aad in (
        (sealing.new_key(), aad),
        (key, sealing.associated_data("ws_a", "art_b")),
        (key, sealing.associated_data("ws_b", "art_a")),
    ):
        with pytest.raises(ArtifactIntegrityError):
            sealing.open_file(sealed, wrong, other_key, other_aad)
        assert not wrong.exists()


def test_a_changed_or_cut_sealed_file_is_refused(tmp_path: Path) -> None:
    plain = tmp_path / "plain.csv"
    plain.write_bytes(CONTENT)
    key = sealing.new_key()
    aad = sealing.associated_data("ws_a", "art_a")
    sealed = tmp_path / "sealed"
    sealing.seal_file(plain, sealed, key, aad)
    data = bytearray(sealed.read_bytes())

    data[len(data) // 2] ^= 0x01
    changed = tmp_path / "changed"
    changed.write_bytes(bytes(data))
    cut = tmp_path / "cut"
    cut.write_bytes(sealed.read_bytes()[:-40])
    for bad in (changed, cut):
        with pytest.raises(ArtifactIntegrityError):
            sealing.open_bytes(bad, key, aad)
        with pytest.raises(ArtifactIntegrityError):
            sealing.open_file(bad, tmp_path / "out", key, aad)
        assert not (tmp_path / "out").exists()


# The store


def test_sealing_encrypts_stored_files_and_engines_still_read_plain_copies(
    store: FileWorkspaceStore, folder: Path
) -> None:
    before = _staged(folder, CONTENT)
    store.commit(str(folder), [before])

    assert store.seal(str(folder)) == 1
    assert store.sealed(str(folder))
    stored = folder / "artifacts" / before.artifact.id
    assert sealing.is_sealed(stored)

    after = _staged(folder, CONTENT + b"3,more\n")
    store.commit(str(folder), [after])
    assert not after.path.exists()  # the plain staged file is gone
    assert sealing.is_sealed(folder / "artifacts" / after.artifact.id)
    assert MARKER not in _on_disk(folder)

    copy = store.artifact_path(str(folder), before.artifact.id)
    assert copy.parent == folder / "opened"
    assert copy.read_bytes() == CONTENT
    assert store.read_artifact(str(folder), after.artifact.id) == CONTENT + b"3,more\n"
    assert store.seal(str(folder)) == 0  # running it again changes nothing


def test_the_plain_copies_go_when_the_workspace_opens_or_closes(
    store: FileWorkspaceStore, folder: Path
) -> None:
    staged = _staged(folder, CONTENT)
    store.commit(str(folder), [staged])
    store.seal(str(folder))

    store.artifact_path(str(folder), staged.artifact.id)
    assert store.close_opened(str(folder)) == 1
    assert not any((folder / "opened").iterdir())
    store.artifact_path(str(folder), staged.artifact.id)
    store.recover(str(folder))
    assert not any((folder / "opened").iterdir())


def test_a_sealed_workspace_keeps_duckdb_in_memory(store: FileWorkspaceStore, folder: Path) -> None:
    assert (folder / "data.duckdb").exists()
    store.seal(str(folder))
    assert not (folder / "data.duckdb").exists()

    with store.database(str(folder)) as db:
        db.execute("CREATE TABLE t AS SELECT 'SYNTHETIC-MARKER-7Q4Z' AS v")
        assert db.execute("SELECT count(*) FROM t").fetchone() == (1,)
    assert not (folder / "data.duckdb").exists()
    assert MARKER not in _on_disk(folder)


def test_a_lost_key_is_said_plainly(
    store: FileWorkspaceStore, folder: Path, keyring: Keyring
) -> None:
    staged = _staged(folder, CONTENT)
    store.commit(str(folder), [staged])
    store.seal(str(folder))
    keyring.saved.clear()

    with pytest.raises(WorkspaceKeyMissingError) as raised:
        store.artifact_path(str(folder), staged.artifact.id)
    assert "can't be opened" in raised.value.message
    with pytest.raises(WorkspaceKeyMissingError):
        store.read_artifact(str(folder), staged.artifact.id)
    with pytest.raises(WorkspaceKeyMissingError):
        FileWorkspaceStore(folder.parent).seal(str(folder))


# User-match tables (board 44: encrypted in strict workspaces)

USER_TABLE = '{"version": 1, "users": {"' + MARKER.decode() + '": "005000000000001AAA"}}'
VERSION_A = "users-00000000000000aa"
VERSION_B = "users-00000000000000bb"


def _matches_on_disk(folder: Path) -> list[bytes]:
    return [path.read_bytes() for path in sorted((folder / "user-matches").glob("*.json"))]


def test_a_sealed_workspace_saves_user_match_tables_encrypted(
    store: FileWorkspaceStore, folder: Path
) -> None:
    store.seal(str(folder))
    store.save_user_match(str(folder), VERSION_A, USER_TABLE)
    store.save_user_match(str(folder), VERSION_A, USER_TABLE)  # the same table: kept

    on_disk = _matches_on_disk(folder)
    assert len(on_disk) == 1
    assert on_disk[0].startswith(sealing.MAGIC)
    assert MARKER not in on_disk[0]
    assert store.list_user_matches(str(folder)) == [USER_TABLE]
    assert not list((folder / "user-matches").glob(".*"))  # no partial left


def test_plain_user_match_tables_are_encrypted_when_the_workspace_is_sealed(
    store: FileWorkspaceStore, folder: Path
) -> None:
    store.save_user_match(str(folder), VERSION_A, USER_TABLE)
    store.save_user_match(str(folder), VERSION_B, USER_TABLE.replace("001AAA", "002AAA"))
    before = store.list_user_matches(str(folder))
    assert MARKER in _matches_on_disk(folder)[0]

    assert store.seal(str(folder)) == 2
    assert all(MARKER not in data for data in _matches_on_disk(folder))
    assert store.list_user_matches(str(folder)) == before  # same tables, same order


def test_a_plain_table_left_in_a_sealed_workspace_is_encrypted_when_it_opens(
    store: FileWorkspaceStore, folder: Path
) -> None:
    store.seal(str(folder))
    left = folder / "user-matches" / f"{VERSION_A}.json"
    left.parent.mkdir(exist_ok=True)
    left.write_text(USER_TABLE, encoding="utf-8")  # as an earlier build saved it
    (folder / "user-matches" / f".{VERSION_B}.json.0f.sealing").write_bytes(b"cut")
    assert store.list_user_matches(str(folder)) == [USER_TABLE]  # readable meanwhile

    store.recover(str(folder))
    assert [path.name for path in (folder / "user-matches").iterdir()] == [left.name]
    assert MARKER not in left.read_bytes()
    assert store.list_user_matches(str(folder)) == [USER_TABLE]


def test_a_sealed_user_match_table_opens_only_under_its_own_name_and_key(
    store: FileWorkspaceStore, folder: Path, keyring: Keyring
) -> None:
    store.seal(str(folder))
    store.save_user_match(str(folder), VERSION_A, USER_TABLE)
    saved = folder / "user-matches" / f"{VERSION_A}.json"
    saved.rename(saved.with_name(f"{VERSION_B}.json"))
    with pytest.raises(ArtifactIntegrityError):
        store.list_user_matches(str(folder))

    keyring.saved.clear()
    with pytest.raises(WorkspaceKeyMissingError):
        store.list_user_matches(str(folder))


def test_another_workspaces_key_does_not_open_the_files(tmp_path: Path, keyring: Keyring) -> None:
    store = FileWorkspaceStore(tmp_path / "data", keys=KeyringWorkspaceKeys(keyring))
    folders = []
    for _ in range(2):
        state = WorkspaceState(
            workspace_id=new_workspace_id(), client_id=None, schema_version=STATE_SCHEMA_VERSION
        )
        path = store.default_folder(None, state.workspace_id)
        store.create(path, state)
        store.seal(path)
        folders.append(Path(path))
    staged = _staged(folders[0], CONTENT)
    store.commit(str(folders[0]), [staged])
    other = store.read_state(str(folders[1])).workspace_id
    keys = KeyringWorkspaceKeys(keyring)

    with pytest.raises(ArtifactIntegrityError):
        sealing.open_bytes(
            folders[0] / "artifacts" / staged.artifact.id,
            keys.key(other),
            sealing.associated_data(other, staged.artifact.id),
        )


def test_state_and_keyring_hold_no_value_and_the_key_is_only_in_the_keyring(
    store: FileWorkspaceStore, folder: Path, keyring: Keyring
) -> None:
    staged = _staged(folder, CONTENT)
    store.commit(str(folder), [staged])
    store.seal(str(folder))
    key_text = next(iter(keyring.saved.values()))

    state = (folder / STATE_FILE).read_bytes()
    assert MARKER not in state
    assert key_text.encode() not in _on_disk(folder)
    workspace_id = store.read_state(str(folder)).workspace_id
    assert (data_key_ref(workspace_id).service, "data-key-v1") in keyring.saved


def test_a_key_is_made_once_and_a_broken_one_counts_as_lost(keyring: Keyring) -> None:
    keys = KeyringWorkspaceKeys(keyring)
    workspace_id = new_workspace_id()
    keys.create(workspace_id)
    first = keys.key(workspace_id)
    keys.create(workspace_id)
    assert keys.key(workspace_id) == first
    assert len(first) == 32

    keyring.saved[data_key_ref(workspace_id).service, "data-key-v1"] = "not base64!"
    with pytest.raises(WorkspaceKeyMissingError):
        keys.key(workspace_id)


# The workspace service


@pytest.fixture
def registry(tmp_path: Path) -> Iterator[SqliteRegistry]:
    made = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
    try:
        yield made
    finally:
        made.close()


def _service(
    registry: SqliteRegistry, store: FileWorkspaceStore, volume: Volume
) -> tuple[WorkspaceService, RegistryService]:
    names = RegistryService(registry, now=lambda: NOW)
    return WorkspaceService(registry, names, store, volume, now=lambda: NOW), names


def test_strict_privacy_is_refused_unless_the_disk_is_confirmed_encrypted(
    registry: SqliteRegistry, store: FileWorkspaceStore
) -> None:
    for status in (VolumeStatus.NOT_ENCRYPTED, VolumeStatus.UNKNOWN):
        workspaces, names = _service(registry, store, Volume(status))
        client = names.create_client(f"Client {status.value}")
        made = workspaces.create(client.id, "Q4").workspace

        with pytest.raises(StrictVolumeError) as raised:
            workspaces.set_strict_privacy(made.id, on=True, active_client=client.id)
        assert "BitLocker or FileVault" in raised.value.message
        assert not workspaces.get(made.id, active_client=client.id).strict_privacy
        assert not store.sealed(made.folder)

        names.set_client_strict_privacy(client.id, on=True)
        with pytest.raises(StrictVolumeError):
            workspaces.open(made.id, active_client=client.id)
        with pytest.raises(StrictVolumeError):
            workspaces.add_artifact(made.id, _artifact(CONTENT), CONTENT, active_client=client.id)


def test_the_refusal_names_the_workspace_or_the_client_whichever_has_strict_on(
    registry: SqliteRegistry, store: FileWorkspaceStore
) -> None:
    volume = Volume()
    workspaces, names = _service(registry, store, volume)
    client = names.create_client("Northwind")
    made = workspaces.create(client.id, "Q4").workspace
    workspaces.set_strict_privacy(made.id, on=True, active_client=client.id)
    assert store.sealed(made.folder)
    volume.status = VolumeStatus.NOT_ENCRYPTED
    workspaces, names = _service(registry, store, volume)  # a fresh check of the disk

    with pytest.raises(StrictVolumeError) as by_workspace:
        workspaces.open(made.id, active_client=client.id)
    assert by_workspace.value.client is None
    assert "turn strict privacy off for this workspace" in by_workspace.value.message
    assert "stay encrypted and still open on this computer" in by_workspace.value.message

    names.set_client_strict_privacy(client.id, on=True)
    with pytest.raises(StrictVolumeError) as by_client:
        workspaces.open(made.id, active_client=client.id)
    assert by_client.value.client == "Northwind"
    assert "turn strict privacy off for client Northwind" in by_client.value.message
    assert "for this workspace" not in by_client.value.message


def test_turning_strict_off_on_an_unencrypted_disk_keeps_the_files_readable(
    registry: SqliteRegistry, store: FileWorkspaceStore
) -> None:
    volume = Volume()
    workspaces, names = _service(registry, store, volume)
    client = names.create_client("Acme")
    made = workspaces.create(client.id, "Q4").workspace
    artifact = _artifact(CONTENT)
    workspaces.add_artifact(made.id, artifact, CONTENT, active_client=client.id)
    workspaces.set_strict_privacy(made.id, on=True, active_client=client.id)
    volume.status = VolumeStatus.UNKNOWN
    workspaces, names = _service(registry, store, volume)  # a fresh check of the disk

    workspaces.set_strict_privacy(made.id, on=False, active_client=client.id)
    assert store.sealed(made.folder)
    assert workspaces.open(made.id, active_client=client.id) is not None
    assert store.artifact_path(made.folder, artifact.id).read_bytes() == CONTENT


def test_a_strict_workspace_is_sealed_and_stays_sealed_when_strict_goes_off(
    registry: SqliteRegistry, store: FileWorkspaceStore
) -> None:
    volume = Volume()
    workspaces, names = _service(registry, store, volume)
    client = names.create_client("Acme")
    made = workspaces.create(client.id, "Q4").workspace
    artifact = _artifact(CONTENT)
    workspaces.add_artifact(made.id, artifact, CONTENT, active_client=client.id)
    assert not store.sealed(made.folder)

    workspaces.set_strict_privacy(made.id, on=True, active_client=client.id)
    assert store.sealed(made.folder)
    assert MARKER not in _on_disk(Path(made.folder))

    workspaces.set_strict_privacy(made.id, on=False, active_client=client.id)
    workspaces.open(made.id, active_client=client.id)
    assert store.sealed(made.folder)
    assert workspaces.read_artifact(made.id, artifact.id, active_client=client.id) == CONTENT
    path = workspaces.artifact_path(made.id, artifact.id, active_client=client.id)
    assert path.read_bytes() == CONTENT
    workspaces.close(made.id, active_client=client.id)
    assert not path.exists()
    assert volume.asked == 1  # asked once per folder


def test_a_strict_clients_new_workspace_is_sealed_from_the_start(
    registry: SqliteRegistry, store: FileWorkspaceStore
) -> None:
    workspaces, names = _service(registry, store, Volume())
    client = names.create_client("Acme")
    names.set_client_strict_privacy(client.id, on=True)
    made = workspaces.create(client.id, "Q4").workspace

    assert store.sealed(made.folder)
    workspaces.add_artifact(made.id, _artifact(CONTENT), CONTENT, active_client=client.id)
    assert MARKER not in _on_disk(Path(made.folder))


def test_settings_storage_counts_the_clients_strict_workspaces_and_checks_again(
    registry: SqliteRegistry, store: FileWorkspaceStore, tmp_path: Path
) -> None:
    """Board 44: the Privacy and storage card's numbers."""
    volume = Volume()
    workspaces, names = _service(registry, store, volume)
    client = names.create_client("Northwind")
    other = names.create_client("Acme")
    sealed = workspaces.create(client.id, "Sealed").workspace
    workspaces.set_strict_privacy(sealed.id, on=True, active_client=client.id)
    workspaces.create(client.id, "Plain")
    workspaces.create(other.id, "Elsewhere")
    data = tmp_path / "data"

    seen = workspaces.storage(data, client.id)
    assert (seen.volume, seen.sealed, seen.waiting) == (VolumeStatus.ENCRYPTED, 1, 0)

    names.set_client_strict_privacy(client.id, on=True)  # "Plain" seals on next use
    volume.status = VolumeStatus.NOT_ENCRYPTED
    kept = workspaces.storage(data, client.id)
    assert (kept.volume, kept.sealed, kept.waiting) == (VolumeStatus.ENCRYPTED, 1, 1)
    assert workspaces.storage(data, client.id, again=True).volume is VolumeStatus.NOT_ENCRYPTED
    assert workspaces.storage(data, other.id).sealed == 0
