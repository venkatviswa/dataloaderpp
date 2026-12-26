"""``SqliteRegistry``: the only code that opens registry.sqlite (INT-006, STO-05, ENV-02, ENV-10).

Foreign keys are on for every connection, each public method is one transaction, and the
schema rules live in the database: case-blind unique names among active siblings, at
most one active production environment per family, and triggers that refuse to delete a
registry row. Errors name the kind of record and the rule, never a name.
"""

from __future__ import annotations

import contextlib
import os
import sqlite3
import sys
import threading
from collections.abc import Iterable, Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, Self

from dataloaderpp.core.bindings import EnvironmentBinding
from dataloaderpp.core.connections import ConnectionProfile, KeyringRef
from dataloaderpp.core.registry import (
    Client,
    Environment,
    OrgFamily,
    RecentEntry,
    RegistryConflictError,
    RegistryNotFoundError,
    RegistryVersionError,
    name_key,
)
from dataloaderpp.core.workspace import Workspace, WorkspaceNotFoundError
from dataloaderpp.infrastructure.locations import data_dir
from dataloaderpp.infrastructure.registry.migrations import MIGRATIONS, SCHEMA_VERSION

REGISTRY_FILE: Final = "registry.sqlite"

_CONFLICTS: Final = {
    "environments_one_production": "This org family already has an active production "
    "environment. Archive it first, or choose another type.",
    "clients.name_key": "Another active client already has this name.",
    "org_families.client_id, org_families.name_key": "Another active org family of this "
    "client already has this name.",
    "environments.org_family_id, environments.name_key": "Another active environment in "
    "this org family already has this alias.",
    "workspaces.scope_key, workspaces.name_key": "Another active workspace of this client "
    "already has this name.",
    "workspaces.folder": "Another workspace already uses this folder.",
    "connection_profiles.environment_id, connection_profiles.name_key": "Another active "
    "connection profile of this environment already has this name.",
}


def registry_path(environ: Mapping[str, str]) -> Path:
    """``registry.sqlite`` in the user data folder (or ``DLPP_DATA_DIR``)."""
    return data_dir(environ) / REGISTRY_FILE


def _iso(moment: datetime | None) -> str | None:
    return None if moment is None else moment.astimezone(UTC).isoformat()


def _conflict_message(error: sqlite3.IntegrityError) -> str:
    text = str(error)
    if "environments.org_family_id" in text and "name_key" not in text:
        return _CONFLICTS["environments_one_production"]
    for key, message in _CONFLICTS.items():
        if text.endswith(key):
            return message
    return "The change breaks a registry rule."


def _create_owner_only(path: Path) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.exists():
        handle = os.open(path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(handle)
    if sys.platform != "win32":
        path.chmod(0o600)


class SqliteRegistry:
    """The registry store over one ``registry.sqlite`` file."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._db = connection
        # One connection shared by the window's thread and a background job (INT-031:
        # validation runs off the window's thread); every use holds this lock.
        self._lock = threading.RLock()

    @classmethod
    def open(cls, path: Path) -> Self:
        """Open or create the file and bring it to the current schema version."""
        _create_owner_only(path)
        connection = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            store = cls(connection)
            store._migrate()
        except BaseException:
            connection.close()
            raise
        return store

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def schema_version(self) -> int:
        with self._lock:
            return int(self._db.execute("PRAGMA user_version").fetchone()[0])

    def _migrate(self) -> None:
        found = self.schema_version()
        if found > SCHEMA_VERSION:
            raise RegistryVersionError(found, SCHEMA_VERSION)
        for version in range(found, SCHEMA_VERSION):
            with self._transaction():
                if int(self._db.execute("PRAGMA user_version").fetchone()[0]) > version:
                    continue  # another process ran this step while this one waited
                for statement in MIGRATIONS[version]:
                    self._db.execute(statement)
                self._db.execute(f"PRAGMA user_version = {version + 1}")

    @contextlib.contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    def _write(self, kind: str, sql: str, params: Mapping[str, Any]) -> int:
        try:
            with self._transaction() as db:
                return db.execute(sql, params).rowcount
        except sqlite3.IntegrityError as error:
            if "FOREIGN KEY" in str(error):
                raise RegistryNotFoundError(kind) from None
            raise RegistryConflictError(_conflict_message(error)) from None

    def _rows(self, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
        with self._lock:
            cursor = self._db.execute(sql, params)
            names = [column[0] for column in cursor.description]
            return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]

    def _one(self, kind: str, sql: str, params: Mapping[str, Any]) -> dict[str, Any]:
        rows = self._rows(sql, params)
        if not rows:
            raise RegistryNotFoundError(kind)
        return rows[0]

    # Clients

    @staticmethod
    def _client_params(client: Client) -> dict[str, Any]:
        return {
            "id": client.id,
            "display_name": client.display_name,
            "name_key": name_key(client.display_name),
            "status": client.status.value,
            "created_at": _iso(client.created_at),
            "archived_at": _iso(client.archived_at),
            "strict_privacy": int(client.strict_privacy),
        }

    def add_client(self, client: Client) -> None:
        self._write(
            "client",
            "INSERT INTO clients (id, display_name, name_key, status, created_at, archived_at, "
            "strict_privacy) VALUES "
            "(:id, :display_name, :name_key, :status, :created_at, :archived_at, :strict_privacy)",
            self._client_params(client),
        )

    def update_client(self, client: Client) -> None:
        changed = self._write(
            "client",
            "UPDATE clients SET display_name = :display_name, name_key = :name_key, "
            "status = :status, archived_at = :archived_at, strict_privacy = :strict_privacy "
            "WHERE id = :id",
            self._client_params(client),
        )
        if changed == 0:
            raise RegistryNotFoundError("client")

    _CLIENT_COLUMNS: Final = "id, display_name, status, created_at, archived_at, strict_privacy"

    def get_client(self, client_id: str) -> Client:
        row = self._one(
            "client",
            f"SELECT {self._CLIENT_COLUMNS} FROM clients WHERE id = :id",  # noqa: S608 - fixed columns
            {"id": client_id},
        )
        return Client.model_validate(row)

    def list_clients(self, *, include_archived: bool) -> list[Client]:
        rows = self._rows(
            f"SELECT {self._CLIENT_COLUMNS} FROM clients "  # noqa: S608 - fixed columns
            "WHERE :all OR status = 'active' ORDER BY name_key, created_at",
            {"all": include_archived},
        )
        return [Client.model_validate(row) for row in rows]

    # Org families

    @staticmethod
    def _family_params(family: OrgFamily) -> dict[str, Any]:
        return {
            "id": family.id,
            "client_id": family.client_id,
            "display_name": family.display_name,
            "name_key": name_key(family.display_name),
            "status": family.status.value,
            "created_at": _iso(family.created_at),
            "archived_at": _iso(family.archived_at),
        }

    def add_family(self, family: OrgFamily) -> None:
        self._write(
            "client",
            "INSERT INTO org_families VALUES "
            "(:id, :client_id, :display_name, :name_key, :status, :created_at, :archived_at)",
            self._family_params(family),
        )

    def update_family(self, family: OrgFamily) -> None:
        changed = self._write(
            "org family",
            "UPDATE org_families SET display_name = :display_name, name_key = :name_key, "
            "status = :status, archived_at = :archived_at "
            "WHERE id = :id AND client_id = :client_id",
            self._family_params(family),
        )
        if changed == 0:
            raise RegistryNotFoundError("org family")

    _FAMILY_COLUMNS: Final = "id, client_id, display_name, status, created_at, archived_at"

    def get_family(self, family_id: str) -> OrgFamily:
        row = self._one(
            "org family",
            f"SELECT {self._FAMILY_COLUMNS} FROM org_families WHERE id = :id",  # noqa: S608 - fixed columns
            {"id": family_id},
        )
        return OrgFamily.model_validate(row)

    def list_families(self, client_id: str, *, include_archived: bool) -> list[OrgFamily]:
        rows = self._rows(
            f"SELECT {self._FAMILY_COLUMNS} FROM org_families "  # noqa: S608 - fixed columns
            "WHERE client_id = :client_id AND (:all OR status = 'active') "
            "ORDER BY name_key, created_at",
            {"client_id": client_id, "all": include_archived},
        )
        return [OrgFamily.model_validate(row) for row in rows]

    # Environments

    @staticmethod
    def _environment_params(environment: Environment) -> dict[str, Any]:
        return {
            "id": environment.id,
            "org_family_id": environment.org_family_id,
            "alias": environment.alias,
            "name_key": name_key(environment.alias),
            "expected_type": environment.expected_type.value,
            "access_policy": environment.access_policy.value,
            "status": environment.status.value,
            "created_at": _iso(environment.created_at),
            "archived_at": _iso(environment.archived_at),
            "access_chosen": int(environment.access_chosen),
        }

    def add_environment(self, environment: Environment) -> None:
        self._write(
            "org family",
            "INSERT INTO environments VALUES (:id, :org_family_id, :alias, :name_key, "
            ":expected_type, :access_policy, :status, :created_at, :archived_at, :access_chosen)",
            self._environment_params(environment),
        )

    def update_environment(self, environment: Environment) -> None:
        changed = self._write(
            "environment",
            "UPDATE environments SET alias = :alias, name_key = :name_key, "
            "expected_type = :expected_type, access_policy = :access_policy, "
            "status = :status, archived_at = :archived_at, access_chosen = :access_chosen "
            "WHERE id = :id AND org_family_id = :org_family_id",
            self._environment_params(environment),
        )
        if changed == 0:
            raise RegistryNotFoundError("environment")

    _ENVIRONMENT_COLUMNS: Final = (
        "id, org_family_id, alias, expected_type, access_policy, status, created_at, "
        "archived_at, access_chosen"
    )

    def get_environment(self, environment_id: str) -> Environment:
        row = self._one(
            "environment",
            f"SELECT {self._ENVIRONMENT_COLUMNS} FROM environments WHERE id = :id",  # noqa: S608 - fixed columns
            {"id": environment_id},
        )
        return _environment(row)

    def list_environments(self, family_id: str, *, include_archived: bool) -> list[Environment]:
        rows = self._rows(
            f"SELECT {self._ENVIRONMENT_COLUMNS} FROM environments "  # noqa: S608 - fixed columns
            "WHERE org_family_id = :family_id AND (:all OR status = 'active') "
            "ORDER BY name_key, created_at",
            {"family_id": family_id, "all": include_archived},
        )
        return [_environment(row) for row in rows]

    # Connection profiles (INT-020, ENV-07)

    @staticmethod
    def _profile_params(profile: ConnectionProfile) -> dict[str, Any]:
        ref = profile.secret_ref
        return {
            "id": profile.id,
            "environment_id": profile.environment_id,
            "display_name": profile.display_name,
            "name_key": name_key(profile.display_name),
            "method": profile.method.value,
            "login_host": profile.login_host.value,
            "my_domain": profile.my_domain,
            "sf_target": profile.sf_target,
            "keychain_service": None if ref is None else ref.service,
            "keychain_account": None if ref is None else ref.account,
            "status": profile.status.value,
            "created_at": _iso(profile.created_at),
            "archived_at": _iso(profile.archived_at),
            "verified_user_id": profile.verified_user_id,
            "consumer_key": profile.consumer_key,
        }

    @staticmethod
    def _profile(row: dict[str, Any]) -> ConnectionProfile:
        service, account = row.pop("keychain_service"), row.pop("keychain_account")
        if service is not None:
            row["secret_ref"] = KeyringRef(service=service, account=account)
        return ConnectionProfile.model_validate(row)

    def add_profile(self, profile: ConnectionProfile) -> None:
        self._write(
            "environment",
            "INSERT INTO connection_profiles VALUES (:id, :environment_id, :display_name, "
            ":name_key, :method, :login_host, :my_domain, :sf_target, :keychain_service, "
            ":keychain_account, :status, :created_at, :archived_at, :verified_user_id, "
            ":consumer_key)",
            self._profile_params(profile),
        )

    def update_profile(self, profile: ConnectionProfile) -> None:
        changed = self._write(
            "connection profile",
            "UPDATE connection_profiles SET display_name = :display_name, "
            "name_key = :name_key, login_host = :login_host, my_domain = :my_domain, "
            "sf_target = :sf_target, keychain_service = :keychain_service, "
            "keychain_account = :keychain_account, status = :status, archived_at = :archived_at, "
            "verified_user_id = :verified_user_id, consumer_key = :consumer_key "
            "WHERE id = :id AND environment_id = :environment_id AND method = :method",
            self._profile_params(profile),
        )
        if changed == 0:
            raise RegistryNotFoundError("connection profile")

    _PROFILE_COLUMNS: Final = (
        "id, environment_id, display_name, method, login_host, my_domain, sf_target, "
        "keychain_service, keychain_account, status, created_at, archived_at, verified_user_id, "
        "consumer_key"
    )

    def get_profile(self, profile_id: str) -> ConnectionProfile:
        row = self._one(
            "connection profile",
            f"SELECT {self._PROFILE_COLUMNS} FROM connection_profiles WHERE id = :id",  # noqa: S608 - fixed columns
            {"id": profile_id},
        )
        return self._profile(row)

    def list_profiles(
        self, environment_id: str, *, include_archived: bool
    ) -> list[ConnectionProfile]:
        rows = self._rows(
            f"SELECT {self._PROFILE_COLUMNS} FROM connection_profiles "  # noqa: S608 - fixed columns
            "WHERE environment_id = :environment_id AND (:all OR status = 'active') "
            "ORDER BY name_key, created_at",
            {"environment_id": environment_id, "all": include_archived},
        )
        return [self._profile(row) for row in rows]

    # Environment bindings (INT-021, ENV-12, CON-07): added, never changed

    _BINDING_COLUMNS: Final = (
        "id, environment_id, profile_id, version, org_id, verified_type, auth_method, "
        "api_version, instance_url, verified_at"
    )

    def add_binding(self, binding: EnvironmentBinding) -> None:
        params = binding.model_dump(mode="json")
        params["verified_at"] = _iso(binding.verified_at)
        try:
            with self._transaction() as db:
                db.execute(
                    "INSERT INTO environment_bindings VALUES (:id, :environment_id, "
                    ":profile_id, :version, :org_id, :verified_type, :auth_method, "
                    ":api_version, :instance_url, :verified_at)",
                    params,
                )
        except sqlite3.IntegrityError as error:
            if "FOREIGN KEY" in str(error):
                raise RegistryNotFoundError("environment") from None
            msg = "This environment already has a binding with that version."
            raise RegistryConflictError(msg) from None

    def list_bindings(self, environment_id: str) -> list[EnvironmentBinding]:
        """Every binding of a leaf, newest first."""
        rows = self._rows(
            f"SELECT {self._BINDING_COLUMNS} FROM environment_bindings "  # noqa: S608 - fixed columns
            "WHERE environment_id = :environment_id ORDER BY version DESC",
            {"environment_id": environment_id},
        )
        return [EnvironmentBinding.model_validate(row) for row in rows]

    def latest_binding(self, environment_id: str) -> EnvironmentBinding | None:
        bindings = self.list_bindings(environment_id)
        return bindings[0] if bindings else None

    def leaves_bound_to(self, org_id: str) -> list[str]:
        """Active leaves whose newest binding is to this org (CON-04 duplicate check)."""
        rows = self._rows(
            "SELECT b.environment_id FROM environment_bindings AS b "
            "JOIN environments AS e ON e.id = b.environment_id "
            "WHERE e.status = 'active' AND b.org_id = :org_id AND b.version = ("
            "SELECT max(version) FROM environment_bindings WHERE environment_id = b.environment_id"
            ") ORDER BY b.environment_id",
            {"org_id": org_id},
        )
        return [row["environment_id"] for row in rows]

    # Recents (STO-08)

    def put_recent(self, entry: RecentEntry, *, keep: int) -> None:
        """Add or refresh one entry, then keep only the newest ``keep`` in its scope."""
        scope = entry.client_id or ""
        params = {
            "id": entry.id,
            "scope_key": scope,
            "client_id": entry.client_id,
            "kind": entry.kind.value,
            "ref_id": entry.ref_id,
            "source_path": entry.source_path,
            "ref_key": entry.ref_key,
            "opened_at": _iso(entry.opened_at),
            "keep": keep,
        }
        try:
            with self._transaction() as db:
                db.execute(
                    "INSERT INTO recents VALUES (:id, :scope_key, :client_id, :kind, :ref_id, "
                    ":source_path, :ref_key, :opened_at, "
                    "(SELECT coalesce(max(seq), 0) + 1 FROM recents)) "
                    "ON CONFLICT (scope_key, kind, ref_key) DO UPDATE SET "
                    "opened_at = excluded.opened_at, seq = excluded.seq",
                    params,
                )
                db.execute(
                    "DELETE FROM recents WHERE scope_key = :scope_key AND id NOT IN "
                    "(SELECT id FROM recents WHERE scope_key = :scope_key "
                    "ORDER BY opened_at DESC, seq DESC LIMIT :keep)",
                    params,
                )
        except sqlite3.IntegrityError:
            raise RegistryNotFoundError("client") from None

    def list_recents(self, client_id: str | None) -> list[RecentEntry]:
        rows = self._rows(
            "SELECT id, client_id, kind, ref_id, source_path, opened_at FROM recents "
            "WHERE scope_key = :scope_key ORDER BY opened_at DESC, seq DESC",
            {"scope_key": client_id or ""},
        )
        return [RecentEntry.model_validate(row) for row in rows]

    def clear_recents(self, client_id: str | None) -> int:
        with self._transaction() as db:
            return db.execute(
                "DELETE FROM recents WHERE scope_key = :scope_key", {"scope_key": client_id or ""}
            ).rowcount

    def clear_all_recents(self) -> int:
        with self._transaction() as db:
            return db.execute("DELETE FROM recents").rowcount

    def remember_recents(self) -> bool:
        with self._lock:
            row = self._db.execute(
                "SELECT remember_recents FROM app_settings WHERE id = 1"
            ).fetchone()
        return bool(row[0])

    def set_remember_recents(self, *, enabled: bool) -> None:
        with self._transaction() as db:
            db.execute(
                "UPDATE app_settings SET remember_recents = :enabled WHERE id = 1",
                {"enabled": int(enabled)},
            )

    def last_client(self) -> str | None:
        """The client picked last (INT-115): its ID, '' for Unassigned, None for none yet."""
        with self._lock:
            row = self._db.execute("SELECT last_client FROM app_settings WHERE id = 1").fetchone()
        return None if row[0] is None else str(row[0])

    def set_last_client(self, key: str) -> None:
        with self._transaction() as db:
            db.execute("UPDATE app_settings SET last_client = :key WHERE id = 1", {"key": key})

    # Environment Manager tree state (INT-013, ENV-03)

    def expanded_nodes(self) -> frozenset[str]:
        with self._lock:
            rows = self._db.execute("SELECT node_id FROM tree_state").fetchall()
        return frozenset(str(row[0]) for row in rows)

    def set_expanded_nodes(self, node_ids: Iterable[str]) -> None:
        """Replace the expanded set whole, in one transaction."""
        wanted = sorted(set(node_ids))
        with self._transaction() as db:
            db.execute("DELETE FROM tree_state")
            db.executemany("INSERT INTO tree_state VALUES (?)", [(n,) for n in wanted])

    # Workspace index (INT-007, STO-06)

    @staticmethod
    def _workspace_params(workspace: Workspace) -> dict[str, Any]:
        return {
            "id": workspace.id,
            "scope_key": workspace.client_id or "",
            "client_id": workspace.client_id,
            "display_name": workspace.display_name,
            "name_key": name_key(workspace.display_name),
            "location": workspace.location.value,
            "folder": workspace.folder,
            "retention": workspace.retention.value,
            "status": workspace.status.value,
            "created_at": _iso(workspace.created_at),
            "archived_at": _iso(workspace.archived_at),
            "strict_privacy": int(workspace.strict_privacy),
        }

    def add_workspace(self, workspace: Workspace) -> None:
        self._write(
            "client",
            "INSERT INTO workspaces (id, scope_key, client_id, display_name, name_key, location, "
            "folder, retention, status, created_at, archived_at, strict_privacy) VALUES (:id, "
            ":scope_key, :client_id, :display_name, :name_key, :location, :folder, :retention, "
            ":status, :created_at, :archived_at, :strict_privacy)",
            self._workspace_params(workspace),
        )

    def update_workspace(self, workspace: Workspace) -> None:
        """Change the name, retention or status; the scope and folder never change here."""
        changed = self._write(
            "client",
            "UPDATE workspaces SET display_name = :display_name, name_key = :name_key, "
            "retention = :retention, status = :status, archived_at = :archived_at, "
            "strict_privacy = :strict_privacy WHERE id = :id",
            self._workspace_params(workspace),
        )
        if changed == 0:
            raise WorkspaceNotFoundError

    def assign_workspace(self, workspace: Workspace) -> None:
        """Give an Unassigned workspace its client and folder (ENV-09). A workspace that
        already has a client is never moved, so it reads as not found here."""
        changed = self._write(
            "client",
            "UPDATE workspaces SET client_id = :client_id, scope_key = :scope_key, "
            "folder = :folder WHERE id = :id AND client_id IS NULL",
            self._workspace_params(workspace),
        )
        if changed == 0:
            raise WorkspaceNotFoundError

    _WORKSPACE_COLUMNS: Final = (
        "id, client_id, display_name, location, folder, retention, status, created_at, "
        "archived_at, strict_privacy"
    )

    def get_workspace(self, workspace_id: str) -> Workspace:
        rows = self._rows(
            f"SELECT {self._WORKSPACE_COLUMNS} FROM workspaces WHERE id = :id",  # noqa: S608 - fixed columns
            {"id": workspace_id},
        )
        if not rows:
            raise WorkspaceNotFoundError
        return Workspace.model_validate(rows[0])

    def list_workspaces(self, client_id: str | None, *, include_archived: bool) -> list[Workspace]:
        rows = self._rows(
            f"SELECT {self._WORKSPACE_COLUMNS} FROM workspaces "  # noqa: S608 - fixed columns
            "WHERE scope_key = :scope AND (:all OR status = 'active') "
            "ORDER BY name_key, created_at",
            {"scope": client_id or "", "all": include_archived},
        )
        return [Workspace.model_validate(row) for row in rows]


def _environment(row: dict[str, Any]) -> Environment:
    return Environment.model_validate(row | {"access_chosen": bool(row["access_chosen"])})
